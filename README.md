# Anime Motion Studio

A Claude Code plugin (`anime-motion-studio`) that turns **manga pages**, **photos** or a **text script** into
anime MP4 videos. Manga panels get **real 2D animation** from an AI image-to-video model (fal.ai) that keeps the
original art style, plus **synthesized sound effects** (hits, slashes, explosions, rumbles, wind, rain; no voices,
no music) with impact frames synced to every hit. Everything except the AI animation runs offline with Python,
Pillow, NumPy and FFmpeg.

| Mode | Input | What you get |
|---|---|---|
| **manga** | pages, a folder of pages, or panels | Panel detection and reading order, AI animation of every panel (cached, parallel, cost-capped), per-panel sound effects and ambience, impact frames, camera shake, page-turn whips. Offline fallback: camera moves, speed lines, hand-drawn line boil |
| **photo** | one or more images | Eased Ken Burns zoom/pan/drift with 2.5-D parallax (background, midground and foreground bands), particles, light rays, style grading |
| **script** | JSON or text script, or an inline prompt | Storyboard (JSON + contact sheet), offline cel-shaded scene paintings with true multi-plane parallax, weather particles, ambience sound, captions, transitions |

All modes share the style engine, the atmosphere effects (dust, petals, embers, rain, snow and fireflies,
plus glow, vignette, grain and transitions), H.264/yuv420p/faststart encoding, and the audio mixer
(sound effects, optional voiceover and optional ducked music, loudness-normalized).

---

## Prerequisites

- **Python 3.9+**
- **Pillow ≥ 9.1** and **NumPy ≥ 1.21**: `python -m pip install -r requirements.txt`
- **FFmpeg** with libx264 (any recent build):

| OS | Command |
|---|---|
| macOS | `brew install ffmpeg` |
| Windows | `winget install Gyan.FFmpeg` (then open a new terminal) |
| Debian/Ubuntu | `sudo apt install ffmpeg` |
| Any OS, no admin rights | `python -m pip install imageio-ffmpeg` (a bundled binary, found automatically) |

The CLI looks for FFmpeg in this order: `$ANIME_FFMPEG`, `$FFMPEG_BINARY`, `PATH`, then the `imageio-ffmpeg`
package. Without FFmpeg it still renders, but it writes a half-size animated GIF preview instead of an MP4,
and it skips audio.

Check everything and render a sample clip of about 8 s:

```bash
python scripts/cli.py --self-test          # full check plus a 960x540 test MP4 and an audio-mix test
python scripts/cli.py --self-test --keep   # keep the test clips in outputs/
python scripts/self_test.py --quick        # same checks at low resolution
```

On Windows, use `py -3` wherever this README says `python`.

---

## Using it from Claude Code

### Test locally

```bash
claude --plugin-dir .                       # from this repo's root
```

Then, in Claude Code:

```
/animate photo ./my-art.png --style ghibli-painterly
/animate manga ./chapter-01 --speed-lines always
/animate a lonely traveler crosses a sakura field at dawn, then rain falls on a neon city at night
```

The skill (`skills/anime-animator/SKILL.md`) also triggers on plain requests such as "animate this manga page"
or "make an anime clip from this script".

### Install

This repository is also its own plugin marketplace (`.claude-plugin/marketplace.json`). In Claude Code:

```
/plugin install anime-motion-studio --marketplace amad-99/animate-studio
```

On older Claude Code versions, add the marketplace first and then install:

```
/plugin marketplace add amad-99/animate-studio
/plugin install anime-motion-studio@animate-studio
```

You can also run `/plugin` and pick it from the menu. To validate the manifests:

```bash
claude plugin validate .
```

Every internal path in the skill and command uses `${CLAUDE_PLUGIN_ROOT}`, so the plugin works from any
project and any machine. Videos are written to `./outputs/` in the project where you run it.

---

## CLI usage

```bash
python scripts/cli.py --mode {photo|manga|script} --input <input...> [--style S] [--duration SECONDS]
                      [--fps N] [--voiceover FILE] [--bgm FILE] [--output out.mp4] [options]
python scripts/cli.py --list-styles
python scripts/cli.py --help
```

Common options:
- `--aspect 16:9|9:16|1:1|4:3|21:9` sets the frame shape. Use `--width`/`--height` to override the size.
- `--preview` makes a fast draft at half size and 12 fps.
- `--crf 18` sets H.264 quality.
- `--seed N` controls the random variation; the same seed gives the same video.
- `--particles auto|none|dust|petals|embers|rain|snow|fireflies` and `--density` control particles.
- `--transition cut|crossfade|fade|flash|wipe|wipe-left|wipe-up|wipe-down|whip|zoom` sets the transition.
- `--bgm-volume 0.22` and `--no-duck` control the music.

The CLI prints progress to stderr. The last stdout line is a JSON summary, for example
`{"output": "/abs/path.mp4", "duration": 8.0, ...}`, or `{"error": "..."}` with a non-zero exit code.

### (a) Photo mode

```bash
python scripts/cli.py --mode photo --input art.png --style ghibli-painterly --duration 8 --output outputs/art.mp4
python scripts/cli.py --mode photo --input portrait.jpg --motion zoom-in --focus 0.55,0.3 --style shonen-dramatic
python scripts/cli.py --mode photo --input a.png b.png c.png --duration 18 --caption "Day one" --caption "Day two" --caption "Home"
python scripts/cli.py --mode photo --input wide_panorama.jpg --motion pan-right --aspect 9:16
```

`--motion auto|zoom-in|zoom-out|pan-left|pan-right|pan-up|pan-down|drift|parallax|static`. `auto` pans
panoramas and tall images, and otherwise picks zoom, parallax or drift. `--parallax 0` disables depth.

### (b) Manga mode

```bash
# one shot: automatic prompts and sound effects from panel analysis
python scripts/cli.py --mode manga --input chapter01/ --style shonen-dramatic --output outputs/ch01.mp4

# best results: plan, refine each panel's motion prompt and SFX, then render
python scripts/cli.py --mode manga --input chapter01/ --plan-out outputs/ch01_plan.json
python scripts/cli.py --plan outputs/ch01_plan.json --output outputs/ch01.mp4

python scripts/cli.py --mode manga --input page.png --anim-model flux3max --color-mode anime
python scripts/cli.py --mode manga --input page1.png page2.png --ltr --animate off --debug-panels
```

- Every panel is classified as calm, dynamic or action (focus/speed-line detection and edge energy that
  ignores screentone). That drives the default motion prompt, the sound effects and the cut style.
- With `FAL_KEY` set, each panel is framed to the output aspect, upscaled and animated by an image-to-video
  model (see [Real 2D animation](#real-2d-animation)). Without a key, panels get camera moves, speed lines
  and line boil. The JSON summary says which one happened (`"animation": "cloud" | "offline"`).
- Impact frames (inverted flash, white flash, zoom punch, decaying shake) fire on every hit sound, on AI
  clips and offline clips alike. `--fx-intensity 0..2` scales them; `--boil 0` disables line boil.
- Reading order is right-to-left by default. Pass `--ltr` for Western comics.
- `--debug-panels` saves annotated pages to `<output>_panels/`. Tune detection with `--min-panel`.

**Panel plans.** `--plan-out plan.json` writes one entry per panel plus a PNG of each panel in
`plan_panels/`, without calling any API. Edit an entry's `motion_prompt` (what moves in this panel),
`camera_prompt`, `sfx` (`[{"type": "slash", "at": 1.2, "gain": 0.9}]`), `ambience` (`["rain"]`),
`duration`, `transition` or `animate`, then render it with `--plan plan.json`. The Claude skill does this
automatically: it looks at every panel and reads the onomatopoeia to choose the motion and the sounds.

## Real 2D animation

Manga panels are animated by image-to-video models on [fal.ai](https://fal.ai). It is pay per second of
video, and nothing is sent unless a key is set.

1. Create a key at <https://fal.ai/dashboard/keys> and add credit.
2. Set `FAL_KEY` (PowerShell `$env:FAL_KEY="..."`, bash `export FAL_KEY=...`, or `setx FAL_KEY "..."` on
   Windows for new terminals).
3. Optional: `python -m pip install fal-client` uploads panels through fal's CDN instead of inline data.

| `--anim-model` | Model | List price |
|---|---|---|
| `h3max` (default) | MiniMax H3 Max, 768p, fast | $0.08 / s |
| `h3max-draft` | MiniMax H3 Max, 480p | $0.05 / s |
| `flux3max` | FLUX 3 Max, 720p, top quality | $0.17 / s |
| `kling4` | Kling 4.0, 720p | $0.157 / s |
| `wan3` | Wan 3.0, 720p | $0.10 / s |
| `hailuo23` | Hailuo 2.3, 768p | ~$0.05 / s |
| `seedance25` | Seedance 2.5, 720p | ~$0.47 / s |

Any other fal model id also works (`--anim-model owner/app/image-to-video`). Panels are requested as 5 s
clips, so a page of 6 panels costs about $2.40 with `h3max`. Generated clips are cached in
`outputs/.anim_cache/`, so re-renders, re-timing and sound changes are free. `--max-cost` (default $10) stops
before an expensive run, and `--anim-workers` sets how many panels render in parallel.
Prices are estimates from fal's list prices; check your fal dashboard for actual charges.

### (c) Script mode

```bash
python scripts/cli.py --mode script --input examples/sample_script.json --output outputs/story.mp4
python scripts/cli.py --mode script --input story.txt --storyboard-only        # JSON + contact sheet only
python scripts/cli.py --mode script --input story.txt --voiceover vo.wav --bgm theme.mp3 --fit-voiceover
python scripts/cli.py --mode script --input "Scene 1: Dawn over the mountains, a traveler looks up" --duration 6
```

**JSON scripts** (see [`examples/sample_script.json`](examples/sample_script.json)): `title`, `style`, `fps`,
`resolution`, `voiceover`, `bgm`, and `scenes[]`. Each scene can set:
- `description` and `caption`
- `setting`: `field|mountains|forest|city|ocean|sakura`
- `time_of_day`: `day|dawn|sunset|night`
- `particles`, `camera`, `duration` and `transition`
- `image` or `video` to use your own art, and `prompt` for API hooks

Any field you leave out is inferred from the description.

**Text scripts**: separate scenes with blank lines or `Scene N:` headings. Use `> line` or `NARRATOR: line` for
captions and `[key: value]` for tags:

```text
# The Last Train
Scene 1: A girl waits on a rooftop at night in the rain [duration: 5]
> I missed the last train.

Scene 2: Sunset over the ocean, the camera pans right [transition: fade]
> But the sea was beautiful.
```

### Audio

**Sound effects** are synthesized offline by `scripts/sfx.py`, with no samples, speech or music. One-shots:
`impact`, `heavy_impact`, `hit_sting` (the anime "DON!"), `punch_flurry`, `slash`, `clang`, `swish`, `whoosh`,
`dash`, `explosion`, `rumble`, `thunder`, `electric`, `charge`, `magic`, `sparkle`, `riser`, `heartbeat`,
`footsteps`, `body_fall`, `stomp`, `gunshot`, `glass`, `splash`, `paper`. Ambience beds: `wind`, `rain`, `fire`,
`crickets`, `birds`, `city`, `waves`, `rumble`, `dark_drone`, `room`. Manga panels get cues from their mood
or from the plan. Script scenes get ambience from their setting and weather. The bus is compressed and limited,
and the final mix is loudness-normalized to -16 LUFS. `--no-sfx` disables it, `--sfx-volume` scales it.

`--voiceover` is resampled, high-passed and padded to the video length. `--bgm` (never added automatically)
loops, fades in and out, and is ducked under the effects and voice with `sidechaincompress`. The video stream
is copied untouched and the audio is encoded as AAC at 192 kbps.

---

## Custom style presets

Copy one of the presets in `styles/`, rename it and edit the values. Use it with `--style my-look` if you place
it in `styles/`, or with `--style path/to/my-look.json`. Missing keys fall back to neutral defaults, defined in
`DEFAULTS` in `scripts/style_engine.py`.

```jsonc
{
  "name": "my-look", "display_name": "My Look", "description": "...",
  "grading":     { "contrast": 1.1, "saturation": 1.2, "warmth": 0.02, "brightness": 1.0, "gamma": 1.0,
                   "tint_rgb": [1.0, 1.0, 1.0],
                   "shadow_tint": [0.1, 0.1, 0.25], "shadow_tint_strength": 0.1,   // optional split toning
                   "highlight_tint": [1, 0.95, 0.85], "highlight_tint_strength": 0.05, "smooth": true },
  "stylization": { "edge_strength": 0.6, "edge_threshold": 0.16, "edge_thickness": 1, "edge_color": [0.05, 0.05, 0.1],
                   "posterize_levels": 5, "posterize_mix": 0.5,          // soft cel banding (0 = off)
                   "halftone_intensity": 0.0, "halftone_cell": 6,        // screentone dots in shadows
                   "grain_amount": 0.02, "rim_strength": 0.0, "rim_color": [1, 0.9, 0.7] },
  "atmosphere":  { "particle_type": "dust", "particle_density": 0.5,     // none|dust|petals|embers|rain|snow|fireflies
                   "vignette_strength": 0.3, "vignette_softness": 0.6,
                   "bloom_glow": 0.3, "bloom_threshold": 0.8, "bloom_radius": 12, "light_rays": 0.0 },
  "motion":      { "camera_speed": 1.0, "zoom_range": [1.0, 1.12], "transition_type": "crossfade",
                   "transition_duration": 0.6, "fps": 24,
                   "ease": "ease_in_out",                                // linear|ease_in|ease_out|ease_in_out|smoother
                   "shake": 0.0, "parallax": 0.6 },
  "manga":       { "panel_hold": 2.4, "speed_lines": "auto", "action_threshold": 0.16, "transition": "crossfade", "focus_zoom": 1.15 },
  "palette":     { "saturation": 1.0, "contrast": 1.0, "warmth": 0.0 },  // offline scene painter colours
  "captions":    { "font_size": 0.045, "color": [255, 255, 255], "stroke": [0, 0, 0] }
}
```

## External API hooks (optional)

Script mode can ask an external generator for each scene's image or video. This happens only when you pass
`--use-api` **and** set the environment variables below. Nothing leaves your machine otherwise.

| Variable | Purpose |
|---|---|
| `ANIME_IMAGE_API_URL` / `ANIME_IMAGE_API_KEY` | text-to-image endpoint and optional bearer token |
| `ANIME_VIDEO_API_URL` / `ANIME_VIDEO_API_KEY` | text/image-to-video endpoint and optional bearer token |
| `ANIME_API_TIMEOUT` | seconds per request (default 180) |

The hook sends a POST request with this JSON body:
```json
{"prompt": "...", "negative_prompt": "...", "width": 1600, "height": 900, "style": "cel-classic", "seed": 1101}
```
Video requests also include `duration` and a base64 `image`.

These responses are accepted:
- raw image or video bytes
- `{"image": b64}` or `{"video": b64}`
- `{"url": ...}`
- `{"data": [{"b64_json": ...}]}` or `{"data": [{"url": ...}]}`
- `{"output": [url]}`

Any error or timeout falls back to the offline painter. Generated images still get the style grade and
camera motion. To support a different API shape, edit `_post`/`_extract` in `scripts/api_hooks.py`, or put a
small proxy in front of the service.

---

## Project layout

```
.claude-plugin/plugin.json      plugin manifest (name: anime-motion-studio)
.claude-plugin/marketplace.json single-plugin marketplace for /plugin install
.claude-plugin/icon.png         plugin icon (painted by the offline scene painter)
skills/anime-animator/SKILL.md  skill instructions for all three modes
commands/animate.md             /animate slash command
styles/*.json                   cel-classic, ghibli-painterly, shonen-dramatic presets
scripts/cli.py                  unified CLI
scripts/style_engine.py         grading, ink edges, cel posterize, halftone, rim, bloom, vignette, grain
scripts/ken_burns.py            camera paths, easing, band parallax (single image) and layered parallax
scripts/manga_sequencer.py      panel detection/ordering, mood analysis, panel plans, clip assembly
scripts/panel_animator.py       fal.ai image-to-video client: prompts, framing, cache, cost estimate
scripts/manga_fx.py             impact frames, camera shake and line boil synced to SFX cues
scripts/sfx.py                  procedural sound effects + ambience beds, timeline render, mastering
scripts/atmosphere.py           particles, light rays, glow, transitions
scripts/script_storyboard.py    script parsing, storyboard export, offline scene painter
scripts/api_hooks.py            optional external image/video hooks for script mode
scripts/audio_mixer.py          SFX + voiceover + ducked BGM mixing, loudness normalization
scripts/renderer.py             timeline, captions, FFmpeg H.264 piping (GIF fallback)
scripts/self_test.py            dependency checks + sample render
examples/sample_script.json     five-scene example script
```

### Extending
- **New particle type:** add an entry to `_KINDS` in `atmosphere.py`. Its count, size, speed, sway, colours and
  glow are all data.
- **New transition:** add a branch to `atmosphere.transition()` and its name to `TRANSITIONS`.
- **New camera move:** add a case to `ken_burns.plan_camera()` and its name to `MOTIONS`.
- **New painted setting:** add keywords to `_KW["setting"]` and a branch in `script_storyboard.paint_scene()`.
- **New sound effect:** write a function returning a stereo array in `sfx.py` and register it in `SOUNDS`
  (add it to `IMPACT_KINDS` if it should trigger an impact frame). New ambience: a branch in `_bed_segment`.
- **New animation model:** add a `ModelPreset` to `PRESETS` in `panel_animator.py`.

## License

MIT
