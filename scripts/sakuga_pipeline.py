"""End-to-end sakuga pipeline: extract → clean → colorize → choreograph → render → VFX."""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from PIL import Image, ImageOps

from scripts.atmosphere import SakugaFX, anime_grade
from scripts.character_bank import CharacterBank
from scripts.choreographer import choreograph_project
from scripts.colorizer import colorize_to_file
from scripts.config import get_config
from scripts.impact_frames import SakugaImpactFX
from scripts.manga_extractor import ASPECTS, enhance_lineart, export_manifest, extract_page, normalize_aspect
from scripts.bubble_cleaner import clean_and_save
from scripts.renderer import Clip, Timeline, VideoFileClip, conform_fps, encode, extract_native_audio, find_ffmpeg, log
from scripts.schemas import MangaPanel, StoryboardProject
from scripts.sound_designer import design_project
from scripts.style_engine import StyleEngine, load_style
from scripts.vfx_camera import VFXCamera


def new_project_id() -> str:
    return time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]


def build_project(inputs, style: str = "sakuga-jjk", aspect: str = "16:9", rtl: bool = True,
                  intensity: str = "shonen", project_id: str | None = None, erase_bubbles: bool = True,
                  colorize: bool = True, char_refs=None, draft: bool = False, model: str = "auto",
                  beats: int | None = None) -> StoryboardProject:
    cfg = get_config()
    cfg.ensure_dirs()
    pid = project_id or new_project_id()
    work = cfg.work_dir / pid
    panels_dir = work / "panels"
    clean_dir = work / "cleaned"
    color_dir = work / "colorized"
    panels_dir.mkdir(parents=True, exist_ok=True)

    from scripts.manga_sequencer import collect_pages
    pages = collect_pages(inputs)
    entries = []
    for pi, page in enumerate(pages):
        entries.extend(extract_page(page, panels_dir, rtl=rtl, aspect=aspect, page_index=pi))

    panels: list[MangaPanel] = []
    for e in entries:
        img = Image.open(e["image"]).convert("RGB")
        cleaned_path = clean_dir / f"{e['id']}.png"
        info = clean_and_save(img, cleaned_path, erase_bubbles=erase_bubbles, erase_sfx=False)
        src_for_color = info["image"]
        color_path = ""
        if colorize:
            color_path = str(colorize_to_file(src_for_color, color_dir / f"{e['id']}.png", style=style).resolve())
        panels.append(MangaPanel(
            id=e["id"], page=e["page"], page_index=e["page_index"], box=e["box"],
            image=e["image"], cleaned_image=info["image"], colorized_image=color_path,
            focus=e["focus"], mood=e["mood"], energy=e["energy"], radial=e.get("radial", 0),
            dialogue=info.get("dialogue", []), duration=3.0 if e["mood"] == "action" else 2.4,
            animate=True, speed_lines=e["mood"] == "action",
        ))

    project = StoryboardProject(
        project_id=pid, title=pid, style=style, aspect=aspect,  # type: ignore[arg-type]
        reading_order="rtl" if rtl else "ltr", intensity=intensity,  # type: ignore[arg-type]
        draft=draft, model=model, panels=panels, impact_frames=True, auto_sfx=True,
    )

    bank = CharacterBank(work)
    if char_refs:
        bank.add_refs(char_refs)
    else:
        for p in panels[:3]:
            src = p.cleaned_image or p.image
            if src and Path(src).is_file():
                bank.harvest_from_panel(Image.open(src).convert("RGB"), panel_id=p.id)
    project.characters = bank.characters

    choreograph_project(project, beats=beats)
    if project.auto_sfx:
        design_project(project, fetch_missing=False)

    export_manifest(
        [p.model_dump() if hasattr(p, "model_dump") else p.__dict__ for p in panels],
        work / "panels.json",
        meta={"project_id": pid, "style": style, "aspect": aspect, "reading_order": project.reading_order},
    )
    project.to_json(work / "storyboard.json")
    log(f"Sakuga project {pid}: {len(panels)} panels → {len(project.shots)} shots  ({work})")
    return project


def _size_for_aspect(aspect: str, preview: bool = False):
    from scripts.cli import ASPECTS
    # Extend with cinematic
    table = dict(ASPECTS)
    table["2.39:1"] = (1920, 804)
    w, h = table.get(aspect, (1280, 720))
    if preview:
        w, h = w // 2, h // 2
    return (max(2, w // 2 * 2), max(2, h // 2 * 2))


def render_project(project: StoryboardProject, out_path, seed: int = 7, workers: int = 4,
                   impact_frames: bool = False, auto_sfx: bool = False, bgm: str | None = None,
                   motion_ref: str | None = None, preview: bool = False, max_cost: float | None = 10.0,
                   no_sfx: bool = True, sfx_volume: float = 1.0, fx_intensity: float = 0.25,
                   aggressive_fx: bool = False) -> dict:
    """Clean studio path: soft Ken Burns + gentle camera. Impact/debris/synth SFX are opt-in."""
    from scripts.api_hooks import render_shots_parallel
    from scripts.ken_burns import KenBurns, prepare_source
    from scripts.model_router import estimate_cost, pick_model

    style = load_style(project.style)
    engine = StyleEngine(style, seed)
    size = _size_for_aspect(project.aspect, preview=preview)
    fps = int(project.fps or style["motion"].get("fps", 24))
    work = project.work_dir()
    raw_dir = work / "raw_shots"
    sakuga = style.get("sakuga", {})

    if motion_ref:
        for s in project.shots:
            if s.role in ("dash", "impact", "clash", "follow_through"):
                s.motion_ref = motion_ref

    cost = estimate_cost(project.shots, draft=project.draft, override=project.model)
    if max_cost is not None and cost > max_cost and project.model != "offline":
        log(f"  estimated ${cost:.2f} > max_cost ${max_cost:.2f}; uncached shots use offline painterly path")

    videos = {}
    if project.model != "offline":
        videos = render_shots_parallel(
            project.shots, raw_dir, size, workers=workers, draft=project.draft,
            model_override=project.model)

    for s in project.shots:
        vid = videos.get(s.id)
        if vid and Path(vid).is_file():
            conf = raw_dir / f"{s.id}_24.mp4"
            try:
                conform_fps(vid, conf, fps=fps, on_twos=bool(s.on_twos and aggressive_fx))
                videos[s.id] = conf
                s.raw_clip = str(conf)
            except Exception as e:  # noqa: BLE001
                log(f"  [warn] conform failed for {s.id}: {e}")
                s.raw_clip = str(vid)

    clips = []
    native_parts = []
    for n, s in enumerate(project.shots):
        dur = float(s.duration)
        events = s.impacts or [] if (impact_frames and project.impact_frames) else []
        cues = []
        if auto_sfx and not no_sfx:
            cues = [{"type": c.type, "at": c.at, "gain": c.gain} for c in (s.sfx or [])]
        render = None
        vid = videos.get(s.id)
        if vid and Path(vid).is_file():
            try:
                vc = VideoFileClip(vid, size, fps, max_seconds=dur + 1.0)
                dur = min(dur, vc.duration)
                render = vc.render
                if "seedance" in (pick_model(s, project.draft, project.model)):
                    wav = work / f"{s.id}_native.wav"
                    if extract_native_audio(vid, wav):
                        native_parts.append(str(wav))
                        s.native_audio = True
            except Exception as e:  # noqa: BLE001
                log(f"  [warn] decode {s.id}: {e}")
        if render is None:
            src_path = s.start_frame or (project.panels[0].image if project.panels else None)
            if not src_path or not Path(src_path).is_file():
                continue
            img = engine.grade(prepare_source(Image.open(src_path).convert("RGB"), size, 1.12))
            # Soft multi-plane-friendly motions only
            motion = "zoom-in" if s.role in ("anticipation", "hold", "aftermath") else "drift"
            if s.role == "dash":
                motion = "pan-right"
            kb = KenBurns(img, size, dur, motion, style, seed + n, parallax=0.7)
            render = kb.render

        # Soft cinema camera always; impact ink / debris only when explicitly enabled
        if impact_frames and project.impact_frames:
            render = SakugaImpactFX(render, size, events, fps=fps, seed=seed + n,
                                    intensity=min(fx_intensity, 0.8), enabled=True).render
        render = VFXCamera(render, size, events, role=s.role, intensity=fx_intensity,
                           letterbox_on_climax=False, seed=seed + n,
                           chromatic=aggressive_fx, smear=aggressive_fx).render
        if aggressive_fx:
            render = SakugaFX(render, size, events, intensity="mild", seed=seed + n,
                              electric=False, splatter=False, focus=(0.5, 0.45)).render

        grain = min(float(style["stylization"].get("grain_amount", 0.015)), 0.03)
        bloom = min(float(style["atmosphere"].get("bloom_glow", 0.25)), 0.4)

        def graded(t, _r=render, _n=n):
            return anime_grade(_r(t), bloom=bloom, grain=grain, seed=seed,
                               frame_index=int(t * fps) + _n * 1000)

        tr = s.transition if s.transition in ("cut", "crossfade", "fade") else "crossfade"
        clips.append(Clip(dur, graded, tr, max(float(s.transition_duration), 0.35) if tr != "cut" else 0.0,
                          name=s.id, sfx=cues, ambience=[]))

    if not clips:
        raise RuntimeError("No shots could be rendered")

    tl = Timeline(clips)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sfx_wav = None
    # Prefer real library/Freesound files; synth only if auto_sfx and no beds — skipped by default
    if auto_sfx and not no_sfx and find_ffmpeg() and any(c.sfx for c in clips):
        from scripts.sfx import render_for_timeline
        sfx_wav = render_for_timeline(tl, out_path.with_name(out_path.stem + ".sfx.wav"), seed)

    native = native_parts[0] if len(native_parts) == 1 else None
    has_audio = bool(bgm or sfx_wav or native)
    target = out_path.with_name(out_path.stem + ".silent.mp4") if has_audio and find_ffmpeg() else out_path
    written = encode(tl, target, size, fps, crf=18)
    if has_audio and written.suffix == ".mp4":
        from scripts.audio_mixer import mix_audio
        mix_audio(written, out_path, bgm=bgm, sfx=sfx_wav, native_audio=native,
                  duration=tl.total, sfx_volume=sfx_volume, lufs=-14.0)
        written.unlink(missing_ok=True)
        written = out_path
    if sfx_wav:
        sfx_wav.unlink(missing_ok=True)

    project.to_json(work / "storyboard.json")
    return {
        "output": str(written.resolve()),
        "project_id": project.project_id,
        "work": str(work.resolve()),
        "panels": len(project.panels),
        "shots": len(project.shots),
        "duration": round(tl.total, 2),
        "style": project.style,
        "model": project.model,
        "estimated_cost_usd": cost,
        "impact_frames": bool(impact_frames and project.impact_frames),
    }
