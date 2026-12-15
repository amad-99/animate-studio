"""Style engine: loads styles/*.json and applies anime color grading, edge (ink line)
enhancement, cel posterize, halftone, rim light, bloom, vignette and film grain.

Style schema (all keys optional; missing keys fall back to DEFAULTS below):

    grading:      contrast, saturation, warmth, brightness, gamma, tint_rgb,
                  shadow_tint(+_strength), highlight_tint(+_strength), smooth
    stylization:  edge_strength, edge_threshold, edge_thickness, edge_color,
                  posterize_levels, posterize_mix, halftone_intensity, halftone_cell,
                  grain_amount, rim_strength, rim_color
    atmosphere:   particle_type, particle_density, vignette_strength, vignette_softness,
                  bloom_glow, bloom_threshold, bloom_radius, light_rays
    motion:       camera_speed, zoom_range, transition_type, transition_duration, fps,
                  ease, shake, parallax
    manga / palette / captions: mode-specific extras (see README)

Grading is split in two stages so rendering stays fast:

* ``grade(image)``  - static, expensive look, applied once per source image or layer.
* ``finish(frame)`` - cheap per-frame film finish (vignette + animated grain).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
STYLES_DIR = ROOT / "styles"
DEFAULT_STYLE = "cel-classic"

DEFAULTS: dict = {
    "name": "custom",
    "display_name": "Custom",
    "description": "",
    "grading": {
        "contrast": 1.0, "saturation": 1.0, "warmth": 0.0, "brightness": 1.0, "gamma": 1.0,
        "tint_rgb": [1.0, 1.0, 1.0],
        "shadow_tint": [0.0, 0.0, 0.0], "shadow_tint_strength": 0.0,
        "highlight_tint": [1.0, 1.0, 1.0], "highlight_tint_strength": 0.0,
        "smooth": False,
    },
    "stylization": {
        "edge_strength": 0.0, "edge_threshold": 0.18, "edge_thickness": 1, "edge_color": [0.0, 0.0, 0.0],
        "posterize_levels": 0, "posterize_mix": 0.5,
        "halftone_intensity": 0.0, "halftone_cell": 6,
        "grain_amount": 0.0,
        "rim_strength": 0.0, "rim_color": [1.0, 0.95, 0.85],
    },
    "atmosphere": {
        "particle_type": "none", "particle_density": 0.6,
        "vignette_strength": 0.0, "vignette_softness": 0.6,
        "bloom_glow": 0.0, "bloom_threshold": 0.85, "bloom_radius": 10,
        "light_rays": 0.0,
    },
    "motion": {
        "camera_speed": 1.0, "zoom_range": [1.0, 1.1], "transition_type": "crossfade",
        "transition_duration": 0.6, "fps": 24, "ease": "ease_in_out", "shake": 0.0, "parallax": 0.6,
    },
    "manga": {"panel_hold": 2.4, "speed_lines": "auto", "action_threshold": 0.16,
              "transition": "crossfade", "focus_zoom": 1.15},
    "palette": {"saturation": 1.0, "contrast": 1.0, "warmth": 0.0},
    "captions": {"font_size": 0.045, "color": [255, 255, 255], "stroke": [0, 0, 0]},
}


# ----------------------------------------------------------------------------- loading
def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def list_styles() -> list[str]:
    return sorted(p.stem for p in STYLES_DIR.glob("*.json"))


def load_style(name: str | None = None) -> dict:
    """Load a style by name (``cel-classic``) or by path to any JSON file."""
    name = name or DEFAULT_STYLE
    path = Path(name)
    if not (path.suffix.lower() == ".json" and path.is_file()):
        path = STYLES_DIR / f"{name}.json"
    if not path.is_file():
        raise ValueError(f"Unknown style '{name}'. Available: {', '.join(list_styles())}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    style = _deep_merge(DEFAULTS, data)
    style["name"] = data.get("name", path.stem)
    return style


# ----------------------------------------------------------------------------- array helpers
def to_array(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0


def ordered_dither(arr: np.ndarray) -> np.ndarray:
    """Bayer 4×4 ordered dither before 8-bit quantize — kills banding without heavy grain."""
    bayer = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]],
                      dtype=np.float32) + 0.5) / 16.0 - 0.5
    h, w = arr.shape[:2]
    tile = np.tile(bayer, (h // 4 + 1, w // 4 + 1))[:h, :w]
    return np.clip(arr + tile[..., None] / 255.0 * 1.2, 0.0, 1.0)


def to_image(arr: np.ndarray, mode: str = "RGB", dither: bool = True) -> Image.Image:
    a = np.clip(arr.astype(np.float32), 0.0, 1.0)
    if dither:
        a = ordered_dither(a)
    return Image.fromarray((a * 255.0 + 0.5).astype(np.uint8), mode)


def filmic_tonemap(a: np.ndarray, shoulder: float = 0.85) -> np.ndarray:
    """ACES-inspired soft shoulder — prevents blown bloom/glow whites."""
    a = np.clip(a, 0.0, None)
    # Simple Reinhard-ish with shoulder control
    return a * (1.0 + a / (shoulder * shoulder)) / (1.0 + a)


def luminance(a: np.ndarray) -> np.ndarray:
    return a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722


def smoothstep(e0: float, e1: float, x):
    d = np.asarray(e1, dtype=np.float32) - np.asarray(e0, dtype=np.float32)
    d = np.where(np.abs(d) < 1e-6, 1e-6, d)
    t = np.clip((x - e0) / d, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def sobel(g: np.ndarray) -> np.ndarray:
    """Gradient magnitude of a 2-D float array (roughly 0..1.4 for 0..1 input)."""
    p = np.pad(g, 1, mode="edge")
    gx = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[1:-1, :-2] + p[2:, :-2])
    gy = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[:-2, 1:-1] + p[:-2, 2:])
    return np.hypot(gx, gy) / 4.0


def blur_array(a: np.ndarray, radius: float) -> np.ndarray:
    """Gaussian blur of a float RGB array via Pillow (done at half size for speed)."""
    h, w = a.shape[:2]
    small = to_image(a).resize((max(1, w // 2), max(1, h // 2)), Image.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(max(0.5, radius / 2.0)))
    return to_array(small.resize((w, h), Image.BILINEAR))


def halftone_mask(lum: np.ndarray, cell: float) -> np.ndarray:
    """Manga screentone: 45-degree dot grid whose dots grow as tones get darker (0..1 ink)."""
    h, w = lum.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = (xx + yy) * 0.70710678 / cell
    v = (xx - yy) * 0.70710678 / cell
    du, dv = u - np.floor(u) - 0.5, v - np.floor(v) - 0.5
    dist = np.sqrt(du * du + dv * dv)                 # 0 at dot centre, ~0.707 at corner
    radius = np.sqrt(np.clip(1.0 - lum, 0, 1)) * 0.62
    return smoothstep(radius + 0.06, radius - 0.06, dist) * smoothstep(0.55, 0.18, lum)


# ----------------------------------------------------------------------------- engine
class StyleEngine:
    def __init__(self, style: dict | str | None = None, seed: int = 0):
        self.style = style if isinstance(style, dict) else load_style(style)
        self.seed = int(seed)
        self._vignette_cache: dict = {}

    @property
    def name(self) -> str:
        return self.style.get("name", "custom")

    # -- static look -------------------------------------------------------------------------
    def edge_mask(self, rgb: np.ndarray, alpha: np.ndarray | None = None) -> np.ndarray:
        sz = self.style["stylization"]
        g = luminance(rgb)
        g = np.asarray(Image.fromarray((g * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8)),
                       dtype=np.float32) / 255.0
        e = sobel(g)
        if alpha is not None:
            e = np.maximum(e, sobel(alpha) * 1.5)
        thr = float(sz.get("edge_threshold", 0.18))
        mask = smoothstep(thr * 0.6, thr * 1.4, e)
        t = int(sz.get("edge_thickness", 1))
        if t > 1:
            m = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * (t // 2) + 1))
            mask = np.asarray(m, dtype=np.float32) / 255.0
        if alpha is not None:
            mask = mask * alpha
        return mask

    def grade(self, img: Image.Image) -> Image.Image:
        """Apply the full static look. RGBA layers keep their alpha (and get outlined)."""
        g, sz, at = self.style["grading"], self.style["stylization"], self.style["atmosphere"]
        alpha = None
        if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
            img = img.convert("RGBA")
            alpha = np.asarray(img.getchannel("A"), dtype=np.float32) / 255.0
        rgb_img = img.convert("RGB")
        if g.get("smooth"):
            rgb_img = rgb_img.filter(ImageFilter.MedianFilter(3))
        a = to_array(rgb_img)

        edge_amt, rim_amt = float(sz["edge_strength"]), float(sz["rim_strength"])
        edges = self.edge_mask(a, alpha) if (edge_amt > 0 or rim_amt > 0) else None

        # tone: brightness, contrast, saturation, warmth, tint, gamma
        a = a * float(g["brightness"])
        a = (a - 0.5) * float(g["contrast"]) + 0.5
        lum = luminance(a)[..., None]
        a = lum + (a - lum) * float(g["saturation"])
        w = float(g["warmth"])
        if w:
            a = a + np.array([w, w * 0.3, -w], np.float32)
        a = a * np.array(g["tint_rgb"], np.float32)
        a = np.clip(a, 0.0, 1.0)
        gamma = float(g["gamma"])
        if abs(gamma - 1.0) > 1e-3:
            a = a ** gamma

        # split toning
        lum = luminance(a)
        s_str = float(g["shadow_tint_strength"])
        if s_str > 0:
            k = (((1.0 - lum) ** 2) * s_str)[..., None]
            a = a * (1 - k) + np.array(g["shadow_tint"], np.float32) * k
        h_str = float(g["highlight_tint_strength"])
        if h_str > 0:
            k = ((lum ** 3) * h_str)[..., None]
            a = a * (1 - k) + np.array(g["highlight_tint"], np.float32) * k

        # soft cel posterize (luminance bands, hue preserved)
        n, mix = int(sz.get("posterize_levels") or 0), float(sz.get("posterize_mix", 0.5))
        if n >= 2 and mix > 0:
            lum = luminance(a) + 1e-4
            x = lum * n
            k = np.floor(x)
            lq = (k + smoothstep(0.3, 0.7, x - k)) / n
            ratio = np.clip(lq / lum, 0.0, 3.0)[..., None]
            a = a * (1 - mix) + np.clip(a * ratio, 0, 1) * mix

        # halftone screentone in the shadows
        ht = float(sz.get("halftone_intensity", 0))
        if ht > 0:
            cell = max(3.0, float(sz.get("halftone_cell", 6)) * a.shape[1] / 1280.0)
            dots = halftone_mask(luminance(a), cell)[..., None] * ht
            a = a * (1 - dots) + np.array(sz["edge_color"], np.float32) * dots

        # rim light on bright edges
        if edges is not None and rim_amt > 0:
            rim = (edges * smoothstep(0.5, 0.9, luminance(a)) * rim_amt)[..., None]
            a = a + rim * np.array(sz["rim_color"], np.float32)

        # ink lines
        if edges is not None and edge_amt > 0:
            k = (edges * edge_amt)[..., None]
            a = a * (1 - k) + np.array(sz["edge_color"], np.float32) * k

        # Selective warm halation / bloom on high-luminance edges
        bloom = float(at.get("bloom_glow", 0))
        if bloom > 0:
            a = np.clip(a, 0, 1)
            lum = luminance(a)
            bright = a * smoothstep(float(at["bloom_threshold"]), 1.0, lum)[..., None]
            glow = blur_array(bright, float(at["bloom_radius"]) * a.shape[1] / 1280.0 + 2) * bloom
            # Warm red-orange halation bias
            warm = np.array([1.05, 0.92, 0.78], np.float32)
            glow = glow * warm
            a = 1.0 - (1.0 - a) * (1.0 - np.clip(glow, 0, 1))
            a = filmic_tonemap(a)

        # Preserve ink lines after blur/bloom
        if edges is not None and edge_amt > 0:
            k = (edges * edge_amt * 0.85)[..., None]
            a = a * (1 - k) + np.array(sz["edge_color"], np.float32) * k

        out = to_image(a)
        if alpha is not None:
            out.putalpha(Image.fromarray((alpha * 255 + 0.5).astype(np.uint8)))
        return out

    # -- per-frame finish --------------------------------------------------------------------
    def _vignette(self, h: int, w: int) -> np.ndarray | None:
        at = self.style["atmosphere"]
        strength = float(at.get("vignette_strength", 0))
        if strength <= 0:
            return None
        if (h, w) not in self._vignette_cache:
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            x = (xx / max(w - 1, 1)) * 2 - 1
            y = (yy / max(h - 1, 1)) * 2 - 1
            r = np.sqrt(x * x + y * y) / np.sqrt(2.0)
            lo = 1.0 - float(at.get("vignette_softness", 0.6))
            self._vignette_cache[(h, w)] = (1.0 - strength * smoothstep(lo, 1.1, r)).astype(np.float32)
        return self._vignette_cache[(h, w)]

    def _grain(self, h: int, w: int, frame_index: int) -> np.ndarray:
        """Animated film grain from a small bank of precomputed noise fields, shifted per frame."""
        key = ("grain", h, w)
        if key not in self._vignette_cache:
            rng = np.random.default_rng(self.seed + 99)
            bank = []
            for _ in range(4):
                n = rng.standard_normal((max(1, h // 2), max(1, w // 2))).astype(np.float32)
                bank.append(np.asarray(Image.fromarray(n, "F").resize((w, h), Image.BILINEAR), dtype=np.float32))
            self._vignette_cache[key] = bank
        bank = self._vignette_cache[key]
        rng = np.random.default_rng(self.seed * 1_000_003 + frame_index)
        dy, dx = int(rng.integers(0, h)), int(rng.integers(0, w))
        n = bank[frame_index % len(bank)]
        return np.roll(np.roll(n, dy, axis=0), dx, axis=1) * (1.0 if frame_index % 2 else -1.0)

    def finish(self, frame: Image.Image, frame_index: int = 0) -> Image.Image:
        # Soft monochromatic organic grain (overlay blend); defaults stay low
        grain = min(float(self.style["stylization"].get("grain_amount", 0)), 0.045)
        vig = self._vignette(frame.height, frame.width)
        if vig is None and grain <= 0:
            return frame
        a = np.asarray(frame.convert("RGB"), dtype=np.float32) / 255.0
        h, w = a.shape[:2]
        if vig is not None:
            a = a * vig[..., None]
        if grain > 0:
            n = self._grain(h, w, frame_index)
            # Overlay blend of mono grain (softer than additive)
            g = 0.5 + n * grain * 0.55
            g = np.clip(g, 0.0, 1.0)[..., None]
            a = np.where(a < 0.5, 2 * a * g, 1 - 2 * (1 - a) * (1 - g))
        return to_image(a)
