"""Smart model router: pick Wan / Kling / Seedance / offline per shot."""
from __future__ import annotations

from scripts.config import get_config
from scripts.schemas import ShotSpec

# Maps router aliases → panel_animator / fal preset ids
ALIAS = {
    "wan": "wan3",
    "kling": "kling4",
    "seedance": "seedance25",
    "luma": "luma",
    "ray": "luma",
    "ray-2": "luma",
    "ray-3": "luma",
    "luma-draft": "luma-draft",
    "ray-flash": "luma-draft",
    "vidu": "vidu",
    "h3max": "h3max",
    "h3max-draft": "h3max-draft",
    "flux3max": "flux3max",
    "hailuo23": "hailuo23",
    "offline": "offline",
    "auto": "auto",
}


def resolve_alias(name: str) -> str:
    return ALIAS.get((name or "auto").lower(), name)


def pick_model(shot: ShotSpec | dict, draft: bool = False, override: str | None = None) -> str:
    """Return a preset id or ``offline``."""
    cfg = get_config()
    if override and override != "auto":
        m = resolve_alias(override)
        if m == "offline" or cfg.has_any_video_key() or m != "offline":
            if m != "offline" and not cfg.has_any_video_key():
                return "offline"
            return m if m != "auto" else _auto(shot, draft, cfg)
        return "offline"

    default = resolve_alias(cfg.anime_default_model)
    if default != "auto" and default != "offline":
        if not cfg.has_any_video_key():
            return "offline"
        return default if not draft else "h3max-draft"

    return _auto(shot, draft or cfg.anime_draft_mode, cfg)


def _auto(shot: ShotSpec | dict, draft: bool, cfg) -> str:
    if not cfg.has_any_video_key():
        return "offline"
    role = shot.role if isinstance(shot, ShotSpec) else shot.get("role", "hold")
    has_motion_ref = bool(shot.motion_ref if isinstance(shot, ShotSpec) else shot.get("motion_ref"))
    char_refs = shot.char_refs if isinstance(shot, ShotSpec) else shot.get("char_refs") or []
    if draft:
        if cfg.luma_api_key:
            return "luma-draft"
        return "wan3" if cfg.has_fal() else "h3max-draft"
    if has_motion_ref or role in ("dash", "impact", "clash", "follow_through", "windup"):
        if cfg.has_fal() or cfg.kling_api_key:
            return "kling4"
        if cfg.luma_api_key:
            return "luma"
    if role in ("dialogue", "hold") or len(char_refs) >= 2:
        if cfg.has_fal() or cfg.seedance_api_key:
            return "seedance25"
        if cfg.vidu_api_key:
            return "vidu"
        if cfg.luma_api_key:
            return "luma"
    if cfg.luma_api_key:
        return "luma"
    if cfg.has_fal():
        return "h3max"
    if cfg.vidu_api_key:
        return "vidu"
    return "offline"


def estimate_cost(shots: list, draft: bool = False, override: str | None = None) -> float:
    """Rough USD estimate using panel_animator preset prices when available."""
    try:
        from scripts.panel_animator import resolve_model
    except Exception:  # noqa: BLE001
        return 0.0
    total = 0.0
    for s in shots:
        mid = pick_model(s, draft=draft, override=override)
        if mid == "offline":
            continue
        try:
            preset = resolve_model(mid)
            dur = float(s.duration if hasattr(s, "duration") else s.get("duration", 3))
            total += max(5.0, dur) * float(getattr(preset, "price_per_s", 0.08))
        except Exception:  # noqa: BLE001
            total += 0.4
    return round(total, 2)
