"""Unified CLI for Anime Motion Studio (invoked by the Claude Code skill and /animate).

    python scripts/cli.py --mode photo  --input art.png [--input more.png] --style ghibli-painterly
    python scripts/cli.py --mode manga  --input page1.png page2.png   (or a folder of pages)
    python scripts/cli.py --mode script --input examples/sample_script.json
    python scripts/cli.py --mode script --input "Scene 1: A girl on a rooftop at night in the rain"
    python scripts/cli.py --list-styles
    python scripts/cli.py --self-test

Common: --style --duration --fps --voiceover --bgm --output (see --help for everything).
``--duration`` is the target length of the whole video (photo mode defaults to 8 s per image).
Progress goes to stderr; the last stdout line is a JSON summary: {"output": ..., "duration": ...}.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image, ImageOps  # noqa: E402

from scripts import __version__  # noqa: E402
from scripts.atmosphere import PARTICLE_KINDS, TRANSITIONS, LightRays, ParticleSystem  # noqa: E402
from scripts.ken_burns import MOTIONS, KenBurns, LayeredParallax, prepare_source  # noqa: E402
from scripts.renderer import CaptionTrack, Clip, Timeline, encode, find_ffmpeg, log  # noqa: E402
from scripts.style_engine import StyleEngine, list_styles, load_style  # noqa: E402

MODES = ["photo", "manga", "script", "sakuga"]
ASPECTS = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1080, 1080), "4:3": (1024, 768),
           "21:9": (1680, 720), "2.39:1": (1920, 804)}


# ----------------------------------------------------------------------------- shared helpers
def resolve_size(args, style: dict):
    bw, bh = ASPECTS[args.aspect]
    w, h = args.width or bw, args.height or bh
    if args.width and not args.height:
        h = round(args.width * bh / bw)
    if args.height and not args.width:
        w = round(args.height * bw / bh)
    fps = args.fps or int(style["motion"].get("fps", 24))
    if args.preview:
        w, h = w // 2, h // 2
        fps = args.fps or 12
    return (max(2, w // 2 * 2), max(2, h // 2 * 2)), fps


def output_path(args) -> Path:
    if args.output:
        p = Path(args.output)
        return p if p.suffix else p.with_suffix(".mp4")
    return Path("outputs") / f"{args.mode}_{time.strftime('%Y%m%d_%H%M%S')}.mp4"


def with_effects(render, size, particles: str, density: float, seed: int, rays: LightRays | None = None):
    """Wrap a clip renderer with particles and light rays (applied before transitions)."""
    ps = ParticleSystem(particles, size, density, seed) if particles and particles != "none" else None
    if ps is None and rays is None:
        return render

    def fx(t):
        img = render(t)
        if rays is not None:
            img = rays.render(img, t)
        if ps is not None:
            img = ps.render(img, t)
        return img
    return fx


def load_image(path) -> Image.Image:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Image not found: {p}")
    return ImageOps.exif_transpose(Image.open(p)).convert("RGB")


def parse_focus(s):
    if not s:
        return None
    x, y = (float(v) for v in s.split(","))
    return (min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0))


def style_particles(args, style) -> tuple[str, float]:
    at = style["atmosphere"]
    kind = at.get("particle_type", "none") if args.particles == "auto" else args.particles
    density = args.density if args.density is not None else float(at.get("particle_density", 0.6))
    return kind, density


def deliver(clips, args, size, fps, engine: StyleEngine, extra: dict | None = None) -> dict:
    """Encode clips (+ film finish and captions), mix audio, print and return a JSON summary."""
    tl = Timeline(clips)
    out = output_path(args)
    captions = CaptionTrack(tl.caption_cues(), size, engine.style) if any(c.caption for c in clips) else None

    def post(img, i, t):
        img = engine.finish(img, i)
        return captions.draw(img, t) if captions else img

    t0 = time.time()
    sfx_wav = None
    n_cues = sum(len(c.sfx) for c in clips)
    if not args.no_sfx and find_ffmpeg() and any(c.sfx or c.ambience for c in clips):
        from scripts.sfx import render_for_timeline
        log(f"Synthesizing sound effects ({n_cues} cue(s)) ...")
        sfx_wav = render_for_timeline(tl, out.with_name(out.stem + ".sfx.wav"), args.seed)
    has_audio = bool(args.voiceover or args.bgm or sfx_wav)
    target = out.with_name(out.stem + ".silent.mp4") if has_audio and find_ffmpeg() else out
    log(f"Rendering {tl.total:.1f}s @ {size[0]}x{size[1]} {fps}fps, style '{engine.name}', {len(clips)} clip(s)")
    written = encode(tl, target, size, fps, post, crf=args.crf)
    if has_audio and written.suffix == ".mp4":
        from scripts.audio_mixer import mix_audio
        log("Mixing audio ...")
        mix_audio(written, out, args.voiceover, args.bgm, tl.total, args.bgm_volume, duck=not args.no_duck,
                  sfx=sfx_wav, sfx_volume=args.sfx_volume)
        written.unlink(missing_ok=True)
        written = out
    if sfx_wav:
        sfx_wav.unlink(missing_ok=True)
    summary = {"output": str(written.resolve()), "mode": args.mode, "duration": round(tl.total, 2),
               "size": list(size), "fps": fps, "style": engine.name, "clips": len(clips),
               "sfx_cues": n_cues if sfx_wav else 0, "seconds_to_render": round(time.time() - t0, 1)}
    if written.suffix != ".mp4":
        summary["warning"] = "FFmpeg not found: wrote a GIF preview instead of MP4 (see README)."
    summary.update(extra or {})
    log(f"Done: {written}")
    print(json.dumps(summary))
    return summary


# ----------------------------------------------------------------------------- mode (a): photo
def run_photo(args):
    style = load_style(args.style)
    engine = StyleEngine(style, args.seed)
    size, fps = resolve_size(args, style)
    particles, density = style_particles(args, style)
    rays_amt = float(style["atmosphere"].get("light_rays", 0))
    mo = style["motion"]
    n = len(args.input)
    tdur = float(mo["transition_duration"])
    per = (args.duration + tdur * (n - 1)) / n if args.duration else 8.0
    zmax = max(mo["zoom_range"]) + 0.05
    clips = []
    for i, path in enumerate(args.input):
        img = engine.grade(prepare_source(load_image(path), size, zmax))
        kb = KenBurns(img, size, per, args.motion, style, args.seed + i, parse_focus(args.focus),
                      parallax=args.parallax)
        rays = LightRays(size, rays_amt, seed=args.seed + i) if rays_amt > 0 else None
        render = with_effects(kb.render, size, particles, density, args.seed + i, rays)
        cap = args.caption[i] if args.caption and i < len(args.caption) else None
        clips.append(Clip(per, render, args.transition or mo["transition_type"], tdur, cap, Path(path).name))
        log(f"  {Path(path).name}: motion={kb.path.motion} parallax={kb.path.parallax:.2f} {per:.1f}s")
    return deliver(clips, args, size, fps, engine)


# ----------------------------------------------------------------------------- mode (b): manga
def run_manga(args):
    from scripts import panel_animator as pa
    from scripts.manga_sequencer import build_clips, collect_pages, load_plan, plan_panels, save_plan
    meta = {}
    plan = None
    if args.plan:
        plan, meta = load_plan(args.plan)
    style = load_style(args.style or meta.get("style"))
    engine = StyleEngine(style, args.seed)
    size, fps = resolve_size(args, style)
    out = output_path(args)
    args.output = str(out)

    key = pa.api_key()
    if args.animate == "cloud" and not key:
        raise ValueError("--animate cloud needs a fal.ai key: set FAL_KEY (https://fal.ai/dashboard/keys)")
    use_cloud = args.animate == "cloud" or (args.animate == "auto" and bool(key))
    rtl = not (args.ltr or meta.get("ltr", False))

    debug_dir = out.parent / (out.stem + "_panels") if args.debug_panels else None
    if plan is None:
        pages = collect_pages(args.input)
        plan = plan_panels(pages, size, style, rtl=rtl, panel_duration=args.panel_duration,
                           speed_lines=args.speed_lines, establish=args.establish, seed=args.seed,
                           transition=args.transition, min_area=args.min_panel, debug_dir=debug_dir,
                           total_duration=args.duration, animated=use_cloud or bool(args.plan_out),
                           sfx=not args.no_sfx)
    n_pages = len({p.get("page") or p.get("image") for p in plan})

    if args.plan_out:
        preset = pa.resolve_model(args.anim_model)
        n_anim = sum(1 for p in plan if p.get("animate", True) and not p.get("establish"))
        est = round(sum(max(5.0, float(p["duration"])) for p in plan
                        if p.get("animate", True) and not p.get("establish")) * preset.price_per_s, 2)
        path = save_plan(plan, args.plan_out, {"style": style["name"], "ltr": not rtl, "model": preset.model_id})
        summary = {"plan": str(path.resolve()), "panels_dir": str(path.with_name(path.stem + "_panels").resolve()),
                   "pages": n_pages, "panels": len(plan), "animatable_panels": n_anim,
                   "animation_model": preset.label or preset.model_id, "estimated_cost_usd": est,
                   "fal_key_set": bool(key)}
        log(f"Plan written: {path}  ({len(plan)} panels, about ${est:.2f} to animate with {preset.model_id})")
        print(json.dumps(summary))
        return summary

    animator = None
    if use_cloud:
        animator = pa.PanelAnimator(args.anim_model, out.parent / ".anim_cache", args.anim_workers, args.color_mode)
    clips, stats = build_clips(plan, size, engine, fps=fps, rtl=rtl, seed=args.seed, animator=animator,
                               boil=args.boil, fx_intensity=args.fx_intensity, max_cost=args.max_cost)
    if args.particles not in ("auto", "none"):   # manga stays clean unless particles are requested
        kind, density = style_particles(args, style)
        for i, c in enumerate(clips):
            c.render = with_effects(c.render, size, kind, density, args.seed + i)
    extra = {"pages": n_pages, "panels": len(clips), "animation": "cloud" if animator else "offline",
             "animated_panels": stats["animated"], "offline_panels": stats["offline"]}
    if animator:
        extra["animation_model"] = animator.preset.model_id
        extra["estimated_cost_usd"] = stats.get("estimated_cost_usd", 0.0)
        if stats["failed"]:
            extra["failed_panels"] = stats["failed"]
    elif args.animate == "auto":
        extra["note"] = ("No FAL_KEY set: panels used the offline motion. Set FAL_KEY for real AI 2D animation "
                         "of every panel (see README 'Real 2D animation').")
    if debug_dir:
        extra["panel_debug_dir"] = str(debug_dir.resolve())
    return deliver(clips, args, size, fps, engine, extra)


# ----------------------------------------------------------------------------- mode (d): sakuga
def print_mode_banner(cfg=None):
    """Clear cloud vs offline banner at startup."""
    from scripts.config import get_config
    cfg = cfg or get_config()
    if cfg.has_any_video_key() or getattr(cfg, "luma_api_key", None) or getattr(cfg, "vidu_api_key", None):
        keys = []
        if cfg.fal_key:
            keys.append("fal.ai")
        if getattr(cfg, "luma_api_key", None):
            keys.append("Luma")
        if cfg.kling_api_key:
            keys.append("Kling")
        if getattr(cfg, "vidu_api_key", None):
            keys.append("Vidu")
        log(f"[cloud] Video APIs active: {', '.join(keys) or 'custom'}. Heavy 2D animation runs remotely (no local GPU).")
    else:
        log("[offline] Painterly mode — no cloud video key set. Soft multi-plane camera + atmospheric lighting.")
        log("         Add LUMA_API_KEY or FAL_KEY to .env for studio-grade AI animation (see .env.example).")


def _apply_export_preset(args):
    """Map --preset to aspect / size / crf hints."""
    preset = getattr(args, "preset", None)
    if not preset:
        return
    table = {
        "youtube-4k": dict(aspect="16:9", width=3840, height=2160, crf=18),
        "youtube-1080p": dict(aspect="16:9", width=1920, height=1080, crf=18),
        "reels-9x16": dict(aspect="9:16", width=1080, height=1920, crf=20),
        "x-720p": dict(aspect="16:9", width=1280, height=720, crf=23),
        "discord-8mb": dict(aspect="16:9", width=1280, height=720, crf=28),
    }
    cfg = table.get(preset) or {}
    for k, v in cfg.items():
        if k == "aspect":
            args.aspect = v
        elif k == "width" and not args.width:
            args.width = v
        elif k == "height" and not args.height:
            args.height = v
        elif k == "crf":
            args.crf = v


def run_sakuga(args):
    """Clean studio pipeline (offline painterly by default; cloud when keys exist)."""
    from scripts.config import get_config
    from scripts.remotion_bridge import render_via_remotion, resolve_engine
    from scripts.sakuga_pipeline import build_project, render_project

    cfg = get_config()
    cfg.ensure_dirs()
    print_mode_banner(cfg)
    _apply_export_preset(args)
    style = args.style or "studio-ghibli"
    rtl = not args.ltr
    intensity = args.intensity or "mild"
    model = args.model or ("luma" if args.draft else "auto")
    if args.animate == "off" or model == "offline":
        if getattr(args, "allow_offline", False):
            model = "offline"
        elif not cfg.has_any_video_key():
            raise ValueError("Cloud key required (or pass --allow-offline).")
    elif not cfg.has_any_video_key() and getattr(args, "allow_offline", False):
        model = "offline"
    # Impact frames / synth SFX are opt-in
    want_impact = bool(getattr(args, "impact_frames", False)) and not getattr(args, "no_impact_frames", False)
    want_sfx = bool(getattr(args, "auto_sfx", False)) and not args.no_sfx
    project = build_project(
        args.input, style=style, aspect=args.aspect, rtl=rtl, intensity=intensity,
        erase_bubbles=not args.keep_bubbles, colorize=args.color_mode == "anime" or args.colorize,
        char_refs=args.char_ref, draft=bool(args.draft), model=model, beats=args.beats or 3,
    )
    project.impact_frames = want_impact
    out = output_path(args)
    args.output = str(out)

    if getattr(args, "fork_project", None):
        import shutil
        from pathlib import Path
        src = project.work_dir()
        dest = Path(args.fork_project)
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
            log(f"[fork] copied project → {dest}")

    engine = resolve_engine(getattr(args, "engine", "auto"))
    if engine == "remotion":
        # Stage cloud I2V clips onto ShotSpec.raw_clip for HybridMediaLayer (no Pillow encode)
        if project.model != "offline" and cfg.has_any_video_key():
            try:
                from scripts.api_hooks import render_shots_parallel
                from scripts.model_router import estimate_cost
                work = project.work_dir()
                raw_dir = work / "raw_shots"
                cost = estimate_cost(project.shots, draft=project.draft, override=project.model)
                if args.max_cost is None or cost <= args.max_cost:
                    videos = render_shots_parallel(
                        project.shots, raw_dir, (1280, 720),
                        workers=args.anim_workers, draft=project.draft, model_override=project.model)
                    for s in project.shots:
                        if videos.get(s.id):
                            s.raw_clip = str(videos[s.id])
            except Exception as e:  # noqa: BLE001
                log(f"[hybrid] cloud clip pre-pass skipped: {e}")
        summary = render_via_remotion(
            project, out,
            draft_overlay=bool(getattr(args, "draft_overlay", False)),
            bilingual=bool(getattr(args, "bilingual", False)),
            hybrid=bool(getattr(args, "hybrid", False)),
            bgm=args.bgm, voiceover=args.voiceover,
            shot_index=getattr(args, "shot", None),
            codec=getattr(args, "codec", "h264"),
            crf=args.crf,
            preview=bool(getattr(args, "remotion_preview", False) or args.preview),
        )
        summary["mode"] = "sakuga"
        summary["engine"] = "remotion"
        print(json.dumps(summary))
        return summary

    summary = render_project(
        project, out, seed=args.seed, workers=args.anim_workers,
        impact_frames=want_impact, auto_sfx=want_sfx, bgm=args.bgm, motion_ref=args.motion_ref,
        preview=args.preview, max_cost=args.max_cost, no_sfx=not want_sfx,
        sfx_volume=args.sfx_volume, fx_intensity=min(args.fx_intensity, 0.5),
        aggressive_fx=want_impact,
    )
    summary["mode"] = "sakuga"
    summary["engine"] = "python"
    print(json.dumps(summary))
    return summary


# ----------------------------------------------------------------------------- mode (c): script
def scene_sound(s):
    """Ambience beds and one-shots that match a script scene's setting, time and weather."""
    night = s.time_of_day == "night"
    beds = {"rain": "rain", "embers": "fire", "fireflies": "crickets", "snow": "wind"}
    amb = [beds[s.weather]] if s.weather in beds else []
    if s.setting == "city":
        amb.append("city")
    elif s.setting == "ocean":
        amb.append("waves")
    elif s.setting in ("forest", "field", "sakura"):
        amb.append("crickets" if night else "birds")
    if not amb or s.setting == "mountains":
        amb.append("wind")
    cues = []
    if s.weather == "rain" and night:
        cues.append({"type": "thunder", "at": round(s.duration * 0.4, 2), "gain": 0.6})
    return [{"type": a} for a in dict.fromkeys(amb)], cues


def run_script(args):
    from scripts import api_hooks
    from scripts.audio_bootstrap import default_bgm_path, ensure_audio_ready
    from scripts.config import MAX_DURATION_SEC
    from scripts.prompt_director import (
        clamp_duration, detect_style_from_text, expand_plain_prompt,
        infer_duration_from_story, parse_duration_from_text,
    )
    from scripts.renderer import VideoFileClip
    from scripts.script_storyboard import contact_sheet, flatten, paint_scene, parse_script, storyboard_to_json
    from scripts.sound_designer import design_script_scenes

    # Zero-touch synth audio (no cloud video key required)
    ensure_audio_ready(fetch=True)

    from scripts.remotion_bridge import remotion_ready, resolve_engine, script_board_to_project, mix_synth_audio, render_via_remotion

    src = " ".join(args.input)
    src_path = Path(src) if args.input and len(args.input) == 1 else None
    is_plain = not (src_path and src_path.is_file()) and not src.lstrip().startswith(("{", "["))

    # Natural-language style + duration (no flags required)
    nl_style = detect_style_from_text(src, args.style)
    nl_dur = parse_duration_from_text(src)
    if args.duration is not None:
        target = clamp_duration(args.duration)
    elif nl_dur is not None:
        target = nl_dur
    else:
        target = None

    if is_plain and (nl_style or target or not src_path):
        board = expand_plain_prompt(src, style=nl_style or args.style or "one-piece", duration=target)
        log(f"[prompt] plain-text → style={board['style']} duration={board['target_duration']:.0f}s "
            f"scenes={len(board['scenes'])} (max {MAX_DURATION_SEC}s)")
    else:
        board = parse_script(src)
        if not board.get("style"):
            board["style"] = nl_style or args.style
        if target is None and not args.duration:
            target = parse_duration_from_text(src) or infer_duration_from_story(src)

    style_name = args.style or board.get("style") or nl_style or "one-piece"
    style = load_style(style_name)
    engine = StyleEngine(style, args.seed)
    if board.get("resolution") and not (args.width or args.height):
        args.width, args.height = (int(v) for v in board["resolution"])
    if board.get("fps") and not args.fps:
        args.fps = int(board["fps"])
    size, fps = resolve_size(args, style)
    args.voiceover = args.voiceover or board.get("voiceover")
    args.bgm = args.bgm or board.get("bgm") or (str(default_bgm_path()) if default_bgm_path() else None)

    # Optional TTS from dialogue lines when a key/module is available
    dialogue = board.get("dialogue_lines") or []
    if not args.voiceover and dialogue:
        try:
            from scripts.edge_tts_voice import synthesize
            vo_path = Path("outputs") / f"_tts_{args.seed}.wav"
            vo_path.parent.mkdir(parents=True, exist_ok=True)
            got = synthesize(" ".join(dialogue), vo_path)
            if got:
                args.voiceover = str(got)
                log(f"[audio] TTS voiceover → {got}")
        except Exception as e:  # noqa: BLE001
            log(f"[audio] TTS skipped ({e})")

    shots = board["scenes"]
    # Lock character bank before Scene 1 (shared refs across chunks)
    try:
        from scripts.character_bank import CharacterBank
        from scripts.config import get_config
        bank = CharacterBank(get_config().work_dir / f"chars_{args.seed}")
        board["characters_locked"] = True
        log(f"[chars] character bank locked ({len(bank.characters)} sheet(s))")
    except Exception as e:  # noqa: BLE001
        log(f"[chars] bank skipped: {e}")

    mo = style["motion"]
    tdur = float(mo["transition_duration"])

    if args.scene_duration:
        for s in shots:
            s.duration = args.scene_duration
    if args.fit_voiceover and args.voiceover:
        from scripts.audio_mixer import probe_duration
        vd = probe_duration(args.voiceover)
        if vd:
            target = clamp_duration(vd + 0.8)
    if target is None:
        target = clamp_duration(sum(float(s.duration) for s in shots))
    else:
        target = clamp_duration(target)
    # Scale / re-chunk to target (12–15s scenes when >15s already from expand_plain_prompt)
    total = sum(float(s.duration) for s in shots)
    if total > 0 and abs(total - target) > 0.35:
        overlap = tdur * max(0, len(shots) - 1)
        k = (target + overlap) / max(total, 1e-6)
        for s in shots:
            s.duration = round(max(1.0, float(s.duration) * k), 2)
        log(f"  scene timing scaled x{k:.2f} to fit {target:.1f}s (clamped ≤{MAX_DURATION_SEC})")

    # Auto sound design for every scene (punches, Haki, etc.)
    if not args.no_sfx:
        design_script_scenes(shots, style_name=style["name"])
        args.no_sfx = False  # ensure deliver synthesizes

    out = output_path(args)
    args.output = str(out)
    _, density = style_particles(args, style)
    rays_amt = float(style["atmosphere"].get("light_rays", 0))
    use_api = args.use_api and (api_hooks.image_api_configured() or api_hooks.video_api_configured())
    if args.use_api and not use_api:
        log("[info] --use-api given but ANIME_IMAGE_API_URL / ANIME_VIDEO_API_URL are not set; painting offline.")

    want_impact = bool(style.get("sakuga", {}).get("impact_frames")) or getattr(args, "impact_frames", False)

    if not args.bgm:
        bp = default_bgm_path()
        if bp:
            args.bgm = str(bp)

    engine_name = resolve_engine(getattr(args, "engine", "auto"))
    out = output_path(args)
    args.output = str(out)
    sb_json = out.with_name(out.stem + "_storyboard.json")
    sb_json.parent.mkdir(parents=True, exist_ok=True)
    data = storyboard_to_json(board)
    data["style"] = style["name"]
    data["target_duration"] = target
    sb_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
    extra = {"storyboard_json": str(sb_json.resolve()), "scenes": len(shots),
             "style": style["name"], "target_duration": target}

    # Code-drawn path: JS StyleWorld → headless Chrome → ffmpeg (no Pillow plate loop)
    if engine_name == "remotion" and remotion_ready() and not args.storyboard_only:
        log("[engine] Remotion code-drawn frames (your styles, not Lemo-Opuscar skins)")
        project = script_board_to_project(board, bgm=args.bgm)
        summary = render_via_remotion(
            project, out, draft_overlay=bool(getattr(args, "draft_overlay", False)),
            bgm=args.bgm, voiceover=args.voiceover, codec=getattr(args, "codec", "h264"), crf=args.crf,
            preview=bool(getattr(args, "remotion_preview", False)),
        )
        if Path(summary.get("output") or out).is_file() and not getattr(args, "remotion_preview", False):
            mix_synth_audio(Path(summary["output"]), project, bgm=args.bgm, voiceover=args.voiceover)
        summary.update(extra)
        summary["mode"] = "script"
        summary["engine"] = "remotion-code"
        print(json.dumps(summary))
        return summary

    clips, thumbs = [], []
    for s in shots:
        log(f"  scene {s.index + 1}/{len(shots)}: {s.setting}/{s.time_of_day} cam={s.camera} "
            f"fx={s.weather or '-'} {s.duration:.1f}s")
        meta = {"sun": (0.2, 0.05)}
        render = thumb = None
        if s.video and Path(s.video).is_file():
            vc = VideoFileClip(s.video, size, fps, s.duration)
            render, thumb = vc.render, vc.render(0)
        else:
            img = load_image(s.image) if s.image else None
            if img is None and use_api:
                img = api_hooks.generate_image(s.prompt, (size[0] * 5 // 4, size[1] * 5 // 4), style["name"], s.seed)
                if api_hooks.video_api_configured():
                    vp = api_hooks.generate_video(s.prompt, size, s.duration, style["name"], s.seed, img)
                    if vp:
                        vc = VideoFileClip(vp, size, fps, s.duration)
                        render, thumb = vc.render, vc.render(0)
            if render is None and img is not None:
                img = engine.grade(prepare_source(img, size, max(mo["zoom_range"]) + 0.05))
                kb = KenBurns(img, size, s.duration, s.camera, style, s.seed)
                render, thumb = kb.render, img
            elif render is None:
                layers, meta = paint_scene(s, size, style)
                layers = [(engine.grade(layer), d) for layer, d in layers]
                lp = LayeredParallax(layers, size, s.duration, s.camera, style, s.seed)
                render, thumb = lp.render, flatten(layers)
        thumbs.append(thumb)
        if args.storyboard_only:
            continue
        particles = s.weather or "none"
        if args.particles != "auto":
            particles = args.particles
        rays = None
        if rays_amt > 0 and s.time_of_day != "night" and s.weather not in ("rain", "snow"):
            sx, sy = meta["sun"]
            rays = LightRays(size, rays_amt, origin=(sx, min(sy, 0.3) - 0.1), seed=s.seed)
        render = with_effects(render, size, particles, density, s.seed, rays)
        if want_impact:
            from scripts.impact_frames import SakugaImpactFX
            from scripts.schemas import ImpactEvent
            evs = [ImpactEvent(t=float(s.duration) * 0.45, kind="heavy_punch", invert=True,
                               intensity=1.0, hit_stop_frames=2)]
            render = SakugaImpactFX(render, size, evs, fps=fps, seed=s.seed, intensity=0.85, enabled=True).render
        tr = s.transition or args.transition or mo["transition_type"]
        amb = getattr(s, "ambience", None) or []
        cues = getattr(s, "sfx", None) or []
        if not amb and not cues and not args.no_sfx:
            amb, cues = scene_sound(s)
        clips.append(Clip(s.duration, render, tr, tdur, None if args.no_captions else (s.caption or None),
                          f"scene{s.index + 1}", sfx=cues, ambience=amb))

    sb_png = out.with_name(out.stem + "_storyboard.png")
    contact_sheet(board, thumbs, sb_png)
    extra["storyboard_png"] = str(sb_png.resolve())
    log(f"Storyboard: {sb_json}  +  {sb_png}")
    if args.storyboard_only:
        summary = {"output": None, "mode": "script", **extra,
                   "duration": round(sum(s.duration for s in shots) - tdur * max(0, len(shots) - 1), 2)}
        print(json.dumps(summary))
        return summary
    if engine_name != "python" and not getattr(args, "allow_offline", False):
        raise ValueError(
            "Code-drawn Remotion engine needs `cd studio && npm install` once. "
            "In Claude use /animate after that. Pass --allow-offline only for Pillow."
        )
    return deliver(clips, args, size, fps, engine, extra)


# ----------------------------------------------------------------------------- misc
def list_styles_cmd():
    rows = []
    for name in list_styles():
        st = load_style(name)
        rows.append({"name": name, "display_name": st.get("display_name", name),
                     "description": st.get("description", ""),
                     "particle_type": st["atmosphere"]["particle_type"],
                     "transition_type": st["motion"]["transition_type"]})
        log(f"  {name:20s} {st.get('description', '')}")
    print(json.dumps({"styles": rows}))


def build_parser():
    p = argparse.ArgumentParser(
        prog="anime-motion-studio",
        description="Anime-style motion video generator (photo / manga / script modes).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--mode", choices=MODES, help="photo / manga / script / sakuga (fight choreography pipeline)")
    p.add_argument("--input", "-i", nargs="+", action="extend", default=None,
                   help="image(s) / page(s) / folder / script file, or inline script text in script mode")
    p.add_argument("--output", "--out", "-o", default=None, help="output .mp4 (default outputs/<mode>_<time>.mp4)")
    p.add_argument("--style", default=None, help=f"preset name or JSON path ({', '.join(list_styles())})")
    p.add_argument("--duration", type=float, default=None,
                   help="target total length in seconds (photo default: 8 s per image)")
    p.add_argument("--fps", type=int, default=None, help="frames per second (default: the style's fps)")
    p.add_argument("--voiceover", default=None, help="narration audio file (kept clear)")
    p.add_argument("--bgm", default=None, help="background music (looped, ducked under voice)")
    p.add_argument("--list-styles", action="store_true", help="list style presets and exit")
    p.add_argument("--self-test", action="store_true", help="check dependencies and render a test clip")

    o = p.add_argument_group("look & output")
    o.add_argument("--aspect", default="16:9", choices=list(ASPECTS))
    o.add_argument("--width", type=int, default=None)
    o.add_argument("--height", type=int, default=None)
    o.add_argument("--preview", action="store_true", help="fast draft: half size, 12 fps")
    o.add_argument("--crf", type=int, default=18, help="H.264 quality (lower = better/larger)")
    o.add_argument("--seed", type=int, default=7, help="random seed (same seed = same video)")
    o.add_argument("--particles", default="auto", choices=["auto"] + PARTICLE_KINDS,
                   help="auto = style default (photo) / scene weather (script) / none (manga)")
    o.add_argument("--density", type=float, default=None, help="particle density multiplier")
    o.add_argument("--transition", default=None, choices=TRANSITIONS, help="override the style's transition")
    o.add_argument("--bgm-volume", type=float, default=0.22)
    o.add_argument("--no-duck", action="store_true", help="do not duck BGM under the voiceover / SFX")
    o.add_argument("--no-sfx", action="store_true", help="no synthesized sound effects or ambience")
    o.add_argument("--sfx-volume", type=float, default=1.0, help="sound-effects level")

    e = p.add_argument_group("hybrid engine (Upgrades 101–200)")
    e.add_argument("--engine", choices=["auto", "python", "remotion"], default="auto",
                   help="python = Pillow/FFmpeg path; remotion = studio/ Remotion; auto = remotion if Node ready")
    e.add_argument("--hybrid", action="store_true",
                   help="cloud AI hero shots + Remotion/GLSL for skies, VFX, titles")
    e.add_argument("--draft-overlay", action="store_true",
                   help="burn timecode/shot metadata (hidden on final unless set)")
    e.add_argument("--shot", type=int, default=None, help="render only shot index N (Remotion --frames)")
    e.add_argument("--codec", choices=["h264", "prores", "webm"], default="h264")
    e.add_argument("--bilingual", action="store_true", help="Japanese above English subtitles")
    e.add_argument("--fork-project", default=None, help="copy work dir and re-style for A/B tests")
    e.add_argument("--preset", choices=["youtube-4k", "youtube-1080p", "reels-9x16", "x-720p", "discord-8mb"],
                   default=None, help="export profile")
    e.add_argument("--doctor", action="store_true", help="diagnose Python/Node/Remotion/FFmpeg/API keys")
    e.add_argument("--remotion-preview", action="store_true",
                   help="launch npx remotion studio (live scrubbing) instead of encoding")
    e.add_argument("--allow-offline", action="store_true",
                   help="permit Pillow offline encode when no cloud key (off by default)")

    a = p.add_argument_group("photo mode")
    a.add_argument("--motion", default="auto", choices=MOTIONS)
    a.add_argument("--focus", default=None, help="zoom target x,y in 0..1, e.g. 0.6,0.4")
    a.add_argument("--parallax", type=float, default=None, help="depth strength override (0 = flat)")
    a.add_argument("--caption", action="append", help="caption for each image (repeatable)")

    m = p.add_argument_group("manga mode")
    m.add_argument("--ltr", action="store_true",
                   help="left-to-right reading order / --reading-order ltr (default right-to-left)")
    m.add_argument("--reading-order", choices=["rtl", "ltr"], default=None,
                   help="panel reading order (overrides --ltr)")
    m.add_argument("--panel-duration", type=float, default=None, help="base seconds per panel")
    m.add_argument("--speed-lines", choices=["auto", "always", "never"], default=None)
    m.add_argument("--establish", action="store_true", help="show each full page before its panels")
    m.add_argument("--min-panel", type=float, default=0.015, help="minimum panel area (fraction of page)")
    m.add_argument("--debug-panels", action="store_true", help="save pages with detected panels outlined")
    m.add_argument("--animate", choices=["auto", "cloud", "off"], default="auto",
                   help="real 2D animation of each panel through fal.ai (auto = when FAL_KEY is set)")
    m.add_argument("--anim-model", default=None,
                   help="animation model preset (h3max, h3max-draft, flux3max, kling4, wan3, hailuo23, "
                        "seedance25) or a full fal model id; default h3max or $ANIME_FAL_MODEL")
    m.add_argument("--anim-workers", type=int, default=4, help="panels animated in parallel")
    m.add_argument("--max-cost", type=float, default=10.0, help="abort if the estimated animation cost (USD) "
                                                                "of uncached panels is higher")
    m.add_argument("--color-mode", choices=["keep", "anime"], default="keep",
                   help="keep = original art (B&W stays B&W); anime = colorize while animating")
    m.add_argument("--plan-out", default=None, help="write a panel plan JSON (+ panel PNGs) and stop")
    m.add_argument("--plan", default=None, help="render from a (possibly edited) panel plan JSON")
    m.add_argument("--boil", type=float, default=1.0, help="hand-drawn line boil on offline panels (0 = off)")
    m.add_argument("--fx-intensity", type=float, default=1.0, help="impact frame / shake strength (0 = off)")

    k = p.add_argument_group("sakuga pipeline")
    k.add_argument("--draft", action="store_true", help="cheap Wan/draft preview path")
    k.add_argument("--model", default=None,
                   help="auto|wan|kling|seedance|offline (or anim preset id)")
    k.add_argument("--motion-ref", default=None, help="martial-arts / motion-control reference video")
    k.add_argument("--char-ref", action="append", default=None, help="character reference image (repeatable)")
    k.add_argument("--intensity", choices=["mild", "shonen", "seinen"], default=None,
                   help="VFX / gore / debris intensity")
    k.add_argument("--impact-frames", action="store_true", default=False,
                   help="opt-in ink impact flashes (off by default — avoids strobe artifacts)")
    k.add_argument("--no-impact-frames", action="store_true", help="force-disable impact frames")
    k.add_argument("--auto-sfx", action="store_true", default=False,
                   help="opt-in SFX mapping (prefer --bgm or Freesound assets; synth off by default)")
    k.add_argument("--colorize", action="store_true", help="force offline/cloud manga colorization")
    k.add_argument("--keep-bubbles", action="store_true", help="do not inpaint speech bubbles")
    k.add_argument("--beats", type=int, default=None, help="shots per action panel (3–5)")

    s = p.add_argument_group("script mode")
    s.add_argument("--storyboard-only", action="store_true", help="write storyboard JSON + contact sheet only")
    s.add_argument("--use-api", action="store_true", help="use ANIME_IMAGE/VIDEO_API_URL hooks if configured")
    s.add_argument("--scene-duration", type=float, default=None, help="force every scene to this length")
    s.add_argument("--fit-voiceover", action="store_true", help="fit total length to the voiceover")
    s.add_argument("--no-captions", action="store_true")

    t = p.add_argument_group("self-test")
    t.add_argument("--keep", action="store_true", help="keep the self-test clip in outputs/")
    t.add_argument("--quick", action="store_true", help="self-test at low resolution")
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        from scripts.config import get_config
        cfg = get_config()  # load .env early
        if getattr(args, "doctor", False):
            from scripts.remotion_bridge import doctor
            from scripts.renderer import find_ffmpeg
            info = doctor()
            info["ffmpeg"] = find_ffmpeg()
            info["fal_key"] = bool(cfg.fal_key)
            info["luma_key"] = bool(getattr(cfg, "luma_api_key", None))
            info["freesound"] = bool(cfg.freesound_api_key)
            print(json.dumps(info, indent=2))
            return info
        if args.mode and args.mode != "sakuga" and not args.self_test and not args.list_styles:
            print_mode_banner(cfg)
        if args.self_test:
            from scripts.self_test import run
            sys.exit(run(keep=args.keep, quick=args.quick))
        if args.list_styles:
            return list_styles_cmd()
        if getattr(args, "reading_order", None) == "ltr":
            args.ltr = True
        if args.plan and not args.mode:
            args.mode = "manga"
        # Plain-text prompt with no --mode → script pipeline (One Piece zero-touch)
        if not args.mode and args.input:
            p = Path(args.input[0]) if len(args.input) == 1 else None
            looks_image = p and p.is_file() and p.suffix.lower() in (
                ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
            looks_json = p and p.is_file() and p.suffix.lower() == ".json"
            if not looks_image and not looks_json:
                args.mode = "script"
                log("[prompt] plain-text detected → --mode script (auto style/duration/audio)")
        if not args.mode or not (args.input or (args.mode == "manga" and args.plan)):
            parser.error("--mode and --input are required (or use --list-styles / --self-test / --doctor)")
        if args.duration is not None and args.duration <= 0:
            parser.error("--duration must be positive")
        if args.duration is not None and args.duration > 300:
            from scripts.config import MAX_DURATION_SEC
            log(f"[duration] clamping --duration {args.duration} → {MAX_DURATION_SEC}s")
            args.duration = float(MAX_DURATION_SEC)
        return {"photo": run_photo, "manga": run_manga, "script": run_script,
                "sakuga": run_sakuga}[args.mode](args)
    except (FileNotFoundError, ValueError) as e:
        log(f"error: {e}")
        print(json.dumps({"error": str(e)}))
        sys.exit(2)
    except RuntimeError as e:
        log(f"error: {e}")
        print(json.dumps({"error": (str(e).splitlines() or ['runtime error'])[0]}))
        sys.exit(3)
    except KeyboardInterrupt:
        log("interrupted")
        sys.exit(130)


if __name__ == "__main__":
    main()
