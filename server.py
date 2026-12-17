import argparse
import functools
import http.server
import json
import mimetypes
import re
import socketserver
import subprocess
import threading
import urllib.parse
from pathlib import Path

import prepare_clips
import qa_check
import render_video
import sync_stage_rules
import sync_timings

ROOT = Path(__file__).resolve().parent
FUN_SFX_ROOT = sync_timings.resolve_fun_sfx_root()
FUN_SFX_CATALOG = FUN_SFX_ROOT / "catalog.json"

EXPORT_LOCK = threading.Lock()
ACTIVE_EXPORTS: dict[str, bool] = {}


def _default_project() -> str:
    try:
        return sync_timings.find_default_project(ROOT)
    except FileNotFoundError:
        return ""


def json_response(handler: http.server.BaseHTTPRequestHandler, status: int, data: object) -> None:
    raw = json.dumps(data, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(raw)


def read_json_body(handler: http.server.BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length) if length > 0 else b"{}"
    return json.loads(raw.decode("utf-8"))


def safe_project_dir(name: str) -> Path:
    clean = Path(name).name
    p = ROOT / "projects" / clean
    if not p.is_dir() or not (p / "project.json").exists():
        raise FileNotFoundError(f"Unknown project: {name}")
    return p


def list_stage_templates() -> list[dict]:
    sync_stage_rules.sync_all_stages(ROOT, quiet=True)
    files = sorted(ROOT.glob("stage*.html"), key=lambda p: (0 if p.name == "stage.html" else 1, p.name))
    out = []
    for p in files:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"<title>(.*?)</title>", txt, flags=re.I | re.S)
        title = m.group(1).strip() if m else p.stem
        out.append({"file": p.name, "label": title})
    return out


def list_character_assets(project_name: str = "") -> list[dict]:
    """Discover transparent character PNG/image assets from characters/, My characters/, and optional project/characters/."""
    exts = {".png", ".webp", ".jpg", ".jpeg"}
    scan_dirs: list[tuple[str, Path]] = [
        ("characters", ROOT / "characters"),
        ("My characters", ROOT / "My characters"),
    ]
    if project_name:
        clean = Path(project_name).name
        proj_chars = ROOT / "projects" / clean / "characters"
        if proj_chars.is_dir():
            scan_dirs.append((f"projects/{clean}/characters", proj_chars))

    seen_urls: set[str] = set()
    items: list[dict] = []
    for folder_label, dpath in scan_dirs:
        if not dpath.is_dir():
            continue
        for fpath in sorted(dpath.rglob("*")):
            if not fpath.is_file() or fpath.suffix.lower() not in exts:
                continue
            rel = fpath.relative_to(ROOT).as_posix()
            url = "/" + urllib.parse.quote(rel, safe="/")
            if url in seen_urls:
                continue
            seen_urls.add(url)
            items.append({
                "id": rel,
                "name": fpath.stem,
                "folder": folder_label,
                "url": url,
                "size_kb": max(1, round(fpath.stat().st_size / 1024)),
            })
    return items


def run_git(args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def run_export_bg(project_name: str, workers: int = 4) -> None:
    proj_dir = ROOT / "projects" / project_name
    try:
        ACTIVE_EXPORTS[project_name] = True
        prepare_clips.prepare_project_clips(project_name, force=False)
        prepare_clips.remix_project_audio(project_name)
        render_video.render_project(project_name, mode="render", workers=workers)
        qa = qa_check.run_qa(project_name, emit_sheet=True)
        status_path = proj_dir / "export_status.json"
        cur = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
        cur["qa"] = qa
        if not qa.get("ok", True):
            cur["state"] = "error"
            cur["message"] = "QA failed: " + "; ".join(qa.get("validation_errors", []))
        status_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    except Exception as exc:
        (proj_dir / "export_status.json").write_text(
            json.dumps({"state": "error", "progress": 0, "message": str(exc)}, indent=2),
            encoding="utf-8",
        )
    finally:
        ACTIVE_EXPORTS[project_name] = False


class WorkspaceHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def end_headers(self):
        # Prevent stale cached stage HTML/JS/CSS when creator studio assets are updated locally
        req_path = urllib.parse.urlparse(getattr(self, "path", "")).path.lower()
        if req_path.endswith((".html", ".js", ".css")):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def handle(self):
        try:
            super().handle()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def _is_forbidden(self, req_path: str) -> bool:
        parts = [p.lower() for p in Path(req_path).parts]
        return any(p == ".env" or p.startswith(".env.") or p == ".git" for p in parts)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if self._is_forbidden(path):
            self.send_error(403, "Forbidden")
            return

        if path in {"/", "/creator_workspace", "/creator_workspace/"}:
            target = ROOT / "creator_workspace.html"
            raw = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return

        if path == "/favicon.ico":
            fav = ROOT / "brand" / "favicon.ico"
            if fav.exists():
                raw = fav.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/x-icon")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_response(204)
            self.end_headers()
            return

        try:
            if path == "/api/stages":
                return json_response(self, 200, {"stages": list_stage_templates()})

            if path == "/api/characters":
                pname = qs.get("project", [""])[0]
                return json_response(self, 200, {
                    "characters": list_character_assets(pname),
                    "folders": ["characters", "My characters"],
                })

            if path == "/api/projects":
                projs = []
                p_root = ROOT / "projects"
                if p_root.is_dir():
                    for d in sorted(p_root.iterdir()):
                        if d.is_dir() and (d / "project.json").exists():
                            cfg = json.loads((d / "project.json").read_text(encoding="utf-8"))
                            projs.append({"name": d.name, "title": cfg.get("title", d.name)})
                return json_response(self, 200, {"projects": projs})

            if path == "/api/project":
                pname = qs.get("name", [_default_project()])[0]
                pdir = safe_project_dir(pname)
                cfg = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
                script = json.loads((pdir / "script.json").read_text(encoding="utf-8")) if (pdir / "script.json").exists() else {}
                overrides = json.loads((pdir / "overrides.json").read_text(encoding="utf-8")) if (pdir / "overrides.json").exists() else {"texts": {}, "transforms": {}, "captions": {}, "poses": {}, "charClips": []}
                if isinstance(overrides, dict):
                    overrides.setdefault("poses", {})
                    overrides.setdefault("charClips", [])
                words = json.loads((pdir / "audio" / "words.json").read_text(encoding="utf-8")) if (pdir / "audio" / "words.json").exists() else {}
                cues = json.loads((pdir / "sfx" / "cue_sheet.json").read_text(encoding="utf-8")) if (pdir / "sfx" / "cue_sheet.json").exists() else {"bgm": "0% (none)", "cues": []}
                status = json.loads((pdir / "export_status.json").read_text(encoding="utf-8")) if (pdir / "export_status.json").exists() else {"state": "idle", "progress": 0}
                out_file = pdir / cfg.get("output_video", f"{pname}_explainer.mp4")
                export_meta = {
                    "exists": out_file.exists(),
                    "filename": out_file.name,
                    "size_mb": round(out_file.stat().st_size / (1024 * 1024), 2) if out_file.exists() else 0,
                    "mtime": out_file.stat().st_mtime if out_file.exists() else 0,
                }
                return json_response(self, 200, {
                    "project": cfg,
                    "script": script,
                    "overrides": overrides,
                    "words": words,
                    "cue_sheet": cues,
                    "export_status": status,
                    "export_file": export_meta,
                })

            if path == "/api/sfx/catalog":
                if not FUN_SFX_CATALOG.exists():
                    return json_response(self, 200, {
                        "ownership_notice": prepare_clips.DEFAULT_OWNERSHIP_NOTICE,
                        "sounds": [],
                        "available": False,
                    })
                cat = json.loads(FUN_SFX_CATALOG.read_text(encoding="utf-8"))
                sounds = [
                    {
                        "id": s["id"],
                        "title": s["title"],
                        "category": s["category"],
                        "tags": s.get("tags", []),
                        "duration_seconds": s.get("audio", {}).get("duration_seconds", 0),
                        "intent": s.get("usage", {}).get("intent", ""),
                    }
                    for s in cat.get("sounds", [])
                ]
                return json_response(self, 200, {
                    "ownership_notice": prepare_clips.DEFAULT_OWNERSHIP_NOTICE,
                    "sounds": sounds,
                })

            if path == "/api/sfx/preview":
                sid = qs.get("id", [""])[0]
                cat = json.loads(FUN_SFX_CATALOG.read_text(encoding="utf-8"))
                match = next((s for s in cat.get("sounds", []) if s["id"] == sid), None)
                if not match:
                    return json_response(self, 404, {"error": "Sound ID not found"})
                audio_file = FUN_SFX_ROOT / match["audio_path"]
                if not audio_file.exists():
                    return json_response(self, 404, {"error": "Audio file missing"})
                raw = audio_file.read_bytes()
                ctype = mimetypes.guess_type(str(audio_file))[0] or "audio/mpeg"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/api/export/status":
                pname = qs.get("project", [_default_project()])[0]
                pdir = safe_project_dir(pname)
                status = json.loads((pdir / "export_status.json").read_text(encoding="utf-8")) if (pdir / "export_status.json").exists() else {"state": "idle", "progress": 0}
                status["running"] = ACTIVE_EXPORTS.get(pname, False)
                cfg = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
                out_file = pdir / cfg.get("output_video", f"{pname}_explainer.mp4")
                status["export_file"] = {
                    "exists": out_file.exists(),
                    "filename": out_file.name,
                    "size_mb": round(out_file.stat().st_size / (1024 * 1024), 2) if out_file.exists() else 0,
                    "mtime": out_file.stat().st_mtime if out_file.exists() else 0,
                }
                return json_response(self, 200, status)

            if path == "/api/download":
                pname = qs.get("project", [_default_project()])[0]
                pdir = safe_project_dir(pname)
                cfg = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
                out_file = pdir / cfg.get("output_video", f"{pname}_explainer.mp4")
                if not out_file.exists():
                    return json_response(self, 404, {"error": "No exported MP4 found yet. Run Export first."})
                size = out_file.stat().st_size
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Disposition", f'attachment; filename="{out_file.name}"')
                self.send_header("Content-Length", str(size))
                self.end_headers()
                with out_file.open("rb") as f:
                    while True:
                        buf = f.read(1024 * 256)
                        if not buf:
                            break
                        self.wfile.write(buf)
                return

            if path == "/api/git/history":
                rc, _, _ = run_git(["rev-parse", "--is-inside-work-tree"])
                if rc != 0:
                    return json_response(self, 200, {"initialized": False, "commits": [], "dirty": []})
                _, log_out, _ = run_git(["log", "-n", "20", "--pretty=format:%H|%h|%ai|%s"])
                _, st_out, _ = run_git(["status", "--short"])
                commits = []
                for line in log_out.splitlines():
                    if "|" in line:
                        h, sh, dt, msg = line.split("|", 3)
                        commits.append({"hash": h, "short": sh, "date": dt, "message": msg})
                dirty = [ln for ln in st_out.splitlines() if ln.strip()]
                return json_response(self, 200, {"initialized": True, "commits": commits, "dirty": dirty})

        except Exception as exc:
            return json_response(self, 500, {"error": str(exc)})

        super().do_GET()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            body = read_json_body(self)
            pname = qs.get("project", [body.get("project") or _default_project()])[0]

            if path == "/api/overrides":
                pdir = safe_project_dir(pname)
                ov = {
                    "texts": body.get("texts", {}),
                    "transforms": body.get("transforms", {}),
                    "captions": body.get("captions", {}),
                    "poses": body.get("poses", {}),
                    "charClips": body.get("charClips", []),
                }
                (pdir / "overrides.json").write_text(json.dumps(ov, indent=2), encoding="utf-8")
                return json_response(self, 200, {"ok": True, "overrides": ov})

            if path == "/api/stage_template":
                pdir = safe_project_dir(pname)
                st = Path(str(body.get("stage_template", "stage.html"))).name
                allowed = {s["file"] for s in list_stage_templates()}
                if st not in allowed:
                    return json_response(self, 400, {"error": f"Unknown stage template: {st}"})
                cfg_path = pdir / "project.json"
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                cfg["stage_template"] = st
                cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
                return json_response(self, 200, {"ok": True, "stage_template": st})

            if path == "/api/audio/remix":
                safe_project_dir(pname)
                cue_sheet = body.get("cue_sheet")
                updated = prepare_clips.remix_project_audio(pname, cue_sheet=cue_sheet)
                return json_response(self, 200, {
                    "ok": True,
                    "cue_sheet": updated,
                    "audio_url": f"/projects/{pname}/audio/audio_final.wav?v={int(threading.get_ident())}_{int((ROOT / 'projects' / pname / 'audio' / 'audio_final.wav').stat().st_mtime * 1000)}",
                })

            if path == "/api/export":
                pdir = safe_project_dir(pname)
                with EXPORT_LOCK:
                    if ACTIVE_EXPORTS.get(pname, False):
                        return json_response(self, 409, {"error": "Export already running for this project."})
                    workers = int(body.get("workers", 3))
                    (pdir / "export_status.json").write_text(
                        json.dumps({"state": "starting", "progress": 2, "message": "Preparing clips & workers..."}, indent=2),
                        encoding="utf-8",
                    )
                    t = threading.Thread(target=run_export_bg, args=(pname, workers), daemon=True)
                    t.start()
                return json_response(self, 202, {"ok": True, "message": "Export started"})

            if path == "/api/git/commit":
                msg = (body.get("message") or "Creator workspace checkpoint").strip()
                run_git(["add", "-A"])
                rc, out, err = run_git(["commit", "-m", msg])
                if rc != 0 and "nothing to commit" in (out + err).lower():
                    return json_response(self, 200, {"ok": True, "message": "Working tree clean — nothing new to commit."})
                if rc != 0:
                    return json_response(self, 400, {"error": err or out})
                return json_response(self, 200, {"ok": True, "message": out})

            if path == "/api/git/revert":
                target_hash = body.get("hash", "").strip()
                if not target_hash:
                    return json_response(self, 400, {"error": "Missing commit hash"})
                rc, _, err = run_git(["cat-file", "-t", target_hash])
                if rc != 0:
                    return json_response(self, 400, {"error": f"Invalid commit: {err}"})
                # Restore tracked editable workspace & project files cleanly as a new revert commit
                restore_targets = [
                    "stage.html", "creator_workspace.html", "generate_audio.py",
                    "prepare_clips.py", "render_video.py", "qa_check.py", "server.py", "projects"
                ]
                existing_targets = [t for t in restore_targets if (ROOT / t).exists()]
                rc2, _, err2 = run_git(["restore", "--source", target_hash, "--", *existing_targets])
                if rc2 != 0:
                    return json_response(self, 500, {"error": err2})
                run_git(["add", "-A"])
                rc3, out3, err3 = run_git(["commit", "-m", f"Revert workspace to {target_hash[:7]}"])
                # Also remix audio if cue_sheet changed
                try:
                    prepare_clips.remix_project_audio(pname)
                except Exception:
                    pass
                return json_response(self, 200, {"ok": True, "message": out3 or f"Restored {target_hash[:7]}"})

            return json_response(self, 404, {"error": f"Unknown API endpoint: {path}"})
        except Exception as exc:
            return json_response(self, 500, {"error": str(exc)})


class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    request_queue_size = 128
    allow_reuse_address = True


def main() -> None:
    parser = argparse.ArgumentParser(description="Live Creator Workspace studio server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    sync_stage_rules.sync_all_stages(ROOT)
    handler = functools.partial(WorkspaceHandler, directory=str(ROOT))
    httpd = ThreadingServer((args.host, args.port), handler)
    print(f"Creator Workspace running at http://{args.host}:{args.port}/creator_workspace", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Creator Workspace...")
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
