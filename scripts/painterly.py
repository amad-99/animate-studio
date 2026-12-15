"""Studio-grade offline painterly scenes — Ghibli/TOHO skies, god-rays, water, silhouettes.

Never draws raw geometric placeholder blobs as the main scene.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from scripts.style_engine import filmic_tonemap, to_image, to_array


SKY_PALETTES = {
    "dawn": [(28, 36, 72), (90, 110, 160), (255, 180, 140), (255, 220, 180)],
    "day": [(110, 170, 230), (160, 200, 240), (210, 230, 250), (245, 248, 252)],
    "golden-hour": [(40, 50, 90), (255, 120, 70), (255, 180, 90), (255, 230, 170)],
    "sunset": [(20, 24, 60), (120, 50, 100), (255, 90, 50), (255, 200, 120)],
    "twilight": [(12, 16, 40), (40, 50, 100), (90, 80, 140), (180, 140, 160)],
    "night": [(4, 6, 18), (12, 18, 40), (30, 40, 70), (50, 60, 90)],
}


def _vert_gradient(h, w, stops):
    """stops: list of (y01, rgb) sorted."""
    yy = np.linspace(0, 1, h, dtype=np.float32)
    col = np.zeros((h, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        y0, c0 = stops[i]
        y1, c1 = stops[i + 1]
        if y1 <= y0:
            continue
        c0a = np.array(c0, np.float32) / 255.0
        c1a = np.array(c1, np.float32) / 255.0
        t = np.clip((yy - y0) / max(y1 - y0, 1e-6), 0, 1)[:, None]
        m = ((yy >= y0) & (yy <= y1))[:, None]
        blend = c0a + (c1a - c0a) * t
        col = np.where(m, blend, col)
    return np.broadcast_to(col[:, None, :], (h, w, 3)).copy()


def paint_sky(size, time_of_day: str = "golden-hour", seed: int = 0) -> np.ndarray:
    w, h = size
    pal = SKY_PALETTES.get(time_of_day, SKY_PALETTES["day"])
    stops = [(0.0, pal[0]), (0.35, pal[1]), (0.7, pal[2]), (1.0, pal[3])]
    sky = _vert_gradient(h, w, stops)
    # Soft watercolor cloud blobs
    rng = np.random.default_rng(seed + 3)
    clouds = np.zeros((h, w), dtype=np.float32)
    n = 7 if time_of_day != "night" else 3
    for _ in range(n):
        cx = rng.uniform(0.1, 0.9) * w
        cy = rng.uniform(0.05, 0.45) * h
        rx = rng.uniform(0.12, 0.28) * w
        ry = rx * rng.uniform(0.25, 0.45)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
        clouds = np.maximum(clouds, np.clip(1.0 - d, 0, 1) ** 1.8)
    # Blur clouds
    cimg = Image.fromarray((clouds * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(max(4, w // 80)))
    clouds = np.asarray(cimg, dtype=np.float32) / 255.0
    white = np.array([0.95, 0.94, 0.92], np.float32)
    if time_of_day in ("sunset", "golden-hour"):
        white = np.array([1.0, 0.85, 0.7], np.float32)
    elif time_of_day == "night":
        white = np.array([0.35, 0.4, 0.55], np.float32)
        # Stars
        stars = rng.random((h, w)) > 0.998
        sky[stars] = np.array([0.9, 0.92, 1.0], np.float32)
    sky = sky * (1 - clouds[..., None] * 0.55) + white * clouds[..., None] * 0.55
    return np.clip(sky, 0, 1)


def paint_mountains(size, sky, seed: int = 0, color=(60, 80, 100)) -> np.ndarray:
    w, h = size
    rng = np.random.default_rng(seed + 9)
    xs = np.linspace(0, w, 24)
    ys = h * (0.55 + 0.12 * np.sin(xs / w * math.tau * 2 + rng.uniform(0, 3)))
    ys += rng.normal(0, h * 0.02, len(xs))
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    pts = [(0, h)] + list(zip(xs, ys)) + [(w, h)]
    d.polygon(pts, fill=255)
    m = np.asarray(mask, dtype=np.float32) / 255.0
    m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2)),
                   dtype=np.float32) / 255.0
    col = np.array(color, np.float32) / 255.0
    # Atmospheric perspective — fade toward sky
    fade = np.linspace(0.35, 1.0, h, dtype=np.float32)[:, None]
    layer = col * fade[..., None]
    return sky * (1 - m[..., None] * 0.92) + layer * m[..., None] * 0.92


def paint_meadow(size, base, seed: int = 0) -> np.ndarray:
    w, h = size
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    grass_lo = np.array([0.22, 0.42, 0.22], np.float32)
    grass_hi = np.array([0.45, 0.7, 0.35], np.float32)
    field = grass_lo + (grass_hi - grass_lo) * yy
    soft = np.clip((yy - 0.55) / 0.08, 0, 1)
    out = base * (1 - soft) + np.broadcast_to(field, base.shape) * soft
    # Foreground grass blades (subtle)
    rng = np.random.default_rng(seed + 21)
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for _ in range(int(80 * w / 1280)):
        x = rng.uniform(0, w)
        y0 = rng.uniform(0.7, 0.98) * h
        hgt = rng.uniform(8, 28) * h / 720
        col = (int(rng.uniform(40, 90)), int(rng.uniform(100, 160)), int(rng.uniform(40, 80)),
               int(rng.uniform(100, 180)))
        d.line([(x, y0), (x + rng.uniform(-4, 4), y0 - hgt)], fill=col, width=1)
    img = to_image(out).convert("RGBA")
    img = Image.alpha_composite(img, overlay)
    return to_array(img.convert("RGB"))


def god_rays(arr: np.ndarray, origin=(0.75, 0.12), strength: float = 0.35, seed: int = 0) -> np.ndarray:
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ox, oy = origin[0] * w, origin[1] * h
    ang = np.arctan2(yy - oy, xx - ox)
    dist = np.hypot(xx - ox, yy - oy) / (math.hypot(w, h) + 1e-6)
    rng = np.random.default_rng(seed + 4)
    table = rng.uniform(0.15, 1.0, 64) ** 2
    idx = ((ang - ang.min()) / max(np.ptp(ang), 1e-6) * 63).astype(int)
    rays = table[idx] * np.clip(1.1 - dist * 1.2, 0, 1) * strength
    rays = np.asarray(Image.fromarray((rays * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(3, w // 100))), dtype=np.float32) / 255.0
    warm = np.array([1.0, 0.92, 0.75], np.float32)
    glow = rays[..., None] * warm
    out = 1.0 - (1.0 - arr) * (1.0 - glow * 0.55)
    return filmic_tonemap(np.clip(out, 0, 1.5))


def water_shimmer(arr: np.ndarray, t: float, band=(0.72, 0.95), strength: float = 0.08) -> np.ndarray:
    h, w = arr.shape[:2]
    y0, y1 = int(band[0] * h), int(band[1] * h)
    if y1 <= y0:
        return arr
    out = arr.copy()
    strip = out[y0:y1].copy()
    yy = np.arange(y1 - y0, dtype=np.float32)[:, None]
    xx = np.arange(w, dtype=np.float32)[None, :]
    shift = (np.sin(xx * 0.04 + t * 2.2 + yy * 0.08) * strength * w * 0.01).astype(np.int32)
    for row in range(strip.shape[0]):
        strip[row] = np.roll(strip[row], int(shift[row, 0]), axis=0)
    # Specular sparkles
    spark = (np.sin(xx * 0.2 + t * 5) * np.sin(yy * 0.3 - t * 3) > 0.92).astype(np.float32)
    strip = strip + spark[..., None] * 0.15
    out[y0:y1] = np.clip(strip, 0, 1)
    return out


def wind_sway_mesh(img: Image.Image, t: float, amp: float = 2.5, band_top: float = 0.55) -> Image.Image:
    """Displace lower portion (grass/foliage) with a travelling sine."""
    w, h = img.size
    amp = amp * w / 1280
    mesh = []
    gx, gy = 12, 8
    for j in range(gy):
        for i in range(gx):
            x0 = int(i * w / gx)
            y0 = int(j * h / gy)
            x1 = int((i + 1) * w / gx)
            y1 = int((j + 1) * h / gy)
            cy = (y0 + y1) / 2 / max(h, 1)
            sway = math.sin(t * 1.4 + i * 0.4) * amp * max(0.0, (cy - band_top) / max(1 - band_top, 0.01))
            def p(x, y, s=sway):
                return int(x + s), int(y)
            mesh.append(((x0, y0, x1, y1), (*p(x0, y0), *p(x0, y1), *p(x1, y1), *p(x1, y0))))
    return img.transform(img.size, Image.MESH, mesh, Image.BILINEAR)


def cel_silhouette(size, pose: str = "standing", rim=(255, 220, 180), fill=(30, 28, 40),
                   seed: int = 0) -> Image.Image:
    """Clean layered cel-shaded character cutout (not stick figures)."""
    w, h = size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = w * 0.5, h * 0.62
    s = min(w, h) * 0.22
    # Body
    d.ellipse([cx - s * 0.35, cy - s * 1.1, cx + s * 0.35, cy + s * 0.2], fill=(*fill, 230))
    # Head
    d.ellipse([cx - s * 0.28, cy - s * 1.55, cx + s * 0.28, cy - s * 0.95], fill=(*fill, 240))
    # Soft rim light via offset
    rim_l = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(rim_l)
    off = max(2, int(s * 0.04))
    dr.ellipse([cx - s * 0.28 + off, cy - s * 1.55, cx + s * 0.28 + off, cy - s * 0.95], fill=(*rim, 90))
    dr.ellipse([cx - s * 0.35 + off, cy - s * 1.1, cx + s * 0.35 + off, cy + s * 0.2], fill=(*rim, 70))
    out = Image.alpha_composite(rim_l, layer)
    return out.filter(ImageFilter.GaussianBlur(0.6))


def lens_bokeh(arr: np.ndarray, t: float, strength: float = 0.2, seed: int = 0) -> np.ndarray:
    if strength <= 0.02:
        return arr
    h, w = arr.shape[:2]
    rng = np.random.default_rng(seed + 8)
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for _ in range(int(12 * strength * 5)):
        x = rng.uniform(0, w)
        y = rng.uniform(0.55, 1.0) * h
        r = rng.uniform(4, 18) * w / 1280
        a = int(rng.uniform(30, 90) * strength)
        col = (255, 230, 180, a)
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    base = to_image(arr).convert("RGBA")
    return to_array(Image.alpha_composite(base, overlay).convert("RGB"))


def render_landscape(size, time_of_day: str = "golden-hour", setting: str = "field",
                     t: float = 0.0, seed: int = 0, figure: bool = False) -> Image.Image:
    """Full painterly offline frame for a landscape scene."""
    sky = paint_sky(size, time_of_day, seed)
    if setting in ("mountains", "field", "sakura", "forest"):
        sky = paint_mountains(size, sky, seed, color=(70, 90, 110) if time_of_day != "night" else (25, 30, 50))
    if setting in ("field", "sakura", "forest"):
        sky = paint_meadow(size, sky, seed)
    if setting == "ocean":
        sky = water_shimmer(sky, t, band=(0.55, 1.0), strength=0.1)
    if time_of_day in ("golden-hour", "sunset", "dawn"):
        sky = god_rays(sky, origin=(0.78, 0.1), strength=0.4, seed=seed)
    sky = lens_bokeh(sky, t, strength=0.15 if time_of_day != "night" else 0.05, seed=seed)
    img = to_image(np.clip(sky, 0, 1))
    img = wind_sway_mesh(img, t, amp=2.0 if setting != "ocean" else 0.5)
    if figure:
        sil = cel_silhouette(size, seed=seed)
        img = Image.alpha_composite(img.convert("RGBA"), sil).convert("RGB")
    return img
