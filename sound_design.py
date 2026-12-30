"""Sound design for Motion Kit (stage-v5) videos: places effects on the animation, mixes them around the voice, checks the result.

  python sound_design.py --project <slug>            build the mix, put it in the finished MP4 (picture is not re-rendered)
  python sound_design.py --project <slug> --mix-only build the mix and report only
  python sound_design.py --project <slug> --ears     also ask Antigravity (agy) to listen and write sfx/listening_report.md

Per-video direction lives in projects/<slug>/sfx/sound_design.json. Guide: sound-kit/README.md
"""
from __future__ import annotations

import argparse, json, re, shutil, subprocess, tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import maximum_filter1d
from scipy.signal import butter, fftconvolve, resample_poly, sosfiltfilt, sosfilt

ROOT = Path(__file__).resolve().parent
KIT = ROOT / "sound-kit"
SR = 48000
BED_DB = -49.0  # room bed level
FX_DB = -5.0    # all effects together, below the levels written in the rules


# ------------------------------------------------------------------ timeline
def load_timeline(project: str) -> list[dict]:
    """Ask the real stage for its resolved scenes, so sound and picture share one clock."""
    import render_video as rv
    from playwright.sync_api import sync_playwright
    httpd, port = rv.start_server()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, executable_path=rv.CHROME_PATH); g = b.new_page(viewport={"width": 1080, "height": 1920})
            stage = json.loads((ROOT / "projects" / project / "project.json").read_text(encoding="utf-8"))["stage_template"]
            g.goto(f"http://127.0.0.1:{port}/{stage}?project={project}"); g.evaluate("()=>window.__initStage()")
            tl = g.evaluate("()=>JSON.parse(JSON.stringify(window.PROJECT_SCENES))"); b.close()
    finally:
        httpd.shutdown()
    if not tl or "nodes" not in tl[0]: raise SystemExit(f"{project} is not a Motion Kit project (needs scenes with nodes).")
    return tl


# ------------------------------------------------------------------ rules: animation -> sound
class Cues(list):
    def __init__(self): super().__init__(); self.rr = {}
    def pick(self, *names):
        i = self.rr.get(names, 0); self.rr[names] = i + 1; return names[i % len(names)]
    def put(self, tag, t, sound, db, pri=1, pan=0.0, semi=0.0, dur=None, rev=0.12, to=None):
        """db = loudness of the loudest moment. pri 3 = hero, 2 = clear, 1 = detail (dropped when crowded)."""
        self.append(dict(tag=tag, t=t, sound=sound, db=db, pri=pri, pan=float(np.clip(pan, -0.7, 0.7)), pan_to=to, semi=semi, dur=dur, rev=rev))


PENTA = [0, 2, 4, 7, 9, 12, 14, 16]
panx = lambda x: (x - 540) / 900


def auto_cues(tl: list[dict]) -> Cues:
    c = Cues()
    for i, s in enumerate(tl):
        sid, t0, px, e = s["id"], s["start"], s["skin"] == "arcade", s["enter"]
        k, d, tag = e["type"], e.get("dur", 0), f"{sid}.enter"
        if i:
            if k == "pixels": c.put(tag, t0 + d * 0.42, c.pick("pixels_2", "pixels_1"), -29, 2)
            elif k == "glitch": c.put(tag, t0, "data_1", -26, 2, dur=max(0.3, d)); c.put(tag, t0 + d * 0.5, "whoosh_fast_1", -25, 2)
            elif k == "slide":
                a = {"left": 0.5, "right": -0.5}.get(e.get("dir", "left"), 0); c.put(tag, t0 + d * 0.5, c.pick("whoosh_soft_1", "whoosh_soft_2", "whoosh_soft_3"), -23, 2, pan=a, to=-a)
            elif k in ("zoomIn", "zoomOut"): c.put(tag, t0 + d * 0.52, c.pick("whoosh_big_1", "whoosh_big_2"), -20, 2)
            elif k == "iris": c.put(tag, t0 + d * 0.4, c.pick("whoosh_fast_1", "whoosh_fast_2"), -23, 2)
            elif k == "warp": c.put(tag, t0 + d * 0.45, c.pick("whoosh_big_2", "whoosh_big_1"), -21, 2)
            elif k == "shutter": c.put(tag, t0 + d * 0.35, c.pick("whoosh_fast_2", "whoosh_fast_1"), -23, 2, pan=-0.4, to=0.4); c.put(tag, t0 + d * 0.8, "snap_2", -29, 1)
            elif k == "scan": c.put(tag, t0 + d * 0.5, "swipe_1", -24, 2); c.put(tag, t0 + d * 0.15, "data_1", -31, 1, dur=0.35)
            elif k == "morph": c.put(tag, t0 + d * 0.5, "swipe_1", -28, 1)
        rigs, stack, decal = sum(n["type"] == "rig" for n in s["nodes"]), 0, 0
        for n in sorted(s["nodes"], key=lambda n: n["at"]):
            ty, at, tag, pan = n["type"], n["at"], f"{sid}.{n['id']}", panx(n["x"]); new = at >= t0 - 0.02
            if ty == "title" and px and new:
                for j in range(min(6, max(2, len(n["text"].replace("|", "")) // 2))): c.put(tag, at + 0.05 + j * 2 * n.get("gap", 0.034), c.pick("type_1", "type_2"), -34, 1, pan=-0.25 + j * 0.1)
            elif ty == "sign" and new: c.put(tag, at + 0.12, c.pick("thud_heavy", "snap_2", "thud_1"), -23, 2, pan=pan)
            elif ty == "brick" and new and n.get("enter") in ("drop", "rise", "pop"):
                if n.get("studs") == 0: c.put(tag, at + 0.12, c.pick("thud_1", "thud_heavy", "thud_2"), -22, 2, pan=pan, semi=3 - min(8, n.get("h", 130) / 55))
                else: c.put(tag, at + 0.12, c.pick("snap_1", "click_4", "click_2", "click_3"), -28, 2, pan=pan, semi=PENTA[stack % 8] - 3); c.put(tag, at + 0.125, c.pick("thud_2", "thud_3", "land_1"), -26, 2, pan=pan, semi=PENTA[stack % 8] * 0.4); stack += 1
            elif ty == "pill" and new: c.put(tag, at + 0.05, "ding_3" if n.get("tick") else "tok_1", -27, 2, pan=pan)
            elif ty in ("stat", "counter") and n.get("from", 0) != n.get("to"):
                a = n.get("countAt", at + (0.3 if ty == "counter" else 0)); d2 = n.get("countDur", 1.4 if ty == "counter" else 1.1); big = abs(n["to"] - n.get("from", 0)) >= 1000
                for j in range(18 if big else 6): c.put(tag, a + d2 * (1 - (1 - (j + 0.5) / (18.5 if big else 6.5)) ** 0.25), c.pick("tick_3", "tick_4"), -31, 1, pan=pan + 0.2 * (-1) ** j, semi=j * 0.35)
                if big: c.put(tag, a + d2 * 0.7, "ding_2", -23, 3, pan=pan)
            elif ty == "bar" and new: c.put(tag, at + 0.25 + n.get("fillDur", 1.1) * 0.55, "confirm_1", -27, 2, pan=0.2)
            elif ty == "setting":
                for r in n["rows"]:
                    if r.get("at") is None: continue
                    c.put(tag, r["at"], "click_2", -22, 2, pan=0.3)
                    if r.get("kind") == "toggle": c.put(tag, r["at"] + 0.09, "ding_3", -25, 2, pan=0.3)
            elif ty == "cursor" and n.get("clickAt") is not None: c.put(tag, n["clickAt"], "click_1", -25, 2, pan=pan)
            elif ty == "burst" and new:
                if px: c.put(tag, at, "sparkle_1", -27, 1, pan=pan, rev=0.25)
            elif ty == "clip" and at > t0 + 0.3: c.put(tag, at + 0.15, "swipe_1", -26, 1, pan=pan)
            elif ty == "decal" and new and n.get("enter", "pop") == "pop": c.put(tag, at + 0.06, c.pick("pop_1", "pop_2"), -23, 2, pan=pan, semi=PENTA[decal % 8]); decal += 1
            elif ty in ("card", "bubble", "checklist", "phone", "monitor") and new: c.put(tag, at + 0.08, "pop_2" if not px else "thud_3", -25, 2, pan=pan)
            elif ty == "neon" and new:
                a = n.get("lightAt", at + 0.15); c.put(tag, a, "tick_3", -28, 1, pan=pan); c.put(tag, a + 0.12, "tick_4", -27, 1, pan=pan); c.put(tag, a + 0.3, "confirm_2", -26, 2, pan=pan)
            elif ty == "portal" and new: c.put(tag, at + 0.25, "swell_1", -25, 2, pan=pan, rev=0.3)
            elif ty in ("chat", "notify"):
                for j, it in enumerate(n["items"]):
                    a = it.get("at", at + 0.2 + j * 0.7)
                    if a >= t0 - 0.02: c.put(tag, a + (0.42 if ty == "chat" else 0.05), "ding_3" if ty == "notify" else c.pick("pop_2", "pop_1"), -25, 2, pan=-0.25 if (it.get("side") or ("right" if j % 2 else "left")) == "left" else 0.25, semi=j * 2)
            elif ty == "keys" and new:
                p0 = n.get("pressAt", at + 0.6)
                for j in range(len(n["keys"])): c.put(tag, p0[j] if isinstance(p0, list) else p0 + j * 0.09, c.pick("click_1", "click_2"), -23, 2, pan=pan + j * 0.12)
            elif ty in ("gauge", "chart") and new: c.put(tag, n.get("fillAt", n.get("drawAt", at + 0.2)) + n.get("fillDur", n.get("drawDur", 1.2)) * 0.6, "confirm_1", -26, 2, pan=pan)
            elif ty == "layers":
                for j, it in enumerate(n["items"]):
                    a = (it.get("at") if isinstance(it, dict) else None) or n.get("splitAt", at + 0.45) + 0.25 + j * 0.12
                    if a >= t0 - 0.02: c.put(tag, a + 0.05, c.pick("snap_1", "click_4", "click_2"), -26, 2, pan=0.15, semi=PENTA[j % 6])
            elif ty in ("handheld", "laptop") and new: c.put(tag, at + 0.12, "thud_3" if px else "snap_1", -25, 2, pan=pan)
            elif ty == "gpu": c.put(tag, n.get("spinAt", at), "spinup_1", -30, 2, rev=0)
            elif ty == "holo" and new: c.put(tag, at, "hum_1", -32, 2, rev=0.2)
            elif ty == "sprite" and new: c.put(tag, at + 0.05, "coin_2", -26, 2, pan=pan)
            elif ty == "code":
                end = min(s["end"] - 0.05, at + 0.25 + sum(len(l) for l in n.get("lines", [])) / n.get("cps", 38)); t, j = max(t0 + 0.12, at + 0.25), 0
                while t < end: c.put(tag, t, f"key_{j * 3 % 5 + 1}", -30, 1, pan=-0.15 + 0.1 * (j % 4)); t += [0.075, 0.06, 0.09, 0.065, 0.11][j % 5]; j += 1
            elif ty == "prompt":
                a = at + 0.35; b = n.get("until") or a + len(n["text"]) / n.get("cps", 26); t, j = max(a, t0), 0
                while t < b: c.put(tag, t, f"key_{j * 3 % 5 + 1}", -29, 1, pan=-0.2 + 0.1 * (j % 4)); t += [0.08, 0.065, 0.095, 0.07, 0.12][j % 5]; j += 1
                c.put(tag, n.get("sendAt", b + 0.2), "click_2", -24, 2, pan=0.35)
            elif ty == "graph":
                for j, b in enumerate(n["boxes"]):
                    if b.get("at", at) >= t0 - 0.02: c.put(tag, b.get("at", at + 0.12 * j) + 0.04, "pop_3", -29, 1, pan=panx(n["x"] - 424 + b["x"] + 130), semi=PENTA[j % 6] - 2)
                for j, w in enumerate(n.get("wires", [])):
                    if w.get("at", at + 0.5) >= t0: c.put(tag, w.get("at", at + 0.5) + 0.36, "tok_1", *((-25, 2) if len(n["wires"]) <= 4 else (-29, 1)), pan=0.2, semi=PENTA[(j * 2) % 7])
            elif ty == "rig" and rigs <= 2:
                for h in n.get("hits", []): c.put(tag, h["at"], c.pick("punch_1", "punch_2"), -18, 3, pan=pan + 0.15); c.put(tag, h["at"], c.pick("thud_1", "snap_2"), -26, 3, pan=pan + 0.15)
                seq = [{"at": max(at, t0 + 0.1), "style": n.get("style", "idle")}] + n.get("styles", []); arcs = [m for m in n.get("moves", []) if m.get("arc")]
                for a, b in zip(seq, seq[1:] + [{"at": s["end"]}]):
                    st = {"run": 0.3, "walk": 0.475, "duck": 0.35, "injured": 0.625, "zombie": 0.75, "skip": 0.475}.get(a["style"]); t = max(a["at"], t0 + 0.1) + 0.05
                    while st and t < b["at"] - 0.04:
                        if not any(m["at"] - 0.05 < t < m["at"] + m.get("dur", 0.7) + 0.05 for m in arcs): c.put(tag, t, c.pick("step_1", "step_2"), -29, 1, pan=0 if s["camera"] else pan)
                        t += st
            if ty in ("rig", "char"):
                for m in n.get("moves", []):
                    if m.get("arc") and m["at"] >= t0: a, d2 = m["at"], m.get("dur", 0.7); v = c.pick(0, -3, 2, -5, 4); c.put(tag, a, ("jump_2" if ty == "rig" else c.pick("jump_1", "cloth_1", "whoosh_fast_2", "cloth_2")) if px else "cloth_1", -30, 2, pan=pan, semi=v); c.put(tag, a + d2, c.pick("land_1", "land_2") if ty == "char" else "stomp_1", -25, 2, pan=pan, semi=v * 0.5)
            if ty == "char" and new and at > t0 + 0.02 or ty == "char" and px and i and new: c.put(tag, at + 0.2, "land_2", -27, 1, pan=pan)
    return c


def resolve_when(expr, tl, total):
    """"S07", "S07+0.3", "S07.nodeId-0.1", "end-0.2" or plain seconds."""
    if isinstance(expr, (int, float)): return float(expr)
    m = re.fullmatch(r"(end|[^.+\-]+)(?:\.([^+\-]+))?([+-][\d.]+)?", expr.strip())
    if not m: raise SystemExit(f"sound_design.json: cannot read time {expr!r}")
    off = float(m[3] or 0)
    if m[1] == "end": return total + off
    s = next((s for s in tl if s["id"] == m[1]), None)
    if not s: raise SystemExit(f"sound_design.json: no scene {m[1]!r}")
    if not m[2]: return s["start"] + off
    n = next((n for n in s["nodes"] if n["id"] == m[2]), None)
    if not n: raise SystemExit(f"sound_design.json: scene {m[1]} has no piece {m[2]!r}")
    return n["at"] + off


def thin(auto, mine, total, gap=0.3):
    """Keep it clear: hand-placed cues win, details give way to bigger sounds, no doubled or crowded hits."""
    keep = list(mine); fam = lambda q: q["sound"].split("_")[0]
    for q in sorted(auto, key=lambda q: (-q["pri"], q["t"])):
        if not -0.05 <= q["t"] < total: continue
        near = [k for k in keep if abs(k["t"] - q["t"]) < 0.13 and fam(k) not in ("riser", "swell")]
        if any(fam(k) == fam(q) and abs(k["t"] - q["t"]) < 0.05 for k in near): continue
        other = [k for k in near if k["tag"] != q["tag"]]
        if q["pri"] == 1 and any(k["pri"] >= 2 and abs(k["t"] - q["t"]) < 0.08 for k in other): continue
        if q["pri"] == 2 and any(k["pri"] == 3 for k in other) and fam(q) not in ("whoosh", "pixels", "hum", "spinup"): continue
        if len(near) >= 3: continue
        # breathing room: between separate events, a new sound needs a little silence before it earns its place
        if q["pri"] == 2 and any(k["pri"] >= 2 and k["tag"] != q["tag"] and fam(k) not in ("riser", "swell", "hum", "spinup") and abs(k["t"] - q["t"]) < (gap * 1.5 if fam(q) in ("whoosh", "pixels", "swipe") else gap) for k in keep): continue
        keep.append(q)
    return sorted((q for q in keep if q["t"] < total + 0.01), key=lambda q: q["t"])


# ------------------------------------------------------------------ audio helpers
db = lambda v: 10 ** (v / 20)
def bq(kind, f, gain, q=0.9):
    A, w = 10 ** (gain / 40), 2 * np.pi * f / SR; al, cs = np.sin(w) / (2 * q), np.cos(w)
    if kind == "peak": b, a = [1 + al * A, -2 * cs, 1 - al * A], [1 + al / A, -2 * cs, 1 - al / A]
    else:
        r = 2 * np.sqrt(A) * al; sg = 1 if kind == "low" else -1
        b = [A * ((A + 1) - sg * (A - 1) * cs + r), sg * 2 * A * ((A - 1) - sg * (A + 1) * cs), A * ((A + 1) - sg * (A - 1) * cs - r)]; a = [(A + 1) + sg * (A - 1) * cs + r, -sg * 2 * ((A - 1) + sg * (A + 1) * cs), (A + 1) + sg * (A - 1) * cs - r]
    return np.array([[*np.array(b) / a[0], *np.array(a) / a[0]]])


def follow(x, attack, release):
    """Smooth envelope at 1 kHz (x mono)."""
    p = np.sqrt(np.add.reduceat(x ** 2, np.arange(0, len(x), 48)) / 48); ka, kr = np.exp(-1 / attack), np.exp(-1 / release); y, v = np.empty_like(p), 0.0
    for i, s in enumerate(p): k = ka if s > v else kr; v = k * v + (1 - k) * s; y[i] = v
    return y
up = lambda env, n: np.interp(np.arange(n) / 48, np.arange(len(env)), env)[:, None]


VOICE_EQ = {"one": {"gain": 0.8, "eq": [["low", 190, 1.8], ["peak", 2700, -2.2]]}, "two": {"gain": -1.4, "eq": [["peak", 360, -3.2], ["peak", 2700, 2.2], ["high", 6500, -2.5]]}}


def polish_voice(x, words, cfg):
    """Gentle: rumble cut, tone match between the two speakers, light de-esser. The takes and timing are untouched."""
    x = sosfiltfilt(butter(2, 75, "high", fs=SR, output="sos"), x, axis=0); out = np.zeros_like(x); n = len(x); turns = words["turns"]; ramp = int(0.02 * SR); spec = {**VOICE_EQ, **cfg.get("voice", {})}
    for sp in {t["speaker"] for t in turns}:
        m = np.zeros(n)
        for i, t in enumerate(turns):
            if t["speaker"] != sp: continue
            a = 0 if i == 0 else int((turns[i - 1]["end"] + t["start"]) / 2 * SR); b = n if i + 1 == len(turns) else int((t["end"] + turns[i + 1]["start"]) / 2 * SR); m[a:b] = 1
        m = np.convolve(m, np.ones(ramp) / ramp, "same"); y = x; v = spec.get(sp, {})
        for k, f, g in v.get("eq", []): y = sosfilt(bq(k, f, g), y, axis=0)
        out += y * m[:, None] * db(v.get("gain", 0))
    s = sosfiltfilt(butter(2, [5200, 9500], "band", fs=SR, output="sos"), out, axis=0); e = follow(s.mean(1), 1, 45); ref = np.percentile(e[e > 1e-4], 80) if (e > 1e-4).any() else 1
    return out - s * (1 - up(np.clip(ref * 1.1 / np.maximum(e, 1e-6), 0.5, 1), n))


def render_cues(cues, cat, total):
    n = int(total * SR); dry, send, cache = np.zeros((n + SR * 3, 2)), np.zeros((n + SR * 3, 2)), {}
    for q in cues:
        if q["sound"] not in cat: raise SystemExit(f"unknown sound {q['sound']!r}. See sound-kit/README.md for the list.")
        key = (q["sound"], round(q["semi"], 2)); r = 2 ** (q["semi"] / 12)
        if key not in cache:
            x, _ = sf.read(KIT / "sounds" / f"{q['sound']}.wav", always_2d=True)
            if q["semi"]: x = resample_poly(x, 1000, int(round(1000 * r)), axis=0)
            cache[key] = x
        x = cache[key]; x = x[: int(q["dur"] * SR)] if q["dur"] else x; x = x.copy(); f = min(len(x), 480); x[-f:] *= np.linspace(1, 0, f)[:, None]
        p = np.linspace(q["pan"], q["pan_to"], len(x)) if q["pan_to"] is not None else np.full(len(x), q["pan"]); th = (p + 1) * np.pi / 4; x = np.stack([x[:, 0] * np.cos(th), x[:, 1] * np.sin(th)], 1) * np.sqrt(2) * db(q["db"] + 20)
        a = int(round((q["t"] - cat[q["sound"]]["anchor"] / r) * SR))
        if a < 0: x = x[-a:]; a = 0
        b = min(len(dry), a + len(x)); dry[a:b] += x[: b - a]; send[a:b] += x[: b - a] * q["rev"]
    import sys; sys.path.insert(0, str(KIT)); import synth
    ir = synth.ir(0.55, 6000); wet = np.stack([fftconvolve(send[:, c], ir[:, c])[: len(dry)] for c in (0, 1)], 1)
    return (dry + 2.2 * wet)[:n]


def bed(tl, total, level):
    n = int(total * SR); out = np.zeros((n, 2)); src = {k: sf.read(KIT / "sounds" / f"air_{k}.wav", always_2d=True)[0] for k in ("clean", "arcade")}; ramp = int(0.25 * SR)
    for k, x in src.items():
        m = np.zeros(n)
        for s in tl:
            if s["skin"] == k: m[int(s["start"] * SR): int(s["end"] * SR)] = 1
        m = np.convolve(m, np.ones(ramp) / ramp, "same"); out += np.tile(x, (n // len(x) + 1, 1))[:n] * m[:, None]
    return out * db(level + 20)


def word_margins(voice, fx, words):
    """For each spoken word: how many dB the voice sits above the effects in the speech range."""
    w = lambda x: sosfilt(butter(2, [300, 5000], "band", fs=SR, output="sos"), x.mean(1)); v, f = follow(w(voice), 20, 60), follow(w(fx), 5, 60); out = []
    for q in words["words"]:
        a, b = int(q["start"] * 1000), max(int(q["end"] * 1000), int(q["start"] * 1000) + 60); out.append((q, float(20 * np.log10((np.sqrt((v[a:b] ** 2).mean()) + 1e-6) / (np.sqrt((f[a:b] ** 2).mean()) + 1e-6)))))
    return out


def duck(fx, voice, amount, words, guard=9.0):
    """Move effects out of the way while someone speaks: mostly the speech range, very little of the weight."""
    n = len(fx); e = follow(voice.mean(1), 6, 160); k = np.clip(e / (np.percentile(e[e > 1e-3], 60) + 1e-9), 0, 1) ** 0.6
    low = sosfiltfilt(butter(2, 700, "low", fs=SR, output="sos"), fx, axis=0); high = sosfiltfilt(butter(2, 5500, "high", fs=SR, output="sos"), fx, axis=0); mid = fx - low - high
    g = lambda d: db(-d * amount * up(k, n)); fx = low * g(1.5) + mid * g(7) + high * g(4)
    # word guard: wherever a word would still be covered, dip the effects just for that word
    for _ in range(2):
        need = np.zeros(int(n / 48) + 2)
        for q, m in word_margins(voice, fx, words):
            if m < guard: need[max(0, int(q["start"] * 1000) - 12): int(max(q["end"], q["start"] + 0.06) * 1000)] = min(guard - m, 11)
        k = 25; need = np.convolve(maximum_filter1d(need, k), np.ones(k) / k, "same"); low = sosfiltfilt(butter(2, 220, "low", fs=SR, output="sos"), fx, axis=0); fx = low * db(-0.35 * up(need, n)) + (fx - low) * db(-up(need, n))
    return fx


def ff_loud(path):
    t = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr.split("Summary:")[-1]
    f = lambda k: float(re.search(k + r":\s+(-?[\d.]+)", t)[1]); return dict(lufs=f("I"), lra=f("LRA"), true_peak=f("Peak"))


def master(x, out, target=-14.0):
    """Loudness to target, true-peak limited. Straight gain, so quiet and loud moments keep their contrast."""
    with tempfile.TemporaryDirectory() as td:
        a, g = Path(td) / "a.wav", 0.0
        for _ in range(4):
            sf.write(a, x * db(g), SR, subtype="FLOAT")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(a), "-af", "aresample=192000,alimiter=limit=0.80:attack=3:release=60:level=0:latency=1,aresample=48000", "-ar", str(SR), "-c:a", "pcm_s16le", str(out)], check=True)
            r = ff_loud(out)
            if abs(r["lufs"] - target) < 0.15: break
            g += target - r["lufs"]
    return r


# ------------------------------------------------------------------ report
def report(voice, fx, cues, tl, words, total, loud):
    hidden = [{"word": q["word"], "t": q["start"], "voice_over_effects_db": round(m, 1)} for q, m in word_margins(voice, fx, words) if m < 8]
    main = [q for q in cues if q["pri"] >= 2]; ts = sorted({0.0, total, *[q["t"] for q in main]}); beats = sum(b - a > 0.13 for a, b in zip(ts, ts[1:])); gap = max(((b - a), a) for a, b in zip(ts, ts[1:])); m = follow((voice + fx).mean(1), 5, 30)
    quiet = run = 0
    for e in m: run = run + 1 if e < db(-58) else 0; quiet = max(quiet, run)
    return {"loudness": loud, "effects": len(cues), "sound_moments_per_10s": round(beats / total * 10, 1), "longest_stretch_without_a_main_effect_s": round(gap[0], 2), "at_s": round(gap[1], 2),
            "words_at_risk": hidden, "longest_dead_silence_ms": quiet, "scenes_without_sound": [s["id"] for s in tl if not any(s["start"] - 0.1 <= q["t"] < s["end"] for q in main)]}


EARS = """You are a senior sound designer reviewing the final mix of a fast vertical tech explainer (two cartoon hosts, scenes alternate between pixel-arcade and clean app look). Listen natively to %s with your file viewing tool. Do not run code, do not create files. The planned effects are listed below; timestamps are exact.
%s
Report in plain English, max 450 words: 1) is every word clear? List any time where an effect covers speech. 2) Effects that sound cheap, harsh, too loud, too quiet or repetitive, with times. 3) Does the opening 3 seconds stop a scroll, do reveals build and land, does the ending invite a rewatch? 4) Any stretch that still feels empty. 5) Scores 1-10: voice clarity, balance, polish, retention. 6) The 5 most valuable changes, each with a time and a concrete direction (louder/softer/remove/replace)."""


def ears(pd, cues):
    d = Path(tempfile.mkdtemp(prefix="ears_")); subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(pd / "sfx" / "design_mix.wav"), "-b:a", "256k", str(d / "mix.mp3")], check=True)
    plan = "; ".join(f"{q['t']:.2f}s {q['sound']}" for q in cues if q["pri"] >= 2)
    agy = shutil.which("agy")
    if not agy: return print("Antigravity (agy) is not installed; skipped the listening report.")
    r = subprocess.run([agy, "--add-dir", str(d), "--mode", "plan", "--print-timeout", "480s", "-p", EARS % ("mix.mp3", plan)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=580, stdin=subprocess.DEVNULL)
    (pd / "sfx" / "listening_report.md").write_text(r.stdout or r.stderr, encoding="utf-8"); print(r.stdout or r.stderr)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--project", required=True); ap.add_argument("--mix-only", action="store_true"); ap.add_argument("--ears", action="store_true"); a = ap.parse_args()
    pd = ROOT / "projects" / a.project; cat = json.loads((KIT / "catalog.json").read_text(encoding="utf-8")); words = json.loads((pd / "audio" / "words.json").read_text(encoding="utf-8")); total = float(words["total_duration"])
    cp = pd / "sfx" / "sound_design.json"; cfg = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {}
    import prepare_clips
    dry, vn = pd / "audio" / "voice_dry.wav", pd / "audio" / "voice_norm.wav"
    if not vn.exists() or dry.exists() and dry.stat().st_mtime > vn.stat().st_mtime: prepare_clips.remix_project_audio(a.project)  # refresh the levelled voice first
    tl = load_timeline(a.project); auto = auto_cues(tl); mute = cfg.get("mute", [])
    auto = [q for q in auto if not any(q["tag"] == m or q["tag"].split(".")[0] == m for m in mute)]
    for q in auto: q["db"] += cfg.get("auto_db", 0) - (3 if q["pri"] == 1 else 0)
    mine = Cues()
    for q in cfg.get("cues", []): mine.put(q.get("why", "direction"), resolve_when(q["at"], tl, total), q["sound"], q.get("db", -22), q.get("pri", 3), q.get("pan", 0), q.get("semi", 0), q.get("dur"), q.get("rev", 0.15))
    cues = thin(auto, mine, total, cfg.get("min_gap", 0.3))
    voice, r = sf.read(pd / "audio" / "voice_norm.wav", always_2d=True); assert r == SR; n = int(total * SR); voice = np.pad(voice, ((0, max(0, n - len(voice))), (0, 0)))[:n]
    voice = polish_voice(voice, words, cfg); fx = duck(render_cues(cues, cat, total) * db(cfg.get("fx_db", FX_DB)), voice, cfg.get("duck", 1.0), words, cfg.get("word_guard_db", 12.0)) + bed(tl, total, cfg.get("bed_db", BED_DB))
    out = pd / "sfx" / "design_mix.wav"; loud = master(voice + fx, out); sf.write(pd / "sfx" / "design_effects_only.wav", np.clip(fx, -1, 1), SR, subtype="PCM_16")
    rep = report(voice, fx, cues, tl, words, total, loud); rep["cues"] = [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in q.items() if v is not None} for q in cues]; (pd / "sfx" / "sound_report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k != "cues"}, indent=1))
    if a.ears: ears(pd, cues)
    if a.mix_only: return
    prepare_clips.remix_project_audio(a.project); mp4 = pd / json.loads((pd / "project.json").read_text(encoding="utf-8"))["output_video"]; silent = pd / "stage_silent.mp4"
    if not silent.exists(): return print("No rendered picture yet; render_video.py will use this mix.")
    old = mp4.with_name(mp4.stem + "_before_sound.mp4")
    if mp4.exists() and not old.exists(): shutil.copy2(mp4, old)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(pd / "audio" / "audio_final.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", str(mp4)], check=True)
    # prove that the finished video really carries this mix
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True, check=True).stdout; got = np.frombuffer(raw, np.float32); want = resample_poly(sf.read(out)[0].mean(1), 1, 6); m = min(len(got), len(want)); match = float(np.corrcoef(got[:m], want[:m])[0, 1])
    if match < 0.97 and not json.loads((pd / "sfx" / "cue_sheet.json").read_text(encoding="utf-8")).get("cues"): raise SystemExit(f"The MP4 does not contain the designed mix (match {match:.3f}).")
    print(f"Updated {mp4} (mix match {match:.4f}, {json.dumps(ff_loud(mp4))})")


if __name__ == "__main__":
    main()
