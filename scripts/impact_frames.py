"""Sakuga impact frames + hit-stop (freeze) keyed to ImpactEvent timestamps."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from scripts.schemas import ImpactEvent


def make_impact_silhouette(img: Image.Image, jagged: bool = True, seed: int = 0) -> Image.Image:
    """Stark B&W inverted silhouette with jagged ink streaks (One Piece / JJK style)."""
    g = ImageOps.autocontrast(img.convert("L"))
    # Hard threshold → silhouette
    arr = np.asarray(g)
    cut = np.percentile(arr, 45)
    mask = arr < cut
    out = np.where(mask[..., None], 255, 0).astype(np.uint8)
    out = np.repeat(out, 3, axis=2)
    # Invert paper/ink for classic impact flash
    inv = 255 - out
    result = Image.fromarray(inv)
    if jagged:
        result = _jagged_streaks(result, seed=seed)
    return result


def _jagged_streaks(img: Image.Image, seed: int = 0, count: int = 28) -> Image.Image:
    w, h = img.size
    rng = np.random.default_rng(seed + 17)
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    cx, cy = w / 2, h / 2
    for _ in range(count):
        ang = rng.uniform(0, math.tau)
        length = rng.uniform(0.25, 0.7) * math.hypot(w, h)
        thick = max(2, int(rng.uniform(2, 7) * w / 1280))
        x1 = cx + math.cos(ang) * length * 0.15
        y1 = cy + math.sin(ang) * length * 0.15
        x2 = cx + math.cos(ang) * length
        y2 = cy + math.sin(ang) * length
        # Zigzag
        pts = []
        steps = rng.integers(4, 9)
        for i in range(steps):
            t = i / (steps - 1)
            px = x1 + (x2 - x1) * t
            py = y1 + (y2 - y1) * t
            n = rng.uniform(-12, 12) * (w / 1280)
            px += -math.sin(ang) * n
            py += math.cos(ang) * n
            pts.append((px, py))
        col = (255, 255, 255, int(rng.uniform(160, 255))) if rng.random() > 0.35 else (0, 0, 0, 230)
        d.line(pts, fill=col, width=thick)
    base = img.convert("RGBA")
    return Image.alpha_composite(base, overlay).convert("RGB")


def hit_stop_window(t: float, events: list[ImpactEvent], fps: int = 24) -> tuple[bool, float]:
    """Return (frozen, freeze_source_t) if ``t`` falls inside a hit-stop window."""
    for ev in events:
        frames = int(getattr(ev, "hit_stop_frames", 0) or 0)
        if frames <= 0:
            continue
        start = float(ev.t)
        end = start + frames / max(fps, 1)
        if start <= t < end:
            return True, start
    return False, t


def impact_flash_active(t: float, events: list[ImpactEvent], window: float = 0.08) -> ImpactEvent | None:
    for ev in events:
        if not getattr(ev, "invert", True):
            continue
        if abs(t - float(ev.t)) <= window * float(getattr(ev, "intensity", 1.0) or 1.0):
            return ev
    return None


class SakugaImpactFX:
    """Wrap render(t) with impact silhouettes + hit-stop for ImpactEvent lists."""

    def __init__(self, render, size, events: list[ImpactEvent] | list[dict], fps: int = 24,
                 seed: int = 0, intensity: float = 1.0, enabled: bool = True):
        self.base = render
        self.w, self.h = size
        self.fps = fps
        self.seed = seed
        self.k = intensity
        self.enabled = enabled
        self.events: list[ImpactEvent] = []
        for e in events or []:
            if isinstance(e, ImpactEvent):
                self.events.append(e)
            else:
                self.events.append(ImpactEvent(**e) if not hasattr(ImpactEvent, "model_validate")
                                   else ImpactEvent.model_validate(e))

    def render(self, t: float) -> Image.Image:
        if not self.enabled or self.k <= 0:
            return self.base(t)
        frozen, src_t = hit_stop_window(t, self.events, self.fps)
        img = self.base(src_t if frozen else t)
        ev = impact_flash_active(t, self.events, window=0.07 * self.k)
        if ev is not None and not frozen:
            sil = make_impact_silhouette(img, jagged=True, seed=self.seed + int(ev.t * 100))
            # Brief blend then full invert look
            age = abs(t - float(ev.t))
            if age < 0.04 * self.k:
                return sil
            return Image.blend(img, sil, 0.65)
        return img
