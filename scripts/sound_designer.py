"""Map ImpactEvents / transitions → SFX files or synth cues with millisecond timing."""
from __future__ import annotations

from pathlib import Path

from scripts.config import get_config
from scripts.schemas import AudioCue, ImpactEvent, ShotSpec, StoryboardProject

# whoosh 150ms before impact, bass/punch at 0, debris +200ms
IMPACT_CHAIN = {
    "heavy_punch": [("whoosh", -0.15, 0.55), ("heavy_impact", 0.0, 1.0), ("rumble", 0.2, 0.45)],
    "heavy_impact": [("whoosh", -0.15, 0.55), ("heavy_impact", 0.0, 1.0), ("rumble", 0.2, 0.45)],
    "sword_clash": [("swish", -0.12, 0.5), ("clang", 0.0, 1.0), ("sparkle", 0.08, 0.35)],
    "explosion": [("riser", -0.25, 0.5), ("explosion", 0.0, 1.0), ("rumble", 0.15, 0.6)],
    "anime_whoosh": [("whoosh", 0.0, 0.8)],
    "ground_shatter": [("impact", 0.0, 0.7), ("rumble", 0.2, 0.5)],
    "lightning_crackle": [("electric", 0.0, 1.0), ("charge", -0.2, 0.4)],
}


def _library_lookup(kind: str) -> Path | None:
    cfg = get_config()
    manifest = cfg.assets_sfx / "manifest.json"
    if manifest.is_file():
        import json
        data = json.loads(manifest.read_text(encoding="utf-8"))
        entry = data.get(kind) or data.get("aliases", {}).get(kind)
        if entry:
            p = cfg.assets_sfx / entry if not Path(entry).is_file() else Path(entry)
            if p.is_file():
                return p
    # loose files
    for ext in (".mp3", ".wav", ".ogg"):
        p = cfg.assets_sfx / f"{kind}{ext}"
        if p.is_file():
            return p
    return None


def cues_for_impact(ev: ImpactEvent | dict, prefer_files: bool = True) -> list[AudioCue]:
    if isinstance(ev, dict):
        ev = ImpactEvent(**ev) if not hasattr(ImpactEvent, "model_validate") else ImpactEvent.model_validate(ev)
    chain = IMPACT_CHAIN.get(ev.kind, [(ev.kind, 0.0, 1.0 * ev.intensity)])
    cues = []
    for kind, offset, gain in chain:
        at = max(0.0, round(float(ev.t) + offset, 3))
        path = _library_lookup(kind) if prefer_files else None
        source = "file" if path else "synth"
        # Map to synth names used by scripts/sfx.py
        synth = {
            "heavy_punch": "heavy_impact",
            "sword_clash": "clang",
            "anime_whoosh": "whoosh",
            "ground_shatter": "rumble",
            "lightning_crackle": "electric",
        }.get(kind, kind)
        cues.append(AudioCue(type=synth if not path else kind, at=at, gain=gain * float(ev.intensity),
                             path=str(path) if path else "", source=source))
    return cues


def design_shot(shot: ShotSpec) -> ShotSpec:
    """Fill / extend shot.sfx from impacts."""
    existing = list(shot.sfx or [])
    have = {(c.type, round(c.at, 2)) for c in existing}
    for ev in shot.impacts or []:
        for c in cues_for_impact(ev):
            key = (c.type, round(c.at, 2))
            if key not in have:
                existing.append(c)
                have.add(key)
    shot.sfx = existing
    return shot


def design_project(project: StoryboardProject, fetch_missing: bool = False) -> StoryboardProject:
    if fetch_missing:
        try:
            from scripts.audio_bootstrap import ensure_audio_ready
            ensure_audio_ready(fetch=True)
        except Exception:  # noqa: BLE001
            try:
                from scripts.sfx_fetcher import fetch_pack
                kinds = {ev.kind for s in project.shots for ev in (s.impacts or [])}
                fetch_pack(sorted(kinds) or None)
            except Exception:  # noqa: BLE001
                pass
    project.shots = [design_shot(s) for s in project.shots]
    return project


def design_script_scenes(scenes, style_name: str = "") -> list:
    """Attach frame-accurate SFX/ambience dicts onto script Shot dataclasses for deliver()."""
    from scripts.audio_bootstrap import ensure_audio_ready
    ensure_audio_ready(fetch=True)
    one_piece = "one-piece" in (style_name or "").lower() or "onepiece" in (style_name or "").lower()
    for s in scenes:
        text = f"{getattr(s, 'description', '')} {getattr(s, 'prompt', '')} {getattr(s, 'weather', '')}".lower()
        dur = float(getattr(s, "duration", 4.0) or 4.0)
        cues = list(getattr(s, "sfx", None) or [])
        amb = list(getattr(s, "ambience", None) or [])
        # Always give a bed
        if not amb:
            if "rain" in text or getattr(s, "weather", "") == "rain":
                amb = [{"type": "rain"}]
            elif "ocean" in text or getattr(s, "setting", "") == "ocean":
                amb = [{"type": "waves"}]
            else:
                amb = [{"type": "wind"}]
        # Combat / Haki events
        mid = round(dur * 0.45, 2)
        late = round(dur * 0.72, 2)
        if any(k in text for k in ("punch", "hit", "strike", "clash", "finisher", "haki", "battle", "fight")):
            cues += [
                {"type": "whoosh", "at": max(0.0, mid - 0.15), "gain": 0.55},
                {"type": "heavy_impact", "at": mid, "gain": 1.0},
                {"type": "rumble", "at": mid + 0.2, "gain": 0.45},
            ]
            if one_piece or "haki" in text or "lightning" in text:
                cues.append({"type": "electric", "at": mid + 0.05, "gain": 0.85})
            if "slash" in text or "sword" in text:
                cues.append({"type": "clang", "at": late, "gain": 0.9})
            if "explod" in text or "shockwave" in text:
                cues.append({"type": "explosion", "at": late, "gain": 0.85})
        if "foot" in text or "run" in text or "dash" in text:
            cues.append({"type": "whoosh", "at": round(dur * 0.25, 2), "gain": 0.5})
        # Dedup by (type, at)
        seen = set()
        uniq = []
        for c in cues:
            key = (c.get("type"), round(float(c.get("at", 0)), 2))
            if key not in seen:
                seen.add(key)
                uniq.append(c)
        s.sfx = uniq  # type: ignore[attr-defined]
        s.ambience = amb  # type: ignore[attr-defined]
    return scenes


def timeline_file_cues(shots: list[ShotSpec]) -> list[dict]:
    """Flatten file-based cues with absolute times for FFmpeg adelay mixing."""
    t = 0.0
    out = []
    for s in shots:
        for c in s.sfx or []:
            if c.path and Path(c.path).is_file():
                out.append({"path": c.path, "at": t + float(c.at), "gain": float(c.gain),
                            "type": c.type, "source": c.source})
        # transition overlaps ignored here; absolute placement uses sequential durations
        t += float(s.duration) - (float(s.transition_duration) if s.transition != "cut" else 0.0) * 0.5
    return out
