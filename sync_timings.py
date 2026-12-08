import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def find_default_project(root: Path = ROOT) -> str:
    """Return the first valid project directory under projects/."""
    p_root = root / "projects"
    if p_root.is_dir():
        for d in sorted(p_root.iterdir()):
            if d.is_dir() and (d / "project.json").exists():
                return d.name
    raise FileNotFoundError("No initialized project found under projects/. Pass --project <slug> or run Gate 0 Initiation first.")


def find_chrome_executable() -> str | None:
    """Resolve Chrome/Chromium executable path across Windows, macOS, and Linux."""
    env_p = os.environ.get("CHROME_PATH", "").strip()
    if env_p and Path(env_p).exists():
        return env_p
    win_default = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if win_default.exists():
        return str(win_default)
    for cand in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        hit = shutil.which(cand)
        if hit:
            return hit
    return None


def resolve_fun_sfx_root() -> Path:
    """Locate bundled fun-sfx library (FUN_SFX_DIR -> repo ./fun-sfx -> ~/.gemini fallback)."""
    env_p = os.environ.get("FUN_SFX_DIR", "").strip()
    if env_p:
        return Path(env_p)
    repo_sfx = ROOT / "fun-sfx"
    if (repo_sfx / "catalog.json").exists():
        return repo_sfx
    return Path.home() / ".gemini" / "config" / "skills" / "fun-sfx"


def _clean_tok(word: str) -> str:
    return re.sub(r'^[\"\'\(\[]+|[\"\'\.,!?;:\)\]]+$', "", word).lower()


def resolve_anchor(words_data: dict, anchor: dict) -> float:
    """Resolve a {turn, word, occurrence, edge, offset} anchor against words.json."""
    turns = words_data.get("turns", [])
    words = words_data.get("words", [])
    turn_idx = int(anchor["turn"])
    if turn_idx < 0 or turn_idx >= len(turns):
        raise ValueError(f"Anchor turn {turn_idx} out of range (0..{len(turns) - 1})")

    offset = float(anchor.get("offset", 0.0))
    edge = anchor.get("edge", "start")
    if edge not in ("start", "end"):
        raise ValueError(f"Unsupported anchor edge '{edge}'")

    target_word = anchor.get("word")
    if not target_word:
        return round(max(0.0, float(turns[turn_idx][edge]) + offset), 2)

    needle = _clean_tok(target_word)
    occurrence = int(anchor.get("occurrence", 1))
    turn_words = [w for w in words if int(w.get("turn_index", -1)) == turn_idx]
    exact = [w for w in turn_words if _clean_tok(w["word"]) == needle]
    matches = exact if exact else [w for w in turn_words if needle in _clean_tok(w["word"])]
    if len(matches) < occurrence:
        raise ValueError(
            f"Anchor word '{target_word}' (occurrence {occurrence}) not found in turn {turn_idx}: '{turns[turn_idx]['text']}'"
        )
    hit = matches[occurrence - 1]
    return round(max(0.0, float(hit[edge]) + offset), 2)


def _extract_js_object(text: str, var_name: str) -> tuple[re.Match | None, dict | None]:
    pat = re.compile(rf"(?:const|let|var)\s+{re.escape(var_name)}\s*=\s*(\{{.*?\}})\s*;", re.S)
    m = pat.search(text)
    if not m:
        return None, None
    raw = re.sub(r"//.*?$", "", m.group(1), flags=re.M)
    json_like = re.sub(r'([{\[,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1"\2":', raw)
    json_like = re.sub(r",\s*([}\]])", r"\1", json_like)
    return m, json.loads(json_like)


def resolve_cue_sheet_dict(cue_sheet: dict, words_data: dict) -> tuple[dict, list[dict]]:
    """Return updated cue_sheet copy with any cue['anchor'] resolved cleanly."""
    drifts = []
    updated = json.loads(json.dumps(cue_sheet))
    for i, cue in enumerate(updated.get("cues", [])):
        if "anchor" not in cue:
            continue
        target_t = resolve_anchor(words_data, cue["anchor"])
        cur_t = round(float(cue.get("timeline_start_seconds", 0.0)), 2)
        if abs(target_t - cur_t) > 0.05:
            drifts.append({"source": "cue_sheet.json", "index": i, "id": cue.get("id"), "current": cur_t, "resolved": target_t})
        cue["timeline_start_seconds"] = target_t
    return updated, drifts


def check_project_timings(project_name: str, write: bool = False, tol: float = 0.05) -> dict:
    """Validate and optionally synchronize cue_sheet.json and SCENE_ANCHORS against words.json."""
    proj_dir = ROOT / "projects" / project_name
    words_path = proj_dir / "audio" / "words.json"
    if not words_path.exists():
        raise FileNotFoundError(f"Missing words.json at {words_path}")
    words_data = json.loads(words_path.read_text(encoding="utf-8"))
    total_dur = float(words_data["total_duration"])

    errors: list[str] = []
    warnings: list[str] = []
    drifts: list[dict] = []

    cue_path = proj_dir / "sfx" / "cue_sheet.json"
    if cue_path.exists():
        cue_sheet = json.loads(cue_path.read_text(encoding="utf-8"))
        if cue_sheet.get("bgm") != "0% (none)":
            errors.append(f"cue_sheet.json bgm must be '0% (none)', got {cue_sheet.get('bgm')!r}")
        if not cue_sheet.get("ownership_notice"):
            errors.append("cue_sheet.json missing required 'ownership_notice'")

        resolved_cues, cue_drifts = resolve_cue_sheet_dict(cue_sheet, words_data)
        for i, cue in enumerate(resolved_cues.get("cues", [])):
            ts = float(cue.get("timeline_start_seconds", 0.0))
            if ts < 0 or ts > total_dur:
                errors.append(f"cue_sheet cue[{i}] ({cue.get('id')}) start {ts}s outside [0, {total_dur:.2f}s]")
        if write and cue_drifts:
            cue_path.write_text(json.dumps(resolved_cues, indent=2) + "\n", encoding="utf-8")
        else:
            drifts.extend(cue_drifts)

    scenes_path = proj_dir / "scenes.js"
    if scenes_path.exists():
        stxt = scenes_path.read_text(encoding="utf-8")
        _, anchors_map = _extract_js_object(stxt, "SCENE_ANCHORS")
        beats_m, beats_map = _extract_js_object(stxt, "SCENE_BEATS")
        if anchors_map and beats_map:
            new_beats = dict(beats_map)
            beat_changed = False
            for k, anc in anchors_map.items():
                resolved_val = [resolve_anchor(words_data, a) for a in anc] if isinstance(anc, list) else resolve_anchor(words_data, anc)
                cur_val = beats_map.get(k)
                if cur_val is None:
                    drifts.append({"source": "scenes.js", "key": k, "current": None, "resolved": resolved_val})
                    new_beats[k] = resolved_val
                    beat_changed = True
                elif isinstance(resolved_val, list):
                    if not isinstance(cur_val, list) or len(cur_val) != len(resolved_val) or any(abs(a - b) > tol for a, b in zip(cur_val, resolved_val)):
                        drifts.append({"source": "scenes.js", "key": k, "current": cur_val, "resolved": resolved_val})
                        new_beats[k] = resolved_val
                        beat_changed = True
                elif abs(float(cur_val) - float(resolved_val)) > tol:
                    drifts.append({"source": "scenes.js", "key": k, "current": cur_val, "resolved": resolved_val})
                    new_beats[k] = resolved_val
                    beat_changed = True

            if write and beat_changed and beats_m is not None:
                lines = ["const SCENE_BEATS = {"]
                items = list(new_beats.items())
                for idx, (bk, bv) in enumerate(items):
                    comma = "," if idx < len(items) - 1 else ""
                    lines.append(f"  {bk}: {json.dumps(bv)}{comma}")
                lines.append("};")
                updated_txt = stxt[:beats_m.start()] + "\n".join(lines) + stxt[beats_m.end():]
                scenes_path.write_text(updated_txt, encoding="utf-8")

    if not write and drifts:
        for d in drifts:
            errors.append(f"Anchor drift in {d['source']} ({d.get('key', d.get('id'))}): current={d['current']} resolved={d['resolved']}")

    return {"project": project_name, "total_duration": total_dur, "drifts": drifts, "warnings": warnings, "errors": errors, "ok": len(errors) == 0}


def main() -> None:
    parser = argparse.ArgumentParser(description="Resolve and validate word-anchored timings for SFX cues and scenes.")
    parser.add_argument("--project", default=None)
    parser.add_argument("--write", action="store_true", help="Write resolved anchor timestamps back into cue_sheet.json and SCENE_BEATS.")
    args = parser.parse_args()
    project = args.project or find_default_project(ROOT)
    res = check_project_timings(project, write=args.write)
    print(json.dumps(res, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
