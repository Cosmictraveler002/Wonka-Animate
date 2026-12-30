import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

import sync_timings

ROOT = Path(__file__).resolve().parent
FUN_SFX_ROOT = sync_timings.resolve_fun_sfx_root()
FUN_SFX_SCRIPT = FUN_SFX_ROOT / "scripts" / "sfx.py"
FUN_SFX_CATALOG = FUN_SFX_ROOT / "catalog.json"

_VIDEO_META_CACHE: dict[str, tuple[int, int, float]] = {}

DEFAULT_OWNERSHIP_NOTICE = (
    "The FUN SFX maintainer does not own any of the bundled sounds. "
    "All rights remain with their respective owners. Bundled recordings have unverified rights."
)


def resolve_resource_path(spec: dict, default_video: Path) -> Path:
    custom = spec.get("resource")
    if not custom:
        return default_video
    p = Path(custom)
    return p if p.is_absolute() else (ROOT / p)


def probe_video(src_video: Path) -> tuple[int, int, float]:
    key = str(src_video.resolve())
    if key in _VIDEO_META_CACHE:
        return _VIDEO_META_CACHE[key]
    raw = subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(src_video)],
        text=True,
    )
    info = json.loads(raw)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    res = (int(vs["width"]), int(vs["height"]), float(info["format"]["duration"]))
    _VIDEO_META_CACHE[key] = res
    return res


def parse_crop(crop_str: str | None) -> tuple[int, int, int, int] | None:
    if not crop_str:
        return None
    m = re.match(r"crop=(\d+):(\d+):(\d+):(\d+)$", crop_str.strip())
    if not m:
        return None
    return tuple(int(g) for g in m.groups())  # w, h, x, y


def validate_project_clip_specs(
    project_name: str,
    allow_fast_montage: bool = False,
    allow_overlap: bool = False,
) -> dict:
    """Validate crop bounds, durations, overlaps, and montage strobe guards before extraction."""
    proj_dir = ROOT / "projects" / project_name
    cfg = json.loads((proj_dir / "project.json").read_text(encoding="utf-8"))
    errors: list[str] = []
    warnings: list[str] = []

    res_rel = cfg.get("resource_video")
    if not res_rel:
        return {"errors": [], "warnings": [], "ok": True}
    default_video = (ROOT / res_rel) if not Path(res_rel).is_absolute() else Path(res_rel)

    by_source: dict[str, list[tuple[str, float, float]]] = {}
    for spec in cfg.get("clip_specs", []):
        name = spec["name"]
        src_video = resolve_resource_path(spec, default_video)
        if not src_video.exists():
            errors.append(f"clip '{name}' missing source video: {src_video}")
            continue
        sw, sh, sdur = probe_video(src_video)
        st, dur = float(spec["start"]), float(spec["duration"])
        if st < 0 or dur <= 0 or (st + dur) > sdur + 0.10:
            errors.append(f"clip '{name}' [{st:.2f}..{st + dur:.2f}s] out of source range [0..{sdur:.2f}s]")
        crop = parse_crop(spec.get("crop"))
        if spec.get("crop") and crop is None:
            errors.append(f"clip '{name}' invalid crop syntax: {spec.get('crop')!r}")
        elif crop is not None:
            cw, ch, cx, cy = crop
            if cx + cw > sw or cy + ch > sh:
                errors.append(f"clip '{name}' crop {cw}x{ch}+{cx}+{cy} exceeds source {sw}x{sh}")
        by_source.setdefault(str(src_video.resolve()), []).append((name, st, st + dur))

    if not allow_overlap and not cfg.get("allow_clip_overlap", False):
        for src_key, spans in by_source.items():
            spans_s = sorted(spans, key=lambda it: it[1])
            for i in range(len(spans_s) - 1):
                n1, s1, e1 = spans_s[i]
                n2, s2, e2 = spans_s[i + 1]
                ov = min(e1, e2) - max(s1, s2)
                if ov > 0.25:
                    errors.append(f"clip '{n1}' [{s1:.2f}..{e1:.2f}] overlaps '{n2}' [{s2:.2f}..{e2:.2f}] by {ov:.2f}s")

    cuts = cfg.get("montage_cuts", [])
    if cuts:
        cut_spans: list[tuple[str, float, float]] = []
        for idx, cut in enumerate(cuts):
            src_video = resolve_resource_path(cut, default_video)
            if not src_video.exists():
                errors.append(f"montage_cuts[{idx}] missing source video: {src_video}")
                continue
            sw, sh, sdur = probe_video(src_video)
            st, dur = float(cut["start"]), float(cut["duration"])
            if st < 0 or dur <= 0 or (st + dur) > sdur + 0.10:
                errors.append(f"montage_cuts[{idx}] [{st:.2f}..{st + dur:.2f}s] exceeds source {sdur:.2f}s")
            crop = parse_crop(cut.get("crop"))
            if crop is not None:
                cw, ch, cx, cy = crop
                if cx + cw > sw or cy + ch > sh:
                    errors.append(f"montage_cuts[{idx}] crop {cw}x{ch}+{cx}+{cy} exceeds source {sw}x{sh}")
            cut_spans.append((str(src_video.resolve()), st, st + dur))

        if not allow_fast_montage and not cfg.get("allow_fast_montage", False):
            rendered_durs = [float(c["duration"]) / float(c.get("speed", 1.0)) for c in cuts]
            multi_src = len({s[0] for s in cut_spans}) > 1
            jumps = [abs(cut_spans[i + 1][1] - cut_spans[i][2]) for i in range(len(cut_spans) - 1)]
            heterogeneous = multi_src or any(j > 2.5 for j in jumps)
            fast_cuts = [i for i, d in enumerate(rendered_durs) if d < 1.8]
            if any(d < 0.5 for d in rendered_durs):
                errors.append(f"montage_cuts contains ultra-short <0.5s strobe slice: {[round(d, 2) for d in rendered_durs]}")
            elif heterogeneous and fast_cuts:
                errors.append(
                    f"montage_cuts has heterogeneous fast cuts <1.8s at indices {fast_cuts}: {[round(d, 2) for d in rendered_durs]} (increase duration >=2.0s or set allow_fast_montage)"
                )

    return {"project": project_name, "errors": errors, "warnings": warnings, "ok": len(errors) == 0}


def build_cropped_clips_sheet(proj_dir: Path, cfg: dict, clips_dir: Path, manifest: dict) -> Path:
    """Create ref_frames/cropped_clips_sheet.png showing start/mid/end frames of every extracted clip."""
    ref_dir = proj_dir / "ref_frames"
    ref_dir.mkdir(parents=True, exist_ok=True)
    out_path = ref_dir / "cropped_clips_sheet.png"

    tile_w, tile_h = 320, 180
    rows_imgs: list[Image.Image] = []
    specs_by_name = {c["name"]: c for c in cfg.get("clip_specs", [])}

    entries = [c["name"] for c in cfg.get("clip_specs", [])]
    if (clips_dir / "bg_montage").is_dir() and any((clips_dir / "bg_montage").glob("f_*.jpg")):
        entries.append("bg_montage")

    for name in entries:
        frames = sorted((clips_dir / name).glob("f_*.jpg"))
        if not frames:
            continue
        picks = [frames[0], frames[len(frames) // 2], frames[-1]]
        spec = specs_by_name.get(name, {})
        meta_lbl = (
            f"{name} | {float(spec['start']):.2f}s+{float(spec['duration']):.2f}s @{spec.get('speed', 1.0)}x"
            if spec else f"bg_montage | {len(frames)}f"
        )
        row = Image.new("RGB", (tile_w * 3, tile_h + 26), (18, 18, 18))
        d = ImageDraw.Draw(row)
        d.text((8, 5), meta_lbl, fill=(255, 212, 46))
        for col, fp in enumerate(picks):
            im = Image.open(fp).convert("RGB")
            im.thumbnail((tile_w - 4, tile_h - 4), Image.Resampling.LANCZOS)
            px = col * tile_w + (tile_w - im.width) // 2
            py = 26 + (tile_h - im.height) // 2
            row.paste(im, (px, py))
        rows_imgs.append(row)

    if not rows_imgs:
        return out_path
    sheet = Image.new("RGB", (tile_w * 3, sum(r.height for r in rows_imgs)), (18, 18, 18))
    y = 0
    for r in rows_imgs:
        sheet.paste(r, (0, y))
        y += r.height
    sheet.save(out_path)
    return out_path


def extract_clip_frames(res_video: Path, clips_dir: Path, spec: dict, fps: int) -> int:
    name = spec["name"]
    src_video = resolve_resource_path(spec, res_video)
    out_dir = clips_dir / name
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.jpg"):
        old.unlink()
    pts_factor = 1.0 / float(spec.get("speed", 1.0))
    vf = f"{spec['crop']},setpts={pts_factor:.4f}*PTS,fps={fps},scale={spec['w']}:{spec['h']}:flags=lanczos"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{float(spec['start']):.3f}", "-t", f"{float(spec['duration']):.3f}",
            "-i", str(src_video),
            "-an", "-vf", vf, "-q:v", "3",
            str(out_dir / "f_%04d.jpg"),
        ],
        check=True,
    )
    return len(list(out_dir.glob("*.jpg")))


def extract_bg_montage(res_video: Path, clips_dir: Path, cuts: list[dict], fps: int, width: int, height: int) -> int:
    out_dir = clips_dir / "bg_montage"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.jpg"):
        old.unlink()
    if not cuts:
        return 0

    temp_segs = []
    for i, cut in enumerate(cuts):
        src_video = resolve_resource_path(cut, res_video)
        seg_mp4 = clips_dir / f"_mseg_{i:02d}.mp4"
        pts_factor = 1.0 / float(cut.get("speed", 1.0))
        crop_prefix = f"{cut['crop']}," if cut.get("crop") else ""
        vf = (
            f"{crop_prefix}setpts={pts_factor:.4f}*PTS,fps={fps},"
            f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
            "eq=saturation=0.85:contrast=1.05"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{float(cut['start']):.3f}", "-t", f"{float(cut['duration']):.3f}",
                "-i", str(src_video),
                "-an", "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                str(seg_mp4),
            ],
            check=True,
        )
        temp_segs.append(seg_mp4)

    concat_list = clips_dir / "_montage_concat.txt"
    concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in temp_segs), encoding="utf-8")
    montage_mp4 = clips_dir / "bg_montage.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(montage_mp4)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(montage_mp4), "-vf", f"fps={fps}", "-q:v", "4", str(out_dir / "f_%04d.jpg")], check=True)

    for p in temp_segs:
        p.unlink(missing_ok=True)
    concat_list.unlink(missing_ok=True)
    return len(list(out_dir.glob("*.jpg")))


def prepare_project_clips(
    project_name: str,
    force: bool = False,
    allow_fast_montage: bool = False,
    allow_overlap: bool = False,
) -> dict:
    proj_dir = ROOT / "projects" / project_name
    cfg = json.loads((proj_dir / "project.json").read_text(encoding="utf-8"))
    clips_dir = proj_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = clips_dir / "manifest.json"

    v_res = validate_project_clip_specs(project_name, allow_fast_montage=allow_fast_montage, allow_overlap=allow_overlap)
    if not v_res["ok"]:
        raise ValueError("Clip validation failed:\n  - " + "\n  - ".join(v_res["errors"]))

    res_rel = cfg.get("resource_video")
    if not res_rel:
        manifest = {}
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest

    res_video = (ROOT / res_rel) if not Path(res_rel).is_absolute() else Path(res_rel)
    used_sources = sorted({str(resolve_resource_path(s, res_video)) for s in [*cfg.get("clip_specs", []), *cfg.get("montage_cuts", [])]})
    sig_obj = {
        "resource": str(res_video),
        "sources": [[p, Path(p).stat().st_mtime, Path(p).stat().st_size] for p in used_sources],
        "clip_specs": cfg.get("clip_specs", []),
        "montage_cuts": cfg.get("montage_cuts", []),
        "fps": cfg.get("fps", 30),
    }
    sig_hash = hashlib.sha256(json.dumps(sig_obj, sort_keys=True).encode("utf-8")).hexdigest()[:16]

    cropped_sheet = proj_dir / "ref_frames" / "cropped_clips_sheet.png"
    if not force and manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        if existing.get("__cache_sig") == sig_hash:
            if not cropped_sheet.exists():
                build_cropped_clips_sheet(proj_dir, cfg, clips_dir, existing)
            print(f"[clips] Cache hit ({sig_hash}), skipping extraction.")
            return existing

    fps = int(cfg.get("fps", 30))
    manifest = {"__cache_sig": sig_hash}
    for spec in cfg.get("clip_specs", []):
        n = extract_clip_frames(res_video, clips_dir, spec, fps)
        manifest[spec["name"]] = {"frames": n, "w": spec["w"], "h": spec["h"]}
        print(f"Extracted {spec['name']}: {n} frames")

    n_bg = extract_bg_montage(res_video, clips_dir, cfg.get("montage_cuts", []), fps, int(cfg.get("width", 1080)), int(cfg.get("height", 1920)))
    manifest["bg_montage"] = {"frames": n_bg, "w": int(cfg.get("width", 1080)), "h": int(cfg.get("height", 1920))}
    print(f"Extracted bg_montage: {n_bg} frames")

    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    sheet_path = build_cropped_clips_sheet(proj_dir, cfg, clips_dir, manifest)
    print(f"Saved cropped clip review sheet: {sheet_path}")
    return manifest


_SFX_DURATIONS: dict[str, float] | None = None


def get_sfx_duration(sound_id: str) -> float:
    global _SFX_DURATIONS
    if _SFX_DURATIONS is None:
        _SFX_DURATIONS = {}
        if FUN_SFX_CATALOG.exists():
            cat = json.loads(FUN_SFX_CATALOG.read_text(encoding="utf-8"))
            for s in cat.get("sounds", []):
                _SFX_DURATIONS[s["id"]] = float(s.get("audio", {}).get("duration_seconds", 0.0))
    return _SFX_DURATIONS.get(sound_id, 1.0)


def export_sfx_cue(sfx_dir: Path, cue: dict) -> Path:
    sfx_dir.mkdir(parents=True, exist_ok=True)
    cid = cue["id"]
    total_dur = get_sfx_duration(cid)
    src_start = max(0.0, min(float(cue.get("source_start_seconds", 0.0)), max(0.0, total_dur - 0.1)))
    max_avail = max(0.05, total_dur - src_start - 0.005)
    dur = min(float(cue.get("duration_seconds", min(0.8, max_avail))), max_avail)
    gain_db = float(cue.get("gain_db", -12.0))
    fade_ms = float(cue.get("fade_ms", 15.0))
    key = hashlib.sha256(f"{cid}|{src_start:.3f}|{dur:.3f}|{gain_db:.2f}|{fade_ms:.1f}".encode("utf-8")).hexdigest()[:10]
    out_wav = sfx_dir / f"cue_{cid[:24]}_{key}.wav"
    if out_wav.exists():
        return out_wav
    if not FUN_SFX_SCRIPT.exists():
        raise FileNotFoundError(f"fun-sfx script not found at {FUN_SFX_SCRIPT}")
    subprocess.run(
        [
            sys.executable, str(FUN_SFX_SCRIPT), "export", cid, str(out_wav),
            "--start", f"{src_start:.3f}", "--duration", f"{dur:.3f}",
            "--gain-db", str(gain_db), "--fade-ms", str(fade_ms),
        ],
        check=True,
    )
    return out_wav


def remix_project_audio(project_name: str, cue_sheet: dict | None = None) -> dict:
    proj_dir = ROOT / "projects" / project_name
    audio_dir = proj_dir / "audio"
    sfx_dir = proj_dir / "sfx"
    sfx_dir.mkdir(parents=True, exist_ok=True)
    cue_sheet_path = sfx_dir / "cue_sheet.json"

    was_explicit = cue_sheet is not None
    if was_explicit:
        cue_sheet.setdefault("bgm", "0% (none)")
        cue_sheet.setdefault("ownership_notice", DEFAULT_OWNERSHIP_NOTICE)
        cue_sheet_path.write_text(json.dumps(cue_sheet, indent=2), encoding="utf-8")
    elif cue_sheet_path.exists():
        cue_sheet = json.loads(cue_sheet_path.read_text(encoding="utf-8"))
    else:
        cue_sheet = {"bgm": "0% (none)", "ownership_notice": DEFAULT_OWNERSHIP_NOTICE, "cues": []}
        cue_sheet_path.write_text(json.dumps(cue_sheet, indent=2), encoding="utf-8")

    words_path = audio_dir / "words.json"
    if not was_explicit and words_path.exists() and any("anchor" in c for c in cue_sheet.get("cues", [])):
        words_data = json.loads(words_path.read_text(encoding="utf-8"))
        resolved_sheet, drifts = sync_timings.resolve_cue_sheet_dict(cue_sheet, words_data)
        if drifts:
            cue_sheet = resolved_sheet
            cue_sheet_path.write_text(json.dumps(cue_sheet, indent=2) + "\n", encoding="utf-8")

    voice_dry = audio_dir / "voice_dry.wav"
    voice_norm = audio_dir / "voice_norm.wav"
    audio_final = audio_dir / "audio_final.wav"

    if not voice_norm.exists():
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(voice_dry), "-af", "loudnorm=I=-14:TP=-1.5:LRA=7", "-ac", "2", "-ar", "48000", "-sample_fmt", "s16", str(voice_norm)],
            check=True,
        )

    # Projects with a designed mix (sound_design.py) use it as the base; cue_sheet cues are added on top.
    design_mix = sfx_dir / "design_mix.wav"
    if design_mix.exists():
        if design_mix.stat().st_mtime >= voice_norm.stat().st_mtime:
            voice_norm = design_mix
        else:
            print(f"Voice changed after the sound design. Run: python sound_design.py --project {project_name}")

    cues = cue_sheet.get("cues", [])
    if not cues:
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(voice_norm), "-ac", "2", "-ar", "48000", "-sample_fmt", "s16", str(audio_final)],
            check=True,
        )
        return cue_sheet

    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(voice_norm)]
    filter_parts, mix_labels = [], ["[0:a]"]
    for i, cue in enumerate(cues, start=1):
        cue_wav = export_sfx_cue(sfx_dir, cue)
        cmd.extend(["-i", str(cue_wav)])
        delay_ms = max(0, int(round(float(cue.get("timeline_start_seconds", 0.0)) * 1000)))
        lbl = f"[s{i}]"
        filter_parts.append(f"[{i}:a]adelay={delay_ms}:all=1{lbl}")
        mix_labels.append(lbl)

    filter_parts.append(f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,alimiter=limit=0.95:level=0:latency=1[mix]")
    cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[mix]", "-ac", "2", "-ar", "48000", str(audio_final)])
    subprocess.run(cmd, check=True)
    return cue_sheet


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare cropped resource clips & remix fun-sfx cues.")
    parser.add_argument("--project", default=None)
    parser.add_argument("--force-clips", action="store_true")
    parser.add_argument("--audio-only", action="store_true")
    parser.add_argument("--allow-fast-montage", action="store_true")
    parser.add_argument("--allow-overlap", action="store_true")
    args = parser.parse_args()
    project = args.project or sync_timings.find_default_project(ROOT)
    if not args.audio_only:
        prepare_project_clips(
            project,
            force=args.force_clips,
            allow_fast_montage=args.allow_fast_montage,
            allow_overlap=args.allow_overlap,
        )
    remix_project_audio(project)
    print(f"Clips and audio mix ready for '{project}'.")


if __name__ == "__main__":
    main()
