"""Unified video/image provider layer with offline fallback.

Keeps the original ``generate_image`` / ``generate_video`` helpers for script mode,
and adds a ``VideoProvider`` interface with fal gateway adapters (Wan / Kling / Seedance),
retry/backoff, and automatic offline fallback when keys are missing.
"""
from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image

from scripts.cache import AssetCache
from scripts.config import get_config
from scripts.renderer import log

STYLE_PROMPTS = {
    "cel-classic": "anime key visual, crisp cel shading, clean bold lineart, vivid flat colors",
    "ghibli-painterly": "hand-painted anime background, soft watercolor gouache, warm light, lush detail",
    "shonen-dramatic": "dynamic shonen anime frame, dramatic lighting, high contrast, rim light, intense",
    "sakuga-jjk": "jujutsu kaisen inspired sakuga, high contrast, cyan rim light, intense action",
    "sakuga-onepiece": "one piece inspired sakuga, bold impact frames, warm rim light, elastic motion",
}
NEGATIVE = "photo, photorealistic, 3d render, text, watermark, signature, blurry, deformed"


def image_api_configured() -> bool:
    return bool(os.environ.get("ANIME_IMAGE_API_URL"))


def video_api_configured() -> bool:
    cfg = get_config()
    return bool(os.environ.get("ANIME_VIDEO_API_URL") or cfg.has_any_video_key())


def _post(url: str, key: str | None, payload: dict, auth_scheme: str = "Bearer") -> tuple[bytes, str]:
    headers = {"Content-Type": "application/json", "User-Agent": "anime-motion-studio/2.0"}
    if key:
        headers["Authorization"] = f"{auth_scheme} {key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers=headers)
    timeout = get_config().anime_api_timeout
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "anime-motion-studio/2.0"}),
        timeout=get_config().anime_api_timeout,
    ) as r:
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
    except Exception as e:  # noqa: BLE001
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


# --------------------------------------------------------------------------- providers
class VideoProvider(ABC):
    name = "base"

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def render(self, image: Image.Image, prompt: str, duration: float, size,
               seed: int = 0, end_image: Image.Image | None = None,
               motion_ref: Path | None = None) -> Path | None: ...

    def render_with_retry(self, *args, retries: int = 3, **kwargs) -> Path | None:
        delay = 1.5
        last = None
        for attempt in range(retries):
            try:
                out = self.render(*args, **kwargs)
                if out:
                    return out
            except Exception as e:  # noqa: BLE001
                last = e
                log(f"  [{self.name}] attempt {attempt + 1}/{retries} failed: {e}")
            time.sleep(delay)
            delay *= 2
        if last:
            log(f"  [{self.name}] giving up ({last}); offline fallback")
        return None


class OfflineProvider(VideoProvider):
    name = "offline"

    def available(self) -> bool:
        return True

    def render(self, image, prompt, duration, size, seed=0, end_image=None, motion_ref=None):
        return None  # caller uses Ken Burns / ImpactFX path


class FalQueueProvider(VideoProvider):
    """Primary gateway: one FAL_KEY routes to Wan / Kling / Seedance / etc."""

    name = "fal"

    # fal model ids (aligned with panel_animator presets)
    MODELS = {
        "wan3": "alibaba/wan-3.0/image-to-video",
        "wan": "alibaba/wan-3.0/image-to-video",
        "kling4": "kling/v4/image-to-video",
        "kling": "kling/v4/image-to-video",
        "kling3": "fal-ai/kling-video/v1.6/standard/image-to-video",
        "seedance25": "fal-ai/bytedance/seedance/v1.5/pro/image-to-video",
        "seedance": "fal-ai/bytedance/seedance/v1.5/pro/image-to-video",
        "h3max": "minimax/h3-max/image-to-video",
        "h3max-draft": "minimax/h3-max/image-to-video",
        "hailuo23": "fal-ai/minimax/hailuo-2.3/standard/image-to-video",
        "flux3max": "blackforestlabs/flux-3-max/image-to-video",
    }

    def __init__(self, model: str = "h3max"):
        self.model_key = model
        self.model_id = self.MODELS.get(model, model)
        self.cache = AssetCache("video")

    def available(self) -> bool:
        return bool(get_config().fal_key)

    def _upload(self, image: Image.Image) -> str:
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "JPEG", quality=92)
        data = buf.getvalue()
        try:
            import fal_client
            return fal_client.upload(data, "image/jpeg")
        except Exception:
            return "data:image/jpeg;base64," + base64.b64encode(data).decode()

    def render(self, image, prompt, duration, size, seed=0, end_image=None, motion_ref=None):
        cfg = get_config()
        if not cfg.fal_key:
            return None
        key = self.cache.key(self.model_id, prompt, duration, seed, size[0], size[1])
        hit = self.cache.get(key, ".mp4")
        if hit:
            log(f"  [fal/{self.model_key}] cache hit")
            return hit

        img_url = self._upload(image)
        payload = {
            "prompt": prompt,
            "image_url": img_url,
            "duration": max(5, int(round(duration))),
            "aspect_ratio": "16:9" if size[0] >= size[1] else "9:16",
        }
        if self.model_key.startswith("kling"):
            payload["start_image_url"] = img_url
            payload.pop("image_url", None)
        if end_image is not None:
            payload["end_image_url"] = self._upload(end_image)
        if self.model_key == "h3max-draft":
            payload["resolution"] = "480P"
        if motion_ref and Path(motion_ref).is_file():
            payload["motion_reference_url"] = str(motion_ref)  # best-effort; fal may ignore

        queue = cfg.anime_fal_queue_url.rstrip("/")
        submit_url = f"{queue}/{self.model_id}"
        body, _ = _post(submit_url, cfg.fal_key, payload, auth_scheme="Key")
        meta = json.loads(body.decode())
        status_url = meta.get("status_url")
        response_url = meta.get("response_url")
        if not status_url:
            # sync-style response
            raw = _extract(body, "application/json", "video")
            if raw:
                return self.cache.put_bytes(key, raw, ".mp4", {"model": self.model_id})
            raise ValueError("fal submit returned no status_url")

        # poll
        t0 = time.time()
        while time.time() - t0 < cfg.anime_api_timeout:
            req = urllib.request.Request(status_url, headers={"Authorization": f"Key {cfg.fal_key}"})
            with urllib.request.urlopen(req, timeout=60) as r:
                st = json.loads(r.read().decode())
            status = (st.get("status") or "").upper()
            if status in ("COMPLETED", "OK", "SUCCESS"):
                break
            if status in ("FAILED", "ERROR", "CANCELLED"):
                raise RuntimeError(f"fal job failed: {st}")
            time.sleep(2.0)
        else:
            raise TimeoutError("fal poll timeout")

        req = urllib.request.Request(response_url or status_url,
                                     headers={"Authorization": f"Key {cfg.fal_key}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            resp = json.loads(r.read().decode())
        video = resp.get("video") or resp.get("output") or {}
        url = video.get("url") if isinstance(video, dict) else None
        if not url and isinstance(resp.get("video"), str):
            url = resp["video"]
        if not url:
            raise ValueError(f"no video.url in fal response keys={list(resp.keys())}")
        raw = _fetch(url)
        path = self.cache.put_bytes(key, raw, ".mp4", {"model": self.model_id, "prompt": prompt[:120]})
        log(f"  [fal/{self.model_key}] rendered {path.name}")
        return path


class WanDraftProvider(FalQueueProvider):
    name = "wan"

    def __init__(self):
        super().__init__("wan3")


class KlingActionProvider(FalQueueProvider):
    name = "kling"

    def __init__(self, version: str = "kling4"):
        super().__init__(version)


class SeedanceProvider(FalQueueProvider):
    name = "seedance"

    def __init__(self):
        super().__init__("seedance25")


class LumaProvider(VideoProvider):
    """Luma Dream Machine — Ray 3.2 / ray-flash-2 draft. Zero local GPU."""

    name = "luma"
    API = "https://api.lumalabs.ai/dream-machine/v1/generations"

    def __init__(self, draft: bool = False):
        cfg = get_config()
        self.draft = draft
        self.model = cfg.luma_draft_model if draft else cfg.luma_model
        self.cache = AssetCache("luma")

    def available(self) -> bool:
        return bool(get_config().luma_api_key)

    def _headers(self):
        return {"Authorization": f"Bearer {get_config().luma_api_key}",
                "Content-Type": "application/json", "Accept": "application/json"}

    def _upload_data_uri(self, image: Image.Image) -> str:
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "JPEG", quality=92)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    def render(self, image, prompt, duration, size, seed=0, end_image=None, motion_ref=None,
               keyframes: dict | None = None):
        """keyframes may include frame0..frame15 data-URIs for multi-keyframe direction."""
        cfg = get_config()
        key = self.cache.key(self.model, prompt, duration, seed, size[0], "luma")
        hit = self.cache.get(key, ".mp4")
        if hit:
            return hit
        payload = {
            "prompt": prompt + ", 2D anime, cel shaded, clean lineart, studio quality",
            "model": self.model,
            "aspect_ratio": "16:9" if size[0] >= size[1] else "9:16",
        }
        # Image-to-video / multi-keyframe
        kf = dict(keyframes or {})
        if image is not None and "frame0" not in kf:
            kf["frame0"] = self._upload_data_uri(image)
        if end_image is not None and "frame1" not in kf:
            kf["frame1"] = self._upload_data_uri(end_image)
        if kf:
            payload["keyframes"] = kf
        req = urllib.request.Request(self.API, data=json.dumps(payload).encode(), method="POST",
                                     headers=self._headers())
        with urllib.request.urlopen(req, timeout=60) as r:
            meta = json.loads(r.read().decode())
        job_id = meta.get("id")
        if not job_id:
            raise ValueError(f"Luma submit missing id: {meta}")
        # Persist job for resume
        jobs = Path(cfg.work_dir) / "_luma_jobs.json"
        try:
            doc = json.loads(jobs.read_text()) if jobs.is_file() else {}
        except Exception:
            doc = {}
        doc[job_id] = {"prompt": prompt[:120], "model": self.model, "cache_key": key}
        jobs.parent.mkdir(parents=True, exist_ok=True)
        jobs.write_text(json.dumps(doc, indent=2), encoding="utf-8")

        t0 = time.time()
        while time.time() - t0 < cfg.anime_api_timeout:
            req = urllib.request.Request(f"{self.API}/{job_id}", headers=self._headers())
            with urllib.request.urlopen(req, timeout=60) as r:
                st = json.loads(r.read().decode())
            state = (st.get("state") or st.get("status") or "").lower()
            if state in ("completed", "succeeded", "success"):
                assets = st.get("assets") or {}
                url = assets.get("video") or st.get("video", {}).get("url") if isinstance(st.get("video"), dict) else st.get("video")
                if not url:
                    raise ValueError(f"Luma completed but no video url: {list(st.keys())}")
                raw = _fetch(url)
                path = self.cache.put_bytes(key, raw, ".mp4", {"provider": "luma", "job": job_id})
                log(f"  [luma/{self.model}] rendered {path.name}")
                return path
            if state in ("failed", "error", "canceled"):
                raise RuntimeError(f"Luma job failed: {st}")
            time.sleep(3.0)
        raise TimeoutError("Luma poll timeout")


class ViduProvider(VideoProvider):
    """Vidu anime-oriented adapter (API key via VIDU_API_KEY)."""

    name = "vidu"
    API = "https://api.vidu.com/ent/v2/img2video"  # placeholder endpoint; override with ANIME_VIDEO_API_URL

    def __init__(self):
        self.cache = AssetCache("vidu")

    def available(self) -> bool:
        return bool(get_config().vidu_api_key)

    def render(self, image, prompt, duration, size, seed=0, end_image=None, motion_ref=None):
        cfg = get_config()
        url = cfg.anime_video_api_url or self.API
        key = self.cache.key("vidu", prompt, duration, seed)
        hit = self.cache.get(key, ".mp4")
        if hit:
            return hit
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "PNG")
        payload = {
            "prompt": prompt + ", consistent 2D anime character, clean illustration",
            "image": base64.b64encode(buf.getvalue()).decode(),
            "duration": float(duration),
            "seed": int(seed),
        }
        body, ctype = _post(url, cfg.vidu_api_key, payload)
        raw = _extract(body, ctype, "video")
        if not raw:
            raise ValueError("Vidu: no video in response")
        return self.cache.put_bytes(key, raw, ".mp4", {"provider": "vidu"})


def get_provider(model: str = "auto") -> VideoProvider:
    from scripts.model_router import resolve_alias
    cfg = get_config()
    m = resolve_alias(model)
    if m == "offline" or not cfg.has_any_video_key():
        return OfflineProvider()
    if m in ("luma", "ray", "ray-2", "ray-3"):
        return LumaProvider(draft=False)
    if m in ("luma-draft", "ray-flash", "ray-flash-2"):
        return LumaProvider(draft=True)
    if m in ("vidu",):
        return ViduProvider()
    if m in ("wan", "wan3"):
        return WanDraftProvider()
    if m in ("kling", "kling4", "kling3"):
        return KlingActionProvider("kling4" if m != "kling3" else "kling3")
    if m in ("seedance", "seedance25"):
        return SeedanceProvider()
    # Prefer Luma when only LUMA_API_KEY is set
    if cfg.luma_api_key and (m == "auto" or not cfg.fal_key):
        return LumaProvider(draft=cfg.anime_draft_mode)
    if cfg.fal_key:
        return FalQueueProvider(m if m != "auto" else "h3max")
    if cfg.vidu_api_key:
        return ViduProvider()
    return OfflineProvider()


def render_shots_parallel(shots: list, out_dir, size, workers: int = 4,
                          draft: bool = False, model_override: str | None = None) -> dict[str, Path | None]:
    """Shot-by-shot parallel rendering → ``work/<id>/raw_shots/``."""
    from scripts.model_router import pick_model

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Path | None] = {}

    def one(shot):
        sid = shot.id if hasattr(shot, "id") else shot["id"]
        mid = pick_model(shot, draft=draft, override=model_override)
        if mid == "offline":
            return sid, None
        provider = get_provider(mid)
        if not provider.available():
            return sid, None
        start = shot.start_frame if hasattr(shot, "start_frame") else shot.get("start_frame")
        end = shot.end_frame if hasattr(shot, "end_frame") else shot.get("end_frame")
        prompt = shot.motion_prompt if hasattr(shot, "motion_prompt") else shot.get("motion_prompt", "")
        dur = float(shot.duration if hasattr(shot, "duration") else shot.get("duration", 3))
        motion_ref = shot.motion_ref if hasattr(shot, "motion_ref") else shot.get("motion_ref")
        if not start or not Path(start).is_file():
            return sid, None
        img = Image.open(start).convert("RGB")
        end_img = Image.open(end).convert("RGB") if end and Path(end).is_file() else None
        path = provider.render_with_retry(
            img, prompt, dur, size, seed=0, end_image=end_img,
            motion_ref=Path(motion_ref) if motion_ref else None)
        if path:
            dest = out_dir / f"{sid}.mp4"
            if Path(path).resolve() != dest.resolve():
                dest.write_bytes(Path(path).read_bytes())
            return sid, dest
        return sid, None

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(one, s) for s in shots]
        for fut in as_completed(futs):
            sid, path = fut.result()
            results[sid] = path
            log(f"  shot {sid}: {'OK ' + path.name if path else 'offline fallback'}")
    return results
