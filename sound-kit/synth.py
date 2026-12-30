"""Generated sounds for the Sound Kit. Everything here is made from maths, so there are no rights to clear.

Each function returns stereo float audio at 48 kHz. Run `python sound-kit/build_kit.py` to write them to disk.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR = 48000


def rng(seed): return np.random.default_rng(seed)
def T(dur): return np.arange(int(dur * SR)) / SR
def st(x): return np.stack([x, x], 1) if x.ndim == 1 else x
def filt(x, kind, f, order=2): return sosfilt(butter(order, f, kind, fs=SR, output="sos"), x, axis=0)
def fade(x, a=0.002, b=0.02):
    x = x.copy(); i, o = max(1, int(a * SR)), max(1, int(b * SR))
    x[:i] *= np.linspace(0, 1, i)[:, None] if x.ndim == 2 else np.linspace(0, 1, i)
    x[-o:] *= np.linspace(1, 0, o)[:, None] if x.ndim == 2 else np.linspace(1, 0, o)
    return x
def norm(x): return x / (np.abs(x).max() + 1e-9)
def glide(freq): return np.sin(2 * np.pi * np.cumsum(freq) / SR)


def ir(dur=0.7, bright=7000, seed=5):
    """Smooth stereo reverb tail."""
    t = T(dur); n = rng(seed).standard_normal((len(t), 2)) * np.exp(-6.2 * t / dur)[:, None]
    n = filt(filt(n, "low", bright), "high", 250); n[: int(0.008 * SR)] *= 0.2
    return n / np.sqrt((n ** 2).sum(0)).max()


def verb(x, wet=0.3, dur=0.7, bright=7000):
    x = st(x); r = ir(dur, bright); y = np.zeros((len(x) + len(r) - 1, 2)); y[: len(x)] = x
    return y + wet * np.stack([fftconvolve(x[:, c], r[:, c]) for c in (0, 1)], 1)


def swept_noise(dur, centre, width, env, seed=1, tilt=0.0):
    """Noise through a band that moves over time (centre in Hz, width in octaves; both arrays of any length)."""
    n, hop = 2048, 256; L = int(dur * SR); r = rng(seed)
    mono = r.standard_normal(L + n * 2); out = np.zeros((L + n * 2, 2)); win = np.hanning(n); f = np.fft.rfftfreq(n, 1 / SR); f[0] = 1
    sides = [mono * 0.75 + r.standard_normal(L + n * 2) * 0.65 for _ in (0, 1)]
    for s in range(0, L + n, hop):
        p = min(1, s / L); c = np.interp(p, np.linspace(0, 1, len(centre)), centre); w = np.interp(p, np.linspace(0, 1, len(width)), width)
        g = np.exp(-0.5 * (np.log2(f / c) / w) ** 2) * (f / c) ** tilt
        for ch in (0, 1): out[s:s + n, ch] += np.fft.irfft(np.fft.rfft(sides[ch][s:s + n] * win) * g, n) * win
    out = out[n // 2:n // 2 + L]
    return out * np.interp(np.linspace(0, 1, L), np.linspace(0, 1, len(env)), env)[:, None]


def bell_env(p, a=2.2, b=2.6, n=200):
    x = np.linspace(0, 1, n); return np.where(x < p, (x / p) ** a, ((1 - x) / (1 - p)) ** b)


# ---------- movement ----------
def whoosh(dur=0.5, peak=0.45, lo=260, hi=2600, seed=1, body=0.5):
    e = bell_env(peak); x = np.linspace(0, 1, 200); c = np.where(x < peak, lo * (hi / lo) ** (x / peak), hi * (lo * 1.6 / hi) ** ((x - peak) / (1 - peak)))
    a = norm(swept_noise(dur, c, [0.75], e, seed, -0.25)); b = norm(swept_noise(dur, c * 0.28, [0.6], e, seed + 9))
    return fade(a + body * b, 0.004, 0.03)


def riser(dur=1.4, seed=3, chord=(110, 164.8, 220, 329.6)):
    """Wide air + low rumble + soft chord, all breathing in together. No whistling filter sweep."""
    x = np.linspace(0, 1, 300); t = T(dur); p = t / dur; r = rng(seed)
    air_ = norm(swept_noise(dur, 500 * (2600 / 500) ** x, [1.5], x ** 2.8, seed)); low = norm(swept_noise(dur, [90, 170], [0.7], x ** 1.8, seed + 5))
    y = np.zeros((len(t), 2))
    for i, f in enumerate(chord):
        for ch in (0, 1):
            for h in (1, 2, 3): y[:, ch] += np.sin(2 * np.pi * f * h * (1 + r.uniform(-0.003, 0.003)) * t + r.uniform(0, 6)) / (h ** 1.6 * (1 + i * 0.3)) * p ** (1.6 + 0.8 * h)
    trem = 0.75 + 0.25 * np.sin(2 * np.pi * np.cumsum(4 + 8 * p) / SR)
    return fade(0.55 * air_ + 0.6 * low + 0.7 * norm(y) * trem[:, None], 0.02, 0.012)


def swell(dur=1.0, seed=4):
    """Reversed airy chord: breathes in, stops on the cut."""
    t = T(dur); y = np.zeros((len(t), 2)); r = rng(seed)
    for f in (440, 659.3, 880, 1318.5, 1760):
        for ch in (0, 1): y[:, ch] += np.sin(2 * np.pi * f * (1 + r.uniform(-0.002, 0.002)) * t + r.uniform(0, 6)) / (f / 440) ** 0.7
    air = norm(swept_noise(dur, [2500, 6000], [0.8], [0.2, 1], seed))
    return fade((norm(y) + 0.5 * air) * (t / dur)[:, None] ** 2.6, 0.02, 0.02)


# ---------- weight ----------
def sub_drop(dur=0.85):
    t = T(dur); s = glide(40 + 95 * np.exp(-7 * t)) * np.exp(-3.6 * t); s = np.tanh(4.5 * s) + 0.35 * glide(80 + 190 * np.exp(-7 * t)) * np.exp(-6 * t)
    return fade(st(filt(s, "low", 1500)), 0.003, 0.08)


def boom(seed=7, dur=1.0):
    t = T(dur); s = np.tanh(2.6 * glide(46 + 110 * np.exp(-16 * t)) * np.exp(-5 * t))
    n = filt(rng(seed).standard_normal(len(t)), "low", 1800) * np.exp(-22 * t); c = filt(rng(seed + 1).standard_normal(len(t)), "high", 2500) * np.exp(-160 * t)
    return fade(verb(s + 0.5 * norm(n) + 0.25 * norm(c), 0.35, 0.8, 3500), 0.001, 0.1)


def punch(seed=8):
    t = T(0.32); s = np.tanh(3 * glide(70 + 190 * np.exp(-38 * t)) * np.exp(-15 * t)); n = filt(rng(seed).standard_normal(len(t)), "band", [500, 3200]) * np.exp(-45 * t)
    return fade(st(s + 0.8 * norm(n)), 0.0008, 0.03)


# ---------- objects ----------
def modal(freqs, decays, amps, dur, click=0.4, seed=10):
    t = T(dur); y = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-d * t) for f, d, a in zip(freqs, decays, amps))
    return y + click * norm(filt(rng(seed).standard_normal(len(t)), "high", 1800)) * np.exp(-330 * t)


def brick(step=0, seed=11):
    """Plastic brick snapping on. step raises the pitch (pentatonic), for stacks."""
    k = 2 ** ([0, 2, 4, 7, 9, 12][step % 6] / 12)
    a = modal([330 * k, 880 * k, 1510 * k, 2470 * k], [38, 52, 70, 95], [1, 0.75, 0.5, 0.3], 0.22, 0.6, seed); b = np.zeros(int(0.26 * SR)); b[: len(a)] += a
    pre = modal([1900 * k, 3100 * k], [150, 180], [0.4, 0.3], 0.05, 0.5, seed + 1); b = np.concatenate([np.zeros(int(0.026 * SR)), b]); b[: len(pre)] += 0.55 * pre
    return fade(verb(b, 0.12, 0.25, 6000), 0.0005, 0.03)


def tick(seed=12): return fade(st(modal([2100, 3400], [240, 300], [1, 0.6], 0.04, 0.5, seed)), 0.0004, 0.008)


def key(seed=13):
    r = rng(seed); a = modal([310 * r.uniform(0.9, 1.1), 1250 * r.uniform(0.9, 1.1), 2900], [95, 130, 210], [0.7, 0.5, 0.25], 0.09, 0.8, seed)
    return fade(st(a), 0.0005, 0.02)


# ---------- arcade ----------
def sq(f, duty=0.5): p = np.cumsum(f) / SR % 1; return np.where(p < duty, 1.0, -1.0)


def pixels(dur=0.42, up=True, seed=15):
    """Screen dissolving into pixels: soft air with a quiet scatter of rounded blips."""
    r = rng(seed); y = np.zeros((int((dur + 0.05) * SR), 2)); n = 15; scale = [0, 3, 5, 7, 10]
    for i in range(n):
        p = i / n; at = int((p + r.uniform(-0.01, 0.01)) * dur * SR) if i else 0; f = 220 * 2 ** ((scale[r.integers(5)] + 12 * r.integers(0, 2)) / 12); t = T(0.03); s = filt(sq(np.full(len(t), f), 0.5), "low", 1800) * np.exp(-90 * t); q = r.uniform(0.15, 0.85); y[at:at + len(t), 0] += s * (1 - q); y[at:at + len(t), 1] += s * q
    w = whoosh(dur + 0.05, 0.4, 260, 1900, seed, 0.6); m = min(len(w), len(y)); return fade(0.55 * norm(y)[:m] * (0.5 + 0.5 * np.sin(np.pi * np.linspace(0, 1, m)))[:, None] + 0.9 * w[:m], 0.002, 0.04)


def blip(step=0):
    k = 2 ** ([0, 3, 5, 7, 10, 12][step % 6] / 12); t = T(0.055); return fade(st(filt(sq(np.full(len(t), 520 * k), 0.25) * np.exp(-38 * t), "low", 4500)), 0.001, 0.01)


# ---------- machines and air ----------
def spinup(dur=2.6, seed=17):
    """Fan coming up to speed: soft air with a low blade flutter."""
    x = np.linspace(0, 1, 200); r = np.clip(x * 2, 0, 1); e = np.clip(x * 4, 0, 1) * np.clip((1 - x) * 2.5, 0, 1); t = T(dur); y = norm(swept_noise(dur, 260 + 500 * r, [1.2], e, seed)); f = np.interp(t / dur, x, 7 + 26 * r)
    return fade(y * (0.95 + 0.05 * glide(f))[:, None], 0.02, 0.2)


def hum(dur=2.2, seed=18):
    t = T(dur); y = np.stack([sum(np.sin(2 * np.pi * f * d * t) / (i + 1) for i, f in enumerate((110, 220, 330.6, 660))) for d in (0.998, 1.002)], 1); air = norm(swept_noise(dur, [3000, 4500, 3000], [0.5], [1], seed))
    e = np.clip(t / 0.25, 0, 1) * np.clip((dur - t) / 0.5, 0, 1) * (0.8 + 0.2 * np.sin(2 * np.pi * 6 * t)); return (norm(y) + 0.35 * air) * e[:, None]


def air(kind="clean", dur=8.0, seed=19):
    """Quiet room bed so gaps between speakers are never digital silence. Loops cleanly."""
    L = int(dur * SR); X = int(1.0 * SR); r = rng(seed); f = np.fft.rfftfreq(L + X, 1 / SR); f[0] = 1; out = []
    for ch in (0, 1):
        s = np.fft.rfft(r.standard_normal(L + X)) / f ** 0.6; s *= 1 / (1 + (f / (1400 if kind == "clean" else 700)) ** 2) * (f > 60)
        for c in ((220, 329.6, 440, 659.3) if kind == "clean" else (110, 164.8, 220)): s *= 1 + 7 * np.exp(-0.5 * ((f - c) / 3.5) ** 2)
        out.append(np.fft.irfft(s, L + X))
    y = norm(np.stack(out, 1)); w = np.sqrt(np.linspace(0, 1, X))[:, None]; y[:X] = y[:X] * w + y[L:] * w[::-1]; return norm(y[:L])


SYNTH = {
    "whoosh_soft_1": lambda: whoosh(0.55, 0.45, 220, 1700, 1), "whoosh_soft_2": lambda: whoosh(0.6, 0.42, 200, 1500, 21), "whoosh_soft_3": lambda: whoosh(0.5, 0.48, 240, 1900, 41),
    "whoosh_fast_1": lambda: whoosh(0.34, 0.5, 400, 3000, 2, 0.45), "whoosh_fast_2": lambda: whoosh(0.3, 0.5, 450, 3300, 22, 0.45),
    "whoosh_big_1": lambda: whoosh(0.95, 0.62, 140, 2800, 3, 0.9), "whoosh_big_2": lambda: whoosh(0.85, 0.6, 150, 2400, 23, 0.9),
    "riser_short": lambda: riser(0.7, 3), "riser_mid": lambda: riser(1.2, 4), "riser_long": lambda: riser(2.0, 5, (98, 146.8, 220, 293.7)), "swell_1": lambda: swell(0.9), "swell_2": lambda: swell(1.3, 24),
    "sub_drop_1": sub_drop, "boom_1": boom, "boom_2": lambda: boom(27, 0.8), "punch_1": punch, "punch_2": lambda: punch(28),
    "snap_1": lambda: brick(0), "tick_1": tick, "tick_2": lambda: tick(32), **{f"key_{i + 1}": (lambda i=i: key(13 + i)) for i in range(5)},
    "pixels_1": pixels, "pixels_2": lambda: pixels(0.42, False, 35), "blip_1": lambda: blip(0),
    "spinup_1": spinup, "hum_1": hum, "air_clean": lambda: air("clean"), "air_arcade": lambda: air("arcade", 8.0, 39),
}
