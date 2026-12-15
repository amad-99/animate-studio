"""Anime post-motion for manga clips, synchronized with the sound-effect cues.

* ``line_boil``   - hand-drawn "boiling line" wobble: a smooth random mesh warp that changes
                    8 times per second, so a still panel reads as animated on twos/threes.
* ``ImpactFX``    - at every impact cue: 1-2 frames of inverted "impact frame", a white flash,
                    a zoom punch and a decaying camera shake; rumble cues add a low continuous
                    tremor. Used on offline panels and on AI-animated clips alike.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageOps

from scripts.sfx import IMPACT_KINDS, SHAKE_KINDS


def _boil_mesh(size, t: float, seed: int, amp: float, rate: float = 8.0, grid=(10, 6)):
    w, h = size
    gx, gy = grid
    step = int(math.floor(t * rate))
    rng = np.random.default_rng(seed * 1009 + step)
    off = rng.uniform(-amp, amp, (gy + 1, gx + 1, 2))
    off[0, :, 1] = off[-1, :, 1] = 0       # keep the frame edges pinned
    off[:, 0, 0] = off[:, -1, 0] = 0
    xs = [round(i * w / gx) for i in range(gx + 1)]
    ys = [round(j * h / gy) for j in range(gy + 1)]

    def p(i, j):
        return xs[i] + off[j, i, 0], ys[j] + off[j, i, 1]

    mesh = []
    for j in range(gy):
        for i in range(gx):
            mesh.append(((xs[i], ys[j], xs[i + 1], ys[j + 1]),
                         (*p(i, j), *p(i, j + 1), *p(i + 1, j + 1), *p(i + 1, j))))
    return mesh


def line_boil(img: Image.Image, t: float, seed: int = 0, strength: float = 1.0) -> Image.Image:
    if strength <= 0:
        return img
    amp = max(0.6, img.width / 1280 * 1.3) * strength
    return img.transform(img.size, Image.MESH, _boil_mesh(img.size, t, seed, amp), resample=Image.BILINEAR)


def _punch(img: Image.Image, zoom: float, dx: float, dy: float) -> Image.Image:
    if zoom <= 1.0005 and abs(dx) < 0.3 and abs(dy) < 0.3:
        return img
    w, h = img.size
    cw, ch = w / zoom, h / zoom
    x0 = (w - cw) / 2 + dx
    y0 = (h - ch) / 2 + dy
    x0 = min(max(x0, 0), w - cw)
    y0 = min(max(y0, 0), h - ch)
    return img.resize((w, h), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))


class ImpactFX:
    """Wraps ``render(t)`` with impact frames / shake keyed to cue times (seconds, clip-local)."""

    def __init__(self, render, size, cues, seed: int = 0, boil: float = 0.0, invert: bool = True,
                 intensity: float = 1.0):
        self.base = render
        self.w, self.h = size
        self.seed = seed
        self.boil = boil
        self.invert = invert
        self.k = intensity
        self.hits = [float(c.get("at", 0)) for c in cues if c.get("type") in IMPACT_KINDS]
        self.heavy = [float(c.get("at", 0)) for c in cues
                      if c.get("type") in ("heavy_impact", "explosion", "hit_sting", "don", "stomp")]
        self.shakes = []
        for c in cues:
            if c.get("type") in SHAKE_KINDS:
                at = float(c.get("at", 0))
                self.shakes.append((at, at + (4.0 if c.get("type") == "rumble" else 1.2)))

    def render(self, t: float) -> Image.Image:
        img = self.base(t)
        if self.boil > 0:
            img = line_boil(img, t, self.seed, self.boil)
        zoom, dx, dy, flash, inv = 1.0, 0.0, 0.0, 0.0, False
        for at in self.hits:
            u = t - at
            if -0.001 <= u < 0.7:
                heavy = at in self.heavy
                k = self.k * (1.6 if heavy else 1.0)
                zoom = max(zoom, 1.0 + 0.07 * k * math.exp(-u / 0.12))
                amp = self.w * 0.012 * k * math.exp(-u / 0.18)
                dx += amp * math.sin(u * 87 + at * 13)
                dy += amp * math.cos(u * 71 + at * 7)
                inv_end = (0.045 * (2 if heavy else 1)) if self.invert else 0.0
                flash_end = inv_end + 0.045
                if u < inv_end:
                    inv = True
                elif u < flash_end:
                    flash = max(flash, min(0.55 * k, 0.8))
                elif u < flash_end + 0.16:
                    flash = max(flash, 0.45 * (1 - (u - flash_end) / 0.16) * min(k, 1.2))
        for a, b in self.shakes:
            if a <= t <= b:
                env = min(1.0, (t - a) / 0.3, (b - t) / 0.6)
                amp = self.w * 0.004 * self.k * env
                dx += amp * (math.sin(t * 53) + 0.6 * math.sin(t * 97 + 1.7))
                dy += amp * (math.sin(t * 61 + 0.9) + 0.6 * math.sin(t * 89))
        if zoom > 1.0 or dx or dy:
            margin = 1.0 + 2.2 * (abs(dx) + abs(dy)) / max(self.w, 1)
            img = _punch(img, max(zoom, margin), dx, dy)
        if inv:
            img = ImageOps.invert(img.convert("RGB"))
        if flash > 0.01:
            img = Image.blend(img.convert("RGB"), Image.new("RGB", img.size, (255, 255, 255)), min(flash, 0.9))
        return img
