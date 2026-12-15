"""Self-test: checks Python / Pillow / NumPy / FFmpeg, exercises every engine, and renders an
8-second test clip (two painted scenes, parallax, particles, light rays, captions, transition,
style grading, H.264 encode, and an audio-mix pass with a generated tone).

    python scripts/cli.py --self-test [--keep] [--quick]
    python scripts/self_test.py [--keep] [--quick]
Exit code 0 = everything needed for MP4 output works.
"""
from __future__ import annotations

import math
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[tuple[str, str, str]] = []


def check(name: str, ok: bool | None, detail: str = ""):
    status = "PASS" if ok else ("WARN" if ok is None else "FAIL")
    RESULTS.append((status, name, detail))
    print(f"  [{status}] {name}" + (f" - {detail}" if detail else ""), flush=True)
    return ok


def _tone(path: Path, seconds: float = 3.0, freq: float = 220.0):
    sr = 22050
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        frames = b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * freq * i / sr)
                                               * min(1.0, i / 2000, (seconds * sr - i) / 2000)))
                          for i in range(int(seconds * sr)))
        w.writeframes(frames)


def run(keep: bool = False, quick: bool = False, out_dir: str | None = None) -> int:
    print(f"Anime Motion Studio self-test  ({platform.system()} {platform.release()})", flush=True)
    print("\nDependencies", flush=True)
    py_ok = sys.version_info >= (3, 9)
    check("Python >= 3.9", py_ok, platform.python_version())
    try:
        import PIL
        from PIL import Image
        pil_ok = tuple(int(x) for x in PIL.__version__.split(".")[:2]) >= (9, 1)
        check("Pillow >= 9.1", pil_ok, PIL.__version__)
    except ImportError:
        check("Pillow", False, "not installed: pip install -r requirements.txt")
        return 1
    try:
        import numpy as np
        check("NumPy", True, np.__version__)
    except ImportError:
        check("NumPy", False, "not installed: pip install -r requirements.txt")
        return 1

    from scripts.renderer import ffmpeg_has_encoder, find_ffmpeg
    ff = find_ffmpeg()
    if ff:
        try:
            ver = subprocess.run([ff, "-version"], capture_output=True, text=True, timeout=30).stdout.splitlines()[0]
        except Exception as e:  # noqa: BLE001
            ver = f"unrunnable: {e}"
        check("FFmpeg", True, f"{ver[:60]}  ({ff})")
        check("FFmpeg libx264 encoder", ffmpeg_has_encoder("libx264") or None,
              "" if ffmpeg_has_encoder("libx264") else "missing; MPEG-4 fallback will be used")
        check("FFmpeg aac encoder", ffmpeg_has_encoder("aac") or None)
    else:
        check("FFmpeg", False, "not found on PATH / ANIME_FFMPEG / imageio-ffmpeg - MP4 output disabled (GIF fallback)")

    print("\nHybrid / Remotion preflight", flush=True)
    node = shutil.which("node")
    npm = shutil.which("npm")
    check("Node.js", bool(node), node or "not on PATH — --engine remotion will fall back to python")
    check("npm", bool(npm), npm or "not on PATH")
    studio_pkg = ROOT / "studio" / "package.json"
    check("studio/package.json", studio_pkg.is_file(), str(studio_pkg) if studio_pkg.is_file() else "missing")
    schema = ROOT / "schemas" / "render_manifest.schema.json"
    check("render_manifest schema", schema.is_file())
    try:
        from scripts.remotion_bridge import remotion_ready, resolve_engine
        check("remotion_ready", remotion_ready() or None,
              "ready" if remotion_ready() else "Node/studio incomplete (python engine still OK)")
        check("resolve_engine(auto)", resolve_engine("auto") in ("python", "remotion"), resolve_engine("auto"))
        check("resolve_engine(python)", resolve_engine("python") == "python")
    except Exception as e:  # noqa: BLE001
        check("remotion_bridge", False, str(e))
    try:
        from scripts.render_manifest import RenderManifest
        m = RenderManifest(projectId="selftest", fps=24, width=1280, height=720, durationFrames=24,
                           style="studio-ghibli",
                           shots=[{"id": "s1", "startMs": 0, "durationMs": 1000}])
        check("RenderManifest validate", len(m.validate_contract()) == 0)
    except Exception as e:  # noqa: BLE001
        check("RenderManifest", False, str(e))

    print("\nEngines", flush=True)
    from scripts.atmosphere import PARTICLE_KINDS, TRANSITIONS, LightRays, ParticleSystem, transition
    from scripts.ken_burns import KenBurns, LayeredParallax
    from scripts.manga_sequencer import analyze_panel, detect_panels
    from scripts.script_storyboard import flatten, paint_scene, parse_script
    from scripts.style_engine import StyleEngine, list_styles, load_style

    size = (480, 270) if quick else (960, 540)
    try:
        styles = list_styles()
        for s in styles:
            load_style(s)
        check("Styles load", len(styles) >= 3, ", ".join(styles))
    except Exception as e:  # noqa: BLE001
        check("Styles load", False, str(e))

    try:
        t0 = time.time()
        board = parse_script(ROOT / "examples" / "sample_script.json")
        check("Script parser", len(board["scenes"]) >= 2, f"{len(board['scenes'])} scenes from sample_script.json")
        txt = parse_script("# T\n\nScene 1: A girl on a rooftop at night in the rain [duration: 3]\n> Hello\n\n"
                           "Scene 2: Sunset over the ocean, camera pans right")
        s0, s1 = txt["scenes"]
        ok = (s0.setting, s0.time_of_day, s0.weather, s0.figure, s0.caption, s0.duration) == \
             ("city", "night", "rain", True, "Hello", 3.0) and (s1.setting, s1.time_of_day, s1.camera) == \
             ("ocean", "sunset", "pan-right")
        check("Text script inference", ok, f"{s0.setting}/{s0.time_of_day}/{s0.weather} + {s1.setting}/{s1.camera}")
        layers, _ = paint_scene(s1, size, load_style("studio-ghibli"))
        check("Offline scene painter", len(layers) >= 2, f"{len(layers)} layers in {time.time() - t0:.1f}s")
    except Exception as e:  # noqa: BLE001
        check("Script / painter", False, f"{type(e).__name__}: {e}")
        layers = None

    try:
        eng = StyleEngine("shonen-dramatic", 1)
        img = Image.new("RGB", (320, 180), (90, 140, 200))
        Image.Image.paste(img, (240, 200, 120), (60, 40, 200, 140))
        g = eng.grade(img)
        f = eng.finish(g, 3)
        kb = KenBurns(g, size, 2.0, "parallax", eng.style, 1)
        fr = kb.render(1.0)
        check("Style grade + Ken Burns parallax", fr.size == size and f.size == g.size)
    except Exception as e:  # noqa: BLE001
        check("Style grade + Ken Burns", False, f"{type(e).__name__}: {e}")

    try:
        base = Image.new("RGB", size, (40, 50, 80))
        for k in PARTICLE_KINDS:
            ParticleSystem(k, size, 0.5, 1).render(base, 1.3)
        LightRays(size, 0.4).render(base, 0.5)
        for k in TRANSITIONS:
            transition(k, base, Image.new("RGB", size, (200, 100, 50)), 0.5)
        check("Particles / light rays / transitions", True, f"{len(PARTICLE_KINDS) - 1} particle kinds, {len(TRANSITIONS)} transitions")
    except Exception as e:  # noqa: BLE001
        check("Atmosphere", False, f"{type(e).__name__}: {e}")

    try:
        page = Image.new("RGB", (800, 1100), (255, 255, 255))
        from PIL import ImageDraw
        d = ImageDraw.Draw(page)
        rects = [(30, 30, 770, 380), (30, 410, 390, 760), (410, 410, 770, 760), (30, 790, 770, 1070)]
        for r in rects:
            d.rectangle(r, fill=(225, 225, 225), outline=(0, 0, 0), width=4)
            for i in range(12):
                d.line([(r[0] + 10, r[1] + 10 + i * 20), (r[2] - 10, r[1] + 30 + i * 18)], fill=(30, 30, 30), width=2)
        boxes = detect_panels(page, rtl=True)
        order_ok = len(boxes) == 4 and boxes[1][0] > boxes[2][0]  # right panel before left in RTL
        check("Manga panel detection (RTL order)", order_ok, f"{len(boxes)} panels found")
        analyze_panel(page.crop(boxes[0]))
    except Exception as e:  # noqa: BLE001
        check("Manga sequencer", False, f"{type(e).__name__}: {e}")

    try:
        from scripts import sfx
        t0 = time.time()
        x = sfx.render_track([{"type": "impact", "t": 0.2}, {"type": "slash", "t": 0.8},
                              {"type": "explosion", "t": 1.4}], [{"type": "wind", "start": 0, "end": 3}], 3.0, 1)
        ok = x.shape == (sfx.SR * 3, 2) and bool(np.isfinite(x).all()) and float(np.abs(x).max()) > 0.5
        check("Sound-effects synth", ok, f"{len(sfx.SOUNDS)} sounds, {len(sfx.BEDS)} ambience beds "
                                         f"in {time.time() - t0:.1f}s")
    except Exception as e:  # noqa: BLE001
        check("Sound-effects synth", False, f"{type(e).__name__}: {e}")

    try:
        from scripts.manga_fx import ImpactFX
        base = Image.new("RGB", size, (230, 230, 230))
        fx = ImpactFX(lambda t: base, size, [{"type": "impact", "at": 0.1}], boil=1.0)
        frames = [fx.render(t) for t in (0.0, 0.11, 0.2, 0.5)]
        inverted = frames[1].getpixel((size[0] // 2, size[1] // 2))[0] < 60
        check("Impact frames + line boil", all(f.size == size for f in frames) and inverted)
    except Exception as e:  # noqa: BLE001
        check("Impact frames", False, f"{type(e).__name__}: {e}")

    from scripts.panel_animator import api_key
    check("fal.ai key (real 2D animation of manga panels)", True if api_key() else None,
          "FAL_KEY set" if api_key() else "FAL_KEY not set - manga panels use the offline motion")

    # --- Sakuga pipeline modules (offline) ---
    try:
        from scripts.config import get_config
        from scripts.schemas import ImpactEvent, StoryboardProject
        from scripts.choreographer import expand_panel
        from scripts.impact_frames import SakugaImpactFX, make_impact_silhouette
        from scripts.vfx_camera import VFXCamera, chromatic_burst
        from scripts.manga_extractor import detect_panels_cv, enhance_lineart, normalize_aspect
        from scripts.bubble_cleaner import detect_bubbles, inpaint_local
        from scripts.colorizer import offline_colorize
        from scripts.atmosphere import SakugaFX, anime_grade
        cfg = get_config()
        check("Config + schemas", True, f"cache={cfg.cache_dir.name}")
        page = Image.new("RGB", (640, 900), (250, 248, 240))
        from PIL import ImageDraw
        d = ImageDraw.Draw(page)
        d.rectangle([20, 20, 620, 400], outline=(0, 0, 0), width=4, fill=(220, 220, 220))
        d.ellipse([80, 80, 280, 220], fill=(255, 255, 255), outline=(0, 0, 0), width=3)  # bubble
        boxes = detect_panels_cv(page, rtl=True)
        check("OpenCV/XY panel extract", len(boxes) >= 1, f"{len(boxes)} box(es)")
        crop = enhance_lineart(page.crop(boxes[0]))
        norm = normalize_aspect(crop, "16:9")
        bubbles = detect_bubbles(page)
        cleaned = inpaint_local(page, bubbles[0]["mask"]) if bubbles else page
        col = offline_colorize(cleaned, "sakuga-jjk")
        check("Bubble clean + colorize", col.size[0] > 0 and norm.size[0] > 0, f"{len(bubbles)} bubble(s)")
        from scripts.schemas import MangaPanel
        panel = MangaPanel(id="p1-1", image="", mood="action", energy=0.2, radial=0.5, duration=5.0)
        shots = expand_panel(panel, intensity="shonen")
        check("Sakuga choreographer", len(shots) >= 3, f"{len(shots)} shots, impacts={sum(len(s.impacts) for s in shots)}")
        sil = make_impact_silhouette(norm, seed=1)
        fx = SakugaImpactFX(lambda t: norm.resize(size), size,
                            [ImpactEvent(t=0.2, kind="heavy_punch", hit_stop_frames=3)], fps=24)
        cam = VFXCamera(fx.render, size, [ImpactEvent(t=0.2, kind="heavy_punch", chromatic=True)],
                        role="impact", intensity=1.0)
        fr = anime_grade(SakugaFX(cam.render, size, [ImpactEvent(t=0.2)], intensity="shonen").render(0.22))
        check("Impact / hit-stop / VFX camera", fr.size == size and sil.mode == "RGB")
        chromatic_burst(fr, 0.8)
        check("Styles include sakuga", "sakuga-jjk" in list_styles() and "sakuga-onepiece" in list_styles())
    except Exception as e:  # noqa: BLE001
        check("Sakuga modules", False, f"{type(e).__name__}: {e}")

    if not ff:
        print("\nSkipping MP4 render test: FFmpeg is required.", flush=True)
        return _summary()

    print("\nRender test", flush=True)
    out_dir_p = Path(out_dir) if out_dir else (ROOT / "outputs" if keep else Path(tempfile.mkdtemp(prefix="anime_selftest_")))
    out_dir_p.mkdir(parents=True, exist_ok=True)
    clip_path = out_dir_p / "selftest.mp4"
    try:
        from scripts import cli
        script = ("# Self-test\n\n"
                  "Scene 1: Sunset over a mountain valley, sakura petals drifting, a traveler stands on the hill "
                  "[duration: 4.5] [particles: petals]\n> Anime Motion Studio self-test\n\n"
                  "Scene 2: Night city skyline in the rain, neon signs glow [duration: 4.5] [transition: crossfade]\n"
                  "> Rendering, encoding and mixing OK")
        argv = ["--mode", "script", "--input", script, "--style", "cel-classic",
                "--output", str(clip_path), "--crf", "23"]
        if quick:
            argv += ["--preview"]
        else:
            argv += ["--width", str(size[0]), "--height", str(size[1])]
        t0 = time.time()
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            summary = cli.run_script(cli.build_parser().parse_args(argv))
        dt = time.time() - t0
        ok = clip_path.is_file() and clip_path.stat().st_size > 20_000
        check("Render 8s test clip", ok, f"{summary['duration']}s, {clip_path.stat().st_size // 1024} KB in {dt:.1f}s")

        from scripts.audio_mixer import mix_audio, probe_duration
        dur = probe_duration(clip_path)
        check("Encoded duration", dur is not None and abs(dur - summary["duration"]) < 0.5, f"{dur}s")
        tone_v, tone_b = out_dir_p / "_voice.wav", out_dir_p / "_bgm.wav"
        _tone(tone_v, 3.0, 330.0)
        _tone(tone_b, 2.0, 165.0)
        mixed = out_dir_p / "selftest_audio.mp4"
        mix_audio(clip_path, mixed, tone_v, tone_b, summary["duration"])
        r = subprocess.run([ff, "-hide_banner", "-i", str(mixed)], capture_output=True, text=True, errors="replace")
        has_a = "Audio: aac" in r.stderr
        check("Voiceover + BGM ducking mix", has_a, "AAC track present" if has_a else r.stderr[-200:])
        tone_v.unlink(missing_ok=True)
        tone_b.unlink(missing_ok=True)
        if keep:
            print(f"\n  Test clip kept: {clip_path}\n  With audio:     {mixed}", flush=True)
    except Exception as e:  # noqa: BLE001
        check("Render test", False, f"{type(e).__name__}: {e}")

    # Ghibli-inspired painterly landscape demo (no strobes / harsh synth)
    print("\nPainterly Ghibli demo", flush=True)
    try:
        from scripts.painterly import render_landscape
        from scripts.ken_burns import KenBurns
        from scripts.renderer import Clip, Timeline, encode, frame_is_sane
        from scripts.style_engine import StyleEngine, load_style
        style = load_style("studio-ghibli")
        engine = StyleEngine(style, 7)
        sz = (640, 360) if quick else (960, 540)
        plate = engine.grade(render_landscape(sz, time_of_day="golden-hour", setting="field",
                                              t=0.0, seed=3, figure=True))
        check("Painterly landscape frame", frame_is_sane(plate), f"mean={np.asarray(plate).mean():.1f}")
        kb = KenBurns(plate, sz, 4.0 if quick else 8.0, "drift", style, 3, parallax=0.8)
        ghibli_out = out_dir_p / "ghibli_demo.mp4"
        tl = Timeline([Clip(4.0 if quick else 8.0, lambda t: engine.finish(kb.render(t), int(t * 12)),
                            "cut", 0.0, name="meadow")])
        encode(tl, ghibli_out, sz, 12 if quick else 24, crf=22)
        ok = ghibli_out.is_file() and ghibli_out.stat().st_size > 5_000
        probe = subprocess.run([ff, "-hide_banner", "-i", str(ghibli_out)],
                               capture_output=True, text=True, errors="replace")
        check("Ghibli offline demo MP4", ok and "Video:" in probe.stderr,
              f"{ghibli_out.stat().st_size // 1024} KB")
        # Clean manga path (no impact strobes)
        from scripts.sakuga_pipeline import build_project, render_project
        demo_page = out_dir_p / "_clean_page.png"
        page = Image.new("RGB", (800, 1000), (245, 242, 235))
        from PIL import ImageDraw
        d = ImageDraw.Draw(page)
        for r in [(40, 40, 760, 450), (40, 480, 760, 960)]:
            d.rectangle(r, fill=(210, 215, 220), outline=(20, 20, 25), width=4)
        page.save(demo_page)
        project = build_project([demo_page], style="studio-ghibli", aspect="16:9", intensity="mild",
                                colorize=False, model="offline", beats=1)
        clean_out = out_dir_p / "clean_manga_demo.mp4"
        for s in project.shots:
            s.duration = min(float(s.duration), 1.5 if quick else 2.5)
        summary = render_project(project, clean_out, seed=3, workers=1, preview=True,
                                 max_cost=0.0, fx_intensity=0.2, impact_frames=False, no_sfx=True)
        check("Clean manga offline (no strobes)", Path(summary["output"]).is_file(),
              f"{summary.get('duration')}s impact={summary.get('impact_frames')}")
        # Hybrid bridge: StoryboardProject → RenderManifest (no Node required)
        from scripts.remotion_bridge import storyboard_to_manifest, write_manifest
        from scripts.render_manifest import RenderManifest
        manif = storyboard_to_manifest(project, hybrid=True)
        check("Hybrid manifest from sakuga project", isinstance(manif, RenderManifest) and len(manif.shots) > 0,
              f"{len(manif.shots)} shots, {manif.durationFrames} frames")
        tmp_manif = out_dir_p / "hybrid_manifest.json"
        write_manifest(manif, tmp_manif)
        check("Manifest JSON written", tmp_manif.is_file())
        if keep:
            print(f"  Ghibli demo: {ghibli_out}\n  Clean manga: {clean_out}\n  Manifest: {tmp_manif}", flush=True)
    except Exception as e:  # noqa: BLE001
        check("Painterly / clean demo", False, f"{type(e).__name__}: {e}")

    if not keep and not out_dir:
        shutil.rmtree(out_dir_p, ignore_errors=True)
    return _summary()


def _summary() -> int:
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    warns = [r for r in RESULTS if r[0] == "WARN"]
    print(f"\nResult: {len(RESULTS) - len(fails) - len(warns)} passed, {len(warns)} warnings, {len(fails)} failed",
          flush=True)
    if fails:
        print("Fix the FAIL items above (see README 'Prerequisites').", flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--out-dir", default=None)
    a = ap.parse_args()
    sys.exit(run(a.keep, a.quick, a.out_dir))
