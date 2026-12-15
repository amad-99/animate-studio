"""Manga-to-anime colorization: fal/cloud hook + offline duotone/cel tint fallback."""
from __future__ import annotations

import base64
import io
import json
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

from scripts.cache import AssetCache
from scripts.config import get_config


# Flat cel palettes by style mood
PALETTES = {
    "sakuga-jjk": {
        "shadow": (28, 22, 48),
        "mid": (90, 78, 140),
        "lit": (240, 220, 200),
        "accent": (120, 220, 255),
        "skin": (232, 186, 158),
    },
    "sakuga-onepiece": {
        "shadow": (20, 40, 70),
        "mid": (60, 110, 180),
        "lit": (255, 236, 200),
        "accent": (255, 90, 60),
        "skin": (240, 198, 160),
    },
    "default": {
        "shadow": (30, 28, 40),
        "mid": (100, 110, 140),
        "lit": (245, 235, 220),
        "accent": (255, 160, 80),
        "skin": (235, 190, 165),
    },
}


def is_grayscale(img: Image.Image, tol: float = 8.0) -> bool:
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    return float(np.abs(arr[:, :, 0] - arr[:, :, 1]).mean() + np.abs(arr[:, :, 1] - arr[:, :, 2]).mean()) < tol


def offline_colorize(img: Image.Image, style: str = "sakuga-jjk") -> Image.Image:
    """Duotone / hard-shadow cel tint — readable anime keyframe without an API."""
    pal = PALETTES.get(style, PALETTES["default"])
    g = np.asarray(ImageOps.autocontrast(img.convert("L")), dtype=np.float32) / 255.0
    # Three-band cel: shadow / mid / lit
    out = np.zeros((*g.shape, 3), dtype=np.float32)
    shadow = np.array(pal["shadow"], dtype=np.float32)
    mid = np.array(pal["mid"], dtype=np.float32)
    lit = np.array(pal["lit"], dtype=np.float32)
    # Soft bands
    t0, t1 = 0.28, 0.62
    w_s = np.clip((t0 - g) / t0, 0, 1)
    w_l = np.clip((g - t1) / (1 - t1), 0, 1)
    w_m = 1.0 - w_s - w_l
    out = w_s[..., None] * shadow + w_m[..., None] * mid + w_l[..., None] * lit
    # Keep ink lines dark
    ink = g < 0.18
    out[ink] = out[ink] * 0.15
    # Accent on bright specular-ish peaks
    peak = g > 0.92
    accent = np.array(pal["accent"], dtype=np.float32)
    out[peak] = 0.55 * out[peak] + 0.45 * accent
    result = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    # Mild chroma pop
    result = ImageEnhance.Color(result).enhance(1.15)
    result = ImageEnhance.Contrast(result).enhance(1.08)
    # Composite original ink edges on top for crispness
    edges = ImageOps.autocontrast(img.convert("L"))
    edges = ImageOps.invert(edges).point(lambda v: 255 if v > 200 else 0)
    ink_layer = Image.new("RGB", result.size, (15, 12, 20))
    result = Image.composite(ink_layer, result, edges)
    return result


def cloud_colorize(img: Image.Image, style: str = "sakuga-jjk") -> Image.Image | None:
    cfg = get_config()
    url = cfg.anime_colorize_api_url
    # fal image-to-image style endpoint if only FAL_KEY is set (optional)
    if not url and cfg.fal_key:
        # Prefer explicit colorize URL; without it, skip cloud and use offline
        return None
    if not url:
        return None
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG")
    payload = json.dumps({
        "image": base64.b64encode(buf.getvalue()).decode(),
        "prompt": (f"flat color cel-shaded anime keyframe, hard shadows, {style}, "
                   "clean lineart, vivid colors, no text, no speech bubbles"),
        "style": style,
    }).encode()
    req = urllib.request.Request(url, data=payload, method="POST",
                                 headers={"Content-Type": "application/json"})
    if cfg.fal_key:
        req.add_header("Authorization", f"Key {cfg.fal_key}")
    try:
        with urllib.request.urlopen(req, timeout=cfg.anime_api_timeout) as r:
            body = r.read()
        data = json.loads(body.decode())
        b64 = data.get("image") or data.get("b64_json")
        u = data.get("url")
        if u and isinstance(u, str) and u.startswith("http"):
            with urllib.request.urlopen(u, timeout=cfg.anime_api_timeout) as r2:
                return Image.open(io.BytesIO(r2.read())).convert("RGB")
        if not b64:
            return None
        if b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    except Exception:  # noqa: BLE001
        return None


def colorize(img: Image.Image, style: str = "sakuga-jjk", force: bool = False,
             use_cloud: bool = True) -> Image.Image:
    if not force and not is_grayscale(img):
        return img.convert("RGB")
    cache = AssetCache("colorize")
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG")
    key = cache.key(style, "v1", file=None)
    # hash pixels
    import hashlib
    key = hashlib.sha256(buf.getvalue() + style.encode()).hexdigest()[:24]
    hit = cache.get(key, ".png")
    if hit:
        return Image.open(hit).convert("RGB")
    out = cloud_colorize(img, style) if use_cloud else None
    if out is None:
        out = offline_colorize(img, style)
    out_path = cache.path(key, ".png")
    out.save(out_path)
    cache.meta_path(key).write_text(json.dumps({"style": style, "cloud": use_cloud}), encoding="utf-8")
    return out


def colorize_to_file(src, dest, style: str = "sakuga-jjk", **kwargs) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGB") if not isinstance(src, Image.Image) else src
    colorize(img, style=style, **kwargs).save(dest)
    return dest
