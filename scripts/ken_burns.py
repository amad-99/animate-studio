"""Engine 1: smooth eased zoom, pan and drift, plus multi-plane parallax.

Two renderers share one camera rig:

* ``KenBurns``        - a single image. With parallax > 0 the frame is split into
                         background (top), midground and foreground (bottom) depth bands
                         with feathered seams; a piecewise-affine mesh moves each band at
                         its own rate, giving 2.5-D depth with no holes or ghosting.
* ``LayeredParallax`` - true multi-plane parallax for RGBA layers with depth values
                         (used by the offline scene painter).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image

MOTIONS = ["auto", "zoom-in", "zoom-out", "pan-left", "pan-right", "pan-up", "pan-down",
           "drift", "parallax", "static"]


def ease(kind: str, x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    if kind == "linear":
        return x
    if kind == "ease_in":
        return x * x
    if kind == "ease_out":
        return 1 - (1 - x) * (1 - x)
    if kind == "ease_out_expo":
        return 1.0 if x >= 1 else 1 - 2 ** (-10 * x)
    if kind == "smoother":
        return x * x * x * (x * (x * 6 - 15) + 10)
    return x * x * (3 - 2 * x)  # ease_in_out


def prepare_source(img: Image.Image, size: tuple[int, int], max_zoom: float = 1.3) -> Image.Image:
    """Downscale huge sources so that the deepest zoom still samples roughly 1:1."""
    W, H = img.size
    w, h = size
    need = max(w / W, h / H) * max_zoom * 1.05
    if need < 1.0:
        img = img.resize((max(1, round(W * need)), max(1, round(H * need))), Image.LANCZOS)
    return img


def band_depth(y: float, bands=(0.42, 0.72), feather: float = 0.08) -> float:
    """Depth (0 far .. 1 near) for a normalized frame row: three plateaus with feathered seams.

    Rows above ``bands[0]`` are background (0), between the two seams midground (0.5),
    below ``bands[1]`` foreground (1)."""
    def ss(e0, e1, x):
        t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
        return t * t * (3 - 2 * t)
    b0, b1 = bands
    return 0.5 * ss(b0 - feather, b0 + feather, y) + 0.5 * ss(b1 - feather, b1 + feather, y)


@dataclass
class CameraPath:
    zoom0: float
    zoom1: float
    cx0: float
    cy0: float
    cx1: float
    cy1: float
    parallax: float = 0.0
    ease: str = "ease_in_out"
    shake: float = 0.0
    motion: str = "zoom-in"


def plan_camera(motion: str, src_size, out_size, style: dict | None, rng: np.random.Generator,
                focus=None, parallax: float | None = None) -> CameraPath:
    m = (style or {}).get("motion", {})
    speed = float(m.get("camera_speed", 1.0))
    zmin, zmax = m.get("zoom_range", [1.0, 1.12])
    zmax = max(zmax, zmin + 0.02)
    pan = float(m.get("pan", 0.07 * speed))
    par = float(m.get("parallax", 0.6)) if parallax is None else float(parallax)
    ez = m.get("ease", "ease_in_out")
    shake = float(m.get("shake", 0.0))
    fx, fy = focus if focus else (0.5, 0.45)
    W, H = src_size
    w, h = out_size
    src_aspect, out_aspect = W / H, w / h

    if motion == "auto":
        if src_aspect > out_aspect * 1.3:
            motion = str(rng.choice(["pan-left", "pan-right"]))
        elif src_aspect < out_aspect * 0.75:
            motion = str(rng.choice(["pan-down", "pan-up"]))
        else:
            motion = str(rng.choice(["zoom-in", "parallax", "drift", "zoom-out"], p=[0.35, 0.3, 0.2, 0.15]))

    zmid = (zmin + zmax) / 2
    # panoramas/tall images traverse their full length; normal images use the style's pan
    wide = src_aspect > out_aspect * 1.3 or src_aspect < out_aspect * 0.75
    k = 0.5 if wide else min(0.5, pan * 4)
    p = CameraPath(zmin, zmax, 0.5, 0.5, fx, fy, par * 0.5, ez, shake, motion)
    if motion == "zoom-out":
        p = CameraPath(zmax, zmin, fx, fy, 0.5, 0.5, par * 0.5, ez, shake, motion)
    elif motion in ("pan-left", "pan-right"):
        s = 1 if motion == "pan-left" else -1   # pan-left: camera travels right -> left
        zoom = zmin if wide else zmid
        p = CameraPath(zoom, zoom + 0.02, 0.5 + s * k, fy if not wide else 0.5,
                       0.5 - s * k, fy if not wide else 0.5, par * 0.7, ez, shake, motion)
    elif motion in ("pan-up", "pan-down"):
        s = 1 if motion == "pan-down" else -1   # pan-down: camera travels top -> bottom
        zoom = zmin if wide else zmid
        p = CameraPath(zoom, zoom + 0.02, 0.5, 0.5 - s * k, 0.5, 0.5 + s * k, par * 0.4, ez, shake, motion)
    elif motion == "drift":
        ang = rng.uniform(0, 2 * math.pi)
        d = pan * 0.6
        p = CameraPath(zmin + 0.03, zmid, 0.5 - math.cos(ang) * d, 0.5 - math.sin(ang) * d,
                       0.5 + math.cos(ang) * d, 0.5 + math.sin(ang) * d, par * 0.6, "linear", shake, motion)
    elif motion == "parallax":
        s = rng.choice([-1, 1])
        p = CameraPath(zmin + 0.04, zmin + 0.04 + (zmax - zmin) * 0.4, 0.5 - s * pan * 0.8, 0.5,
                       0.5 + s * pan * 0.8, 0.48, max(par, 0.5), ez, shake, motion)
    elif motion == "static":
        p = CameraPath(zmin + 0.02, zmin + 0.04, 0.5, 0.5, 0.5, 0.5, 0.0, "linear", shake, motion)
    elif motion != "zoom-in":
        raise ValueError(f"Unknown motion '{motion}'. Choose from: {', '.join(MOTIONS)}")
    return p


class _Rig:
    """Evaluates the camera path at time t for a given depth (0 = far, 1 = near)."""

    def __init__(self, path: CameraPath, src_size, out_size, duration: float, seed: int = 0):
        self.path, self.duration = path, max(duration, 1e-3)
        self.W, self.H = src_size
        self.w, self.h = out_size
        self.s0 = max(self.w / self.W, self.h / self.H)
        self.seed = seed

    def params(self, t: float, depth: float, spread: float):
        p = self.path
        e = ease(p.ease, t / self.duration)
        f = 1.0 + p.parallax * spread * (depth - 0.5)
        z = p.zoom0 + (p.zoom1 - p.zoom0) * e * f
        z = max(z, 1.0)
        cx = p.cx0 + (p.cx1 - p.cx0) * e * f
        cy = p.cy0 + (p.cy1 - p.cy0) * e * f
        s = self.s0 * z
        vw, vh = self.w / s, self.h / s
        Cx = min(max(cx * self.W, vw / 2), self.W - vw / 2)
        Cy = min(max(cy * self.H, vh / 2), self.H - vh / 2)
        if p.shake > 0:
            amp = p.shake * self.W * (0.5 + depth)
            Cx += amp * (math.sin(t * 23.0 + self.seed) + 0.5 * math.sin(t * 41.0 + 1.3))
            Cy += amp * (math.sin(t * 19.0 + 2.1 + self.seed) + 0.5 * math.sin(t * 37.0))
            Cx = min(max(Cx, vw / 2), self.W - vw / 2)
            Cy = min(max(Cy, vh / 2), self.H - vh / 2)
        return s, Cx - vw / 2, Cy - vh / 2

    def affine(self, t: float, depth: float = 0.5, spread: float = 1.2):
        s, x0, y0 = self.params(t, depth, spread)
        return (1 / s, 0, x0, 0, 1 / s, y0)

    def box(self, t: float, depth: float = 0.5, spread: float = 1.2):
        """Sub-pixel source rectangle for ``Image.resize(box=...)`` - same mapping as ``affine``
        but uses Pillow's SIMD resampler (about 4x faster, properly anti-aliased)."""
        s, x0, y0 = self.params(t, depth, spread)
        return (x0, y0, x0 + self.w / s, y0 + self.h / s)


class KenBurns:
    """Animate a single image. ``render(t)`` returns an RGB frame at ``size``."""

    def __init__(self, image: Image.Image, size, duration: float, motion: str = "auto",
                 style: dict | None = None, seed: int = 0, focus=None, parallax: float | None = None,
                 strips: int = 48, path: CameraPath | None = None, bands=(0.42, 0.72)):
        self.bands = bands
        self.img = image.convert("RGB")
        self.size = tuple(size)
        self.duration = duration
        rng = np.random.default_rng(seed)
        self.path = path or plan_camera(motion, self.img.size, self.size, style, rng, focus, parallax)
        self.rig = _Rig(self.path, self.img.size, self.size, duration, seed)
        self.strips = strips

    def render(self, t: float) -> Image.Image:
        w, h = self.size
        if self.path.parallax <= 0.02:
            return self.img.resize(self.size, Image.BICUBIC, box=self.rig.box(t))
        # 2.5-D: background / midground / foreground bands, from top to bottom of frame.
        mesh = []
        ys = [round(i * h / self.strips) for i in range(self.strips + 1)]

        def src(x, y):
            d = band_depth(y / h, self.bands)
            s, x0, y0 = self.rig.params(t, d, 1.4)
            return x0 + x / s, y0 + y / s

        for i in range(self.strips):
            ya, yb = ys[i], ys[i + 1]
            if yb <= ya:
                continue
            ul, ur = src(0, ya), src(w, ya)
            ll, lr = src(0, yb), src(w, yb)
            mesh.append(((0, ya, w, yb), (*ul, *ll, *lr, *ur)))
        # sources are pre-sized to ~1:1 (prepare_source), so bilinear is sharp here and ~3x faster
        return self.img.transform(self.size, Image.MESH, mesh, resample=Image.BILINEAR)


class LayeredParallax:
    """True multi-plane parallax: ``layers`` is a list of (RGBA image, depth 0..1), back to front."""

    def __init__(self, layers, size, duration: float, motion: str = "auto", style: dict | None = None,
                 seed: int = 0, focus=None, parallax: float | None = None, path: CameraPath | None = None):
        # premultiplied alpha so resampling never bleeds dark fringes; an opaque back layer stays RGB
        self.layers = [(img.convert("RGB") if i == 0 and _opaque(img) else img.convert("RGBA").convert("RGBa"),
                        float(d)) for i, (img, d) in enumerate(layers)]
        self.size = tuple(size)
        self.duration = duration
        src = self.layers[0][0].size
        rng = np.random.default_rng(seed)
        self.path = path or plan_camera(motion, src, self.size, style, rng, focus, parallax)
        if self.path.parallax < 0.3 and self.path.motion != "static":
            self.path.parallax = 0.3 + self.path.parallax
        self.rig = _Rig(self.path, src, self.size, duration, seed)

    def render(self, t: float) -> Image.Image:
        frame = None
        for img, depth in self.layers:
            layer = img.resize(self.size, Image.BICUBIC, box=self.rig.box(t, depth, 2.0)).convert("RGBA")
            frame = layer if frame is None else Image.alpha_composite(frame, layer)
        return frame.convert("RGB")


def _opaque(img: Image.Image) -> bool:
    return img.mode == "RGB" or (img.mode == "RGBA" and img.getchannel("A").getextrema()[0] == 255)
