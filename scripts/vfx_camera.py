"""Procedural camera shake, chromatic aberration, motion smear, letterbox."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from scripts.schemas import ImpactEvent


def damped_shake(t: float, events: list[ImpactEvent] | list, amp: float = 1.0,
                 freq: float = 28.0, decay: float = 7.0) -> tuple[float, float, float]:
    """Return (dx_px_norm, dy_px_norm, rotation_deg) from damped harmonic jolts."""
    dx = dy = rot = 0.0
    for e in events or []:
        et = float(e.t if hasattr(e, "t") else e.get("t", 0))
        inten = float(e.intensity if hasattr(e, "intensity") else e.get("intensity", 1.0))
        shake = float(e.shake if hasattr(e, "shake") else e.get("shake", 1.0))
        age = t - et
        if age < 0 or age > 1.2:
            continue
        env = math.exp(-decay * age) * inten * shake * amp
        dx += env * math.sin(freq * age * math.tau + et * 12.3)
        dy += env * math.cos(freq * 0.87 * age * math.tau + et * 7.1) * 0.85
        rot += env * 2.8 * math.sin(freq * 0.5 * age * math.tau)
    return dx, dy, rot


def apply_shake(img: Image.Image, dx: float, dy: float, rot: float = 0.0) -> Image.Image:
    """dx/dy are normalized (-1..1-ish); scaled to pixels."""
    w, h = img.size
    px, py = dx * w * 0.025, dy * h * 0.025
    # Zoom slightly so shake doesn't show edges
    zoom = 1.0 + min(0.06, (abs(dx) + abs(dy)) * 0.04 + abs(rot) * 0.002)
    cw, ch = w / zoom, h / zoom
    x0 = (w - cw) / 2 + px
    y0 = (h - ch) / 2 + py
    x0 = min(max(x0, 0), w - cw)
    y0 = min(max(y0, 0), h - ch)
    out = img.resize((w, h), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))
    if abs(rot) > 0.05:
        out = out.rotate(rot, resample=Image.BICUBIC, expand=False, fillcolor=(0, 0, 0))
    return out


def chromatic_burst(img: Image.Image, strength: float = 1.0, angle: float = 0.0) -> Image.Image:
    """Directional RGB channel-shift (4–8 frame look when keyed to impacts)."""
    if strength <= 0.01:
        return img
    w, h = img.size
    shift = max(1, int(4 * strength * w / 1280))
    dx = int(math.cos(angle) * shift)
    dy = int(math.sin(angle) * shift)
    r, g, b = img.convert("RGB").split()
    r = ImageChops.offset(r, dx, dy)
    b = ImageChops.offset(b, -dx, -dy)
    return Image.merge("RGB", (r, g, b))


def radial_zoom_blur(img: Image.Image, amount: float = 0.35, samples: int = 6) -> Image.Image:
    """Cheap radial zoom-blur / smear for dashes."""
    if amount <= 0.02:
        return img
    w, h = img.size
    acc = np.asarray(img.convert("RGB"), dtype=np.float32)
    for i in range(1, samples):
        z = 1.0 + amount * (i / samples)
        cw, ch = w / z, h / z
        x0, y0 = (w - cw) / 2, (h - ch) / 2
        scaled = img.resize((w, h), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
        acc += np.asarray(scaled, dtype=np.float32)
    acc /= samples
    return Image.fromarray(np.clip(acc, 0, 255).astype(np.uint8))


def directional_smear(img: Image.Image, angle: float = 0.0, amount: float = 0.4) -> Image.Image:
    if amount <= 0.02:
        return img
    # Motion blur via repeated offset composite
    w, h = img.size
    length = max(1, int(12 * amount * w / 1280))
    dx = math.cos(angle) * length / 4
    dy = math.sin(angle) * length / 4
    acc = np.asarray(img.convert("RGB"), dtype=np.float32)
    base = img.convert("RGB")
    for i in range(1, 5):
        shifted = ImageChops.offset(base, int(dx * i), int(dy * i))
        acc += np.asarray(shifted, dtype=np.float32)
    acc /= 5
    return Image.fromarray(np.clip(acc, 0, 255).astype(np.uint8))


def letterbox(img: Image.Image, amount: float = 0.0) -> Image.Image:
    """Widescreen cinematic bars; ``amount`` 0..0.25 of frame height each side."""
    if amount <= 0.001:
        return img
    w, h = img.size
    bar = int(h * min(amount, 0.28))
    out = img.convert("RGB").copy()
    d = ImageDraw if False else None  # noqa: F841 — keep draw via PIL
    from PIL import ImageDraw as ID
    draw = ID.Draw(out)
    draw.rectangle([0, 0, w, bar], fill=(0, 0, 0))
    draw.rectangle([0, h - bar, w, h], fill=(0, 0, 0))
    return out


class VFXCamera:
    """Composite camera + chromatic + smear driven by impact events and role."""

    def __init__(self, render, size, events=None, role: str = "hold", intensity: float = 1.0,
                 letterbox_on_climax: bool = True, seed: int = 0):
        self.base = render
        self.w, self.h = size
        self.events = events or []
        self.role = role
        self.k = intensity
        self.letterbox_on_climax = letterbox_on_climax
        self.seed = seed

    def render(self, t: float) -> Image.Image:
        img = self.base(t)
        dx, dy, rot = damped_shake(t, self.events, amp=self.k)
        img = apply_shake(img, dx, dy, rot)

        # Chromatic on chromatic-flagged impacts
        for e in self.events:
            et = float(e.t if hasattr(e, "t") else e.get("t", 0))
            chroma = e.chromatic if hasattr(e, "chromatic") else e.get("chromatic", False)
            if chroma and 0 <= (t - et) < 0.18:
                age = t - et
                strength = (1.0 - age / 0.18) * self.k * float(
                    e.intensity if hasattr(e, "intensity") else e.get("intensity", 1))
                img = chromatic_burst(img, strength=strength, angle=et * 2.1)
                break

        if self.role in ("dash", "follow_through"):
            img = radial_zoom_blur(img, amount=0.12 * self.k)
            img = directional_smear(img, angle=0.0, amount=0.25 * self.k)

        if self.letterbox_on_climax and self.role in ("impact", "clash"):
            # Expand bars slightly around impact
            amt = 0.0
            for e in self.events:
                et = float(e.t if hasattr(e, "t") else e.get("t", 0))
                if abs(t - et) < 0.5:
                    amt = max(amt, 0.08 * self.k * (1 - abs(t - et) / 0.5))
            img = letterbox(img, amt)
        return img
