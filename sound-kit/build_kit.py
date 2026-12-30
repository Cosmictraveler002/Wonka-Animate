"""Build sound-kit/sounds + catalog.json from CC0 recordings and generated sounds.

  python sound-kit/build_kit.py --packs <folder with the unzipped CC0 packs>   (rebuild everything)
  python sound-kit/build_kit.py                                                (rebuild generated sounds only)

Every sound is levelled to the same loudness and stores `anchor`: the moment inside the file that should land on the visual.
"""
from __future__ import annotations

import argparse, json, subprocess, sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import synth  # noqa: E402

SR = 48000
KI = ("Interface Sounds by Kenney (kenney.nl)", "https://opengameart.org/content/interface-sounds")
RE = ("512 Sound Effects (8-bit style) by Juhani Junkala", "https://opengameart.org/content/512-sound-effects-8-bit-style")
R1 = ("100 CC0 SFX by rubberduck", "https://opengameart.org/content/100-cc0-sfx")
R2 = ("100 CC0 SFX #2 by rubberduck", "https://opengameart.org/content/100-cc0-sfx-2")
RP = ("RPG Audio by Kenney (kenney.nl)", "https://opengameart.org/content/50-rpg-sound-effects")

# name: (source file, pack, what it is for)
RECORDED = {
    "click_1": ("click_003", KI, "mouse click, tap"), "click_2": ("select_001", KI, "firm click, switch flip"), "click_3": ("click_001", KI, "card select"), "click_4": ("switch_004", KI, "general tap"),
    "pop_1": ("drop_002", KI, "soft card pop-in"), "pop_2": ("drop_003", KI, "soft pop-in, lower"), "pop_3": ("drop_001", KI, "small pop"),
    "tok_1": ("pluck_001", KI, "woody confirm, things snapping in place"), "ping_1": ("pluck_002", KI, "tiny glass ping, highlight"),
    "ding_1": ("glass_001", KI, "clean reveal, success"), "ding_2": ("glass_005", KI, "key stat reveal"), "ding_3": ("toggle_002", KI, "double chime, toggle on"),
    "confirm_1": ("confirmation_001", KI, "two-note confirm"), "confirm_2": ("confirmation_003", KI, "two-note badge"), "swipe_1": ("maximize_003", KI, "tight swipe"),
    "tick_3": ("glitch_001", KI, "crisp counter tick"), "tick_4": ("glitch_002", KI, "softer counter tick"), "data_1": ("scroll_002", KI, "data chatter, glitch cut"),
    "bell_1": ("bell_01", R1, "big reveal bell, use in a pause"), "thud_heavy": ("hit_03", R1, "heavy box or sign landing"), "slap_1": ("hit_01", R1, "sign slam"),
    "thud_1": ("sfx100v2_hit_01", R2, "hero landing, heavy drop"), "thud_2": ("sfx100v2_wood_hit_01", R2, "light box drop"), "thud_3": ("sfx100v2_hit_02", R2, "small drop"), "snap_2": ("sfx100v2_wood_hit_03", R2, "card snapping in"),
    "land_1": ("bookPlace1", RP, "character landing"), "land_2": ("footstep00", RP, "soft landing"), "step_1": ("footstep05", RP, "footstep"), "step_2": ("footstep03", RP, "footstep"),
    "cloth_1": ("cloth2", RP, "body movement"), "cloth_2": ("cloth4", RP, "body movement, quicker"),
    "jump_1": ("sfx_movement_jump1", RE, "pixel jump"), "jump_2": ("sfx_movement_jump9", RE, "bigger pixel jump"), "stomp_1": ("sfx_movement_jump13_landing", RE, "pixel landing"),
    "coin_1": ("sfx_coin_cluster3", RE, "payoff, unlock"), "coin_2": ("sfx_coin_double7", RE, "small ding"), "coin_3": ("sfx_coin_double1", RE, "small beep"),
    "sparkle_1": ("sfx_menu_select3", RE, "pixel reward sparkle"), "type_1": ("sfx_menu_move1", RE, "pixel letters typing"), "type_2": ("sfx_menu_move3", RE, "pixel letters typing"),
    "select_1": ("sfx_sounds_pause1_in", RE, "crisp pixel select"), "combo_1": ("sfx_movement_portal1", RE, "big pixel combo"),
}
SYNTH_USE = {"whoosh": "camera or panel movement", "riser": "build before a reveal; ends on the reveal", "swell": "soft inhale before a reveal", "sub": "weight under a big moment", "boom": "hero hit", "punch": "punch, slam",
             "snap": "plastic click", "tick": "counter tick", "key": "keyboard typing", "pixels": "pixel dissolve", "blip": "pixel blip", "spinup": "fan or machine starting", "hum": "hologram, energy", "air": "quiet room bed"}
ENDS_ON_CUT = ("riser", "swell")
PEAKS_ON_CUT = ("whoosh", "swipe", "pixels", "spinup", "hum")


def momentary(x, ms=100):
    """Loudest short window after a phone-speaker style weighting."""
    y = synth.filt(synth.filt(x, "high", 150), "low", 9000); n = int(ms / 1000 * SR); p = np.convolve((y ** 2).sum(1) / 2, np.ones(n) / n)
    return float(np.sqrt(p.max()))


def finish(name, x):
    a = np.abs(x).max(1); on = np.where(a > a.max() * 0.02)[0]; x = x[max(0, on[0] - 24): on[-1] + 480].copy() if not name.startswith("air") else x
    x *= 0.1 / momentary(x); pk = np.abs(x).max()
    if pk > 0.9: x = np.tanh(x / pk * 1.4) / np.tanh(1.4) * 0.9
    e = np.sqrt(np.convolve((x ** 2).sum(1), np.ones(480) / 480, "same"))
    if name.startswith(ENDS_ON_CUT): anchor = len(x) / SR - 0.012
    elif name.startswith(PEAKS_ON_CUT[:3]): anchor = float(np.argmax(e)) / SR
    elif name.startswith(PEAKS_ON_CUT[3:]): anchor = 0.0
    else: anchor = float(np.argmax(e > e.max() * 0.5)) / SR
    return x, round(anchor, 4)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--packs"); a = ap.parse_args(); out = ROOT / "sounds"; out.mkdir(exist_ok=True)
    cat_p = ROOT / "catalog.json"; cat = json.loads(cat_p.read_text(encoding="utf-8")) if cat_p.exists() else {}
    jobs = [(n, np.asarray(synth.st(f()), float), {"use": next(v for k, v in SYNTH_USE.items() if n.startswith(k)), "source": "generated by sound-kit/synth.py", "license": "ours"}) for n, f in synth.SYNTH.items()]
    if a.packs:
        found = {p.stem: p for p in Path(a.packs).rglob("*") if p.suffix.lower() in (".wav", ".ogg", ".flac", ".mp3")}
        for n, (src, pack, use) in RECORDED.items():
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(found[src]), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
            x = np.frombuffer(raw, np.float32).reshape(-1, 2).astype(float)
            if pack is RE: x = synth.filt(x, "low", 5200)  # tame harsh square-wave edges on phone speakers
            jobs.append((n, synth.filt(x, "high", 60), {"use": use, "source": f"{pack[0]}, file {src}", "url": pack[1], "license": "CC0 1.0"}))
    for n, x, meta in jobs:
        x, anchor = finish(n, x); sf.write(out / f"{n}.wav", x, SR, subtype="PCM_16"); cat[n] = {**meta, "seconds": round(len(x) / SR, 3), "anchor": anchor}
    cat = {k: cat[k] for k in sorted(cat) if k in synth.SYNTH or k in RECORDED}
    for p in out.glob("*.wav"):
        if p.stem not in cat: p.unlink()
    cat_p.write_text(json.dumps(cat, indent=1), encoding="utf-8"); print(len(cat), "sounds")


if __name__ == "__main__":
    main()
