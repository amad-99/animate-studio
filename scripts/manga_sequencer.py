"""Engine 2: manga page -> panel sequence.

* Panel detection by recursive XY-cut on gutters (works for the usual white- or black-gutter
  page layouts), with right-to-left reading order by default.
* Smart crop: panels close to the output aspect are cover-cropped and zoomed toward their
  visual focus; tall or wide panels pan along their long axis; extreme shapes are fitted onto
  a blurred backdrop of themselves.
* Speed lines: radial manga focus lines on high-energy panels (or always / never).
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from scripts.ken_burns import CameraPath, KenBurns, prepare_source
from scripts.renderer import Clip
from scripts.style_engine import StyleEngine, smoothstep, sobel

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}


def _natural_key(p: Path):
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r"(\d+)", p.name)]


def collect_pages(inputs) -> list[Path]:
    pages: list[Path] = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            pages += sorted((f for f in p.iterdir() if f.suffix.lower() in IMAGE_EXTS), key=_natural_key)
        elif p.is_file():
            pages.append(p)
        else:
            raise FileNotFoundError(f"Manga page not found: {p}")
    if not pages:
        raise FileNotFoundError("No manga page images found in the given inputs")
    return pages


# ----------------------------------------------------------------------------- detection
def _segments(gutter: np.ndarray, min_gap: int):
    """Split an axis into content segments separated by gutter runs of length >= min_gap."""
    segs, start, i, n = [], None, 0, len(gutter)
    while i < n:
        if gutter[i]:
            j = i
            while j < n and gutter[j]:
                j += 1
            if j - i >= min_gap or i == 0 or j == n:
                if start is not None:
                    segs.append((start, i))
                    start = None
            elif start is None:
                start = i
            i = j
        else:
            if start is None:
                start = i
            i += 1
    if start is not None:
        segs.append((start, n))
    return segs


def detect_panels(page: Image.Image, rtl: bool = True, min_area: float = 0.015, tol: int = 28,
                  gutter_ink: float = 0.02):
    """Return panel boxes (x0, y0, x1, y1) in reading order.

    The gutter is the page-coloured area *connected to the page margin* (flood fill), so
    white space enclosed by panel borders stays part of its panel. A row/column then counts
    as gutter when at most ``gutter_ink`` of it is content, so stray strokes or sound effects
    crossing a gutter do not merge panels."""
    g = np.asarray(page.convert("L"), dtype=np.int16)
    H, W = g.shape
    border = np.concatenate([g[0], g[-1], g[:, 0], g[:, -1]])
    bg = int(np.median(border))
    ink = np.abs(g - bg) > tol
    # bg-like = 255, ink = 0; thicken ink by 1px to seal hairline gaps in panel borders
    bgmask = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3))
    padded = Image.new("L", (W + 2, H + 2), 255)
    padded.paste(bgmask, (1, 1))
    ImageDraw.floodfill(padded, (0, 0), 128, thresh=0)
    reach = np.asarray(padded, dtype=np.uint8)[1:-1, 1:-1] == 128
    min_gap = max(3, int(min(W, H) * 0.006))
    enclosed = _xy_cut(~reach, rtl, gutter_ink, min_gap, min_area)
    if len(enclosed) > 1:
        return enclosed
    # borderless art, or gutters walled off by crossing strokes: fall back to raw ink
    return _xy_cut(ink, rtl, gutter_ink, min_gap, min_area) or [(0, 0, W, H)]


def _xy_cut(content: np.ndarray, rtl: bool, gutter_ink: float, min_gap: int, min_area: float):
    """Recursive XY-cut of a boolean content mask into boxes in reading order."""
    H, W = content.shape
    boxes = []

    def trim(x0, y0, x1, y1):
        sub = content[y0:y1, x0:x1]
        rows = np.flatnonzero(sub.any(1))
        cols = np.flatnonzero(sub.any(0))
        if rows.size == 0 or cols.size == 0:
            return None
        return x0 + cols[0], y0 + rows[0], x0 + cols[-1] + 1, y0 + rows[-1] + 1

    def cut(box, depth=0):
        box = trim(*box)
        if box is None:
            return
        x0, y0, x1, y1 = box
        sub = content[y0:y1, x0:x1]
        if depth < 12:
            segs = _segments(sub.mean(1) <= gutter_ink, min_gap)
            if len(segs) > 1:
                for a, b in segs:
                    cut((x0, y0 + a, x1, y0 + b), depth + 1)
                return
            segs = _segments(sub.mean(0) <= gutter_ink, min_gap)
            if len(segs) > 1:
                for a, b in (reversed(segs) if rtl else segs):
                    cut((x0 + a, y0, x0 + b, y1), depth + 1)
                return
        boxes.append((int(x0), int(y0), int(x1), int(y1)))

    cut((0, 0, W, H))
    return [b for b in boxes if (b[2] - b[0]) * (b[3] - b[1]) >= min_area * W * H
            and (b[2] - b[0]) > W * 0.05 and (b[3] - b[1]) > H * 0.03]


def debug_panels(page: Image.Image, boxes) -> Image.Image:
    img = page.convert("RGB")
    d = ImageDraw.Draw(img)
    lw = max(3, img.width // 300)
    for i, (x0, y0, x1, y1) in enumerate(boxes, 1):
        d.rectangle([x0, y0, x1, y1], outline=(255, 40, 80), width=lw)
        d.rectangle([x0, y0, x0 + 18 * lw, y0 + 12 * lw], fill=(255, 40, 80))
        d.text((x0 + 3 * lw, y0 + 2 * lw), str(i), fill=(255, 255, 255))
    return img


# ----------------------------------------------------------------------------- analysis
def analyze_panel(img: Image.Image):
    """Return (focus (x, y) normalized, energy 0..1) from edge density."""
    small = ImageOps.contain(img.convert("L"), (256, 256))
    g = np.asarray(small, dtype=np.float32) / 255.0
    e = sobel(g)
    wgt = e ** 2
    tot = wgt.sum()
    h, w = g.shape
    if tot < 1e-6:
        return (0.5, 0.45), 0.0
    yy, xx = np.mgrid[0:h, 0:w]
    fx = float((wgt * xx).sum() / tot / max(w - 1, 1))
    fy = float((wgt * yy).sum() / tot / max(h - 1, 1))
    focus = (0.5 + (fx - 0.5) * 0.6, 0.45 + (fy - 0.45) * 0.6)
    energy = float((e > 0.25).mean())
    return focus, energy


def compose_panel(panel: Image.Image, out_size, rtl: bool = True):
    """Return (image, motion) adapted to the output aspect ratio."""
    w, h = out_size
    pw, ph = panel.size
    r = (pw / ph) / (w / h)
    if 0.7 <= r <= 1.45:
        return panel, "zoom-in"
    if 0.38 <= r < 0.7:
        return panel, "pan-down"
    if 1.45 < r <= 2.8:
        return panel, "pan-left" if rtl else "pan-right"
    # fit onto a blurred, darkened backdrop of itself
    oa = w / h
    if pw / ph > oa:
        cw = int(pw / 0.88)
        ch = int(cw / oa)
    else:
        ch = int(ph / 0.88)
        cw = int(ch * oa)
    bg = ImageOps.fit(panel.convert("RGB"), (cw, ch), Image.BILINEAR)
    bg = bg.filter(ImageFilter.GaussianBlur(max(4, cw // 40)))
    bg = Image.blend(bg, Image.new("RGB", bg.size, (12, 10, 18)), 0.5)
    shadow = Image.new("L", (cw, ch), 0)
    px, py = (cw - pw) // 2, (ch - ph) // 2
    off = max(4, cw // 120)
    ImageDraw.Draw(shadow).rectangle([px + off, py + off, px + pw + off, py + ph + off], fill=170)
    shadow = shadow.filter(ImageFilter.GaussianBlur(off * 2))
    bg.paste(Image.new("RGB", bg.size, (0, 0, 0)), (0, 0), shadow)
    border = max(2, pw // 160)
    bg.paste(Image.new("RGB", (pw + 2 * border, ph + 2 * border), (245, 242, 235)), (px - border, py - border))
    bg.paste(panel.convert("RGB"), (px, py))
    return bg, "zoom-in"


# ----------------------------------------------------------------------------- speed lines
class SpeedLines:
    def __init__(self, size, center=(0.5, 0.5), dark: bool = True, seed: int = 0, count: int = 110):
        self.w, self.h = size
        self.cx, self.cy = center[0] * self.w, center[1] * self.h
        self.color = (12, 10, 16) if dark else (250, 250, 255)
        self.seed, self.count = seed, count
        self.R = math.hypot(self.w, self.h) * 0.75

    def render(self, frame: Image.Image, t: float, strength: float = 1.0) -> Image.Image:
        if strength <= 0.01:
            return frame
        rng = np.random.default_rng(self.seed * 977 + int(t * 12))  # re-scribble 12x per second
        mask = Image.new("L", (self.w, self.h), 0)
        d = ImageDraw.Draw(mask)
        for _ in range(self.count):
            th = rng.uniform(0, 2 * math.pi)
            dth = rng.uniform(0.002, 0.011)
            rin = self.R * rng.uniform(0.42, 0.7)
            pts = [(self.cx + rin * math.cos(th), self.cy + rin * math.sin(th)),
                   (self.cx + self.R * 1.6 * math.cos(th - dth), self.cy + self.R * 1.6 * math.sin(th - dth)),
                   (self.cx + self.R * 1.6 * math.cos(th + dth), self.cy + self.R * 1.6 * math.sin(th + dth))]
            d.polygon(pts, fill=int(255 * rng.uniform(0.55, 0.95)))
        mask = mask.filter(ImageFilter.GaussianBlur(0.7))
        if strength < 1:
            mask = mask.point(lambda v: int(v * strength))
        frame = frame.convert("RGB")
        frame.paste(Image.new("RGB", frame.size, self.color), (0, 0), mask)
        return frame


# ----------------------------------------------------------------------------- sequencing
def build_clips(pages, size, engine: StyleEngine, rtl: bool = True, panel_duration: float | None = None,
                speed_lines: str | None = None, establish: bool = False, seed: int = 0,
                transition: str | None = None, min_area: float = 0.015, debug_dir: Path | None = None,
                total_duration: float | None = None):
    """Detect, order and animate every panel of every page. Returns a list of Clips.

    Pass 1 plans shots (detection, focus, energy, durations); pass 2 grades and animates.
    ``total_duration`` rescales every shot so the finished video has that length.
    """
    from scripts.renderer import log
    st = engine.style
    mg = st["manga"]
    hold = float(panel_duration or mg.get("panel_hold", 2.4))
    sl_mode = speed_lines or mg.get("speed_lines", "auto")
    thr = float(mg.get("action_threshold", 0.16))
    trans = transition or mg.get("transition", "crossfade")
    tdur = float(st["motion"].get("transition_duration", 0.6))
    fz = float(mg.get("focus_zoom", 1.15))

    # ---- pass 1: plan
    plan = []      # dicts: page, box|None, dur, focus, action, transition, tdur
    for pi, path in enumerate(pages):
        page = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        boxes = detect_panels(page, rtl=rtl, min_area=min_area)
        if debug_dir:
            Path(debug_dir).mkdir(parents=True, exist_ok=True)
            debug_panels(page, boxes).save(Path(debug_dir) / f"{Path(path).stem}_panels.png")
        log(f"  page {pi + 1}/{len(pages)} ({Path(path).name}): {len(boxes)} panel(s)")
        if establish and len(boxes) > 1:
            plan.append(dict(page=page, box=None, dur=1.8, focus=(0.5, 0.5), action=False,
                             transition="flash" if plan else "cut", tdur=0.3, name=f"page{pi + 1}"))
        page_area = page.width * page.height
        for bi, (x0, y0, x1, y1) in enumerate(boxes):
            focus, energy = analyze_panel(page.crop((x0, y0, x1, y1)))
            area = (x1 - x0) * (y1 - y0) / page_area
            tr = "cut" if not plan else ("flash" if (bi == 0 and pi > 0 and not establish) else trans)
            plan.append(dict(page=page, box=(x0, y0, x1, y1), dur=hold * (0.8 + min(area, 0.5) * 0.8),
                             focus=focus, action=sl_mode == "always" or (sl_mode == "auto" and energy >= thr),
                             transition=tr, tdur=0.4 if tr == "flash" else tdur, name=f"p{pi + 1}-{bi + 1}"))

    if total_duration:
        overlap = sum(min(p["tdur"], p["dur"] * 0.5) for p in plan[1:] if p["transition"] != "cut")
        k = (float(total_duration) + overlap) / max(sum(p["dur"] for p in plan), 1e-6)
        for p in plan:
            p["dur"] = max(0.6, p["dur"] * k)
        log(f"  panel timing scaled x{k:.2f} to fit {total_duration:.1f}s")

    # ---- pass 2: build
    clips: list[Clip] = []
    for n, p in enumerate(plan):
        dur = p["dur"]
        if p["box"] is None:                       # establishing shot of the whole page
            src, _ = compose_panel(p["page"], size, rtl)
            src = engine.grade(prepare_source(src, size, 1.1))
            kb = KenBurns(src, size, dur, "static", st, seed + n, parallax=0.0)
            clips.append(Clip(dur, kb.render, p["transition"], p["tdur"], name=p["name"]))
            continue
        panel = p["page"].crop(p["box"])
        focus, action = p["focus"], p["action"]
        src, motion = compose_panel(panel, size, rtl)
        if src is not panel:
            focus = (0.5, 0.5)
        src = engine.grade(prepare_source(src, size, fz + 0.05))
        path_ = None
        if motion == "zoom-in":
            path_ = CameraPath(1.0, fz, 0.5, 0.5, focus[0], focus[1], 0.0,
                               "ease_out" if action else st["motion"].get("ease", "ease_in_out"),
                               max(float(st["motion"].get("shake", 0)), 0.0025 if action else 0.0), motion)
        kb = KenBurns(src, size, dur, motion, st, seed + n, focus=focus, parallax=0.0, path=path_)
        render = kb.render
        if action:
            lum = float(np.asarray(panel.convert("L")).mean()) / 255
            sl = SpeedLines(size, (0.5 + (focus[0] - 0.5) * 0.4, 0.5 + (focus[1] - 0.5) * 0.4),
                            dark=lum > 0.45, seed=seed + n)

            def render(t, _kb=kb, _sl=sl, _d=dur):
                k = float(smoothstep(0.0, 0.35, t)) * (1 - 0.6 * float(smoothstep(_d * 0.6, _d, t)))
                return _sl.render(_kb.render(t), t, k * 0.85)

        clips.append(Clip(dur, render, p["transition"], p["tdur"], name=p["name"]))
    return clips
