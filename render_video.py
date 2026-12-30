import argparse
import base64
import functools
import http.server
import json
import os
import socketserver
import subprocess
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

import sync_timings
import validate_project

ROOT = Path(__file__).resolve().parent
CHROME_PATH = sync_timings.find_chrome_executable()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass


class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    request_queue_size = 128
    allow_reuse_address = True


def start_server() -> tuple[ThreadingServer, int]:
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    httpd = ThreadingServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def _render_chunk_worker(args: tuple) -> tuple[int, str, int, int]:
    worker_id, url, start_f, end_f, keys_slice, out_seg_path, width, height, fps = args
    t0 = time.perf_counter()
    deduped = 0
    captured = 0

    with sync_playwright() as p:
        launch_args = [
            "--disable-gpu-vsync",
            "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding",
        ]
        launch_kw = {"executable_path": CHROME_PATH} if CHROME_PATH else {}
        browser = p.chromium.launch(headless=True, args=launch_args, **launch_kw)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        cdp = page.context.new_cdp_session(page)
        page.goto(url, wait_until="domcontentloaded")
        page.evaluate("() => window.__initStage()")

        ff = subprocess.Popen(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
                "-vf", "scale=in_range=full:out_range=tv,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-threads", "2",
                "-g", str(fps), "-keyint_min", str(fps), "-sc_threshold", "0",
                "-pix_fmt", "yuv420p",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                str(out_seg_path),
            ],
            stdin=subprocess.PIPE,
        )
        assert ff.stdin is not None

        prev_key = None
        prev_jpg = None
        for offset, fkey in enumerate(keys_slice):
            f_idx = start_f + offset
            if fkey == prev_key and prev_jpg is not None:
                ff.stdin.write(prev_jpg)
                deduped += 1
                continue

            page.evaluate(f"() => window.__renderFrame({f_idx})")
            shot = cdp.send(
                "Page.captureScreenshot",
                {"format": "jpeg", "quality": 93, "fromSurface": True, "optimizeForSpeed": True},
            )
            jpg_bytes = base64.b64decode(shot["data"])
            ff.stdin.write(jpg_bytes)
            prev_key = fkey
            prev_jpg = jpg_bytes
            captured += 1

        ff.stdin.close()
        rc = ff.wait()
        browser.close()
        if rc != 0:
            raise RuntimeError(f"Worker {worker_id} FFmpeg exited with {rc}")

    elapsed = time.perf_counter() - t0
    print(f"[worker {worker_id}] frames {start_f}..{end_f - 1} ({captured} rendered, {deduped} deduped) in {elapsed:.1f}s", flush=True)
    return worker_id, str(out_seg_path), captured, deduped


def partition_balanced(keys: list[str], workers: int) -> list[tuple[int, int]]:
    """Split [0..N) into `workers` contiguous chunks with equal unique render cost."""
    n = len(keys)
    is_unique = []
    prev = None
    for k in keys:
        u = 1 if k != prev else 0
        is_unique.append(u)
        prev = k
    total_u = sum(is_unique)
    if total_u == 0 or workers <= 1:
        return [(0, n)]

    target_per_worker = total_u / workers
    bounds = []
    start = 0
    acc = 0
    for i, u in enumerate(is_unique):
        acc += u
        # Cut cleanly when chunk hits target and at least 1 frame left for remaining workers
        if len(bounds) < workers - 1 and acc >= target_per_worker and (i + 1) < n:
            bounds.append((start, i + 1))
            start = i + 1
            acc = 0
    if start < n:
        bounds.append((start, n))
    return bounds


def write_status(proj_dir: Path, payload: dict) -> None:
    (proj_dir / "export_status.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def resolve_stage_file(cfg: dict, stage_override: str | None = None) -> str:
    raw = stage_override or cfg.get("stage_template") or "stage.html"
    name = Path(str(raw)).name
    if not (ROOT / name).exists() or not name.startswith("stage") or not name.endswith(".html"):
        raise FileNotFoundError(f"Unknown stage template: {raw}")
    return name


def render_project(project_name: str, mode: str = "render", workers: int = 3, skip_validate: bool = False, stage_override: str | None = None) -> Path:
    t_start = time.perf_counter()
    proj_dir = ROOT / "projects" / project_name
    cfg = json.loads((proj_dir / "project.json").read_text(encoding="utf-8"))
    stage_file = resolve_stage_file(cfg, stage_override=stage_override)
    width = int(cfg.get("width", 1080))
    height = int(cfg.get("height", 1920))
    fps = int(cfg.get("fps", 30))
    out_name = cfg.get("output_video", f"{project_name}_explainer.mp4")

    if mode == "render" and not skip_validate:
        write_status(proj_dir, {"state": "validating", "progress": 3, "message": "Running pre-render validation gate..."})
        v_res = validate_project.validate(project_name, stage_override=stage_file)
        if not v_res["ok"]:
            msg = "Pre-render validation failed: " + "; ".join(v_res["errors"])
            write_status(proj_dir, {"state": "error", "progress": 0, "message": msg})
            raise RuntimeError(msg)
        for w in v_res.get("warnings", []):
            print(f"[validate warning] {w}")

    preview_dir = proj_dir / "preview_frames"
    preview_dir.mkdir(parents=True, exist_ok=True)

    httpd, port = start_server()
    url = f"http://127.0.0.1:{port}/{stage_file}?project={project_name}"

    try:
        with sync_playwright() as p:
            launch_kw = {"executable_path": CHROME_PATH} if CHROME_PATH else {}
            browser = p.chromium.launch(headless=True, **launch_kw)
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
            page.goto(url, wait_until="domcontentloaded")
            meta = page.evaluate("() => window.__initStage()")
            total_frames = int(meta["totalFrames"])
            total_dur = float(meta["totalDuration"])

            if mode == "preview":
                check_times = [2.5, 4.6, 7.0, 12.2, 18.4, 30.0, 33.2, 46.5, 53.5, 62.5, 70.0]
                for ts in check_times:
                    if ts >= total_dur:
                        continue
                    f_idx = min(total_frames - 1, int(round(ts * fps)))
                    page.evaluate(f"() => window.__renderFrame({f_idx})")
                    out_png = preview_dir / f"spot_{int(round(ts)):02d}s.png"
                    page.screenshot(path=str(out_png), type="png")
                browser.close()
                print(f"Saved preview frames to {preview_dir}")
                return preview_dir

            all_keys = page.evaluate(f"() => window.__getAllFrameKeys({total_frames})")
            browser.close()

        workers = max(1, min(workers, os.cpu_count() or 4, 8))
        ranges = partition_balanced(all_keys, workers)
        write_status(proj_dir, {"state": "rendering", "progress": 8, "total_frames": total_frames, "workers": len(ranges), "message": f"Rendering across {len(ranges)} balanced Chrome workers..."})

        seg_dir = proj_dir / "_render_segs"
        seg_dir.mkdir(parents=True, exist_ok=True)
        for old in seg_dir.glob("seg_*.mp4"):
            old.unlink()

        tasks = [
            (w, url, sf, ef, all_keys[sf:ef], str(seg_dir / f"seg_{w:02d}.mp4"), width, height, fps)
            for w, (sf, ef) in enumerate(ranges)
        ]

        seg_paths = []
        total_captured = 0
        total_deduped = 0
        with ProcessPoolExecutor(max_workers=len(tasks)) as ex:
            for wid, spath, cap_n, ded_n in sorted(ex.map(_render_chunk_worker, tasks), key=lambda x: x[0]):
                seg_paths.append(Path(spath))
                total_captured += cap_n
                total_deduped += ded_n

        write_status(proj_dir, {"state": "muxing", "progress": 90, "total_frames": total_frames, "message": "Concatenating segments & muxing audio..."})

        concat_txt = seg_dir / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{sp.as_posix()}'" for sp in seg_paths), encoding="utf-8")
        silent_mp4 = proj_dir / "stage_silent.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(silent_mp4)], check=True)

        final_mp4 = proj_dir / out_name
        audio_wav = proj_dir / "audio" / "audio_final.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(silent_mp4),
                "-i", str(audio_wav),
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k",
                # a designed mix is already mastered; levelling it again would flatten it
                "-af", "aresample=48000" if (proj_dir / "sfx" / "design_mix.wav").exists() else "loudnorm=I=-14:TP=-1.5:LRA=7,aresample=48000",
                "-ar", "48000", "-movflags", "+faststart", "-shortest",
                str(final_mp4),
            ],
            check=True,
        )

        for sp in seg_paths:
            sp.unlink(missing_ok=True)
        concat_txt.unlink(missing_ok=True)

        elapsed = time.perf_counter() - t_start
        write_status(proj_dir, {
            "state": "done",
            "progress": 100,
            "total_frames": total_frames,
            "captured": total_captured,
            "deduped": total_deduped,
            "elapsed_seconds": round(elapsed, 2),
            "output_file": out_name,
            "message": f"Export complete in {elapsed:.1f}s ({total_captured} rendered, {total_deduped} deduped)",
        })
        print(f"Exported {final_mp4} in {elapsed:.1f}s ({total_captured} rendered, {total_deduped} deduped)")
        return final_mp4
    except Exception as exc:
        write_status(proj_dir, {"state": "error", "progress": 0, "message": str(exc)})
        raise
    finally:
        httpd.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(description="High-speed parallel Playwright + FFmpeg video renderer.")
    parser.add_argument("--project", default=None)
    parser.add_argument("--mode", choices=["preview", "render"], default="render")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--skip-validate", action="store_true")
    parser.add_argument("--stage", default=None, help="Optional stage*.html template override")
    args = parser.parse_args()
    project = args.project or sync_timings.find_default_project(ROOT)
    render_project(project, mode=args.mode, workers=args.workers, skip_validate=args.skip_validate, stage_override=args.stage)


if __name__ == "__main__":
    main()
