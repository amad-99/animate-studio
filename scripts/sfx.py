"""Procedural sound-effects engine: every sound is synthesized offline with NumPy (no samples,
no speech, no music).

* One-shots (``SOUNDS``): impacts, slashes, sword clangs, explosions, whooshes, thunder,
  electricity, power-up charges, heartbeats, footsteps, paper flips, glass, splashes ...
* Ambience beds (``BEDS``): wind, rain, fire, night crickets, day birds, city hum, rumble,
  dark drone. Beds are built from 8 s segments chained with crossfades, so any length works.
* ``render_track`` places cues on a timeline, adds beds, then masters the bus (high-pass,
  RMS compressor, soft limiter, -1 dBFS peak) and ``write_wav`` saves 48 kHz 16-bit stereo.

Filters are zero-phase FFT masks; time-varying filters (sweeps) run on a short-time Fourier
transform, which keeps everything vectorized and fast without SciPy.
"""
from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SR = 48000
_EPS = 1e-9


# ----------------------------------------------------------------------------- primitives
def _n(d: float) -> int:
    return max(1, int(round(d * SR)))


def _t(d: float) -> np.ndarray:
    return np.arange(_n(d)) / SR


def _white(n: int, rng) -> np.ndarray:
    return rng.standard_normal(n)


def _colored(n: int, rng, slope: float) -> np.ndarray:
    """Noise with power ~ 1/f**slope (0 white, 1 pink, 2 brown)."""
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = f[1] if n > 1 else 1.0
    spec *= f ** (-slope / 2)
    x = np.fft.irfft(spec, n)
    return x / (np.abs(x).max() + _EPS)


def _pink(n, rng):
    return _colored(n, rng, 1.0)


def _brown(n, rng):
    return _colored(n, rng, 2.0)


def _lp_mag(f, fc, order=2):
    return 1.0 / np.sqrt(1.0 + (f / max(fc, 1.0)) ** (2 * order))


def _hp_mag(f, fc, order=2):
    return 1.0 / np.sqrt(1.0 + (max(fc, 1.0) / np.maximum(f, 1.0)) ** (2 * order))


def _filt(x: np.ndarray, lo: float | None = None, hi: float | None = None, order: int = 2) -> np.ndarray:
    """Static zero-phase filter: ``lo`` = high-pass corner, ``hi`` = low-pass corner (Hz)."""
    n = len(x)
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    m = np.ones_like(f)
    if lo:
        m *= _hp_mag(f, lo, order)
    if hi:
        m *= _lp_mag(f, hi, order)
    return np.fft.irfft(spec * m, n)


def _stft_filter(x: np.ndarray, mask_fn, n_fft: int = 1024, hop: int = 256) -> np.ndarray:
    """Time-varying filter. ``mask_fn(times (F,1), freqs (1,B)) -> gains (F,B)``."""
    n = len(x)
    pad = n_fft
    xp = np.pad(x, (pad, pad + n_fft))
    win = np.hanning(n_fft + 1)[:-1]
    nfr = 1 + (len(xp) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(nfr)[:, None]
    spec = np.fft.rfft(xp[idx] * win, axis=1)
    freqs = np.fft.rfftfreq(n_fft, 1 / SR)[None, :]
    times = ((np.arange(nfr) * hop + n_fft / 2 - pad) / SR)[:, None]
    spec *= mask_fn(times, freqs)
    fr = np.fft.irfft(spec, n=n_fft, axis=1) * win
    r = n_fft // hop
    blocks = fr.reshape(nfr, r, hop)
    y = np.zeros((nfr + r - 1, hop))
    for j in range(r):
        y[j:j + nfr] += blocks[:, j]
    y = y.ravel() / (np.sum(win ** 2) / hop)
    return y[pad:pad + n]


def _sweep_bp(x: np.ndarray, fc_of_t, width: float = 1.5, order: int = 2) -> np.ndarray:
    """Band-pass whose centre follows ``fc_of_t(t)``; ``width`` is the half-band factor."""
    def mask(t, f):
        fc = np.maximum(fc_of_t(np.clip(t, 0, None)), 20.0)
        return (1.0 / np.sqrt(1.0 + (f / (fc * width)) ** (2 * order))) * \
               (1.0 / np.sqrt(1.0 + ((fc / width) / np.maximum(f, 1.0)) ** (2 * order)))
    return _stft_filter(x, mask)


def _sweep_lp(x: np.ndarray, fc_of_t, order: int = 2) -> np.ndarray:
    def mask(t, f):
        fc = np.maximum(fc_of_t(np.clip(t, 0, None)), 20.0)
        return 1.0 / np.sqrt(1.0 + (f / fc) ** (2 * order))
    return _stft_filter(x, mask)


def _conv(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    n = len(x) + len(h) - 1
    N = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, N) * np.fft.rfft(h, N), N)[:n]


def _sine_sweep(f0: float, f1: float, d: float, glide: float | None = None) -> np.ndarray:
    """Sine gliding exponentially from f0 to f1 over ``glide`` seconds (default: whole sound)."""
    t = _t(d)
    g = glide or d
    f = np.where(t < g, f0 * (f1 / f0) ** (np.clip(t / g, 0, 1)), f1)
    return np.sin(2 * np.pi * np.cumsum(f) / SR)


def _exp(t, tau):
    return np.exp(-t / max(tau, 1e-4))


def _attack(t, a):
    return np.clip(t / max(a, 1e-4), 0, 1)


def _smooth_random(n: int, rng, rate_hz: float, lo=0.0, hi=1.0) -> np.ndarray:
    """Slowly varying random curve in [lo, hi] (cosine-interpolated control points)."""
    k = max(2, int(n / SR * rate_hz) + 2)
    pts = rng.uniform(lo, hi, k)
    x = np.linspace(0, k - 1, n)
    i = np.floor(x).astype(int).clip(0, k - 2)
    u = x - i
    u = (1 - np.cos(np.pi * u)) / 2
    return pts[i] * (1 - u) + pts[i + 1] * u


def _impulses(n: int, rng, rate: float, env=None, power: float = 3.0) -> np.ndarray:
    """Sparse random clicks (Poisson, ``rate`` per second), amplitudes skewed toward quiet."""
    x = np.zeros(n)
    count = rng.poisson(rate * n / SR)
    if count:
        pos = rng.integers(0, n, count)
        amp = rng.uniform(0, 1, count) ** power * rng.choice([-1, 1], count)
        if env is not None:
            amp *= env[pos]
        np.add.at(x, pos, amp)
    return x


def _decay_kernel(tau: float, length: float | None = None) -> np.ndarray:
    t = _t(length or tau * 6)
    return np.exp(-t / tau)


def _norm(x: np.ndarray, peak: float = 1.0) -> np.ndarray:
    m = np.abs(x).max()
    return x * (peak / m) if m > _EPS else x


def _sat(x: np.ndarray, drive: float = 1.5) -> np.ndarray:
    return np.tanh(x * drive) / math.tanh(drive)


def _stereo(mono: np.ndarray, pan: float = 0.0) -> np.ndarray:
    a = (np.clip(pan, -1, 1) + 1) * np.pi / 4
    return np.stack([mono * np.cos(a), mono * np.sin(a)], axis=1) * math.sqrt(2)


def _stereo_sweep(mono: np.ndarray, p0: float, p1: float) -> np.ndarray:
    p = np.linspace(p0, p1, len(mono))
    a = (np.clip(p, -1, 1) + 1) * np.pi / 4
    return np.stack([mono * np.cos(a), mono * np.sin(a)], axis=1) * math.sqrt(2)


def _wide(mono_l: np.ndarray, mono_r: np.ndarray) -> np.ndarray:
    return np.stack([mono_l, mono_r], axis=1)


def _pad_to(x: np.ndarray, n: int) -> np.ndarray:
    if len(x) >= n:
        return x[:n]
    shape = (n - len(x),) + x.shape[1:]
    return np.concatenate([x, np.zeros(shape)])


def _place(dst: np.ndarray, src: np.ndarray, at: float, gain: float = 1.0):
    i = int(round(at * SR))
    if src.ndim == 1:
        src = _stereo(src)
    s0 = max(0, -i)
    i = max(0, i)
    m = min(len(dst) - i, len(src) - s0)
    if m > 0:
        dst[i:i + m] += src[s0:s0 + m] * gain


def reverb(x: np.ndarray, rt60: float, mix: float, rng, tone: float = 6000.0, predelay: float = 0.012) -> np.ndarray:
    """Synthetic stereo hall: decorrelated exponentially decaying noise IRs, darker as they decay."""
    if x.ndim == 1:
        x = _stereo(x)
    L = _n(rt60 * 1.15)
    t = np.arange(L) / SR
    env = np.exp(-6.91 * t / rt60)
    out = np.zeros((len(x) + L + _n(predelay), 2))
    pd = _n(predelay)
    for c in range(2):
        nz = rng.standard_normal(L)
        bright = _filt(nz, hi=tone)
        dark = _filt(nz, hi=tone * 0.25)
        k = np.clip(t / max(rt60 * 0.6, 1e-3), 0, 1)
        ir = (bright * (1 - k) + dark * k) * env
        ir /= np.sqrt(np.sum(ir ** 2)) + _EPS
        wet = _conv(x[:, c], ir)
        out[pd:pd + len(wet), c] += wet * mix
        out[:len(x), c] += x[:, c]
    return out


# ----------------------------------------------------------------------------- one-shot sounds
def whoosh(rng, d: float = 0.75, lo: float = 260, hi: float = 3200, p0: float = -0.7, p1: float = 0.7,
           peak: float = 0.58):
    t = _t(d)
    u = t / d
    env = np.where(u < peak, (u / peak) ** 2.2, np.exp(-(u - peak) / max((1 - peak) * 0.35, 1e-3)))
    env = env * _attack(d - t, 0.02)
    x = _pink(len(t), rng)
    y = _sweep_bp(x, lambda tt: lo * (hi / lo) ** np.interp(tt, t, env), width=1.6)
    y = _norm(y * env)
    return _stereo_sweep(y, p0, p1)


def swish(rng, d: float = 0.3):
    side = rng.choice([-1, 1])
    return whoosh(rng, d, 700, 5200, -0.5 * side, 0.6 * side, 0.55)


def impact(rng, weight: float = 1.0):
    d = 0.7
    t = _t(d)
    n = len(t)
    sub = _sine_sweep(150 * (1.1 - 0.2 * weight), 48, d, 0.12) * _exp(t, 0.12 + 0.08 * weight)
    body = _filt(_white(n, rng), hi=900) * _exp(t, 0.045)
    snap = _filt(_white(n, rng), lo=900, hi=2600) * _exp(t, 0.018)
    click = _filt(_white(n, rng), lo=3500) * _exp(t, 0.004)
    x = 1.0 * _norm(sub) + 0.7 * _norm(body) + 0.45 * _norm(snap) + 0.35 * _norm(click)
    x = _sat(_norm(x), 1.8)
    return _norm(reverb(_stereo(x, rng.uniform(-0.15, 0.15)), 0.5, 0.12, rng))


def heavy_impact(rng):
    d = 2.4
    t = _t(d)
    n = len(t)
    sub = _sine_sweep(95, 27, d, 0.45) * _exp(t, 0.65)
    crack = _filt(_white(n, rng), lo=1800) * _exp(t, 0.012)
    debris = _filt(_white(n, rng), lo=200, hi=2600) * _exp(t, 0.28) * _smooth_random(n, rng, 40, 0.3, 1.0)
    thump = _filt(_white(n, rng), hi=300) * _exp(t, 0.18)
    x = 1.0 * _norm(sub) + 0.6 * _norm(crack) + 0.45 * _norm(debris) + 0.8 * _norm(thump)
    x = _sat(_norm(x), 2.4)
    return _norm(reverb(_stereo(x), 1.9, 0.28, rng, tone=3500))


def hit_sting(rng):
    """The anime 'DON!': taiko-like low drum with a huge tail."""
    d = 3.0
    t = _t(d)
    n = len(t)
    drum = _sine_sweep(118, 60, d, 0.09) * _exp(t, 0.38)
    skin = _filt(_white(n, rng), lo=120, hi=600) * _exp(t, 0.06)
    sub = np.sin(2 * np.pi * 44 * t) * _exp(t, 0.9) * _attack(t, 0.01)
    rim = _filt(_white(n, rng), lo=2500) * _exp(t, 0.006)
    x = 1.0 * _norm(drum) + 0.5 * _norm(skin) + 0.7 * _norm(sub) + 0.25 * _norm(rim)
    x = _sat(_norm(x), 1.6)
    return _norm(reverb(_stereo(x), 2.6, 0.38, rng, tone=3000, predelay=0.02))


def punch_flurry(rng, hits: int = 7, gap: float = 0.085):
    out = np.zeros((_n(hits * gap + 1.0), 2))
    for i in range(hits):
        _place(out, swish(rng, 0.14), i * gap, 0.35)
        _place(out, impact(rng, 0.55), i * gap + 0.05, rng.uniform(0.55, 0.9))
    return _norm(out)


def _ring(t, freqs, amps, decays, rng, detune: float = 0.002):
    y = np.zeros_like(t)
    for f, a, dc in zip(freqs, amps, decays):
        f *= 1 + rng.uniform(-0.03, 0.03)
        y += a * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) * _exp(t, dc)
        y += a * 0.6 * np.sin(2 * np.pi * f * (1 + detune) * t) * _exp(t, dc * 0.8)
    return y


def slash(rng):
    d = 1.4
    t = _t(d)
    n = len(t)
    out = np.zeros((n, 2))
    _place(out, swish(rng, 0.32), 0.0, 0.8)
    tr = t[: n - _n(0.12)]
    ring = _ring(tr, [2750, 3920, 5450, 7150], [1, 0.7, 0.5, 0.35], [0.38, 0.27, 0.2, 0.14], rng, 0.004)
    scrape = _filt(_white(len(tr), rng), lo=3800) * _exp(tr, 0.09)
    x = _norm(0.7 * _norm(ring) + 0.6 * _norm(scrape))
    _place(out, _stereo(x, rng.uniform(-0.3, 0.3)), 0.12, 0.85)
    return _norm(reverb(out, 0.9, 0.2, rng))


def clang(rng):
    d = 2.2
    t = _t(d)
    n = len(t)
    ring = _ring(t, [620, 1185, 1960, 2870, 3840, 5230], [1, 0.8, 0.65, 0.5, 0.35, 0.25],
                 [1.4, 1.0, 0.7, 0.5, 0.35, 0.25], rng, 0.003)
    hit = _filt(_white(n, rng), lo=1500) * _exp(t, 0.006)
    x = _norm(0.8 * _norm(ring) + 0.7 * _norm(hit))
    return _norm(reverb(_stereo(x, rng.uniform(-0.2, 0.2)), 1.7, 0.3, rng))


def explosion(rng):
    d = 3.4
    t = _t(d)
    n = len(t)
    body = 0.6 * _brown(n, rng) + 0.5 * _pink(n, rng)
    body = _sweep_lp(body, lambda tt: 250 + 7000 * np.exp(-tt / 0.45), order=2)
    body = _norm(body) * _attack(t, 0.006) * _exp(t, 0.75)
    sub = _sine_sweep(55, 28, d, 0.6) * _exp(t, 1.0) * _attack(t, 0.01)
    crackle = _conv(_filt(_impulses(n, rng, 90, _exp(t, 0.7)), lo=900, hi=6000), _decay_kernel(0.002))[:n]
    x = 1.0 * _norm(body) + 0.9 * _norm(sub) + 0.35 * _norm(crackle)
    x = _sat(_norm(x), 2.0)
    l = _wide(x, np.roll(x, 37))
    return _norm(reverb(l, 2.6, 0.3, rng, tone=3000))


def rumble(rng, d: float = 4.0):
    """'Gogogo' menace: sub-bass growl with a slow, uneven tremolo."""
    t = _t(d)
    n = len(t)
    low = _filt(_brown(n, rng), hi=140, order=4)
    trem = 0.55 + 0.45 * np.sin(2 * np.pi * rng.uniform(4, 7) * t + 3 * _smooth_random(n, rng, 2))
    sub = (np.sin(2 * np.pi * 38 * t) + 0.4 * np.sin(2 * np.pi * 57 * t)) * _smooth_random(n, rng, 1.5, 0.5, 1)
    growl = _filt(_white(n, rng), lo=120, hi=320) * _smooth_random(n, rng, 6, 0.1, 1)
    x = _norm(low) * trem + 0.6 * _norm(sub) + 0.25 * _norm(growl)
    fade = np.minimum(_attack(t, min(1.0, d / 3)), _attack(d - t, min(1.0, d / 3)))
    x = _sat(_norm(x) * fade, 1.4)
    return _wide(x, np.roll(x, 53))


def thunder(rng, d: float = 5.0):
    t = _t(d)
    n = len(t)
    crack = _filt(_white(n, rng), lo=2000) * _exp(t, 0.03)
    mid = np.roll(_filt(_white(n, rng), lo=300, hi=1600) * _exp(t, 0.15), _n(0.04))
    roll = _filt(_brown(n, rng), hi=220) * _smooth_random(n, rng, 5, 0.0, 1.0) ** 2 * _exp(t, 1.7)
    x = 0.8 * _norm(crack) + 0.6 * _norm(mid) + 1.0 * _norm(roll)
    x = _sat(_norm(x), 1.6)
    return _norm(reverb(_wide(x, np.roll(x, 91)), 3.0, 0.35, rng, tone=2500))


def electric(rng, d: float = 1.3):
    t = _t(d)
    n = len(t)
    f = 95 * (1 + 0.25 * (_smooth_random(n, rng, 30) - 0.5))
    ph = np.cumsum(f) / SR
    saw = 2 * (ph % 1) - 1
    buzz = _filt(saw, lo=180, hi=7000)
    crack = _conv(_filt(_impulses(n, rng, 70), lo=3000), _decay_kernel(0.0015))[:n]
    gate = (_smooth_random(n, rng, 35) > 0.35).astype(float)
    gate = _conv(gate, np.ones(_n(0.004)) / _n(0.004))[:n]
    env = _attack(t, 0.01) * _attack(d - t, 0.08)
    x = (_norm(buzz) * 0.8 * gate + 0.6 * _norm(crack)) * env
    x = _sat(_norm(x), 2.0)
    return _wide(x, np.roll(x, 29))


def charge(rng, d: float = 2.6):
    """Power-up: rising tones, accelerating tremolo and a noise riser."""
    t = _t(d)
    n = len(t)
    u = t / d
    f = 120 * (8 ** u)
    ph = np.cumsum(f) / SR
    tone = np.sin(2 * np.pi * ph) + 0.5 * np.sin(2 * np.pi * ph * 1.5) + 0.3 * (2 * (ph * 2 % 1) - 1)
    trem = 0.6 + 0.4 * np.sin(2 * np.pi * np.cumsum(4 + 22 * u ** 2) / SR)
    riser = _sweep_bp(_pink(n, rng), lambda tt: 300 * (20 ** np.clip(tt / d, 0, 1)), width=1.8)
    env = u ** 1.8 * _attack(d - t, 0.03)
    x = (0.6 * _norm(_filt(tone, hi=5000)) * trem + 0.7 * _norm(riser)) * env
    return _norm(reverb(_wide(x, np.roll(x, 41)), 1.4, 0.3, rng))


def riser(rng, d: float = 2.0):
    t = _t(d)
    n = len(t)
    u = t / d
    noise = _sweep_bp(_pink(n, rng), lambda tt: 200 * (40 ** np.clip(tt / d, 0, 1)), width=2.0)
    tones = sum(np.sin(2 * np.pi * np.cumsum(f0 * (2 ** (u * 1.5))) / SR) for f0 in (220, 277, 330))
    x = (0.8 * _norm(noise) + 0.25 * _norm(tones)) * u ** 3 * _attack(d - t, 0.01)
    return _norm(reverb(_wide(x, np.roll(x, 61)), 1.2, 0.25, rng))


def heartbeat(rng, beats: int = 4, bpm: float = 72):
    gap = 60 / bpm
    out = np.zeros((_n(beats * gap + 0.6), 2))
    for i in range(beats):
        for off, f, g in ((0.0, 55, 1.0), (0.27, 64, 0.7)):
            t = _t(0.35)
            x = np.sin(2 * np.pi * f * t) * _attack(t, 0.008) * _exp(t, 0.07)
            x += 0.3 * _filt(_white(len(t), rng), hi=200) * _exp(t, 0.04)
            _place(out, _stereo(_norm(x)), i * gap + off, g)
    return _norm(out)


def footsteps(rng, steps: int = 4, gap: float = 0.42):
    out = np.zeros((_n(steps * gap + 0.4), 2))
    for i in range(steps):
        t = _t(0.25)
        n = len(t)
        heel = _filt(_white(n, rng), hi=1300) * _exp(t, 0.025) + 0.6 * np.sin(2 * np.pi * 85 * t) * _exp(t, 0.035)
        grit = np.roll(_filt(_white(n, rng), lo=2200) * _exp(t, 0.02), _n(0.03)) * 0.4
        _place(out, _stereo(_norm(heel + grit), 0.15 * (-1) ** i), i * gap + rng.uniform(-0.02, 0.02),
               rng.uniform(0.75, 1.0))
    return _norm(reverb(out, 0.6, 0.12, rng))


def dash(rng):
    out = np.zeros((_n(1.0), 2))
    _place(out, footsteps(rng, 3, 0.11), 0.0, 0.6)
    _place(out, whoosh(rng, 0.5, 500, 4500, -0.8, 0.8, 0.45), 0.15, 1.0)
    return _norm(out)


def paper(rng, d: float = 0.55):
    t = _t(d)
    n = len(t)
    crinkle = _smooth_random(n, rng, 160) ** 3
    x = _filt(_white(n, rng), lo=1800, hi=9500) * crinkle
    bell = np.sin(np.pi * np.clip(t / d, 0, 1)) ** 1.5
    air = _filt(_pink(n, rng), lo=150, hi=1400) * bell
    y = (0.8 * _norm(x) + 0.5 * _norm(air)) * bell
    return _stereo_sweep(_norm(y), 0.4, -0.4)


def sparkle(rng, d: float = 1.8):
    t = _t(d)
    out = np.zeros((len(t), 2))
    for _ in range(14):
        at = rng.uniform(0, 0.8)
        tt = _t(0.6)
        f = rng.uniform(2400, 7200)
        ping = np.sin(2 * np.pi * f * tt) * _exp(tt, rng.uniform(0.15, 0.45)) * _attack(tt, 0.002)
        _place(out, _stereo(ping, rng.uniform(-0.8, 0.8)), at, rng.uniform(0.3, 0.8))
    return _norm(reverb(out, 2.0, 0.5, rng, tone=9000))


def glass(rng, d: float = 1.6):
    t = _t(d)
    n = len(t)
    out = np.zeros((n, 2))
    burst = _filt(_white(n, rng), lo=2500) * _exp(t, 0.05)
    _place(out, _stereo(_norm(burst)), 0.0, 0.7)
    for _ in range(34):
        tt = _t(0.4)
        f = rng.uniform(2800, 9500)
        ping = (np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 2.76 * tt)) * _exp(tt, rng.uniform(0.04, 0.25))
        _place(out, _stereo(ping, rng.uniform(-0.9, 0.9)), rng.exponential(0.12), rng.uniform(0.15, 0.6))
    return _norm(reverb(out, 1.1, 0.25, rng, tone=9000))


def splash(rng, d: float = 1.4):
    t = _t(d)
    n = len(t)
    body = _filt(_white(n, rng), lo=400, hi=3500) * _attack(t, 0.01) * _exp(t, 0.22)
    out = np.zeros((n, 2))
    _place(out, _wide(body, np.roll(body, 23)), 0.0, 0.9)
    for _ in range(16):
        tt = _t(0.06)
        f0 = rng.uniform(380, 950)
        bub = np.sin(2 * np.pi * np.cumsum(f0 * (1 + 1.4 * tt / 0.06)) / SR) * _exp(tt, 0.02)
        _place(out, _stereo(bub, rng.uniform(-0.6, 0.6)), rng.uniform(0.05, 0.9), rng.uniform(0.15, 0.45))
    return _norm(reverb(out, 0.7, 0.15, rng))


def gunshot(rng):
    d = 1.6
    t = _t(d)
    n = len(t)
    crack = _filt(_white(n, rng), lo=1500) * _exp(t, 0.005)
    boom = _sine_sweep(160, 55, d, 0.08) * _exp(t, 0.09)
    body = _filt(_white(n, rng), hi=1600) * _exp(t, 0.08)
    x = _sat(_norm(1.0 * _norm(crack) + 0.8 * _norm(boom) + 0.6 * _norm(body)), 3.0)
    return _norm(reverb(_stereo(x), 1.6, 0.35, rng, tone=4000))


def magic(rng, d: float = 2.2):
    """Shimmering spell / aura burst: sparkles over a soft rising pad."""
    t = _t(d)
    n = len(t)
    pad = sum(np.sin(2 * np.pi * f * t * (1 + 0.15 * t / d)) for f in (523, 659, 784, 1047))
    pad = _norm(pad) * np.sin(np.pi * np.clip(t / d, 0, 1)) ** 2 * 0.4
    out = _stereo(pad)
    sp = sparkle(rng, d)
    out[: len(sp)] += sp[: n] * 0.8
    return _norm(out)


def body_fall(rng):
    d = 1.0
    t = _t(d)
    n = len(t)
    thud = _filt(_white(n, rng), hi=500) * _exp(t, 0.09) + 0.8 * np.sin(2 * np.pi * 62 * t) * _exp(t, 0.12)
    cloth = _filt(_white(n, rng), lo=900, hi=5000) * _exp(t, 0.06) * 0.3
    return _norm(reverb(_stereo(_norm(thud + cloth)), 0.6, 0.12, rng))


def stomp(rng):
    out = impact(rng, 1.0)
    return _norm(out + _pad_to(rumble(rng, 0.8) * 0.4, len(out)))


SOUNDS = {
    "whoosh": whoosh, "swish": swish, "impact": impact, "punch": impact, "heavy_impact": heavy_impact,
    "hit_sting": hit_sting, "don": hit_sting, "punch_flurry": punch_flurry, "slash": slash,
    "clang": clang, "explosion": explosion, "rumble": rumble, "thunder": thunder, "electric": electric,
    "charge": charge, "riser": riser, "heartbeat": heartbeat, "footsteps": footsteps, "dash": dash,
    "paper": paper, "sparkle": sparkle, "glass": glass, "splash": splash, "gunshot": gunshot,
    "magic": magic, "body_fall": body_fall, "stomp": stomp,
}

# sounds that should trigger a visual impact frame (flash / invert / camera punch)
IMPACT_KINDS = {"impact", "punch", "heavy_impact", "hit_sting", "don", "punch_flurry", "clang",
                "explosion", "thunder", "gunshot", "stomp", "body_fall", "slash"}
SHAKE_KINDS = {"rumble", "explosion", "heavy_impact", "thunder", "stomp"}

DEFAULT_GAIN = {"rumble": 0.7, "heartbeat": 0.8, "footsteps": 0.6, "paper": 0.5, "sparkle": 0.55,
                "whoosh": 0.6, "swish": 0.6, "riser": 0.6, "charge": 0.75, "magic": 0.6}


# ----------------------------------------------------------------------------- ambience beds
def _bed_segment(kind: str, d: float, rng) -> np.ndarray:
    t = _t(d)
    n = len(t)
    if kind == "wind":
        chans = []
        lfo = _smooth_random(n, rng, 0.35)
        gust = 0.35 + 0.65 * _smooth_random(n, rng, 0.25) ** 1.5
        for _ in range(2):
            y = _sweep_bp(_pink(n, rng), lambda tt: 320 * 2 ** (1.6 * np.interp(tt, t, lfo)), width=1.7)
            chans.append(_norm(y) * gust)
        return _wide(*chans)
    if kind == "rain":
        chans = []
        for _ in range(2):
            hiss = _filt(_pink(n, rng), lo=1200, hi=9000)
            drops = _conv(_filt(_impulses(n, rng, 260), lo=2000, hi=7500), _decay_kernel(0.0012))[:n]
            patter = _filt(_white(n, rng), hi=600)
            chans.append(0.55 * _norm(hiss) + 0.5 * _norm(drops) + 0.18 * _norm(patter))
        return _wide(*chans)
    if kind == "fire":
        chans = []
        for _ in range(2):
            roar = _filt(_brown(n, rng), hi=420) * (0.6 + 0.4 * _smooth_random(n, rng, 3))
            crk = _conv(_filt(_impulses(n, rng, 16), lo=1400), _decay_kernel(0.002))[:n]
            pops = _conv(_filt(_impulses(n, rng, 2.5, power=1), lo=300, hi=2000), _decay_kernel(0.006))[:n]
            chans.append(0.7 * _norm(roar) + 0.5 * _norm(crk) + 0.4 * _norm(pops))
        return _wide(*chans)
    if kind == "crickets":
        out = np.zeros((n, 2))
        for _ in range(int(rng.integers(3, 6))):
            f = rng.uniform(3900, 4800)
            pan = rng.uniform(-0.9, 0.9)
            period = rng.uniform(0.55, 1.2)
            at = rng.uniform(0, period)
            while at < d:
                for k in range(int(rng.integers(2, 5))):
                    tt = _t(0.018)
                    pulse = np.sin(2 * np.pi * f * tt) * np.sin(np.pi * tt / 0.018) ** 2
                    _place(out, _stereo(pulse, pan), at + k * 0.032, rng.uniform(0.25, 0.5))
                at += period * rng.uniform(0.85, 1.15)
        air = _filt(_pink(n, rng), lo=200, hi=1500)
        out += _stereo(_norm(air) * 0.12)
        return out
    if kind == "birds":
        out = np.zeros((n, 2))
        for _ in range(int(d * rng.uniform(0.6, 1.2))):
            at = rng.uniform(0, d)
            pan = rng.uniform(-0.9, 0.9)
            f0 = rng.uniform(2800, 5600)
            for k in range(int(rng.integers(2, 6))):
                cd = rng.uniform(0.05, 0.14)
                tt = _t(cd)
                f = f0 * (1 - 0.3 * tt / cd) + 600 * np.sin(2 * np.pi * rng.uniform(25, 60) * tt)
                ch = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * tt / cd) ** 2
                _place(out, _stereo(ch, pan), at + k * cd * 1.3, rng.uniform(0.2, 0.5))
        air = _filt(_pink(n, rng), lo=300, hi=3000)
        out += _stereo(_norm(air) * 0.1)
        return _norm(reverb(out, 1.2, 0.2, rng))
    if kind == "city":
        chans = []
        for _ in range(2):
            hum = _filt(_brown(n, rng), hi=220)
            traffic = _filt(_pink(n, rng), lo=250, hi=1300) * (0.4 + 0.6 * _smooth_random(n, rng, 0.4))
            chans.append(0.7 * _norm(hum) + 0.45 * _norm(traffic))
        return _wide(*chans)
    if kind == "rumble":
        return rumble(rng, d)
    if kind == "dark_drone":
        lfo = _smooth_random(n, rng, 0.3)
        saw = sum(2 * ((np.cumsum(np.full(n, f)) / SR) % 1) - 1 for f in (55.0, 55.35, 82.4))
        y = _sweep_lp(saw, lambda tt: 160 + 260 * np.interp(tt, t, lfo), order=3)
        low = _filt(_brown(n, rng), hi=120)
        y = 0.7 * _norm(y) + 0.5 * _norm(low)
        return _wide(y, np.roll(y, 97))
    if kind == "waves":
        chans = []
        period = rng.uniform(6.0, 9.0)
        swell = 0.25 + 0.75 * (0.5 - 0.5 * np.cos(2 * np.pi * t / period)) ** 2.5
        for k in range(2):
            wash = _sweep_lp(_pink(n, rng), lambda tt: 300 + 2600 * np.interp(tt, t, swell), order=2)
            chans.append(_norm(wash) * np.roll(swell, k * _n(0.15)))
        return _wide(*chans)
    if kind == "room":
        chans = [_filt(_pink(n, rng), lo=80, hi=900) for _ in range(2)]
        return _wide(*[_norm(c) for c in chans])
    raise ValueError(f"Unknown ambience '{kind}'. Choose from: {', '.join(BEDS)}")


BEDS = ["wind", "rain", "fire", "crickets", "birds", "city", "waves", "rumble", "dark_drone", "room"]
BED_GAIN = {"wind": 0.22, "rain": 0.3, "fire": 0.3, "crickets": 0.22, "birds": 0.22, "city": 0.22,
            "waves": 0.3, "rumble": 0.3, "dark_drone": 0.2, "room": 0.12}


def bed(kind: str, d: float, rng, seg: float = 8.0, xf: float = 1.0) -> np.ndarray:
    """Ambience of any length: 8 s segments chained with equal-power crossfades."""
    total = _n(d)
    out = np.zeros((total, 2))
    pos = 0
    nx = _n(xf)
    while pos < total:
        s = _norm(_bed_segment(kind, seg + xf, rng))
        k = np.ones(len(s))
        if pos > 0:
            k[:nx] = np.sin(np.linspace(0, np.pi / 2, nx)) ** 1
        k[-nx:] = np.minimum(k[-nx:], np.cos(np.linspace(0, np.pi / 2, nx)))
        start = max(0, pos - nx) if pos > 0 else 0
        m = min(total - start, len(s))
        out[start:start + m] += s[:m] * k[:m, None]
        pos = start + len(s)
    return out


# ----------------------------------------------------------------------------- mastering
def _moving_avg(x: np.ndarray, n: int) -> np.ndarray:
    if n <= 1:
        return x
    c = np.cumsum(np.concatenate([[0.0], x]))
    y = (c[n:] - c[:-n]) / n
    return np.concatenate([np.full(n - 1, y[0] if len(y) else 0.0), y])


def master(x: np.ndarray, threshold_db: float = -16.0, ratio: float = 3.0, peak_db: float = -1.0) -> np.ndarray:
    if not len(x):
        return x
    x = np.stack([_filt(x[:, c], lo=28, order=2) for c in range(2)], axis=1)
    x = _norm(x, 0.9)
    mono = np.sqrt(np.mean(x ** 2, axis=1))
    rms = np.sqrt(_moving_avg(mono ** 2, _n(0.012)) + _EPS)
    db = 20 * np.log10(rms + _EPS)
    over = np.maximum(db - threshold_db, 0)
    gain_db = -over * (1 - 1 / ratio)
    gain = 10 ** (_moving_avg(gain_db, _n(0.03)) / 20)
    x = x * gain[:, None]
    x = np.tanh(_norm(x, 1.2) * 1.1) / math.tanh(1.32)
    return _norm(x, 10 ** (peak_db / 20))


# ----------------------------------------------------------------------------- timeline
def make(kind: str, rng, **kw) -> np.ndarray:
    fn = SOUNDS.get(kind)
    if fn is None:
        raise ValueError(f"Unknown sound '{kind}'. Choose from: {', '.join(sorted(SOUNDS))}")
    x = fn(rng, **kw)
    return _stereo(x) if x.ndim == 1 else x


def render_track(cues, beds, total: float, seed: int = 0) -> np.ndarray:
    """``cues``: [{type, t, gain?, pan?}], ``beds``: [{type, start, end, gain?}] -> stereo float array."""
    n = _n(total)
    bus = np.zeros((n + _n(4.0), 2))
    for i, c in enumerate(cues):
        rng = np.random.default_rng(seed * 7919 + i * 104729 + sum(map(ord, c["type"])))
        try:
            s = make(c["type"], rng)
        except ValueError:
            continue
        if c.get("pan") is not None:
            mono = s.mean(axis=1)
            s = 0.4 * s + 0.6 * _stereo(mono, float(c["pan"]))
        g = float(c.get("gain", DEFAULT_GAIN.get(c["type"], 0.85)))
        _place(bus, s, max(0.0, float(c["t"])), g)
    for i, b in enumerate(beds):
        start, end = max(0.0, float(b["start"])), min(total, float(b["end"]))
        if end - start < 0.2:
            continue
        rng = np.random.default_rng(seed * 31 + i * 7 + 17)
        try:
            s = bed(b["type"], end - start, rng)
        except ValueError:
            continue
        fade = min(0.8, (end - start) / 3)
        tt = np.arange(len(s)) / SR
        k = np.minimum(_attack(tt, fade), _attack((end - start) - tt, fade))
        _place(bus, s * k[:, None], start, float(b.get("gain", BED_GAIN.get(b["type"], 0.2))))
    bus = bus[:n]
    if not np.any(bus):
        return bus
    fade_out = np.minimum(1.0, (n - np.arange(n)) / _n(0.25))
    return master(bus * fade_out[:, None])


def write_wav(x: np.ndarray, path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path


def timeline_cues(timeline):
    """Collect per-clip cues and ambience into absolute-time lists (merging continuous beds)."""
    cues, beds = [], []
    for clip, start in zip(timeline.clips, timeline.starts):
        for c in getattr(clip, "sfx", None) or []:
            cues.append({**c, "t": start + float(c.get("at", 0.0))})
        for a in getattr(clip, "ambience", None) or []:
            kind = a["type"] if isinstance(a, dict) else str(a)
            gain = a.get("gain") if isinstance(a, dict) else None
            end = start + clip.duration
            if beds and beds[-1]["type"] == kind and beds[-1]["end"] >= start - 0.05:
                beds[-1]["end"] = max(beds[-1]["end"], end)
            else:
                beds.append({"type": kind, "start": start, "end": end,
                             **({"gain": gain} if gain is not None else {})})
    return cues, beds


def render_for_timeline(timeline, path, seed: int = 0) -> Path | None:
    cues, beds = timeline_cues(timeline)
    if not cues and not beds:
        return None
    return write_wav(render_track(cues, beds, timeline.total, seed), path)
