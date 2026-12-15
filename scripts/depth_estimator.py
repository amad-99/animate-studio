"""Grayscale depth maps for parallax / Luma cues — cloud API or offline heuristic."""
from __future__ import annotations

import base64
import io
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from scripts.config import get_config
from scripts.renderer import log


def _default_out(image_path: Path, out_path: Path | None) -> Path:
    if out_path is not None:
        return Path(out_path)
    cfg = get_config()
    cfg.ensure_dirs()
    return cfg.work_dir / "depth" / f"{image_path.stem}_depth.png"


def _depth_cloud(image_path: Path, out_path: Path) -> Path | None:
    url = os.environ.get("ANIME_DEPTH_API_URL")
    if not url:
        return None
    key = os.environ.get("ANIME_DEPTH_API_KEY")
    data = image_path.read_bytes()
    b64 = base64.b64encode(data).decode("ascii")
    payload = {"image": b64, "format": "png"}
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
        log(f"[depth] cloud API failed: {e}")
        return None

    if ctype.startswith("application/json") or body[:1] in (b"{", b"["):
        try:
            obj = json.loads(body.decode())
            if isinstance(obj, dict):
                raw = obj.get("depth") or obj.get("image") or obj.get("b64_json")
                if isinstance(raw, str) and raw.startswith("http"):
                    with urllib.request.urlopen(raw, timeout=timeout) as r2:
                        body = r2.read()
                elif isinstance(raw, str):
                    body = base64.b64decode(raw)
        except (json.JSONDecodeError, ValueError) as e:
            log(f"[depth] cloud response parse failed: {e}")
            return None

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(body)
    log(f"[depth] wrote cloud depth map → {out_path}")
    return out_path


def _depth_offline(image_path: Path, out_path: Path) -> Path:
    """Luminance + edge-distance heuristic (near = bright)."""
    img = Image.open(image_path).convert("RGB")
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    lum = 1.0 - (gray / 255.0)

    edges = np.asarray(img.convert("L").filter(ImageFilter.FIND_EDGES), dtype=np.float32)
    edges = edges / max(edges.max(), 1.0)

    try:
        from scipy import ndimage
        dist = ndimage.distance_transform_edt(1.0 - (edges > 0.15))
        dist = dist / max(dist.max(), 1.0)
    except ImportError:
        dist = np.zeros_like(lum)
        h, w = lum.shape
        yy, xx = np.mgrid[0:h, 0:w]
        cx, cy = w * 0.5, h * 0.52
        dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        dist = dist / max(dist.max(), 1.0)

    depth = np.clip(0.55 * lum + 0.25 * (1.0 - dist) + 0.20 * edges, 0.0, 1.0)
    depth_u8 = (depth * 255).astype(np.uint8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(depth_u8, mode="L").save(out_path)
    log(f"[depth] offline heuristic → {out_path}")
    return out_path


def estimate_depth(image_path: str | Path, out_path: str | Path | None = None) -> Path:
    """Return path to a grayscale depth PNG (brighter ≈ closer)."""
    src = Path(image_path)
    if not src.is_file():
        raise FileNotFoundError(f"Image not found: {src}")
    dest = _default_out(src, Path(out_path) if out_path else None)
    cloud = _depth_cloud(src, dest)
    if cloud is not None:
        return cloud
    return _depth_offline(src, dest)