"""Pydantic (or lightweight fallback) schemas for the sakuga pipeline.

Every stage passes validated JSON: panels → characters → shots → impacts → audio → project.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

try:
    from pydantic import BaseModel, Field, field_validator
except ImportError:  # offline / minimal install
    class BaseModel:  # type: ignore[no-redef]
        def __init__(self, **data):
            for k, v in data.items():
                setattr(self, k, v)

        def model_dump(self, **_):
            return {k: _dump(v) for k, v in self.__dict__.items() if not k.startswith("_")}

        def model_dump_json(self, **kwargs):
            import json
            return json.dumps(self.model_dump(), **kwargs)

        @classmethod
        def model_validate(cls, data):
            if isinstance(data, cls):
                return data
            return cls(**dict(data))

    def Field(default=None, **_):  # noqa: N802
        return default

    def field_validator(*_a, **_k):  # noqa: ARG001
        def deco(fn):
            return fn
        return deco


def _dump(v):
    if isinstance(v, BaseModel):
        return v.model_dump()
    if isinstance(v, list):
        return [_dump(x) for x in v]
    if isinstance(v, dict):
        return {k: _dump(x) for k, x in v.items()}
    return v


AspectRatio = Literal["16:9", "9:16", "2.39:1", "1:1", "4:3", "21:9"]
Intensity = Literal["mild", "shonen", "seinen"]
ReadingOrder = Literal["rtl", "ltr"]
ModelChoice = Literal["auto", "wan", "kling", "seedance", "offline", "h3max", "h3max-draft",
                      "flux3max", "kling4", "wan3", "hailuo23", "seedance25"]
ShotRole = Literal["anticipation", "dash", "windup", "impact", "clash", "follow_through",
                   "aftermath", "hold", "dialogue", "establish"]


class MangaPanel(BaseModel):
    id: str
    page: str = ""
    page_index: int = 0
    box: Optional[list[int]] = None  # [x0,y0,x1,y1]
    image: str = ""
    cleaned_image: str = ""
    colorized_image: str = ""
    focus: list[float] = Field(default_factory=lambda: [0.5, 0.45])
    mood: str = "calm"
    energy: float = 0.0
    radial: float = 0.0
    dialogue: list[dict[str, Any]] = Field(default_factory=list)
    duration: float = 3.0
    animate: bool = True
    speed_lines: bool = False


class CharacterSheet(BaseModel):
    id: str
    name: str = ""
    ref_images: list[str] = Field(default_factory=list)
    notes: str = ""
    colors: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class ImpactEvent(BaseModel):
    t: float  # seconds within the shot
    kind: str = "heavy_punch"  # heavy_punch, sword_clash, explosion, ...
    intensity: float = 1.0
    hit_stop_frames: int = 0
    shake: float = 1.0
    invert: bool = True
    chromatic: bool = False


class AudioCue(BaseModel):
    type: str
    at: float = 0.0
    gain: float = 1.0
    path: str = ""  # optional sample file override
    source: str = "synth"  # synth | freesound | native | file


class ShotSpec(BaseModel):
    id: str
    role: ShotRole = "hold"
    panel_id: str = ""
    duration: float = 2.0
    start_frame: str = ""  # path to start keyframe image
    end_frame: str = ""
    motion_prompt: str = ""
    camera_prompt: str = ""
    model: str = "auto"
    motion_ref: str = ""
    char_refs: list[str] = Field(default_factory=list)
    impacts: list[ImpactEvent] = Field(default_factory=list)
    sfx: list[AudioCue] = Field(default_factory=list)
    ambience: list[AudioCue] = Field(default_factory=list)
    transition: str = "cut"
    transition_duration: float = 0.0
    on_twos: bool = False
    raw_clip: str = ""
    native_audio: bool = False


class StoryboardProject(BaseModel):
    version: int = 2
    project_id: str = "project"
    title: str = ""
    style: str = "sakuga-jjk"
    aspect: AspectRatio = "16:9"
    reading_order: ReadingOrder = "rtl"
    intensity: Intensity = "shonen"
    fps: int = 24
    draft: bool = False
    model: str = "auto"
    bgm: str = ""
    impact_frames: bool = False
    auto_sfx: bool = False
    panels: list[MangaPanel] = Field(default_factory=list)
    characters: list[CharacterSheet] = Field(default_factory=list)
    shots: list[ShotSpec] = Field(default_factory=list)
    notes: str = ""

    def work_dir(self, root: Any = None) -> Any:
        from pathlib import Path
        from scripts.config import get_config
        base = Path(root) if root else get_config().work_dir
        return base / self.project_id

    def to_json(self, path: Any) -> Any:
        from pathlib import Path
        import json
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.model_dump() if hasattr(self, "model_dump") else _dump(self)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    @classmethod
    def from_json(cls, path: Any) -> "StoryboardProject":
        from pathlib import Path
        import json
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if hasattr(cls, "model_validate"):
            return cls.model_validate(data)
        return cls(**data)
