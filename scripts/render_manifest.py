"""Pydantic models for the shared Remotion render manifest (v3).

Independent of StoryboardProject in scripts/schemas.py — bridge converts between them.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Optional

try:
    from pydantic import BaseModel, Field
except ImportError:  # pragma: no cover
    from scripts.schemas import BaseModel, Field  # type: ignore


class MediaLayer(BaseModel):
    kind: Literal["image", "video", "svg", "shader"] = "image"
    src: str = ""
    startMs: float = 0.0
    durationMs: float = 0.0


class ImpactCue(BaseModel):
    tMs: float = 0.0
    kind: str = "heavy_punch"
    intensity: float = 1.0


class ShotManifest(BaseModel):
    id: str
    role: str = "hold"
    startMs: float = 0.0
    durationMs: float = 2000.0
    transition: str = "crossfade"
    transitionMs: float = 350.0
    media: Optional[MediaLayer] = None
    layers: list[MediaLayer] = Field(default_factory=list)
    impacts: list[ImpactCue] = Field(default_factory=list)
    camera: str = "pan"
    caption: str = ""


class AudioCueManifest(BaseModel):
    src: str
    startMs: float = 0.0
    gain: float = 1.0
    type: str = ""


class AudioManifest(BaseModel):
    bgm: str = ""
    bgmVolume: float = 0.22
    voiceover: str = ""
    cues: list[AudioCueManifest] = Field(default_factory=list)


class SubtitleCue(BaseModel):
    startMs: float
    endMs: float
    text: str
    textJa: str = ""
    speaker: str = ""


class RenderManifest(BaseModel):
    manifestVersion: Literal["3.0"] = "3.0"
    projectId: str = "project"
    title: str = ""
    fps: int = 24
    width: int = 1280
    height: int = 720
    aspect: str = "16:9"
    durationFrames: int = 24
    style: str = "studio-ghibli"
    engine: Literal["remotion", "hybrid", "python"] = "remotion"
    draftOverlay: bool = False
    bilingual: bool = False
    hybrid: bool = False
    shaders: list[str] = Field(default_factory=list)
    shots: list[ShotManifest] = Field(default_factory=list)
    audio: AudioManifest = Field(default_factory=AudioManifest)
    subtitles: list[SubtitleCue] = Field(default_factory=list)
    characters: list[dict[str, Any]] = Field(default_factory=list)
    camera: dict[str, Any] = Field(default_factory=dict)
    fx: list[dict[str, Any]] = Field(default_factory=list)
    panels: list[dict[str, Any]] = Field(default_factory=list)

    def to_json(self, path: Path | str) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.model_dump() if hasattr(self, "model_dump") else self.__dict__
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    @classmethod
    def from_json(cls, path: Path | str) -> "RenderManifest":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if hasattr(cls, "model_validate"):
            return cls.model_validate(data)
        return cls(**data)

    def validate_contract(self) -> list[str]:
        """Lightweight checks mirroring schemas/render_manifest.schema.json."""
        errs: list[str] = []
        if self.manifestVersion != "3.0":
            errs.append(f"manifestVersion must be '3.0', got {self.manifestVersion!r}")
        if self.fps < 1:
            errs.append("fps must be >= 1")
        if self.width < 16 or self.height < 16:
            errs.append("width/height too small")
        if not self.shots:
            errs.append("shots must be non-empty for a full render")
        return errs
