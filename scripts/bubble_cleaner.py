"""Speech-bubble detection, optional OCR hook, and inpainting cleanup.

Offline path uses OpenCV Telea / Navier-Stokes. Optional ``ANIME_INPAINT_API_URL``
for cloud inpainting. Dialogue is captured before erase for subtitles / voice.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from scripts.cache import AssetCache
from scripts.config import get_config


def _cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        return None


def detect_bubbles(img: Image.Image, min_area_frac: float = 0.008, brightness: int = 210):
    """Detect high-brightness closed text bubbles and floating SFX lettering masks.

    Returns list of dicts: {box, mask (PIL L), area, kind}.
    """
    cv2 = _cv2()
    w, h = img.size
    arr = np.asarray(img.convert("RGB"))
    gray = np.asarray(img.convert("L"))
    results = []

    if cv2 is None:
        # Pillow fallback: bright blobs via threshold + connected regions (coarse)
        thr = (gray >= brightness).astype(np.uint8) * 255
        # Simple flood-label via scipy if available, else skip detailed masks
        try:
            from scipy import ndimage
            labeled, n = ndimage.label(thr > 0)
            for i in range(1, n + 1):
                ys, xs = np.where(labeled == i)
                if len(xs) < min_area_frac * w * h:
                    continue
                x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
                if (x1 - x0) < w * 0.05 or (y1 - y0) < h * 0.04:
                    continue
                # Prefer regions that are relatively empty inside (bubble-like)
                fill = thr[y0:y1, x0:x1].mean() / 255
                if fill < 0.45:
                    continue
                mask = Image.new("L", (w, h), 0)
                m = np.zeros((h, w), np.uint8)
                m[labeled == i] = 255
                mask = Image.fromarray(m)
                kind = "sfx" if fill < 0.7 else "bubble"
                results.append({"box": [x0, y0, x1, y1], "mask": mask, "area": int((labeled == i).sum()),
                                "kind": kind})
        except ImportError:
            pass
        return results

    # OpenCV path
    _, thr = cv2.threshold(gray, brightness, 255, cv2.THRESH_BINARY)
    thr = cv2.morphologyEx(thr, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    thr = cv2.morphologyEx(thr, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(thr, connectivity=8)
    min_area = min_area_frac * w * h
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < min_area or bw < w * 0.04 or bh < h * 0.03:
            continue
        if bw > w * 0.85 and bh > h * 0.85:
            continue  # whole-page paper
        # Circularity / fill heuristic: bubbles are bright and fairly compact
        roi = thr[y:y + bh, x:x + bw]
        fill = roi.mean() / 255.0
        if fill < 0.4:
            continue
        # Text-density filter: real bubbles have ink strokes inside; reject empty white eyes /
        # clothing highlights (bright but low edge density)
        gray_roi = gray[y:y + bh, x:x + bw]
        edges = cv2.Canny(gray_roi, 40, 120)
        edge_density = float((edges > 0).mean()) if edges.size else 0.0
        if edge_density < 0.02 and fill > 0.85:
            continue  # blank highlight / eye white
        if edge_density < 0.01:
            continue
        mask_arr = (labels == i).astype(np.uint8) * 255
        # Dilate slightly so ink edges are covered for inpaint
        mask_arr = cv2.dilate(mask_arr, np.ones((3, 3), np.uint8), iterations=2)
        mask = Image.fromarray(mask_arr)
        # Tall skinny bright regions → likely SFX lettering
        aspect = bw / max(bh, 1)
        kind = "sfx" if aspect < 0.45 or aspect > 2.8 else "bubble"
        results.append({"box": [int(x), int(y), int(x + bw), int(y + bh)], "mask": mask,
                        "area": int(area), "kind": kind, "edge_density": round(edge_density, 3)})
    return results


def extract_dialogue(img: Image.Image, bubbles: list[dict], hook=None) -> list[dict]:
    """Optional OCR / vision hook. Saves dialogue + speaker order before erase.

    ``hook(crop_image) -> str`` if provided; otherwise returns empty text placeholders
    with bounding boxes so a later vision step can fill them.
    """
    dialogue = []
    # Reading order: top-to-bottom, then right-to-left within a band
    ordered = sorted(bubbles, key=lambda b: (b["box"][1] // max(img.height // 8, 1), -b["box"][0]))
    for i, b in enumerate(ordered):
        if b.get("kind") == "sfx":
            continue
        x0, y0, x1, y1 = b["box"]
        crop = img.crop((x0, y0, x1, y1))
        text = ""
        if hook is not None:
            try:
                text = hook(crop) or ""
            except Exception:  # noqa: BLE001
                text = ""
        dialogue.append({
            "index": i,
            "box": b["box"],
            "text": text,
            "speaker": f"speaker_{i + 1}",
            "kind": b.get("kind", "bubble"),
        })
    return dialogue


def inpaint_local(img: Image.Image, mask: Image.Image, method: str = "telea") -> Image.Image:
    """Offline inpaint: OpenCV Telea / NS, or a soft paper-fill fallback."""
    cv2 = _cv2()
    arr = np.asarray(img.convert("RGB"))
    m = np.asarray(mask.convert("L"))
    m = (m > 32).astype(np.uint8) * 255
    if cv2 is not None and m.any():
        flag = cv2.INPAINT_TELEA if method != "ns" else cv2.INPAINT_NS
        out = cv2.inpaint(arr, m, 3, flag)
        return Image.fromarray(out)
    # Fallback: fill masked region with median paper color + slight noise
    paper = tuple(int(v) for v in np.median(arr.reshape(-1, 3), axis=0))
    out = img.convert("RGB").copy()
    soft = mask.filter(ImageFilter.GaussianBlur(2))
    fill = Image.new("RGB", img.size, paper)
    return Image.composite(fill, out, soft)


def inpaint_cloud(img: Image.Image, mask: Image.Image) -> Image.Image | None:
    """Optional cloud inpaint via ANIME_INPAINT_API_URL. Returns None on failure."""
    cfg = get_config()
    url = cfg.anime_inpaint_api_url
    if not url:
        return None
    import base64
    import io
    import urllib.request

    buf_i, buf_m = io.BytesIO(), io.BytesIO()
    img.convert("RGB").save(buf_i, "PNG")
    mask.convert("L").save(buf_m, "PNG")
    payload = json.dumps({
        "image": base64.b64encode(buf_i.getvalue()).decode(),
        "mask": base64.b64encode(buf_m.getvalue()).decode(),
    }).encode()
    req = urllib.request.Request(url, data=payload, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=cfg.anime_api_timeout) as r:
            body = r.read()
        data = json.loads(body.decode())
        b64 = data.get("image") or data.get("b64_json")
        if not b64:
            return None
        if b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    except Exception:  # noqa: BLE001
        return None


def clean_panel(img: Image.Image, erase_bubbles: bool = True, erase_sfx: bool = False,
                ocr_hook=None, method: str = "telea") -> tuple[Image.Image, list[dict], Image.Image]:
    """Detect → extract dialogue → inpaint. Returns (cleaned, dialogue, combined_mask)."""
    bubbles = detect_bubbles(img)
    dialogue = extract_dialogue(img, bubbles, hook=ocr_hook)
    mask = Image.new("L", img.size, 0)
    for b in bubbles:
        if b.get("kind") == "sfx" and not erase_sfx:
            continue
        if b.get("kind") == "bubble" and not erase_bubbles:
            continue
        mask = Image.composite(b["mask"], mask, b["mask"])
    if not erase_bubbles and not erase_sfx:
        return img.convert("RGB"), dialogue, mask
    if mask.getextrema() == (0, 0):
        return img.convert("RGB"), dialogue, mask
    cleaned = inpaint_cloud(img, mask)
    if cleaned is None:
        cleaned = inpaint_local(img, mask, method=method)
    return cleaned, dialogue, mask


def clean_and_save(img: Image.Image, out_path, **kwargs) -> dict:
    cleaned, dialogue, mask = clean_panel(img, **kwargs)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cleaned.save(out_path)
    mask_path = out_path.with_name(out_path.stem + "_mask.png")
    mask.save(mask_path)
    return {"image": str(out_path.resolve()), "mask": str(mask_path.resolve()), "dialogue": dialogue}
