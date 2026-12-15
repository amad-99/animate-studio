"""Cloud 2-D animation of manga panels through fal.ai image-to-video models.

Each panel is prepared (framed to the output aspect, upscaled, kept in its original art style),
sent to a video model with a manga-specific motion prompt, and the returned clip is cached in
``<output dir>/.anim_cache`` keyed by image + prompt + model + duration, so re-renders never pay
twice. Requests run in parallel through fal's queue API (plain HTTPS, no extra packages).

    FAL_KEY             fal.ai API key (https://fal.ai/dashboard/keys); ANIME_FAL_KEY also works
    ANIME_FAL_MODEL     default model preset or full fal model id
    ANIME_API_TIMEOUT   seconds to wait for one clip (default 900)

Nothing is sent anywhere unless a key is set and animation is enabled.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from scripts.renderer import log

QUEUE = os.environ.get("ANIME_FAL_QUEUE_URL", "https://queue.fal.run").rstrip("/")


@dataclass
class ModelPreset:
    model_id: str
    image_key: str = "image_url"
    price_per_s: float = 0.1            # USD, list price at the chosen resolution (estimate only)
    durations: tuple = (5,)             # allowed durations; requests snap to the nearest
    duration_type: str = "int"          # int | str | float
    extra: dict = field(default_factory=dict)
    label: str = ""


PRESETS = {
    "h3max": ModelPreset("minimax/h3-max/image-to-video", "image_url", 0.08, (3, 4, 5, 6, 8, 10), "float",
                         {"resolution": "768P"}, "MiniMax H3 Max, 768p: fast and cheap (default)"),
    "h3max-draft": ModelPreset("minimax/h3-max/image-to-video", "image_url", 0.05, (3, 4, 5, 6, 8, 10), "float",
                               {"resolution": "480P"}, "MiniMax H3 Max, 480p draft: cheapest previews"),
    "flux3max": ModelPreset("blackforestlabs/flux-3-max/image-to-video", "image_url", 0.17, tuple(range(5, 21)),
                            "int", {"generate_audio": False}, "FLUX 3 Max, 720p: top-tier quality"),
    "kling4": ModelPreset("kling/v4/image-to-video", "start_image_url", 0.157, tuple(range(3, 31)), "int",
                          {"resolution": "720p"}, "Kling 4.0, 720p: strong anime motion"),
    "wan3": ModelPreset("alibaba/wan-3.0/image-to-video", "start_image_url", 0.10, (5, 10), "int",
                        {"resolution": "720p"}, "Wan 3.0, 720p"),
    "hailuo23": ModelPreset("fal-ai/minimax/hailuo-2.3/standard/image-to-video", "image_url", 0.05, (6, 10), "str",
                            {"prompt_optimizer": False}, "Hailuo 2.3, 768p"),
    "seedance25": ModelPreset("bytedance/seedance-2.5/us/image-to-video", "image_url", 0.47, tuple(range(4, 31)),
                              "int", {}, "Seedance 2.5, 720p: long takes, expensive"),
}
DEFAULT_MODEL = "h3max"

NEGATIVE = ("photorealistic, 3d render, CGI, live action, color bleeding, extra limbs, deformed hands, "
            "morphing face, melting, flicker, warped text, new text, watermark, logo, blurry, low quality")


def api_key() -> str | None:
    return os.environ.get("FAL_KEY") or os.environ.get("ANIME_FAL_KEY")


def resolve_model(name: str | None) -> ModelPreset:
    name = name or os.environ.get("ANIME_FAL_MODEL") or DEFAULT_MODEL
    if name in PRESETS:
        return PRESETS[name]
    if "/" in name:   # any fal model id; assume the common image_url schema
        return ModelPreset(name, os.environ.get("ANIME_FAL_IMAGE_FIELD", "image_url"), 0.15,
                           tuple(range(3, 16)), "int", {}, name)
    raise ValueError(f"Unknown animation model '{name}'. Presets: {', '.join(PRESETS)} (or a full fal model id)")


# ----------------------------------------------------------------------------- prompts
def is_color(img: Image.Image) -> bool:
    small = ImageOps.contain(img.convert("RGB"), (128, 128))
    hsv = small.convert("HSV")
    s = hsv.getchannel("S")
    return sum(s.getdata()) / (small.width * small.height) > 28


MOTION_BY_ENERGY = {
    "action": ("explosive action: the characters strike and react with powerful, fast motion, a sharp impact "
               "moment with a brief camera shake, speed lines streaking, debris and dust bursting outward, "
               "hair and clothes whipping from the force"),
    "dynamic": ("the characters move naturally and expressively, turning and gesturing, hair and clothes "
                "swaying, background elements drifting, a smooth slow camera push-in"),
    "calm": ("subtle living-illustration motion: the characters breathe and blink, hair and fabric move gently "
             "in a light breeze, small ambient movement in the background, a very slow camera push-in"),
}


def build_prompt(entry: dict, color: bool, color_mode: str = "keep") -> str:
    motion = (entry.get("motion_prompt") or "").strip() or MOTION_BY_ENERGY.get(entry.get("mood", "calm"),
                                                                                 MOTION_BY_ENERGY["calm"])
    if color_mode == "anime":
        look = ("Bring this manga panel to life as a fully colored high-budget 2D anime shot, faithful to the "
                "original character designs, line art and composition, vibrant cel-shaded colors")
    elif color:
        look = ("Bring this colored manga/comic panel to life as a high-budget 2D anime shot, keeping the exact "
                "original art style, colors, line art, character designs and composition")
    else:
        look = ("Bring this black-and-white manga panel to life as a high-budget 2D anime shot, keeping the exact "
                "original art style: monochrome ink line art, screentone shading, the same character designs "
                "and composition, no color")
    camera = entry.get("camera_prompt") or ""
    return (f"{look}. {motion}. {camera + '. ' if camera else ''}"
            "Hand-drawn anime animation with clean consistent line weight, fluid key-frame motion, stable faces "
            "and anatomy. Speech bubbles and lettering stay perfectly still and unchanged. "
            "No photorealism, no 3D, no morphing.")


# ----------------------------------------------------------------------------- image preparation
def prepare_input(panel: Image.Image, out_size, focus=(0.5, 0.5), min_long: int = 1280,
                  max_long: int = 1920) -> Image.Image:
    """Frame a panel to the output aspect (cover-crop when close, blurred extension when far)."""
    w, h = out_size
    oa = w / h
    pw, ph = panel.size
    pa = pw / ph
    img = panel.convert("RGB")
    ratio = max(pa / oa, oa / pa)
    if ratio <= 1.35:
        if pa > oa:
            cw = int(ph * oa)
            x0 = int(min(max(focus[0] * pw - cw / 2, 0), pw - cw))
            img = img.crop((x0, 0, x0 + cw, ph))
        else:
            ch = int(pw / oa)
            y0 = int(min(max(focus[1] * ph - ch / 2, 0), ph - ch))
            img = img.crop((0, y0, pw, y0 + ch))
    else:
        if pa > oa:
            cw, ch = pw, int(pw / oa)
        else:
            cw, ch = int(ph * oa), ph
        bg = ImageOps.fit(img, (cw, ch), Image.BILINEAR).filter(ImageFilter.GaussianBlur(max(6, cw // 30)))
        bg = Image.blend(bg, Image.new("RGB", bg.size, (245, 243, 238) if _bright(img) else (14, 12, 18)), 0.35)
        bg.paste(img, ((cw - pw) // 2, (ch - ph) // 2))
        img = bg
    long_side = max(img.size)
    target = min(max(long_side, min_long), max_long)
    if target != long_side:
        k = target / long_side
        img = img.resize((max(300, round(img.width * k)), max(300, round(img.height * k))), Image.LANCZOS)
    return img


def _bright(img: Image.Image) -> bool:
    return sum(img.convert("L").resize((32, 32)).getdata()) / 1024 > 128


# ----------------------------------------------------------------------------- fal queue client
class FalError(RuntimeError):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


def _request(url: str, key: str, payload: dict | None = None, method: str | None = None, timeout: float = 120):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"),
                                 headers={"Authorization": f"Key {key}", "Content-Type": "application/json",
                                          "Accept": "application/json", "User-Agent": "anime-motion-studio/1.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise FalError(f"HTTP {e.code} from fal: {body[:600]}", e.code) from None


def _upload(img: Image.Image, key: str) -> str:
    """CDN URL through the optional fal-client package, else an inline JPEG data URI."""
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=93, optimize=True)
    raw = buf.getvalue()
    try:
        import fal_client  # type: ignore
        os.environ.setdefault("FAL_KEY", key)
        return fal_client.upload(raw, "image/jpeg")
    except Exception:  # noqa: BLE001 - optional dependency or upload hiccup: inline the image
        return "data:image/jpeg;base64," + base64.b64encode(raw).decode()


def _snap_duration(p: ModelPreset, seconds: float):
    d = min(p.durations, key=lambda v: abs(v - seconds))
    return str(d) if p.duration_type == "str" else (float(d) if p.duration_type == "float" else int(d))


def run_model(p: ModelPreset, key: str, image_url: str, prompt: str, seconds: float, seed: int,
              timeout: float, tag: str = "") -> bytes:
    """Submit one job, wait for it, download the MP4. Retries with leaner payloads on schema errors."""
    full = {"prompt": prompt, p.image_key: image_url, "duration": _snap_duration(p, seconds),
            "negative_prompt": NEGATIVE, "seed": int(seed), **p.extra}
    payloads = [full,
                {k: v for k, v in full.items() if k not in ("negative_prompt", "seed")},
                {"prompt": prompt, p.image_key: image_url, "duration": full["duration"]},
                {"prompt": prompt, p.image_key: image_url}]
    last = None
    for payload in payloads:
        try:
            _, sub = _request(f"{QUEUE}/{p.model_id}", key, payload)
            break
        except FalError as e:
            last = e
            if e.status not in (400, 422):
                raise
    else:
        raise last  # type: ignore[misc]
    status_url, response_url = sub.get("status_url"), sub.get("response_url")
    if not status_url or not response_url:
        raise FalError(f"unexpected submit response: {str(sub)[:300]}")
    deadline = time.time() + timeout
    shown = None
    while True:
        _, st = _request(status_url, key)
        s = st.get("status")
        if s != shown:
            log(f"    [fal] {tag} {s.lower().replace('_', ' ') if s else '?'}"
                + (f" (queue position {st.get('queue_position')})" if s == "IN_QUEUE" else ""))
            shown = s
        if s == "COMPLETED":
            break
        if time.time() > deadline:
            try:
                if sub.get("cancel_url"):
                    _request(sub["cancel_url"], key, method="PUT")
            except Exception:  # noqa: BLE001
                pass
            raise FalError(f"timed out after {timeout:.0f}s")
        time.sleep(3.0)
    _, res = _request(response_url, key)
    video = res.get("video") or (res.get("videos") or [None])[0] or {}
    url = video.get("url") if isinstance(video, dict) else video
    if not url:
        raise FalError(f"no video in result: {str(res)[:300]}")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "anime-motion-studio/1.1"}),
                                timeout=300) as r:
        data = r.read()
    if len(data) < 2048:
        raise FalError("downloaded video is empty")
    return data


# ----------------------------------------------------------------------------- batch animator
@dataclass
class AnimJob:
    key: str                 # stable id (panel name)
    image: Image.Image       # prepared input frame
    prompt: str
    seconds: float
    seed: int = 0


class PanelAnimator:
    def __init__(self, model: str | None = None, cache_dir: Path | None = None, workers: int = 4,
                 color_mode: str = "keep", timeout: float | None = None):
        self.preset = resolve_model(model)
        self.key = api_key()
        self.cache_dir = Path(cache_dir or "outputs/.anim_cache")
        self.workers = max(1, workers)
        self.color_mode = color_mode
        self.timeout = timeout or float(os.environ.get("ANIME_API_TIMEOUT", "900"))

    @property
    def available(self) -> bool:
        return bool(self.key)

    def _cache_path(self, job: AnimJob) -> Path:
        h = hashlib.sha256()
        h.update(job.image.tobytes())
        h.update(f"{job.image.size}|{job.prompt}|{self.preset.model_id}|{self.preset.extra}|"
                 f"{_snap_duration(self.preset, job.seconds)}|{job.seed}".encode())
        return self.cache_dir / f"{h.hexdigest()[:24]}.mp4"

    def billable_seconds(self, jobs) -> float:
        total = 0.0
        for j in jobs:
            if not self._cache_path(j).is_file():
                total += float(_snap_duration(self.preset, j.seconds))
        return total

    def estimate(self, jobs) -> float:
        return round(self.billable_seconds(jobs) * self.preset.price_per_s, 2)

    def animate(self, jobs: list[AnimJob]) -> dict[str, Path | None]:
        """Run every job (cached ones are free). Returns key -> mp4 path, or None on failure."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        out: dict[str, Path | None] = {}
        todo = []
        for j in jobs:
            cp = self._cache_path(j)
            if cp.is_file() and cp.stat().st_size > 2048:
                out[j.key] = cp
                log(f"    [fal] {j.key}: cached")
            else:
                todo.append((j, cp))
        if not todo:
            return out
        log(f"  animating {len(todo)} panel(s) with {self.preset.label or self.preset.model_id} "
            f"({self.workers} in parallel) ...")

        def work(j: AnimJob, cp: Path):
            url = _upload(j.image, self.key)
            data = run_model(self.preset, self.key, url, j.prompt, j.seconds, j.seed, self.timeout, j.key)
            tmp = cp.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(cp)
            (cp.with_suffix(".json")).write_text(json.dumps({"key": j.key, "prompt": j.prompt,
                                                             "model": self.preset.model_id}, indent=2),
                                                 encoding="utf-8")
            return cp

        with ThreadPoolExecutor(self.workers) as ex:
            futs = {ex.submit(work, j, cp): j for j, cp in todo}
            for f in as_completed(futs):
                j = futs[f]
                try:
                    out[j.key] = f.result()
                    log(f"    [fal] {j.key}: done")
                except Exception as e:  # noqa: BLE001 - one bad panel falls back offline
                    out[j.key] = None
                    log(f"    [fal] {j.key}: FAILED ({e}); this panel uses offline animation")
        return out
