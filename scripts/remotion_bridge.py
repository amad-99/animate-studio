"""Convert StoryboardProject → RenderManifest, stage assets, invoke Remotion.

Never mutates the Python encode path; used only when --engine remotion|auto.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from scripts.config import ROOT
from scripts.render_manifest import (
    AudioCueManifest,
    AudioManifest,
    ImpactCue,
    MediaLayer,
    RenderManifest,
    ShotManifest,
    SubtitleCue,
)
from scripts.renderer import log
from scripts.schemas import StoryboardProject

STUDIO = ROOT / "studio"
PUBLIC = STUDIO / "public"
MANIFEST_PATH = PUBLIC / "project_manifest.json"
ASPECT_SIZE = {
    "16:9": (1280, 720),
    "9:16": (720, 1280),
    "1:1": (1080, 1080),
    "4:3": (1024, 768),
    "21:9": (1680, 720),
    "2.39:1": (1920, 804),
}


def node_available() -> bool:
    return shutil.which("node") is not None and shutil.which("npm") is not None


def remotion_ready() -> bool:
    return node_available() and (STUDIO / "package.json").is_file() and (
        (STUDIO / "node_modules" / "remotion").is_dir() or (STUDIO / "node_modules").is_dir()
    )


def resolve_engine(requested: str) -> str:
    """Return 'remotion' or 'python'. Default 'auto' prefers code-drawn Remotion (Chrome frames)."""
    req = (requested or "auto").lower()
    if req == "python":
        return "python"
    if remotion_ready():
        return "remotion"
    if req == "remotion":
        raise RuntimeError(
            "Remotion is not installed. In Claude you don't type this yourself — but the plugin needs "
            "`cd studio && npm install` once so Chrome can screenshot JS frames."
        )
    log("[engine] studio/node_modules missing — install with: cd studio && npm install")
    return "python"


def _stage_file(src: str | Path | None, dest_dir: Path, prefix: str) -> str:
    if not src:
        return ""
    p = Path(src)
    if not p.is_file():
        return ""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{prefix}{p.suffix or '.bin'}"
    if p.resolve() != dest.resolve():
        shutil.copy2(p, dest)
    # Remotion staticFile path (relative to public/)
    rel = dest.relative_to(PUBLIC).as_posix()
    return rel


def storyboard_to_manifest(
    project: StoryboardProject,
    *,
    draft_overlay: bool = False,
    bilingual: bool = False,
    hybrid: bool = False,
    bgm: str | None = None,
    voiceover: str | None = None,
    shaders: list[str] | None = None,
) -> RenderManifest:
    """Stage media/audio into studio/public and build a validated RenderManifest."""
    media_dir = PUBLIC / "media"
    audio_dir = PUBLIC / "audio"
    media_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    w, h = ASPECT_SIZE.get(project.aspect, (1280, 720))
    fps = int(project.fps or 24)
    shots_out: list[ShotManifest] = []
    audio_cues: list[AudioCueManifest] = []
    subtitles: list[SubtitleCue] = []
    t_ms = 0.0

    panel_by_id = {p.id: p for p in (project.panels or [])}

    for i, s in enumerate(project.shots or []):
        dur_ms = max(100.0, float(s.duration) * 1000.0)
        layers: list[MediaLayer] = []
        media: MediaLayer | None = None

        if s.raw_clip and Path(s.raw_clip).is_file():
            rel = _stage_file(s.raw_clip, media_dir, f"shot_{s.id}_vid")
            if rel:
                media = MediaLayer(kind="video", src=rel, startMs=t_ms, durationMs=dur_ms)
                layers.append(media)
        else:
            src = s.start_frame
            if not src and s.panel_id and s.panel_id in panel_by_id:
                p = panel_by_id[s.panel_id]
                src = p.colorized_image or p.cleaned_image or p.image
            if not src and project.panels:
                p = project.panels[min(i, len(project.panels) - 1)]
                src = p.colorized_image or p.cleaned_image or p.image
            rel = _stage_file(src, media_dir, f"shot_{s.id}_img")
            if rel:
                media = MediaLayer(kind="image", src=rel, startMs=t_ms, durationMs=dur_ms)
                layers.append(media)

        impacts = [
            ImpactCue(tMs=t_ms + float(ev.t) * 1000.0, kind=ev.kind, intensity=float(ev.intensity))
            for ev in (s.impacts or [])
        ]

        for cue in s.sfx or []:
            if cue.path and Path(cue.path).is_file():
                rel = _stage_file(cue.path, audio_dir, f"sfx_{s.id}_{cue.type}")
                if rel:
                    audio_cues.append(AudioCueManifest(
                        src=rel, startMs=t_ms + float(cue.at) * 1000.0,
                        gain=float(cue.gain), type=cue.type))

        # Dialogue → subtitle cues
        panel = panel_by_id.get(s.panel_id)
        if panel:
            for d in panel.dialogue or []:
                text = (d.get("text") or "").strip()
                if text:
                    subtitles.append(SubtitleCue(
                        startMs=t_ms, endMs=t_ms + dur_ms * 0.85,
                        text=text, speaker=d.get("speaker") or ""))

        shots_out.append(ShotManifest(
            id=s.id, role=s.role, startMs=t_ms, durationMs=dur_ms,
            transition=s.transition or "crossfade",
            transitionMs=float(s.transition_duration or 0.35) * 1000.0,
            media=media, layers=layers, impacts=impacts,
            camera="dolly_zoom" if s.role in ("dash", "impact") else "pan",
        ))
        t_ms += dur_ms - float(s.transition_duration or 0) * 1000.0 * 0.5

    total_ms = max(t_ms, sum(s.durationMs for s in shots_out) * 0.5, 1000.0)
    duration_frames = max(1, int(round(total_ms / 1000.0 * fps)))

    bgm_rel = _stage_file(bgm or project.bgm, audio_dir, "bgm") if (bgm or project.bgm) else ""
    vo_rel = _stage_file(voiceover, audio_dir, "voiceover") if voiceover else ""

    panels_out = []
    for p in project.panels or []:
        rel = _stage_file(p.cleaned_image or p.image, media_dir, f"panel_{p.id}")
        panels_out.append({
            "id": p.id, "box": p.box, "src": rel, "focus": p.focus,
            "mood": p.mood, "page_index": p.page_index,
        })

    chars = []
    for c in project.characters or []:
        refs = [_stage_file(r, media_dir, f"char_{c.id}_{i}") for i, r in enumerate(c.ref_images or [])]
        chars.append({"id": c.id, "name": c.name, "refs": [r for r in refs if r], "colors": c.colors})

    manifest = RenderManifest(
        projectId=project.project_id,
        title=project.title or project.project_id,
        fps=fps, width=w, height=h, aspect=project.aspect,
        durationFrames=duration_frames,
        style=project.style or "studio-ghibli",
        engine="hybrid" if hybrid else "remotion",
        draftOverlay=draft_overlay,
        bilingual=bilingual,
        hybrid=hybrid,
        shaders=shaders or ["film_finish", "halation"],
        shots=shots_out,
        audio=AudioManifest(bgm=bgm_rel, voiceover=vo_rel, cues=audio_cues),
        subtitles=subtitles,
        characters=chars,
        panels=panels_out,
        camera={"default": "pan"},
    )
    errs = manifest.validate_contract()
    if errs:
        raise ValueError("RenderManifest invalid: " + "; ".join(errs))
    return manifest


def write_manifest(manifest: RenderManifest, path: Path | None = None) -> Path:
    path = path or MANIFEST_PATH
    return manifest.to_json(path)


def run_remotion_render(
    out_path: Path,
    *,
    composition: str = "AnimeEpisode",
    frames: str | None = None,
    codec: str = "h264",
    crf: int = 18,
    preview_studio: bool = False,
) -> dict[str, Any]:
    """Invoke npx remotion render (or studio for live preview)."""
    if not remotion_ready():
        raise RuntimeError("Remotion studio workspace not ready (need node + studio/package.json)")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if preview_studio:
        cmd = ["npx", "remotion", "studio"]
        log(f"[remotion] launching Studio: {' '.join(cmd)}")
        subprocess.Popen(cmd, cwd=str(STUDIO), shell=(sys.platform == "win32"))
        return {"preview": True, "studio": str(STUDIO)}

    codec_flag = {
        "h264": ["--codec", "h264", "--crf", str(crf)],
        "prores": ["--codec", "prores", "--prores-profile", "4444"],
        "webm": ["--codec", "vp8"],
    }.get(codec, ["--codec", "h264", "--crf", str(crf)])

    cmd = ["npx", "remotion", "render", composition, str(out_path), *codec_flag]
    if frames:
        cmd.extend(["--frames", frames])

    log(f"[remotion] {' '.join(cmd)}")
    proc = subprocess.run(
        cmd, cwd=str(STUDIO), capture_output=True, text=True,
        shell=(sys.platform == "win32"), timeout=3600,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "remotion failed")[-800:]
        raise RuntimeError(f"Remotion render failed: {err}")
    return {
        "output": str(out_path.resolve()),
        "engine": "remotion",
        "composition": composition,
        "stdout_tail": (proc.stdout or "")[-400:],
    }


def render_via_remotion(
    project: StoryboardProject,
    out_path: Path | str,
    *,
    draft_overlay: bool = False,
    bilingual: bool = False,
    hybrid: bool = False,
    bgm: str | None = None,
    voiceover: str | None = None,
    shot_index: int | None = None,
    codec: str = "h264",
    crf: int = 18,
    preview: bool = False,
) -> dict[str, Any]:
    """Full bridge: convert → write manifest → render (or open Studio)."""
    # Optionally trim to one shot for --shot N
    if shot_index is not None and project.shots:
        idx = max(0, min(shot_index, len(project.shots) - 1))
        project.shots = [project.shots[idx]]

    manifest = storyboard_to_manifest(
        project, draft_overlay=draft_overlay, bilingual=bilingual,
        hybrid=hybrid, bgm=bgm, voiceover=voiceover,
    )
    write_manifest(manifest)

    frames = None
    if shot_index is not None and manifest.shots:
        s0 = manifest.shots[0]
        start_f = int(s0.startMs / 1000.0 * manifest.fps)
        end_f = start_f + max(1, int(s0.durationMs / 1000.0 * manifest.fps)) - 1
        frames = f"{start_f}-{end_f}"

    result = run_remotion_render(
        Path(out_path), frames=frames, codec=codec, crf=crf, preview_studio=preview,
    )
    result.update({
        "project_id": project.project_id,
        "manifest": str(MANIFEST_PATH.resolve()),
        "duration_frames": manifest.durationFrames,
        "style": manifest.style,
        "shots": len(manifest.shots),
    })
    return result


def script_board_to_project(board: dict, *, bgm: str | None = None) -> StoryboardProject:
    """Turn prompt_director / parse_script output into StoryboardProject for Remotion."""
    from scripts.schemas import AudioCue, ImpactEvent, ShotSpec

    style = board.get("style") or "one-piece"
    op = "one-piece" in style or "onepiece" in style
    shots = []
    for s in board.get("scenes") or []:
        dur = float(getattr(s, "duration", 4.0) or 4.0)
        sfx = []
        for c in getattr(s, "sfx", None) or []:
            if isinstance(c, dict):
                sfx.append(AudioCue(type=c.get("type", "impact"), at=float(c.get("at", 0)),
                                    gain=float(c.get("gain", 1)), source="synth"))
        impacts = []
        if op:
            impacts.append(ImpactEvent(t=dur * 0.45, kind="heavy_punch", invert=True, intensity=1.0))
        shots.append(ShotSpec(
            id=f"s{getattr(s, 'index', len(shots))}",
            role="clash" if op else "hold",
            duration=dur,
            motion_prompt=getattr(s, "description", "") or "",
            camera_prompt=getattr(s, "camera", "") or "pan",
            sfx=sfx,
            impacts=impacts,
            transition="wipe" if op else "crossfade",
            transition_duration=0.22 if op else 0.4,
        ))
    return StoryboardProject(
        project_id="prompt",
        title=board.get("title") or "episode",
        style=style,
        fps=int(board.get("fps") or 24),
        model="offline",
        bgm=bgm or board.get("bgm") or "",
        impact_frames=op,
        auto_sfx=True,
        shots=shots,
        notes=board.get("plain_prompt") or "",
    )


def mix_synth_audio(video_path: Path, project: StoryboardProject, bgm: str | None = None,
                    voiceover: str | None = None) -> Path:
    """Local synthesized SFX + looped BGM onto a Remotion silent (or video) MP4."""
    from scripts.audio_mixer import mix_audio
    from scripts.sfx import render_track, write_wav

    video_path = Path(video_path)
    total = sum(float(s.duration) for s in project.shots) or 8.0
    cues, t = [], 0.0
    beds = [{"type": "wind", "start": 0.0, "end": total, "gain": 0.12}]
    for s in project.shots:
        for c in s.sfx or []:
            cues.append({"type": c.type, "t": t + float(c.at), "gain": float(c.gain)})
        for ev in s.impacts or []:
            cues.append({"type": "heavy_impact", "t": t + float(ev.t), "gain": 1.0})
            cues.append({"type": "electric", "t": t + float(ev.t) + 0.05, "gain": 0.7})
        t += float(s.duration)
    sfx_wav = video_path.with_name(video_path.stem + ".sfx.wav")
    if cues:
        buf = render_track(cues, beds, total, seed=7)
        write_wav(buf, sfx_wav)
    out = video_path
    mixed = video_path.with_name(video_path.stem + "_mix.mp4")
    mix_audio(video_path, mixed, voiceover=voiceover, bgm=bgm or project.bgm or None,
              duration=total, sfx=sfx_wav if sfx_wav.is_file() else None, lufs=-14.0)
    if mixed.is_file() and mixed.stat().st_size > 1000:
        if mixed.resolve() != video_path.resolve():
            video_path.write_bytes(mixed.read_bytes())
            mixed.unlink(missing_ok=True)
        out = video_path
    sfx_wav.unlink(missing_ok=True)
    return out


def doctor() -> dict[str, Any]:
    """Diagnostic snapshot for --doctor."""
    info = {
        "node": shutil.which("node"),
        "npm": shutil.which("npm"),
        "studio_package": (STUDIO / "package.json").is_file(),
        "manifest_schema": (ROOT / "schemas" / "render_manifest.schema.json").is_file(),
        "remotion_ready": remotion_ready(),
    }
    if info["node"]:
        try:
            r = subprocess.run(["node", "-v"], capture_output=True, text=True, timeout=10)
            info["node_version"] = (r.stdout or "").strip()
        except Exception as e:  # noqa: BLE001
            info["node_version"] = str(e)
    return info
