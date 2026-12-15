"""Opt-in restrained impact frames — hand-inked B&W flashes, never photo-negative strobes.

Disabled by default. Enable with ``--impact-frames``.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from scripts.schemas import ImpactEvent


def make_ink_impact(img: Image.Image, seed: int = 0, style: str = "ink") -> Image.Image:
    """Genuine ink-burst flash: white paper + black radial streaks (not RGB invert)."""
    w, h = img.size
    # Base: soft paper white with faint subject silhouette (not full invert)
    g = np.asarray(ImageOps.autocontrast(img.convert("L")), dtype=np.float32) / 255.0
    paper = np.full((h, w, 3), 0.96, dtype=np.float32)
    # Keep a gentle gray silhouette of dark regions
    ink = (1.0 - g) ** 1.4
    sil = np.clip(0.15 + ink * 0.55, 0, 0.85)[..., None]
    base = paper * (1 - sil * 0.7)
    out = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))

    rng = np.random.default_rng(seed + 11)
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    cx, cy = w / 2, h / 2
    # Radial ink bursts (hand-drawn feel)
    for _ in range(18):
        ang = rng.uniform(0, math.tau)
        length = rng.uniform(0.2, 0.55) * math.hypot(w, h)
        thick = max(1, int(rng.uniform(1.5, 4) * w / 1280))
        pts = [(cx, cy)]
        x, y = cx, cy
        steps = int(rng.integers(5, 9))
        for i in range(steps):
            x += math.cos(ang) * length / steps + rng.uniform(-3, 3)
            y += math.sin(ang) * length / steps + rng.uniform(-3, 3)
            ang += rng.uniform(-0.12, 0.12)
            pts.append((x, y))
        d.line(pts, fill=(12, 10, 16, int(rng.uniform(180, 255))), width=thick)
    return Image.alpha_composite(out.convert("RGBA"), overlay).convert("RGB")


# Back-compat alias (old name) — now ink style, not photo invert
def make_impact_silhouette(img: Image.Image, jagged: bool = True, seed: int = 0) -> Image.Image:
    return make_ink_impact(img, seed=seed)


def hit_stop_window(t: float, events: list[ImpactEvent], fps: int = 24) -> tuple[bool, float]:
    for ev in events:
        frames = int(getattr(ev, "hit_stop_frames", 0) or 0)
        if frames <= 0:
            continue
        # Cap hit-stop to 2–4 frames for restraint
        frames = min(max(frames, 0), 4)
        start = float(ev.t)
        end = start + frames / max(fps, 1)
        if start <= t < end:
            return True, start
    return False, t


def impact_flash_active(t: float, events: list[ImpactEvent], window: float = 0.05) -> ImpactEvent | None:
    for ev in events:
        if not getattr(ev, "invert", True):
            continue
        if abs(t - float(ev.t)) <= window * float(getattr(ev, "intensity", 1.0) or 1.0):
            return ev
    return None


class SakugaImpactFX:
    """Opt-in impact flashes + short hit-stop. Off when ``enabled=False`` (the default path)."""

    def __init__(self, render, size, events: list[ImpactEvent] | list[dict], fps: int = 24,
                 seed: int = 0, intensity: float = 1.0, enabled: bool = False):
        self.base = render
        self.w, self.h = size
        self.fps = fps
        self.seed = seed
        self.k = min(intensity, 1.0)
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
        ev = impact_flash_active(t, self.events, window=0.04 * self.k)
        if ev is not None and not frozen:
            ink = make_ink_impact(img, seed=self.seed + int(ev.t * 100))
            # Soft 1–2 frame blend, never a hard strobe takeover
            return Image.blend(img, ink, 0.55 * self.k)
        return img
