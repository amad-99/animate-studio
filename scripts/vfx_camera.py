"""Cinema camera: cubic-bezier ease, gentle handheld breathing, soft spring settle.

Aggressive RGB split and violent shake are off unless explicitly requested.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from scripts.schemas import ImpactEvent


def cubic_bezier(t: float, p1: float = 0.25, p2: float = 0.1, p3: float = 0.25, p4: float = 1.0) -> float:
    """Approximate CSS cubic-bezier(p1,p2,p3,p4) for t in 0..1 (ease-out default)."""
    t = min(max(t, 0.0), 1.0)
    # De Casteljau on y with x≈t (good enough for motion curves)
    u = 1 - t
    return 3 * u * u * t * p2 + 3 * u * t * t * p4 + t * t * t


def perlin1(t: float, seed: float = 0.0) -> float:
    """Smooth value-noise (handheld breathing)."""
    x = t * 0.35 + seed * 17.13
    i = math.floor(x)
    f = x - i
    f = f * f * (3 - 2 * f)
    def h(n):
        s = math.sin(n * 127.1 + seed * 311.7) * 43758.5453
        return s - math.floor(s)
    return h(i) * (1 - f) + h(i + 1) * f


def spring_settle(age: float, freq: float = 9.0, damp: float = 6.0) -> float:
    """Underdamped spring envelope → 0."""
    if age < 0:
        return 0.0
    return math.exp(-damp * age) * math.sin(freq * age)


def cinema_offset(t: float, events=None, amp: float = 0.15, breath: float = 1.0,
                  seed: int = 0) -> tuple[float, float, float]:
    """Gentle dx, dy (normalized), rot degrees — breathing + soft spring on impacts."""
    # Handheld micro-drift
    dx = (perlin1(t, seed) - 0.5) * 0.35 * breath * amp
    dy = (perlin1(t + 10.2, seed + 1) - 0.5) * 0.28 * breath * amp
    rot = (perlin1(t + 3.7, seed + 2) - 0.5) * 0.35 * amp

    for e in events or []:
        et = float(e.t if hasattr(e, "t") else e.get("t", 0))
        inten = float(e.intensity if hasattr(e, "intensity") else e.get("intensity", 1.0))
        shake = float(e.shake if hasattr(e, "shake") else e.get("shake", 0.35))
        age = t - et
        if age < 0 or age > 0.7:
            continue
        env = spring_settle(age) * inten * shake * amp * 0.45  # restrained
        dx += env * 0.6
        dy += env * 0.4
        rot += env * 0.8
    return dx, dy, rot


# Back-compat
def damped_shake(t, events=None, amp=0.15, freq=9.0, decay=6.0):
    return cinema_offset(t, events, amp=amp)


def apply_shake(img: Image.Image, dx: float, dy: float, rot: float = 0.0) -> Image.Image:
    w, h = img.size
    px, py = dx * w * 0.012, dy * h * 0.012  # much gentler than v2
    zoom = 1.0 + min(0.025, (abs(dx) + abs(dy)) * 0.02)
    cw, ch = w / zoom, h / zoom
    x0 = min(max((w - cw) / 2 + px, 0), w - cw)
    y0 = min(max((h - ch) / 2 + py, 0), h - ch)
    out = img.resize((w, h), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))
    if abs(rot) > 0.08:
        out = out.rotate(rot * 0.4, resample=Image.BICUBIC, expand=False, fillcolor=(0, 0, 0))
    return out


def chromatic_burst(img: Image.Image, strength: float = 0.0, angle: float = 0.0) -> Image.Image:
    """RGB split — disabled unless strength > 0.15 (opt-in only)."""
    if strength <= 0.15:
        return img
    strength = min(strength, 0.45)
    w, h = img.size
    shift = max(1, int(2 * strength * w / 1280))
    dx = int(math.cos(angle) * shift)
    dy = int(math.sin(angle) * shift)
    r, g, b = img.convert("RGB").split()
    return Image.merge("RGB", (ImageChops.offset(r, dx, dy), g, ImageChops.offset(b, -dx, -dy)))


def radial_zoom_blur(img: Image.Image, amount: float = 0.0, samples: int = 4) -> Image.Image:
    if amount <= 0.03:
        return img
    amount = min(amount, 0.12)
    w, h = img.size
    acc = np.asarray(img.convert("RGB"), dtype=np.float32)
    for i in range(1, samples):
        z = 1.0 + amount * (i / samples)
        cw, ch = w / z, h / z
        x0, y0 = (w - cw) / 2, (h - ch) / 2
        scaled = img.resize((w, h), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
        acc += np.asarray(scaled, dtype=np.float32)
    return Image.fromarray(np.clip(acc / samples, 0, 255).astype(np.uint8))


def directional_smear(img: Image.Image, angle: float = 0.0, amount: float = 0.0) -> Image.Image:
    if amount <= 0.04:
        return img
    amount = min(amount, 0.2)
    w, _ = img.size
    length = max(1, int(6 * amount * w / 1280))
    dx = math.cos(angle) * length / 4
    dy = math.sin(angle) * length / 4
    acc = np.asarray(img.convert("RGB"), dtype=np.float32)
    base = img.convert("RGB")
    for i in range(1, 4):
        acc += np.asarray(ImageChops.offset(base, int(dx * i), int(dy * i)), dtype=np.float32)
    return Image.fromarray(np.clip(acc / 4, 0, 255).astype(np.uint8))


def letterbox(img: Image.Image, amount: float = 0.0) -> Image.Image:
    if amount <= 0.001:
        return img
    w, h = img.size
    bar = int(h * min(amount, 0.18))
    out = img.convert("RGB").copy()
    draw = ImageDraw.Draw(out)
    draw.rectangle([0, 0, w, bar], fill=(0, 0, 0))
    draw.rectangle([0, h - bar, w, h], fill=(0, 0, 0))
    return out


class VFXCamera:
    """Soft cinema camera. Chromatic / smear / letterbox only when ``fx_level`` > 0."""

    def __init__(self, render, size, events=None, role: str = "hold", intensity: float = 0.25,
                 letterbox_on_climax: bool = False, seed: int = 0, chromatic: bool = False,
                 smear: bool = False):
        self.base = render
        self.w, self.h = size
        self.events = events or []
        self.role = role
        self.k = min(max(intensity, 0.0), 1.0) * 0.35  # global softener vs v2
        self.letterbox_on_climax = letterbox_on_climax
        self.seed = seed
        self.chromatic = chromatic
        self.smear = smear

    def render(self, t: float) -> Image.Image:
        img = self.base(t)
        dx, dy, rot = cinema_offset(t, self.events, amp=self.k, breath=1.0, seed=self.seed)
        img = apply_shake(img, dx, dy, rot)

        if self.chromatic:
            for e in self.events:
                et = float(e.t if hasattr(e, "t") else e.get("t", 0))
                chroma = e.chromatic if hasattr(e, "chromatic") else e.get("chromatic", False)
                if chroma and 0 <= (t - et) < 0.12:
                    strength = (1.0 - (t - et) / 0.12) * self.k * 0.8
                    img = chromatic_burst(img, strength=strength, angle=et)
                    break

        if self.smear and self.role in ("dash", "follow_through"):
            img = directional_smear(img, angle=0.0, amount=0.1 * self.k)

        if self.letterbox_on_climax and self.role in ("impact", "clash", "hold"):
            amt = 0.0
            for e in self.events:
                et = float(e.t if hasattr(e, "t") else e.get("t", 0))
                if abs(t - et) < 0.6:
                    amt = max(amt, 0.06 * (1 - abs(t - et) / 0.6))
            img = letterbox(img, amt)
        return img
