import argparse
import functools
import http.server
import json
import math
import os
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

import prepare_clips
import sync_stage_rules
import sync_timings

ROOT = Path(__file__).resolve().parent
CHROME_PATH = sync_timings.find_chrome_executable()


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class _ThreadServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _start_local_server() -> tuple[_ThreadServer, int]:
    httpd = _ThreadServer(("127.0.0.1", 0), functools.partial(_QuietHandler, directory=str(ROOT)))
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, httpd.server_address[1]


def scan_svg_hits(project_name: str) -> list[str]:
    """Zero-SVG audit across root engine scripts, stage variants, and project scenes.js."""
    proj_dir = ROOT / "projects" / project_name
    scan_files = [
        *sorted(ROOT.glob("stage*.html")),
        *sorted((ROOT / "assets").glob("*.js")),
        ROOT / "stage_rules.css",
        ROOT / "sync_stage_rules.py",
        ROOT / "creator_workspace.html",
        ROOT / "render_video.py",
        ROOT / "generate_audio.py",
        ROOT / "prepare_clips.py",
        ROOT / "sync_timings.py",
        ROOT / "server.py",
        proj_dir / "scenes.js",
    ]
    hits: list[str] = []
    for p in scan_files:
        if p.exists():
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r"(<svg\b|\.svg\b)", txt, flags=re.IGNORECASE):
                hits.append(f"{p.name}: {m.group(0)}")
    return hits


def check_js_syntax(project_name: str) -> list[str]:
    errors: list[str] = []
    scenes_js = ROOT / "projects" / project_name / "scenes.js"
    if not scenes_js.exists():
        return [f"Missing scenes.js: {scenes_js}"]
    js_checks = [scenes_js, *sorted((ROOT / "assets").glob("*.js"))]
    for jpath in js_checks:
        proc = subprocess.run(["node", "--check", str(jpath)], capture_output=True, text=True)
        if proc.returncode != 0:
            errors.append(f"{jpath.name} JS syntax error: {(proc.stderr or proc.stdout).strip()}")

    for spath in sorted(ROOT.glob("stage*.html")):
        html_txt = spath.read_text(encoding="utf-8")
        for idx, script in enumerate(re.findall(r"<script>(.*?)</script>", html_txt, flags=re.S)):
            tf = tempfile.NamedTemporaryFile(suffix=".js", delete=False, mode="w", encoding="utf-8")
            try:
                tf.write(script)
                tf.close()
                p2 = subprocess.run(["node", "--check", tf.name], capture_output=True, text=True)
                if p2.returncode != 0:
                    errors.append(f"{spath.name} script[{idx}] syntax error: {(p2.stderr or p2.stdout).strip()}")
            finally:
                if os.path.exists(tf.name):
                    os.unlink(tf.name)
    return errors


def check_stage_purity() -> list[str]:
    """Ensure all stage*.html & assets/*.js contain zero hardcoded topic-specific scene ID workarounds."""
    errs: list[str] = []
    for p in [*sorted(ROOT.glob("stage*.html")), *sorted((ROOT / "assets").glob("*.js"))]:
        txt = p.read_text(encoding="utf-8")
        hits = re.findall(r'scene\.id\s*===\s*["\']S\d+["\']', txt)
        errs.extend(f"Hardcoded scene ID branch in {p.name}: {h}" for h in hits)
    return errs


def compute_scene_cadence(scenes: list[dict], dur: float) -> dict:
    durs = [round(min(float(s["end"]), dur) - float(s["start"]), 3) for s in scenes]
    if not durs:
        return {"scenes": 0, "scene_min_s": 0.0, "scene_max_s": 0.0, "scene_median_s": 0.0, "scene_cv": 0.0}
    mean_d = sum(durs) / len(durs)
    sd = sorted(durs)
    mid = len(sd) // 2
    med = sd[mid] if len(sd) % 2 else (sd[mid - 1] + sd[mid]) / 2.0
    std_d = math.sqrt(sum((x - mean_d) ** 2 for x in durs) / len(durs))
    return {
        "scenes": len(durs),
        "scene_min_s": round(min(durs), 2),
        "scene_max_s": round(max(durs), 2),
        "scene_median_s": round(med, 2),
        "scene_cv": round(std_d / mean_d, 3) if mean_d else 0.0,
    }


def run_headless_audit(project_name: str, cfg: dict, stage_override: str | None = None) -> dict:
    w = int(cfg.get("width", 1080))
    h = int(cfg.get("height", 1920))
    stage_file = Path(str(stage_override or cfg.get("stage_template") or "stage.html")).name
    if not (ROOT / stage_file).exists():
        raise FileNotFoundError(f"Unknown stage template: {stage_file}")
    httpd, port = _start_local_server()
    url = f"http://127.0.0.1:{port}/{stage_file}?project={project_name}"
    try:
        with sync_playwright() as p:
            launch_kw = {"executable_path": CHROME_PATH} if CHROME_PATH else {}
            browser = p.chromium.launch(headless=True, **launch_kw)
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.goto(url, wait_until="domcontentloaded")
            page.evaluate("() => window.__initStage()")
            audit = page.evaluate("() => window.__auditTimeline()")
            # Audit universal stage safe-zone rules against the clean baseline stage (without manual NLE drag offsets)
            page.evaluate("() => window.__setOverrides && window.__setOverrides({ texts: {}, transforms: {}, captions: {}, poses: {}, charClips: [] })")
            layout_errs = set(sync_stage_rules.audit_dom_safe_zones(page))
            scenes = audit.get("scenes") or []
            probe_frames = [0]
            right_sc = next((s for s in scenes if (s.get("char") or {}).get("side") == "right"), None)
            if right_sc:
                fps = int(cfg.get("fps", 30))
                mid_t = float(right_sc["start"]) + min(0.5, (float(right_sc["end"]) - float(right_sc["start"])) * 0.5)
                probe_frames.append(max(0, round(mid_t * fps)))
            for pf in probe_frames:
                page.evaluate(f"() => window.__renderFrame({pf})")
                layout_errs.update(sync_stage_rules.audit_dom_safe_zones(page))
            browser.close()
        audit["pageErrors"] = page_errors
        audit["layoutErrors"] = sorted(layout_errs)
        return audit
    finally:
        httpd.shutdown()


def validate(
    project_name: str,
    allow_fast_montage: bool = False,
    allow_overlap: bool = False,
    stage_override: str | None = None,
) -> dict:
    proj_dir = ROOT / "projects" / project_name
    cfg = json.loads((proj_dir / "project.json").read_text(encoding="utf-8"))
    errors: list[str] = []
    warnings: list[str] = []

    svg_hits = scan_svg_hits(project_name)
    if svg_hits:
        errors.append(f"SVG prohibition violated: {svg_hits}")

    stage_file = Path(str(stage_override or cfg.get("stage_template") or "stage.html")).name
    for rule_err in sync_stage_rules.check_stage_compliant(ROOT / stage_file):
        errors.append(f"Stage layout rules violation ({rule_err}). Run: python sync_stage_rules.py")

    errors.extend(check_stage_purity())
    errors.extend(check_js_syntax(project_name))

    clip_v = prepare_clips.validate_project_clip_specs(
        project_name, allow_fast_montage=allow_fast_montage, allow_overlap=allow_overlap
    )
    errors.extend(clip_v.get("errors", []))
    warnings.extend(clip_v.get("warnings", []))

    cropped_sheet = proj_dir / "ref_frames" / "cropped_clips_sheet.png"
    if cfg.get("clip_specs") and not cropped_sheet.exists():
        warnings.append(f"Missing cropped clip review sheet (run prepare_clips.py): {cropped_sheet}")

    timing_v = sync_timings.check_project_timings(project_name, write=False)
    errors.extend(timing_v.get("errors", []))
    warnings.extend(timing_v.get("warnings", []))

    manifest_path = proj_dir / "clips" / "manifest.json"
    if not manifest_path.exists():
        errors.append(f"Missing clips manifest (run prepare_clips.py): {manifest_path}")

    audit: dict = {}
    cadence: dict = {}
    if not errors or not any("syntax error" in e or "Missing clips manifest" in e for e in errors):
        audit = run_headless_audit(project_name, cfg, stage_override=stage_override)
        for pe in audit.get("pageErrors", []):
            errors.append(f"Runtime JS error in stage.html/scenes.js: {pe}")
        for le in audit.get("layoutErrors", []):
            errors.append(f"Stage layout safe-zone error: {le}")

        scenes = audit.get("scenes", [])
        total_dur = float(audit.get("totalDuration", 0.0))
        cadence = compute_scene_cadence(scenes, total_dur)

        if not scenes:
            errors.append("PROJECT_SCENES is empty")
        else:
            if abs(float(scenes[0]["start"])) > 0.01:
                errors.append(f"First scene {scenes[0]['id']} starts at {scenes[0]['start']}s instead of 0.0s")
            for i in range(len(scenes) - 1):
                gap = abs(float(scenes[i]["end"]) - float(scenes[i + 1]["start"]))
                if gap > 0.015:
                    errors.append(f"Scene boundary gap/overlap between {scenes[i]['id']} ({scenes[i]['end']}) and {scenes[i + 1]['id']} ({scenes[i + 1]['start']})")
            if float(scenes[-1]["end"]) + 0.05 < total_dur:
                errors.append(f"Final scene ends at {scenes[-1]['end']}s before audio total_duration {total_dur:.2f}s")

        if cadence.get("scene_cv", 0.0) > 0.35:
            errors.append(f"Scene cadence CV {cadence['scene_cv']} exceeds 0.35 limit")

        for s in scenes:
            ch = s.get("char")
            if ch and abs(float(ch.get("slideAt", -1)) - float(s["start"])) > 0.02:
                errors.append(f"{s['id']} char.slideAt ({ch.get('slideAt')}) must match scene.start ({s['start']})")
            ca = s.get("charAfter")
            if ca:
                at = float(ca.get("slideAt", -1))
                if not (float(s["start"]) < at < float(s["end"])):
                    errors.append(f"{s['id']} charAfter.slideAt ({at}) must sit strictly inside ({s['start']}, {s['end']})")

        for nr in audit.get("noopRebuilds", []):
            errors.append(f"No-op discreteKey DOM rebuild in {nr['sceneId']} @ {nr['t']}s ({nr['prevKey']} -> {nr['key']})")
        for sk in audit.get("staleDiscreteKeys", []):
            errors.append(f"Stale discreteKey (renderProjectScene changed without discreteKey change) in {sk['sceneId']} @ {sk['t']}s ({sk['key']})")

        for sw in audit.get("stampAnimWarnings", []):
            warnings.append(f"{sw['sceneId']} stamp @ {sw['stampAt']}s animKey settled early ({sw['settledEarlyFrames']}f)")

        for st in audit.get("stampTriggers", []):
            sc_obj = next((x for x in scenes if x["id"] == st["sceneId"]), None)
            if sc_obj and not (sc_obj["start"] <= st["t"] <= sc_obj["end"]):
                errors.append(f"{st['sceneId']} stamp @ {st['t']}s falls outside [{sc_obj['start']}, {sc_obj['end']}]")
            for dt in audit.get("discreteTransitions", []):
                if dt["sceneId"] == st["sceneId"]:
                    delta = abs(float(dt["t"]) - float(st["t"]))
                    if 0.06 <= delta < 0.22:
                        warnings.append(f"{st['sceneId']} card/state transition @ {dt['t']}s is {delta:.2f}s from stamp @ {st['t']}s (<0.22s ease window)")

        for ac in audit.get("clipAspectChecks", []):
            if ac["aspectDiffPct"] > 60.0:
                errors.append(f"{ac['sceneId']} clip '{ac['clip']}' aspect diff {ac['aspectDiffPct']}% (dom={ac['domSize']}, clip={ac['clipSize']})")
            elif ac["aspectDiffPct"] > 25.0:
                warnings.append(f"{ac['sceneId']} clip '{ac['clip']}' aspect diff {ac['aspectDiffPct']}% (dom={ac['domSize']}, clip={ac['clipSize']})")

    return {
        "project": project_name,
        "ok": len(errors) == 0,
        "svg_hits": svg_hits,
        "cadence": cadence,
        "errors": errors,
        "warnings": warnings,
        "audit": {
            "totalDuration": audit.get("totalDuration"),
            "totalFrames": audit.get("totalFrames"),
            "sceneBoundaries": audit.get("sceneBoundaries", []),
            "stampTriggers": audit.get("stampTriggers", []),
            "charAfterSwaps": audit.get("charAfterSwaps", []),
            "discreteTransitions": audit.get("discreteTransitions", []),
            "clipAspectChecks": audit.get("clipAspectChecks", []),
        } if audit else {},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Pre-render validation gate for syntax, sync, clips, and stage transitions.")
    parser.add_argument("--project", default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--allow-fast-montage", action="store_true")
    parser.add_argument("--allow-overlap", action="store_true")
    parser.add_argument("--stage", default=None, help="Optional stage*.html override")
    args = parser.parse_args()
    project = args.project or sync_timings.find_default_project(ROOT)
    res = validate(project, allow_fast_montage=args.allow_fast_montage, allow_overlap=args.allow_overlap, stage_override=args.stage)
    print(json.dumps(res, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
