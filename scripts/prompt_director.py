"""Plain-text prompt → style, duration (≤300s), and chunked storyboard scenes.

Used so users can type only a sentence and get a full One Piece-style video
without CLI flags, JSON, or manual audio setup.
"""
from __future__ import annotations

import re
from typing import Any

from scripts.config import MAX_DURATION_SEC

# Explicit duration phrases → seconds
_DURATION_RE = re.compile(
    r"(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>seconds?|secs?|s|minutes?|mins?|m)\b",
    re.I,
)
_STYLE_ONE_PIECE = re.compile(
    r"\b(one[\s\-]?piece|wano(?:\s+arc)?(?:\s+style)?|gear\s*5|luffy|zoro)\b",
    re.I,
)

_ACTION_BEATS = re.compile(
    r"\b(punch|kick|slash|clash|haki|lightning|shockwave|explode|explosion|dodge|"
    r"dash|jump|land|strike|block|parry|defeat|finisher|transformation|"
    r"then|suddenly|meanwhile|after|finally|until|before)\b",
    re.I,
)
_DIALOGUE_RE = re.compile(
    r'[""]([^""]{3,})[""]|^(narrator|narration|voiceover|v\.?o\.?)\s*:\s*(.+)$',
    re.I | re.M,
)


def clamp_duration(seconds: float | int | None, default: float = 30.0) -> float:
    if seconds is None:
        seconds = default
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        s = default
    if s <= 0:
        s = default
    return min(float(MAX_DURATION_SEC), max(1.0, s))


def parse_duration_from_text(text: str) -> float | None:
    """Return seconds if an explicit time is mentioned, else None."""
    if not text:
        return None
    best = None
    for m in _DURATION_RE.finditer(text):
        num = float(m.group("num"))
        unit = m.group("unit").lower()
        if unit.startswith("m"):
            sec = num * 60.0
        else:
            sec = num
        best = sec if best is None else max(best, sec)
    if best is None:
        return None
    return clamp_duration(best)


def detect_style_from_text(text: str, fallback: str | None = None) -> str | None:
    if text and _STYLE_ONE_PIECE.search(text):
        return "one-piece"
    return fallback


def infer_duration_from_story(text: str) -> float:
    """Heuristic runtime from story scope when no explicit time is given."""
    t = (text or "").strip()
    if not t:
        return 20.0
    beats = len(_ACTION_BEATS.findall(t))
    sentences = max(1, len(re.split(r"[.!?]+", t)) - (0 if t[-1:] in ".!?" else 1))
    words = len(t.split())
    # Single attack / clash
    if beats <= 2 and words < 40:
        return clamp_duration(20.0)
    # Multi-exchange fight
    if beats <= 8 and words < 120:
        return clamp_duration(min(120.0, 45.0 + beats * 12.0 + sentences * 5.0))
    # Multi-act / episode-scale
    return clamp_duration(min(300.0, 150.0 + beats * 15.0 + sentences * 8.0))


def extract_dialogue_lines(text: str) -> list[str]:
    lines = []
    for m in _DIALOGUE_RE.finditer(text or ""):
        if m.group(1):
            lines.append(m.group(1).strip())
        elif m.group(3):
            lines.append(m.group(3).strip())
    return lines


def chunk_duration(total: float, chunk_min: float = 12.0, chunk_max: float = 15.0) -> list[float]:
    """Split total seconds into sequential 12–15s chunks (last may be shorter ≥4s)."""
    total = clamp_duration(total)
    if total <= 15.0:
        return [total]
    chunks: list[float] = []
    remaining = total
    while remaining > 0:
        if remaining <= chunk_max:
            if chunks and remaining < 4.0:
                chunks[-1] = min(chunk_max, chunks[-1] + remaining)
            else:
                chunks.append(remaining)
            break
        # Prefer ~13.5s mid-range
        take = chunk_max if remaining - chunk_max >= chunk_min else chunk_min
        if remaining - take < 4.0:
            take = remaining
        chunks.append(float(take))
        remaining -= take
    return chunks


def expand_plain_prompt(text: str, style: str | None = None, duration: float | None = None) -> dict[str, Any]:
    """Build a storyboard dict (compatible with parse_script output) from plain text."""
    from scripts.script_storyboard import Shot

    raw = (text or "").strip()
    style = detect_style_from_text(raw, style) or style or "one-piece"
    if duration is None:
        duration = parse_duration_from_text(raw)
    if duration is None:
        duration = infer_duration_from_story(raw)
    duration = clamp_duration(duration)

    # Strip duration phrases from description so they don't pollute scene text
    cleaned = _DURATION_RE.sub("", raw)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.-")

    parts = [p.strip() for p in re.split(r"(?:\n\s*\n+)|(?:\bthen\b)|(?:\bfinally\b)", cleaned, flags=re.I) if p.strip()]
    if len(parts) < 2:
        # Sentence-ish split for long prompts
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", cleaned) if len(p.strip()) > 8] or [cleaned]

    chunk_lens = chunk_duration(duration)
    # Map chunks onto narrative parts (cycle if needed)
    shots: list[Shot] = []
    dialogue = extract_dialogue_lines(raw)
    for i, dur in enumerate(chunk_lens):
        desc = parts[i % len(parts)]
        # Prefer fight keywords for one-piece
        if style == "one-piece" and i == len(chunk_lens) - 1 and "finisher" not in desc.lower():
            desc = desc + " Final clash with Conqueror's Haki lightning and a glass-fracture shockwave."
        cap = dialogue[i] if i < len(dialogue) else ""
        weather = "embers" if any(w in desc.lower() for w in ("haki", "fight", "punch", "slash", "battle")) else ""
        cam = "zoom-in" if i % 3 == 2 else ("pan-right" if i % 2 == 0 else "zoom-out")
        shots.append(Shot(
            index=i,
            description=desc,
            setting="city" if "wano" in cleaned.lower() or "town" in desc.lower() else "mountains",
            time_of_day="sunset",
            weather=weather or "embers",
            camera=cam,
            duration=float(dur),
            caption=cap,
            prompt=desc,
            figure=True,
            seed=1000 + i * 101,
        ).fill_defaults())

    return {
        "title": (cleaned[:60] + "…") if len(cleaned) > 60 else (cleaned or "One Piece Scene"),
        "style": style,
        "fps": 24,
        "target_duration": duration,
        "scenes": shots,
        "dialogue_lines": dialogue,
        "plain_prompt": raw,
    }
