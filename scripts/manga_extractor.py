"""Manga page extraction: OpenCV contour/gutter detection + aspect normalizer.

Wraps and upgrades the XY-cut detector in ``manga_sequencer`` with an OpenCV path
when available, RTL/LTR sorting, and smart pad/crop to anime aspect ratios.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from scripts.manga_sequencer import analyze_panel, detect_panels, panel_motion

ASPECTS = {
    "16:9": 16 / 9,
    "9:16": 9 / 16,
    "2.39:1": 2.39,
    "1:1": 1.0,
    "4:3": 4 / 3,
    "21:9": 21 / 9,
}


def _cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        return None


def detect_panels_cv(page: Image.Image, rtl: bool = True, min_area: float = 0.015):
    """OpenCV gutter + contour panel detection; falls back to XY-cut."""
    cv2 = _cv2()
    if cv2 is None:
        return detect_panels(page, rtl=rtl, min_area=min_area)

    rgb = np.asarray(page.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    H, W = gray.shape
    border = np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])
    bg = int(np.median(border))
    # content = away from page background
    diff = cv2.absdiff(gray, np.full_like(gray, bg))
    _, thr = cv2.threshold(diff, 28, 255, cv2.THRESH_BINARY)
    thr = cv2.morphologyEx(thr, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=2)
    # Prefer margin-connected gutters via flood on inverted content
    inv = 255 - thr
    flood = inv.copy()
    mask = np.zeros((H + 2, W + 2), np.uint8)
    cv2.floodFill(flood, mask, (0, 0), 64)
    gutter = flood == 64
    # Row/col projection on non-gutter content
    content = ~gutter & (thr > 0)
    # Fall back if OpenCV found almost nothing
    if content.mean() < 0.01:
        return detect_panels(page, rtl=rtl, min_area=min_area)

    from scripts.manga_sequencer import _xy_cut
    boxes = _xy_cut(content, rtl, gutter_ink=0.02, min_gap=max(3, int(min(W, H) * 0.006)),
                    min_area=min_area)
    if len(boxes) <= 1:
        # Contour fallback: external rectangles of large blobs
        contours, _ = cv2.findContours(thr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        boxes = []
        min_px = min_area * W * H
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if w * h < min_px or w < W * 0.05 or h < H * 0.03:
                continue
            boxes.append((x, y, x + w, y + h))
        boxes = sort_reading_order(boxes, rtl=rtl)
    return boxes or detect_panels(page, rtl=rtl, min_area=min_area)


def sort_reading_order(boxes, rtl: bool = True, row_tol: float = 0.08):
    """Japanese manga: right-to-left, top-to-bottom. Western: LTR."""
    if not boxes:
        return []
    heights = [b[3] - b[1] for b in boxes]
    med_h = float(np.median(heights)) or 1.0
    # Cluster into rows by vertical center
    items = sorted(boxes, key=lambda b: (b[1] + b[3]) / 2)
    rows: list[list] = []
    for b in items:
        cy = (b[1] + b[3]) / 2
        if not rows:
            rows.append([b])
            continue
        prev_cy = np.mean([(x[1] + x[3]) / 2 for x in rows[-1]])
        if abs(cy - prev_cy) < med_h * row_tol * 4:
            rows[-1].append(b)
        else:
            rows.append([b])
    ordered = []
    for row in rows:
        row.sort(key=lambda b: (b[0] + b[2]) / 2, reverse=rtl)
        ordered.extend(row)
    return ordered


def _saliency_focus(panel: Image.Image) -> tuple[float, float]:
    """Edge/saliency-guided focus — bias upward so heads/faces stay in frame."""
    from scripts.manga_sequencer import analyze_panel
    focus, _ = analyze_panel(panel)
    # Prefer upper third slightly (faces sit high in manga panels)
    fy = min(focus[1], 0.42)
    return focus[0], fy


def normalize_aspect(panel: Image.Image, aspect: str = "16:9", mode: str = "smart",
                     focus=(0.5, 0.45), out_size=None) -> Image.Image:
    """Pad or smart-crop to a target anime aspect without cutting off heads."""
    ratio = ASPECTS.get(aspect, 16 / 9)
    pw, ph = panel.size
    if out_size:
        tw, th = out_size
    else:
        if ratio >= 1:
            tw = max(pw, int(ph * ratio))
            th = int(tw / ratio)
        else:
            th = max(ph, int(pw / ratio))
            tw = int(th * ratio)
    tw, th = max(2, tw // 2 * 2), max(2, th // 2 * 2)
    target_r = tw / th
    panel_r = pw / ph

    img = panel.convert("RGB")
    # Default to pad when crop would be aggressive — preserves heads/bleed
    if mode == "pad" or abs(panel_r - target_r) < 0.12 or mode == "smart":
        if abs(panel_r - target_r) < 0.12 or mode == "pad" or panel_r < target_r * 1.35:
            fitted = ImageOps.contain(img, (tw, th), Image.LANCZOS)
            canvas = Image.new("RGB", (tw, th), (243, 240, 232))
            canvas.paste(fitted, ((tw - fitted.width) // 2, (th - fitted.height) // 2))
            # Soft bleed margin
            return canvas

    fx, fy = _saliency_focus(panel) if focus == (0.5, 0.45) else focus
    if panel_r > target_r:
        new_w = int(ph * target_r)
        cx = int(fx * pw)
        x0 = min(max(cx - new_w // 2, 0), pw - new_w)
        crop = img.crop((x0, 0, x0 + new_w, ph))
    else:
        new_h = int(pw / target_r)
        cy = int(fy * ph)
        # Keep top of panel when possible (heads)
        y0 = min(max(cy - int(new_h * 0.4), 0), ph - new_h)
        crop = img.crop((0, y0, pw, y0 + new_h))
    return crop.resize((tw, th), Image.LANCZOS)


def enhance_lineart(panel: Image.Image, denoise: bool = True) -> Image.Image:
    """Crisp ink cleanup: reduce halftone moiré and sharpen black lines (offline)."""
    cv2 = _cv2()
    arr = np.asarray(panel.convert("RGB"))
    if cv2 is None:
        from PIL import ImageFilter, ImageEnhance
        img = panel.convert("RGB")
        if denoise:
            img = img.filter(ImageFilter.MedianFilter(3))
        img = ImageEnhance.Sharpness(img).enhance(1.35)
        img = ImageEnhance.Contrast(img).enhance(1.12)
        return img

    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    if denoise:
        # Bilateral keeps edges; mild blur knocks screentone moiré
        gray = cv2.bilateralFilter(gray, 5, 40, 40)
        gray = cv2.fastNlMeansDenoising(gray, None, 4, 7, 21)
    # Unsharp for ink
    blur = cv2.GaussianBlur(gray, (0, 0), 1.2)
    sharp = cv2.addWeighted(gray, 1.45, blur, -0.45, 0)
    # Soft threshold toward ink
    edges = cv2.Canny(sharp, 60, 140)
    edges = cv2.dilate(edges, np.ones((2, 2), np.uint8), iterations=1)
    out = arr.copy()
    # Recombine: use sharpened luminance
    hsv = cv2.cvtColor(arr, cv2.COLOR_RGB2HSV).astype(np.float32)
    hsv[:, :, 2] = sharp.astype(np.float32)
    out = cv2.cvtColor(np.clip(hsv, 0, 255).astype(np.uint8), cv2.COLOR_HSV2RGB)
    # Reinforce dark lines
    mask = edges > 0
    out[mask] = (out[mask].astype(np.float32) * 0.35).astype(np.uint8)
    return Image.fromarray(out)


def extract_page(page_path, out_dir, rtl: bool = True, aspect: str = "16:9",
                 min_area: float = 0.015, enhance: bool = True, page_index: int = 0) -> list[dict]:
    """Slice one page into normalized panel images; return manifest entries."""
    page_path = Path(page_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    page = ImageOps.exif_transpose(Image.open(page_path)).convert("RGB")
    boxes = detect_panels_cv(page, rtl=rtl, min_area=min_area)
    boxes = sort_reading_order(boxes, rtl=rtl)
    entries = []
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        crop = page.crop((x0, y0, x1, y1))
        focus, energy = analyze_panel(crop)
        mo = panel_motion(crop)
        if enhance:
            crop = enhance_lineart(crop)
        norm = normalize_aspect(crop, aspect=aspect, focus=focus)
        pid = f"p{page_index + 1}-{i + 1}"
        ipath = out_dir / f"{pid}.png"
        norm.save(ipath)
        entries.append({
            "id": pid,
            "page": str(page_path.resolve()),
            "page_index": page_index,
            "box": [int(x0), int(y0), int(x1), int(y1)],
            "image": str(ipath.resolve()),
            "focus": [round(focus[0], 3), round(focus[1], 3)],
            "energy": round(float(energy), 3),
            "radial": mo.get("radial", 0.0),
            "mood": "action" if mo.get("radial", 0) >= 0.3 or energy >= 0.11 else (
                "dynamic" if energy >= 0.05 else "calm"),
        })
    return entries


def export_manifest(entries: list[dict], path, meta: dict | None = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"version": 2, **(meta or {}), "panels": entries}
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
