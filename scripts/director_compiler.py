"""Heuristic natural-language → minimal StoryboardProject-shaped dict."""
from __future__ import annotations

import re
import uuid
from typing import Any

from scripts.api_hooks import STYLE_PROMPTS

_STYLE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(ghibli|watercolor|painterly|soft)\b", re.I), "ghibli-painterly"),
    (re.compile(r"\b(one\s*piece|luffy|elastic)\b", re.I), "sakuga-onepiece"),
    (re.compile(r"\b(jjk|jujutsu|gojo|sukuna)\b", re.I), "sakuga-jjk"),
    (re.compile(r"\b(shonen|battle|fight|punch|clash)\b", re.I), "shonen-dramatic"),
    (re.compile(r"\b(cel|classic|tv\s*anime)\b", re.I), "cel-classic"),
]

_CAMERA_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(close[- ]?up|face|eyes|dialogue)\b", re.I), "MCU slow push-in"),
    (re.compile(r"\b(wide|establish|panorama|landscape)\b", re.I), "wide establish, slow pan"),
    (re.compile(r"\b(dutch|tilt|uneasy)\b", re.I), "dutch angle, handheld drift"),
    (re.compile(r"\b(track|follow|chase|run)\b", re.I), "tracking shot, lateral motion"),
    (re.compile(r"\b(zoom|impact|punch)\b", re.I), "snap zoom on impact"),
    (re.compile(r"\b(aerial|bird|overhead)\b", re.I), "high angle crane"),
]

_SETTING_DEFAULT = "unspecified interior/exterior"


def _guess_style(text: str) -> str:
    for pat, style in _STYLE_RULES:
        if pat.search(text):
            return style
    return "sakuga-jjk"


def _guess_camera(chunk: str) -> str:
    for pat, cam in _CAMERA_RULES:
        if pat.search(chunk):
            return cam
    return "static hold with subtle parallax"


def _split_scenes(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    parts = re.split(
        r"(?im)^(?:scene\s*\d*\s*[:.\-—]|#{1,3}\s*scene\s*|---+)\s*",
        text,
    )
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) > 1:
        return parts
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paras) > 1:
        return paras
    sentences = re.split(r"(?<=[.!?])\s+", text)
    if len(sentences) > 3:
        chunk = max(1, len(sentences) // 3)
        return [
            " ".join(sentences[i : i + chunk])
            for i in range(0, len(sentences), chunk)
        ]
    return [text]


def _scene_setting(chunk: str) -> str:
    m = re.search(
        r"(?:in|at|inside|on)\s+(?:the\s+)?([a-z][\w\s\-']{2,48})",
        chunk,
        re.I,
    )
    if m:
        return m.group(1).strip().rstrip(".,;")
    if re.search(r"\brain\b", chunk, re.I):
        return "outdoors, rain"
    if re.search(r"\bnight|moon|stars\b", chunk, re.I):
        return "night exterior"
    return _SETTING_DEFAULT


def _shot_duration(chunk: str) -> float:
    if re.search(r"\b(fight|battle|chase|impact)\b", chunk, re.I):
        return 2.5
    if re.search(r"\b(dialogue|talk|conversation)\b", chunk, re.I):
        return 4.0
    if re.search(r"\b(establish|wide|slow)\b", chunk, re.I):
        return 5.0
    return 3.0


def _shot_role(chunk: str) -> str:
    if re.search(r"\b(punch|hit|strike|impact|clash)\b", chunk, re.I):
        return "impact"
    if re.search(r"\b(windup|charge|prepare)\b", chunk, re.I):
        return "windup"
    if re.search(r"\b(after|fallen|quiet|still)\b", chunk, re.I):
        return "aftermath"
    if re.search(r"\b(wide|establish)\b", chunk, re.I):
        return "establish"
    if re.search(r"\b(say|speak|dialogue|whisper)\b", chunk, re.I):
        return "dialogue"
    return "hold"


def compile_prompt(text: str) -> dict[str, Any]:
    """Parse freeform director prompt into a StoryboardProject-compatible dict."""
    raw = (text or "").strip()
    style = _guess_style(raw)
    title_m = re.match(r"^(?:title\s*[:]\s*)?(.{0,80})", raw.split("\n", 1)[0])
    title = (title_m.group(1).strip() if title_m else "Untitled")[:80]
    if title.lower().startswith("scene"):
        title = "Untitled"

    project_id = re.sub(r"[^a-z0-9\-]+", "-", title.lower())[:32] or f"proj-{uuid.uuid4().hex[:8]}"
    scenes = _split_scenes(raw)

    shots: list[dict[str, Any]] = []
    panels: list[dict[str, Any]] = []
    for i, chunk in enumerate(scenes):
        pid = f"panel_{i + 1:02d}"
        sid = f"shot_{i + 1:02d}"
        dur = _shot_duration(chunk)
        setting = _scene_setting(chunk)
        camera = _guess_camera(chunk)
        role = _shot_role(chunk)
        panels.append({
            "id": pid,
            "page": "",
            "mood": "dramatic" if role in ("impact", "windup") else "calm",
            "duration": dur,
            "dialogue": [],
            "focus": [0.5, 0.45],
        })
        shots.append({
            "id": sid,
            "role": role,
            "panel_id": pid,
            "duration": dur,
            "motion_prompt": chunk[:400],
            "camera_prompt": camera,
            "transition": "cut",
        })

    if not shots:
        shots.append({
            "id": "shot_01",
            "role": "hold",
            "panel_id": "panel_01",
            "duration": 3.0,
            "motion_prompt": raw[:400] or "static anime frame",
            "camera_prompt": "static hold",
        })
        panels.append({"id": "panel_01", "duration": 3.0, "dialogue": []})

    return {
        "version": 2,
        "project_id": project_id,
        "title": title,
        "style": style,
        "aspect": "16:9",
        "fps": 24,
        "intensity": "shonen" if style.startswith("shonen") or "fight" in raw.lower() else "mild",
        "notes": raw[:2000],
        "panels": panels,
        "characters": [],
        "shots": shots,
        "style_prompt": STYLE_PROMPTS.get(style, ""),
        "scenes": [
            {
                "index": i,
                "setting": _scene_setting(s.get("motion_prompt", "")),
                "duration": s["duration"],
                "camera": s.get("camera_prompt", ""),
                "summary": (s.get("motion_prompt") or "")[:120],
            }
            for i, s in enumerate(shots)
        ],
    }