"""Centralized config: `.env` + environment variables for the sakuga pipeline.

All keys are optional. Missing keys keep the offline Pillow/NumPy/FFmpeg path intact.
Plugin paths should still use ``${CLAUDE_PLUGIN_ROOT}`` in skills/commands.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Hard cap for plain-text / dynamic duration videos (5 minutes).
MAX_DURATION_SEC = 300


def _load_dotenv(path: Path | None = None) -> None:
    """Minimal .env loader (no dependency required). python-dotenv used when installed."""
    env_path = path or (ROOT / ".env")
    if not env_path.is_file():
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)
        return
    except ImportError:
        pass
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv()


def env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    if v is None or v.strip() == "":
        return default
    return v.strip()


def env_bool(name: str, default: bool = False) -> bool:
    v = env(name)
    if v is None:
        return default
    return v.lower() in ("1", "true", "yes", "on")


def env_float(name: str, default: float) -> float:
    v = env(name)
    if v is None:
        return default
    try:
        return float(v)
    except ValueError:
        return default


@dataclass
class Config:
    """Resolved runtime configuration for anime-motion-studio."""

    # Video / image gateways
    fal_key: str | None = None
    luma_api_key: str | None = None
    kling_api_key: str | None = None
    vidu_api_key: str | None = None
    seedance_api_key: str | None = None
    anime_image_api_url: str | None = None
    anime_image_api_key: str | None = None
    anime_video_api_url: str | None = None
    anime_video_api_key: str | None = None
    anime_api_timeout: float = 180.0
    anime_fal_queue_url: str = "https://queue.fal.run"
    anime_fal_model: str | None = None
    anime_default_model: str = "auto"
    anime_draft_mode: bool = False
    luma_model: str = "ray-2"
    luma_draft_model: str = "ray-flash-2"

    # Colorization / inpainting (optional cloud)
    anime_colorize_api_url: str | None = None
    anime_inpaint_api_url: str | None = None

    # Audio
    freesound_api_key: str | None = None
    # Optional Edge-TTS / cloud TTS (graceful skip when unset)
    tts_api_key: str | None = None
    max_duration_sec: float = MAX_DURATION_SEC

    # Paths
    root: Path = field(default_factory=lambda: ROOT)
    cache_dir: Path = field(default_factory=lambda: ROOT / ".cache")
    work_dir: Path = field(default_factory=lambda: ROOT / "work")
    assets_sfx: Path = field(default_factory=lambda: ROOT / "assets" / "sfx")
    assets_bgm: Path = field(default_factory=lambda: ROOT / "assets" / "bgm")

    @classmethod
    def load(cls) -> "Config":
        _load_dotenv()
        fal = env("FAL_KEY") or env("ANIME_FAL_KEY")
        return cls(
            fal_key=fal,
            luma_api_key=env("LUMA_API_KEY"),
            kling_api_key=env("KLING_API_KEY"),
            vidu_api_key=env("VIDU_API_KEY"),
            seedance_api_key=env("SEEDANCE_API_KEY"),
            anime_image_api_url=env("ANIME_IMAGE_API_URL"),
            anime_image_api_key=env("ANIME_IMAGE_API_KEY"),
            anime_video_api_url=env("ANIME_VIDEO_API_URL"),
            anime_video_api_key=env("ANIME_VIDEO_API_KEY"),
            anime_api_timeout=env_float("ANIME_API_TIMEOUT", 300.0),
            anime_fal_queue_url=env("ANIME_FAL_QUEUE_URL", "https://queue.fal.run") or "https://queue.fal.run",
            anime_fal_model=env("ANIME_FAL_MODEL"),
            anime_default_model=env("ANIME_DEFAULT_MODEL", "auto") or "auto",
            anime_draft_mode=env_bool("ANIME_DRAFT_MODE", False),
            luma_model=env("LUMA_MODEL", "ray-2") or "ray-2",
            luma_draft_model=env("LUMA_DRAFT_MODEL", "ray-flash-2") or "ray-flash-2",
            anime_colorize_api_url=env("ANIME_COLORIZE_API_URL"),
            anime_inpaint_api_url=env("ANIME_INPAINT_API_URL"),
            freesound_api_key=env("FREESOUND_API_KEY"),
            tts_api_key=env("TTS_API_KEY") or env("EDGE_TTS_KEY") or env("AZURE_SPEECH_KEY"),
            max_duration_sec=env_float("ANIME_MAX_DURATION", float(MAX_DURATION_SEC)),
            cache_dir=Path(env("ANIME_CACHE_DIR", str(ROOT / ".cache"))),
            work_dir=Path(env("ANIME_WORK_DIR", str(ROOT / "work"))),
        )

    def has_fal(self) -> bool:
        return bool(self.fal_key)

    def has_any_video_key(self) -> bool:
        return bool(self.fal_key or self.luma_api_key or self.kling_api_key or self.vidu_api_key
                    or self.seedance_api_key or self.anime_video_api_url)

    def ensure_dirs(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.assets_sfx.mkdir(parents=True, exist_ok=True)
        self.assets_bgm.mkdir(parents=True, exist_ok=True)


_CFG: Config | None = None


def get_config(reload: bool = False) -> Config:
    global _CFG
    if _CFG is None or reload:
        _CFG = Config.load()
    return _CFG
