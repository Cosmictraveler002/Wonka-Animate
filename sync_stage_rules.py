"""Universal safe-zone, margin, padding, and scaling rule synchronizer & contract verifier.

Applies Wonka-Animate's global 9:16 layout rules cleanly to any new or existing
local ``stage*.html`` file without overwriting project-specific visual themes,
and verifies agent Initiation snippets and live DOM geometry for CI & local QA.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import re
import socketserver
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent

RULES_LINK_TAG = '<link rel="stylesheet" href="/stage_rules.css" />'

HUD_MIN_TOP = 204
HUD_REC_TOP = 210
STAGE_MIN_TOP = 308
STAGE_REC_TOP = 324
SAFE_MIN_LEFT = 80
SAFE_REC_LEFT = 84
SAFE_MAX_WIDTH = 848  # 1080 - 84 left - 148 right IG action-rail clearance
STAGE_MIN_BOTTOM = 540
STAGE_REC_HEIGHT = 1044
CHAR_LEFT_MIN = 34
CHAR_LEFT_REC = 44
CHAR_RIGHT_MIN = 140
CHAR_RIGHT_REC = 140
CAP_MIN_TOP = 1400
CAP_REC_TOP = 1418
CAP_MIN_LEFT = 80
CAP_MAX_WIDTH = 920
CAP_MIN_BOTTOM = 360
CAP_REC_BOTTOM = 374
CAP_BOX_MAX_WIDTH = 900


def _px_val(decl_val: str) -> float | None:
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)px\s*(?:!important)?\s*$", decl_val.strip(), flags=re.I)
    return float(m.group(1)) if m else None


def _rule_pattern(selector: str) -> re.Pattern[str]:
    escaped = re.escape(selector)
    return re.compile(rf"(?m)(^[ \t]*{escaped}\s*\{{)([^}}]*)(\}})")


def _prop_boundary(prop: str) -> str:
    return rf"(?<![a-z0-9_-]){re.escape(prop)}(?=\s*:)"


def _set_or_replace_prop(body: str, prop: str, value: str) -> str:
    """Replace existing property value in-place (works on single- or multi-line rules) or append cleanly."""
    pat = re.compile(rf"(?im)({_prop_boundary(prop)}\s*:\s*)([^;}}]+)(;)")
    if pat.search(body):
        return pat.sub(rf"\g<1>{value}\g<3>", body)
    indent = "    "
    lines = [ln for ln in body.splitlines() if ln.strip() and not ln.strip().startswith("/*")]
    if lines:
        m_ind = re.match(r"^(\s*)", lines[0])
        if m_ind:
            indent = m_ind.group(1)
    base = body.rstrip()
    if base and not base.endswith(";"):
        base += ";"
    if "\n" in body:
        return f"{base}\n{indent}{prop}: {value};\n  "
    return f" {body.strip().rstrip(';')}; {prop}: {value}; "


def _remove_prop(body: str, prop: str) -> str:
    if "\n" in body:
        return re.sub(rf"(?im)^[ \t]*{_prop_boundary(prop)}\s*:[^;]+;\s*\r?\n?", "", body)
    return re.sub(rf"(?im)\s*{_prop_boundary(prop)}\s*:[^;]+;", "", body)


def _get_prop(body: str, prop: str) -> str | None:
    matches = re.findall(rf"(?im){_prop_boundary(prop)}\s*:\s*([^;}}]+);", body)
    return matches[-1].strip() if matches else None


def _patch_rule(css: str, selector: str, fn) -> tuple[str, list[str]]:
    notes: list[str] = []
    pat = _rule_pattern(selector)
    m = pat.search(css)
    if not m:
        return css, notes
    new_body, rule_notes = fn(m.group(2))
    if not rule_notes or new_body == m.group(2):
        return css, notes
    updated = css[: m.start(2)] + new_body + css[m.end(2) :]
    return updated, rule_notes


def _fix_hud(body: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    top_v = _px_val(_get_prop(body, "top") or "")
    if top_v is not None and top_v < HUD_MIN_TOP:
        body = _set_or_replace_prop(body, "top", f"{HUD_REC_TOP}px")
        notes.append(f"#hud top {top_v}px -> {HUD_REC_TOP}px")

    left_v = _px_val(_get_prop(body, "left") or "")
    if left_v is not None and left_v < SAFE_MIN_LEFT:
        body = _set_or_replace_prop(body, "left", f"{SAFE_REC_LEFT}px")
        notes.append(f"#hud left {left_v}px -> {SAFE_REC_LEFT}px")

    w_raw = _get_prop(body, "width")
    w_v = _px_val(w_raw or "")
    r_v = _px_val(_get_prop(body, "right") or "")
    if w_v is not None and w_v > SAFE_MAX_WIDTH:
        body = _set_or_replace_prop(body, "width", f"{SAFE_MAX_WIDTH}px")
        notes.append(f"#hud width {w_v}px -> {SAFE_MAX_WIDTH}px")
    elif w_raw is None and r_v is not None and r_v < CHAR_RIGHT_MIN:
        body = _remove_prop(body, "right")
        body = _set_or_replace_prop(body, "width", f"{SAFE_MAX_WIDTH}px")
        notes.append(f"#hud right {r_v}px -> width {SAFE_MAX_WIDTH}px")
    return body, notes


def _fix_stage(body: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    top_v = _px_val(_get_prop(body, "top") or "")
    if top_v is not None and top_v < STAGE_MIN_TOP:
        body = _set_or_replace_prop(body, "top", f"{STAGE_REC_TOP}px")
        notes.append(f"#stage top {top_v}px -> {STAGE_REC_TOP}px")

    left_v = _px_val(_get_prop(body, "left") or "")
    if left_v is not None and left_v < SAFE_MIN_LEFT:
        body = _set_or_replace_prop(body, "left", f"{SAFE_REC_LEFT}px")
        notes.append(f"#stage left {left_v}px -> {SAFE_REC_LEFT}px")

    w_raw = _get_prop(body, "width")
    w_v = _px_val(w_raw or "")
    r_v = _px_val(_get_prop(body, "right") or "")
    if w_v is not None and w_v > SAFE_MAX_WIDTH:
        body = _set_or_replace_prop(body, "width", f"{SAFE_MAX_WIDTH}px")
        notes.append(f"#stage width {w_v}px -> {SAFE_MAX_WIDTH}px")
    elif w_raw is None and r_v is not None and r_v < CHAR_RIGHT_MIN:
        body = _remove_prop(body, "right")
        body = _set_or_replace_prop(body, "width", f"{SAFE_MAX_WIDTH}px")
        notes.append(f"#stage right {r_v}px -> width {SAFE_MAX_WIDTH}px")

    b_v = _px_val(_get_prop(body, "bottom") or "")
    if b_v is not None and b_v < STAGE_MIN_BOTTOM:
        body = _remove_prop(body, "bottom")
        if _get_prop(body, "height") is None:
            body = _set_or_replace_prop(body, "height", f"{STAGE_REC_HEIGHT}px")
        notes.append(f"#stage bottom {b_v}px -> height {STAGE_REC_HEIGHT}px")
    return body, notes


def _fix_char_layer(body: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    ov = (_get_prop(body, "overflow") or "").lower()
    if ov == "hidden":
        body = _set_or_replace_prop(body, "overflow", "visible")
        notes.append(".char-layer overflow hidden -> visible (no shoe crop)")
    return body, notes


def _fix_char_left(body: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    lv = _px_val(_get_prop(body, "left") or "")
    if lv is not None and lv < CHAR_LEFT_MIN:
        body = _set_or_replace_prop(body, "left", f"{CHAR_LEFT_REC}px")
        notes.append(f"#char-left left {lv}px -> {CHAR_LEFT_REC}px")
    return body, notes


def _fix_char_right(body: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    rv = _px_val(_get_prop(body, "right") or "")
    if rv is not None and rv < CHAR_RIGHT_MIN:
        body = _set_or_replace_prop(body, "right", f"{CHAR_RIGHT_REC}px")
        notes.append(f"#char-right right {rv}px -> {CHAR_RIGHT_REC}px")
    return body, notes


def _fix_caption_zone(body: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    lv = _px_val(_get_prop(body, "left") or "")
    if lv is not None and lv < CAP_MIN_LEFT:
        body = _set_or_replace_prop(body, "left", f"{CAP_MIN_LEFT}px")
        notes.append(f"#caption-zone left {lv}px -> {CAP_MIN_LEFT}px")

    w_raw = _get_prop(body, "width")
    w_v = _px_val(w_raw or "")
    r_v = _px_val(_get_prop(body, "right") or "")
    if w_v is not None and w_v > CAP_MAX_WIDTH:
        body = _set_or_replace_prop(body, "width", f"{CAP_MAX_WIDTH}px")
        notes.append(f"#caption-zone width {w_v}px -> {CAP_MAX_WIDTH}px")
    elif w_raw is None and r_v is not None and r_v < CAP_MIN_LEFT:
        body = _remove_prop(body, "right")
        body = _set_or_replace_prop(body, "width", f"{CAP_MAX_WIDTH}px")
        notes.append(f"#caption-zone right {r_v}px -> width {CAP_MAX_WIDTH}px")

    t_v = _px_val(_get_prop(body, "top") or "")
    b_v = _px_val(_get_prop(body, "bottom") or "")
    if t_v is not None and t_v < CAP_MIN_TOP:
        body = _set_or_replace_prop(body, "top", f"{CAP_REC_TOP}px")
        notes.append(f"#caption-zone top {t_v}px -> {CAP_REC_TOP}px")
    elif t_v is None and b_v is not None and b_v < CAP_MIN_BOTTOM:
        body = _set_or_replace_prop(body, "bottom", f"{CAP_REC_BOTTOM}px")
        notes.append(f"#caption-zone bottom {b_v}px -> {CAP_REC_BOTTOM}px")
    return body, notes


def _fix_caption_box(body: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    mw = _px_val(_get_prop(body, "max-width") or "")
    if mw is not None and mw > CAP_BOX_MAX_WIDTH:
        body = _set_or_replace_prop(body, "max-width", f"{CAP_BOX_MAX_WIDTH}px")
        notes.append(f"#caption-box max-width {mw}px -> {CAP_BOX_MAX_WIDTH}px")
    return body, notes


def apply_universal_rules_to_html(html_text: str) -> tuple[str, list[str]]:
    """Return (updated_html, list_of_applied_changes) idempotently."""
    changes: list[str] = []
    out = html_text

    # 1. Ensure shared universal CSS link right before </head>
    if "/stage_rules.css" not in out:
        head_end = re.search(r"</head>", out, flags=re.I)
        if head_end:
            out = out[: head_end.start()] + f"{RULES_LINK_TAG}\n" + out[head_end.start() :]
            changes.append("Linked /stage_rules.css in <head>")

    # 2. Enforce safe-zone values inside inline <style>...</style> blocks
    style_m = re.search(r"(<style\b[^>]*>)([\s\S]*?)(</style>)", out, flags=re.I)
    if style_m:
        css = style_m.group(2)
        char_layer_m = _rule_pattern(".char-layer").search(css)
        left_pinned_theme = bool(
            char_layer_m
            and re.search(r"left\s*:[^;]*!important", char_layer_m.group(2), flags=re.I)
            and re.search(r"right\s*:\s*auto\s*!important", char_layer_m.group(2), flags=re.I)
        )

        patchers: list[tuple[str, object]] = [
            ("#hud", _fix_hud),
            ("#stage", _fix_stage),
            (".char-layer", _fix_char_layer),
            ("#char-left", _fix_char_left),
            ("#caption-zone", _fix_caption_zone),
            ("#caption-box", _fix_caption_box),
        ]
        if not left_pinned_theme:
            patchers.append(("#char-right", _fix_char_right))

        new_css = css
        for sel, fn in patchers:
            new_css, n = _patch_rule(new_css, sel, fn)
            changes.extend(n)

        # Ensure inactive .cap-word keeps transparent border when .cap-word.active sets border
        cw_active = _rule_pattern(".cap-word.active").search(new_css)
        if cw_active and _get_prop(cw_active.group(2), "border"):
            def _fix_cap_word(b: str) -> tuple[str, list[str]]:
                if _get_prop(b, "border") or _get_prop(b, "border-color"):
                    return b, []
                return _set_or_replace_prop(b, "border", "2.5px solid transparent"), [
                    ".cap-word added transparent border to prevent active highlight jump"
                ]

            new_css, n = _patch_rule(new_css, ".cap-word", _fix_cap_word)
            changes.extend(n)

        if new_css != css:
            out = out[: style_m.start(2)] + new_css + out[style_m.end(2) :]

    return out, changes


def sync_stage_file(path: Path, check_only: bool = False) -> dict:
    raw = path.read_text(encoding="utf-8")
    updated, changes = apply_universal_rules_to_html(raw)
    if changes and not check_only:
        path.write_text(updated, encoding="utf-8")
    return {"file": path.name, "compliant": len(changes) == 0, "changes": changes}


def sync_all_stages(root: Path = ROOT, check_only: bool = False, quiet: bool = False) -> list[dict]:
    if not (root / "stage_rules.css").exists():
        return []
    results = []
    for p in sorted(root.glob("stage*.html")):
        res = sync_stage_file(p, check_only=check_only)
        results.append(res)
        if not quiet and res["changes"]:
            action = "Needs update" if check_only else "Updated"
            print(f"[stage-rules] {action} {res['file']}: " + "; ".join(res["changes"]))
    return results


def check_stage_compliant(stage_path: Path) -> list[str]:
    """Return compliance issue descriptions without modifying the file."""
    if not stage_path.exists():
        return [f"Missing stage file: {stage_path}"]
    res = sync_stage_file(stage_path, check_only=True)
    return [f"{res['file']}: {c}" for c in res["changes"]]


def audit_dom_safe_zones(page) -> list[str]:
    """Evaluate live 1080x1920 Chromium bounding boxes for universal layout rule compliance."""
    return page.evaluate(
        """() => {
          const errs = [];
          const checkBox = (id) => {
            const el = document.getElementById(id);
            if (!el) return null;
            const cs = getComputedStyle(el);
            if (cs.display === 'none') return null;
            const r = el.getBoundingClientRect();
            return { el, cs, left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
          };
          const hud = checkBox('hud');
          if (hud) {
            if (hud.left < 76) errs.push(`#hud left margin ${Math.round(hud.left)}px < 76px safe minimum`);
            if (1080 - hud.right < 132) errs.push(`#hud right clearance ${Math.round(1080 - hud.right)}px < 132px IG rail clearance`);
            if (hud.top < 170) errs.push(`#hud top ${Math.round(hud.top)}px < 170px top safe margin`);
          }
          const stage = checkBox('stage');
          if (stage) {
            if (stage.left < 76) errs.push(`#stage left margin ${Math.round(stage.left)}px < 76px safe minimum`);
            if (1080 - stage.right < 132) errs.push(`#stage right clearance ${Math.round(1080 - stage.right)}px < 132px IG rail clearance`);
            if (stage.top < 270) errs.push(`#stage top ${Math.round(stage.top)}px < 270px safe top`);
            if (stage.bottom > 1420) errs.push(`#stage bottom ${Math.round(stage.bottom)}px overlaps caption zone (>1420px)`);
          }
          const cap = checkBox('caption-zone');
          if (cap) {
            if (cap.left < 72) errs.push(`#caption-zone left margin ${Math.round(cap.left)}px < 72px`);
            if (cap.top < 1380) errs.push(`#caption-zone top ${Math.round(cap.top)}px < 1380px`);
            if (1920 - cap.bottom < 240) errs.push(`#caption-zone bottom clearance ${Math.round(1920 - cap.bottom)}px < 240px`);
          }
          document.querySelectorAll('.char-layer').forEach(el => {
            const cs = getComputedStyle(el);
            if (cs.overflow === 'hidden') {
              errs.push(`#${el.id} has overflow:hidden cropping character feet/hands by default`);
            }
            if (cs.display !== 'none') {
              const r = el.getBoundingClientRect();
              if (r.width > 0) {
                if (el.id === 'char-left' && r.left < 20) errs.push(`#char-left left ${Math.round(r.left)}px < 20px overscan gap`);
                if (el.id === 'char-right' && r.left >= 400 && (1080 - r.right) < 120) {
                  errs.push(`#char-right right clearance ${Math.round(1080 - r.right)}px < 120px IG rail clearance`);
                }
              }
            }
          });
          return errs;
        }"""
    )


def extract_agent_initiation_html(root: Path = ROOT) -> str:
    agent_md = (root / "agent.md").read_text(encoding="utf-8")
    m = re.search(r"```html\s*(<!DOCTYPE html>[\s\S]*?</html>)\s*```", agent_md, flags=re.I)
    if not m:
        raise RuntimeError("Could not find Initiation Stage HTML snippet in agent.md")
    return m.group(1)


def verify_contract(with_dom: bool = False) -> dict:
    """Verify docs, stylesheet, agent.md initiation snippet, and automatic upgrade logic."""
    errors: list[str] = []
    for req in ("STAGE_LAYOUT_RULES.md", "stage_rules.css", "agent.md"):
        if not (ROOT / req).exists():
            errors.append(f"Missing required universal rules file: {req}")

    snippet_html = extract_agent_initiation_html(ROOT)
    _, snippet_changes = apply_universal_rules_to_html(snippet_html)
    if snippet_changes:
        errors.append(f"agent.md Initiation stage.html snippet is non-compliant: {snippet_changes}")

    # Synthetic legacy violating snippet test -> must be upgraded cleanly to zero remaining changes
    legacy_html = """<!DOCTYPE html><html><head><style>
      #hud { position: absolute; top: 96px; left: 48px; right: 48px; }
      #stage { position: absolute; top: 200px; left: 48px; right: 48px; bottom: 380px; }
      .char-layer { position: absolute; bottom: 300px; width: 220px; height: 520px; overflow: hidden; }
      #char-left { left: -14px; }
      #char-right { right: 24px; }
      #caption-zone { position: absolute; left: 40px; width: 1000px; bottom: 180px; }
      .cap-word { padding: 4px 8px; }
      .cap-word.active { border: 2.5px solid #111; }
    </style></head><body><div id="canvas"><div id="hud"></div><div id="stage"></div>
    <div id="char-left" class="char-layer"></div><div id="char-right" class="char-layer"></div>
    <div id="caption-zone"><div id="caption-box"><span class="cap-word active">OK</span></div></div></div></body></html>"""
    upgraded, changes1 = apply_universal_rules_to_html(legacy_html)
    _, changes2 = apply_universal_rules_to_html(upgraded)
    if not changes1:
        errors.append("Legacy violating snippet produced zero upgrade changes")
    if changes2:
        errors.append(f"Upgraded snippet not idempotent on second pass: {changes2}")

    dom_errors: list[str] = []
    if with_dom and not errors:
        from playwright.sync_api import sync_playwright
        import sync_timings

        class _Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, fmt, *a):
                pass

        class _Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            (td_path / "stage_rules.css").write_text((ROOT / "stage_rules.css").read_text(encoding="utf-8"), encoding="utf-8")
            (td_path / "snippet.html").write_text(snippet_html, encoding="utf-8")
            (td_path / "upgraded.html").write_text(upgraded, encoding="utf-8")
            srv = _Srv(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(td_path)))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            port = srv.server_address[1]
            try:
                with sync_playwright() as p:
                    cp = sync_timings.find_chrome_executable()
                    browser = p.chromium.launch(headless=True, **({"executable_path": cp} if cp else {}))
                    for fname in ("snippet.html", "upgraded.html"):
                        page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
                        page.goto(f"http://127.0.0.1:{port}/{fname}", wait_until="domcontentloaded")
                        d_errs = audit_dom_safe_zones(page)
                        for de in d_errs:
                            dom_errors.append(f"{fname}: {de}")
                        page.close()
                    browser.close()
            finally:
                srv.shutdown()

    all_errors = errors + dom_errors
    return {
        "ok": len(all_errors) == 0,
        "snippet_compliant": len(snippet_changes) == 0,
        "legacy_upgrades_applied": len(changes1),
        "dom_checked": with_dom,
        "errors": all_errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply and verify Wonka-Animate global stage layout rules.")
    parser.add_argument("--check", action="store_true", help="Report non-compliant local stage*.html without modifying.")
    parser.add_argument("--quiet", action="store_true", help="Suppress routine console logs.")
    parser.add_argument("--verify-contract", action="store_true", help="Verify docs, CSS, initiation snippet, and legacy upgrader.")
    parser.add_argument("--verify-dom", action="store_true", help="Verify live 1080x1920 Chromium geometry on snippet + upgraded stage.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args()

    if args.verify_contract or args.verify_dom:
        res = verify_contract(with_dom=args.verify_dom)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["ok"] else 1)

    results = sync_all_stages(ROOT, check_only=args.check, quiet=args.quiet or args.json)
    ok = (not args.check) or all(r["compliant"] for r in results)
    if args.json:
        print(json.dumps({"ok": ok, "stages": results}, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
