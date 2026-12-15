"""Optional external image / video generation hooks with automatic offline fallback.

Nothing here runs unless you pass ``--use-api`` AND set an endpoint:

    ANIME_IMAGE_API_URL   POST endpoint for text-to-image
    ANIME_IMAGE_API_KEY   optional bearer token
    ANIME_VIDEO_API_URL   POST endpoint for text/image-to-video
    ANIME_VIDEO_API_KEY   optional bearer token
    ANIME_API_TIMEOUT     seconds (default 180)

Request body (JSON): {"prompt", "negative_prompt", "width", "height", "style", "seed"}
                     (+ "duration" and base64 "image" for video).
Accepted responses: raw image/video bytes; or JSON with one of
    {"image": <base64>} / {"video": <base64>} / {"url": ...} /
    {"data": [{"b64_json": ...} | {"url": ...}]} / {"output": [url, ...]}

Any error, timeout or unexpected payload returns ``None`` and the caller falls back to the
offline painter, so a render never fails because of an API.
"""
from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import urllib.request
from pathlib import Path

from PIL import Image

from scripts.renderer import log

STYLE_PROMPTS = {
    "cel-classic": "anime key visual, crisp cel shading, clean bold lineart, vivid flat colors",
    "ghibli-painterly": "hand-painted anime background, soft watercolor gouache, warm light, lush detail",
    "shonen-dramatic": "dynamic shonen anime frame, dramatic lighting, high contrast, rim light, intense",
}
NEGATIVE = "photo, photorealistic, 3d render, text, watermark, signature, blurry, deformed"


def image_api_configured() -> bool:
    return bool(os.environ.get("ANIME_IMAGE_API_URL"))


def video_api_configured() -> bool:
    return bool(os.environ.get("ANIME_VIDEO_API_URL"))


def _post(url: str, key: str | None, payload: dict) -> tuple[bytes, str]:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "anime-motion-studio/1.0"})
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    timeout = float(os.environ.get("ANIME_API_TIMEOUT", "180"))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "anime-motion-studio/1.0"}),
                                timeout=float(os.environ.get("ANIME_API_TIMEOUT", "180"))) as r:
        return r.read()


def _extract(body: bytes, ctype: str, kind: str) -> bytes | None:
    if not ctype.startswith("application/json") and not body[:1] in (b"{", b"["):
        return body
    data = json.loads(body.decode())
    candidates = []
    if isinstance(data, dict):
        candidates += [data.get(kind), data.get("b64_json"), data.get("url")]
        for k in ("data", "output", "images", "videos"):
            v = data.get(k)
            if isinstance(v, list) and v:
                v = v[0]
            if isinstance(v, dict):
                candidates += [v.get("b64_json"), v.get(kind), v.get("url")]
            elif isinstance(v, str):
                candidates.append(v)
    elif isinstance(data, list) and data:
        candidates.append(data[0] if isinstance(data[0], str) else None)
    for c in candidates:
        if not c or not isinstance(c, str):
            continue
        if c.startswith("http://") or c.startswith("https://"):
            return _fetch(c)
        if c.startswith("data:"):
            c = c.split(",", 1)[1]
        try:
            return base64.b64decode(c)
        except Exception:
            continue
    return None


def generate_image(prompt: str, size, style_name: str = "", seed: int = 0) -> Image.Image | None:
    url = os.environ.get("ANIME_IMAGE_API_URL")
    if not url:
        return None
    w, h = size
    payload = {"prompt": f"{prompt}. {STYLE_PROMPTS.get(style_name, 'anime style')}",
               "negative_prompt": NEGATIVE, "width": int(w), "height": int(h), "style": style_name, "seed": int(seed)}
    try:
        body, ctype = _post(url, os.environ.get("ANIME_IMAGE_API_KEY"), payload)
        raw = _extract(body, ctype, "image")
        if not raw:
            raise ValueError("no image in response")
        img = Image.open(io.BytesIO(raw))
        img.load()
        log(f"  [api] image generated for: {prompt[:60]}")
        return img.convert("RGB")
    except Exception as e:  # noqa: BLE001 - any failure means offline fallback
        log(f"  [api] image hook failed ({type(e).__name__}: {e}); using offline painter")
        return None


def generate_video(prompt: str, size, duration: float, style_name: str = "", seed: int = 0,
                   image: Image.Image | None = None) -> Path | None:
    url = os.environ.get("ANIME_VIDEO_API_URL")
    if not url:
        return None
    w, h = size
    payload = {"prompt": f"{prompt}. {STYLE_PROMPTS.get(style_name, 'anime style')}",
               "negative_prompt": NEGATIVE, "width": int(w), "height": int(h), "duration": float(duration),
               "style": style_name, "seed": int(seed)}
    if image is not None:
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "PNG")
        payload["image"] = base64.b64encode(buf.getvalue()).decode()
    try:
        body, ctype = _post(url, os.environ.get("ANIME_VIDEO_API_KEY"), payload)
        raw = _extract(body, ctype, "video")
        if not raw or len(raw) < 1024:
            raise ValueError("no video in response")
        fd, path = tempfile.mkstemp(suffix=".mp4", prefix="anime_api_")
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        log(f"  [api] video generated for: {prompt[:60]}")
        return Path(path)
    except Exception as e:  # noqa: BLE001
        log(f"  [api] video hook failed ({type(e).__name__}: {e}); using offline animation")
        return None
