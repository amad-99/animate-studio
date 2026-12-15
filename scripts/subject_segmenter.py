"""Subject extraction — RGBA PNG with transparent background."""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from scripts.config import get_config
from scripts.renderer import log


def _cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        return None


def _default_out(image_path: Path, out_path: Path | None) -> Path:
    if out_path is not None:
        return Path(out_path)
    cfg = get_config()
    cfg.ensure_dirs()
    return cfg.work_dir / "segments" / f"{image_path.stem}_subject.png"


def _segment_cloud(image_path: Path, out_path: Path) -> Path | None:
    url = os.environ.get("ANIME_BGREMOVE_API_URL")
    if not url:
        return None
    key = os.environ.get("ANIME_BGREMOVE_API_KEY")
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = {"image": b64}
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "anime-motion-studio/2.0",
    }
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST", headers=headers,
    )
    timeout = get_config().anime_api_timeout
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            ctype = r.headers.get("Content-Type", "")
    except (urllib.error.URLError, TimeoutError) as e:
        log(f"[segment] cloud API failed: {e}")
        return None

    if ctype.startswith("application/json") or body[:1] in (b"{", b"["):
        try:
            obj = json.loads(body.decode())
            if isinstance(obj, dict):
                raw = obj.get("image") or obj.get("mask") or obj.get("b64_json") or obj.get("url")
                if isinstance(raw, str) and raw.startswith("http"):
                    with urllib.request.urlopen(raw, timeout=timeout) as r2:
                        body = r2.read()
                elif isinstance(raw, str):
                    body = base64.b64decode(raw)
        except (json.JSONDecodeError, ValueError) as e:
            log(f"[segment] cloud response parse failed: {e}")
            return None

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(body)
    log(f"[segment] cloud cutout → {out_path}")
    return out_path


def _segment_grabcut(image_path: Path, out_path: Path) -> Path | None:
    cv2 = _cv2()
    if cv2 is None:
        return None
    bgr = cv2.imread(str(image_path))
    if bgr is None:
        return None
    h, w = bgr.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    margin_x, margin_y = int(w * 0.08), int(h * 0.08)
    rect = (margin_x, margin_y, w - 2 * margin_x, h - 2 * margin_y)
    try:
        cv2.grabCut(bgr, mask, rect, bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
    except cv2.error as e:
        log(f"[segment] GrabCut failed: {e}")
        return None
    mask2 = np.where((mask == 2) | (mask == 0), 0, 255).astype(np.uint8)
    mask2 = cv2.GaussianBlur(mask2, (5, 5), 0)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    rgba = np.dstack([rgb, mask2])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba).save(out_path)
    log(f"[segment] GrabCut cutout → {out_path}")
    return out_path


def _segment_ellipse(image_path: Path, out_path: Path) -> Path:
    img = Image.open(image_path).convert("RGBA")
    w, h = img.size
    alpha = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(alpha)
    cx, cy = w * 0.5, h * 0.48
    rx, ry = w * 0.38, h * 0.45
    draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=255)
    alpha = alpha.filter(ImageFilter.GaussianBlur(radius=max(2, int(min(w, h) * 0.02))))
    img.putalpha(alpha)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    log(f"[segment] center-ellipse matte → {out_path}")
    return out_path


def extract_subject(image_path: str | Path, out_path: str | Path | None = None) -> Path:
    """Return RGBA PNG path with transparent background."""
    src = Path(image_path)
    if not src.is_file():
        raise FileNotFoundError(f"Image not found: {src}")
    dest = _default_out(src, Path(out_path) if out_path else None)

    cloud = _segment_cloud(src, dest)
    if cloud is not None:
        return cloud
    gc = _segment_grabcut(src, dest)
    if gc is not None:
        return gc
    return _segment_ellipse(src, dest)