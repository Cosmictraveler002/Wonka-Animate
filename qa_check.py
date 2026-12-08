import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

import validate_project

ROOT = Path(__file__).resolve().parent


def build_transitions_sheet(final_mp4: Path, proj_dir: Path, dur: float, audit: dict) -> Path:
    """Emit preview_frames/qa_transitions_sheet.png with 4-frame micro-bursts around cuts, stamps, and charAfter swaps."""
    out_dir = proj_dir / "preview_frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_sheet = out_dir / "qa_transitions_sheet.png"

    events: list[tuple[float, str]] = []
    seen_ts: set[float] = set()

    def add_event(t_val: float, label: str) -> None:
        key = round(t_val, 2)
        if key in seen_ts:
            return
        seen_ts.add(key)
        events.append((t_val, label))

    for sw in audit.get("charAfterSwaps", []):
        add_event(float(sw["t"]), f"{sw['id']} CHAR->{sw['pose']}")
    for st in audit.get("stampTriggers", []):
        add_event(float(st["t"]), f"{st['sceneId']} STAMP")
    for sb in audit.get("sceneBoundaries", []):
        tag = "BG" if sb.get("bgMontage") else "CUT"
        add_event(float(sb["t"]), f"{sb['id']} {tag}")

    events.sort(key=lambda x: x[0])
    if not events:
        return out_sheet

    tw, th = 225, 400
    header_h = 26
    burst_offsets = [-0.15, 0.0, 0.15, 0.30]
    row_pairs: list[Image.Image] = []

    tmp_frame = out_dir / "_qa_burst_tmp.png"
    for idx in range(0, len(events), 2):
        pair_imgs: list[Image.Image] = []
        for ev_t, ev_lbl in events[idx : idx + 2]:
            block = Image.new("RGB", (tw * 4, th + header_h), (18, 18, 18))
            d = ImageDraw.Draw(block)
            d.text((8, 5), f"{ev_lbl} @ {ev_t:.2f}s", fill=(255, 212, 46))
            for col, off in enumerate(burst_offsets):
                ts = max(0.0, min(dur - 0.04, ev_t + off))
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(final_mp4), "-frames:v", "1", "-vf", f"scale={tw}:{th}", str(tmp_frame)],
                    check=True,
                )
                im = Image.open(tmp_frame).convert("RGB")
                di = ImageDraw.Draw(im)
                di.rectangle([4, 4, 82, 24], fill=(17, 17, 17))
                di.text((8, 7), f"{ts:.2f}s", fill=(255, 255, 255) if abs(off) > 0.01 else (255, 212, 46))
                block.paste(im, (col * tw, header_h))
            pair_imgs.append(block)

        row_w = tw * 8
        row = Image.new("RGB", (row_w, th + header_h), (12, 12, 12))
        row.paste(pair_imgs[0], (0, 0))
        if len(pair_imgs) > 1:
            row.paste(pair_imgs[1], (tw * 4, 0))
        row_pairs.append(row)

    if tmp_frame.exists():
        tmp_frame.unlink()

    sheet = Image.new("RGB", (tw * 8, sum(r.height for r in row_pairs)), (12, 12, 12))
    y = 0
    for r in row_pairs:
        sheet.paste(r, (0, y))
        y += r.height
    sheet.save(out_sheet)
    return out_sheet


def run_qa(project_name: str, emit_sheet: bool = True, allow_fast_montage: bool = False, allow_overlap: bool = False) -> dict:
    proj_dir = ROOT / "projects" / project_name
    cfg = json.loads((proj_dir / "project.json").read_text(encoding="utf-8"))
    final_mp4 = proj_dir / cfg.get("output_video", f"{project_name}_explainer.mp4")
    if not final_mp4.exists():
        raise FileNotFoundError(f"Missing final MP4: {final_mp4}")

    probe_raw = subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(final_mp4)],
        text=True,
    )
    probe = json.loads(probe_raw)
    v_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a_stream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    dur = float(probe["format"]["duration"])

    val_res = validate_project.validate(
        project_name, allow_fast_montage=allow_fast_montage, allow_overlap=allow_overlap
    )
    svg_hits = val_res["svg_hits"]
    cadence = val_res["cadence"] or {"scenes": 0, "scene_min_s": 0.0, "scene_max_s": 0.0, "scene_median_s": 0.0, "scene_cv": 0.0}

    words_data = json.loads((proj_dir / "audio" / "words.json").read_text(encoding="utf-8"))
    chunk_lens = [len(c["words"]) for c in words_data["chunks"]]

    ln_proc = subprocess.run(["ffmpeg", "-i", str(final_mp4), "-af", "loudnorm=print_format=summary", "-f", "null", "-"], capture_output=True, text=True)
    lufs_match = re.search(r"Input Integrated:\s+([-\d.]+)\s+LUFS", ln_proc.stderr)
    tp_match = re.search(r"Input True Peak:\s+([-\d.]+)\s+dBTP", ln_proc.stderr)
    lufs = float(lufs_match.group(1)) if lufs_match else None
    tp_dbtp = float(tp_match.group(1)) if tp_match else None

    if emit_sheet:
        qa_sheet = proj_dir / "preview_frames" / "final_qa_sheet.png"
        qa_sheet.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(final_mp4), "-vf", "fps=0.25,scale=270:480,tile=6x3", "-frames:v", "1", str(qa_sheet)],
            check=True,
        )
        build_transitions_sheet(final_mp4, proj_dir, dur, val_res.get("audit", {}))

    failures = list(val_res.get("errors", []))
    exp_w, exp_h, exp_fps = int(cfg.get("width", 1080)), int(cfg.get("height", 1920)), int(cfg.get("fps", 30))
    if int(v_stream["width"]) != exp_w or int(v_stream["height"]) != exp_h:
        failures.append(f"Video dimensions {v_stream['width']}x{v_stream['height']} != {exp_w}x{exp_h}")
    if v_stream["r_frame_rate"] != f"{exp_fps}/1" or v_stream["pix_fmt"] != "yuv420p":
        failures.append(f"Video format {v_stream['r_frame_rate']} {v_stream['pix_fmt']} != {exp_fps}/1 yuv420p")
    if max(chunk_lens) > 4:
        failures.append(f"Caption max chunk length {max(chunk_lens)} exceeds 4 words")
    if lufs is None or not (-15.5 <= lufs <= -12.5):
        failures.append(f"Loudness {lufs} LUFS outside -14.0 +/- 1.5 LUFS")
    if tp_dbtp is None or tp_dbtp > -1.0:
        failures.append(f"True peak {tp_dbtp} dBTP exceeds -1.0 dBTP")

    return {
        "ok": len(failures) == 0,
        "video": f"{v_stream['width']}x{v_stream['height']}",
        "fps": v_stream["r_frame_rate"],
        "pix_fmt": v_stream["pix_fmt"],
        "codec": v_stream["codec_name"],
        "audio_codec": a_stream["codec_name"],
        "sample_rate": int(a_stream["sample_rate"]),
        "duration_s": round(dur, 2),
        "size_mb": round(final_mp4.stat().st_size / (1024 * 1024), 2),
        "svg_hits": svg_hits,
        "scenes": cadence["scenes"],
        "scene_min_s": cadence["scene_min_s"],
        "scene_max_s": cadence["scene_max_s"],
        "scene_median_s": cadence["scene_median_s"],
        "scene_cv": cadence["scene_cv"],
        "word_count": words_data["word_count"],
        "wpm": words_data["wpm"],
        "wps": round(words_data["word_count"] / dur, 2),
        "caption_chunks": len(chunk_lens),
        "caption_min_words": min(chunk_lens),
        "caption_max_words": max(chunk_lens),
        "lufs": lufs,
        "true_peak_dbtp": tp_dbtp,
        "validation_warnings": val_res.get("warnings", []),
        "validation_errors": failures,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run automated QA check on exported video.")
    parser.add_argument("--project", default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-sheet", action="store_true")
    parser.add_argument("--allow-fast-montage", action="store_true")
    parser.add_argument("--allow-overlap", action="store_true")
    args = parser.parse_args()
    project = args.project or validate_project.sync_timings.find_default_project(ROOT)
    res = run_qa(
        project,
        emit_sheet=not args.no_sheet,
        allow_fast_montage=args.allow_fast_montage,
        allow_overlap=args.allow_overlap,
    )
    print(json.dumps(res, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
