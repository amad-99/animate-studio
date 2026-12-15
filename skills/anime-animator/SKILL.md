---
name: anime-animator
description: Turn a photo, manga panels/pages, or a short text script into an anime-styled MP4 video (Ken Burns and 2.5-D parallax, manga panel focus/pan/zoom with speed lines, particles, glow, cel/painterly/dramatic grading, voiceover + ducked BGM). Use when the user asks to animate an image or artwork, bring a manga page or comic panels to life, make an anime-style clip, AMV-style edit, or a multi-scene anime video from a prompt or script.
---

# Anime Animator

Everything runs locally through one CLI, `${CLAUDE_PLUGIN_ROOT}/scripts/cli.py` (Python 3 with Pillow
and NumPy, and FFmpeg for MP4). No network access is needed. External APIs are opt-in only.

## 0. Before the first render

1. Find a Python 3 interpreter: try `python3`, then `python`, then `py -3` on Windows. Use it as `PY` below.
2. Run the self-test once per session:
   `PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --self-test --quick`
   - If Pillow or NumPy are missing, ask the user to approve
     `PY -m pip install -r "${CLAUDE_PLUGIN_ROOT}/requirements.txt"`.
   - If FFmpeg is missing, tell the user the exact install command for their OS and wait for approval:
     macOS `brew install ffmpeg` · Windows `winget install Gyan.FFmpeg` · Debian/Ubuntu `sudo apt install ffmpeg`
     · any OS, no admin: `PY -m pip install imageio-ffmpeg` (the CLI finds that binary automatically).
     Without FFmpeg the CLI still works but writes a half-size GIF preview instead of an MP4.
3. Always quote paths. Users' paths often contain spaces.

## 1. Pick the mode

| The user gives… | Mode | Key options |
|---|---|---|
| One or more photos / illustrations | `--mode photo` | `--motion`, `--focus x,y`, `--caption` (repeat per image) |
| Manga pages, a folder of pages, or cropped panels | `--mode manga` | `--ltr`, `--speed-lines`, `--establish`, `--debug-panels` |
| A prompt, story idea, or script (text or JSON) | `--mode script` | `--storyboard-only`, `--use-api`, `--fit-voiceover` |

Shared options: `--style`, `--duration` (target total seconds), `--fps`, `--voiceover`, `--bgm`,
`--output`, `--aspect 16:9|9:16|1:1|4:3|21:9`, `--preview` (fast half-res draft), `--particles`,
`--transition`, `--seed`.

### Choosing a style (`--style`)
Run `PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --list-styles` to see the presets, or match the request's mood:
- `cel-classic`: crisp TV-anime cel look, bold lines, clean highlights, light dust. This is the default.
- `ghibli-painterly`: soft, warm, pastoral. Gentle camera, petals, light rays, soft bloom.
- `shonen-dramatic`: action and intensity. Punchy contrast, halftone shadows, rim light, embers, shake, wipe and flash cuts.
A path to a custom JSON preset also works (see the README's "Custom style presets" section).

## 2. Mode (a): photo

Animates still images with eased zoom, pan or drift. With parallax on, the frame splits into
background, midground and foreground bands that move at different rates (2.5-D depth, no holes).
Several images become a slideshow joined by the style's transition.

```
PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode photo --input "photo.jpg" --style ghibli-painterly --duration 8 --output "outputs/photo.mp4"
```
- `--motion`: `auto` (default; picks pan for panoramas and tall images, otherwise zoom, parallax or drift), `zoom-in`,
  `zoom-out`, `pan-left`, `pan-right`, `pan-up`, `pan-down`, `drift`, `parallax`, `static`.
- `--focus 0.62,0.35` zooms toward a point of interest (x, y in 0..1). Look at the image and set it on the
  subject's face or eyes when there is a clear subject.
- `--parallax 0` gives flat motion. Use it for text-heavy images or flat graphics where warping looks wrong.
- `--duration` is the total length. With several images it is split evenly, and each image defaults to 8 s.

## 3. Mode (b): manga

Detects panels with a gutter-aware XY-cut, orders them right-to-left by default (`--ltr` for Western comics),
smart-crops each panel to the frame and animates it:
- Panels close to the frame shape get a focus zoom toward the busiest region (faces, action).
- Tall panels pan downward, and wide panels pan in reading direction.
- Extreme shapes are fitted onto a blurred backdrop of themselves.
- High-energy panels get animated radial speed lines (`--speed-lines auto|always|never`).
- New pages enter with a flash cut. `--establish` shows each whole page first.

```
PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode manga --input "chapter1/" --style shonen-dramatic --output "outputs/ch1.mp4"
PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode manga --input "p1.png" "p2.png" --ltr --duration 30 --debug-panels
```
If the panel count in the JSON summary looks wrong, rerun with `--debug-panels` and inspect the annotated
pages in `<output>_panels/`. Then adjust `--min-panel` (raise it to drop fragments), or pass pre-cropped panels
as separate inputs. Each one is then treated as a single panel.

## 4. Mode (c): script

Turns a prompt or script into a storyboard. It infers setting, time of day, weather and camera from keywords,
paints each scene offline as layered cel-shaded backgrounds (sky, clouds, far, mid and near planes, plus a
silhouette figure when a character is mentioned) and animates them with true multi-plane parallax.
It also writes `<output>_storyboard.json` and a `<output>_storyboard.png` contact sheet.

Input can be a JSON file (`${CLAUDE_PLUGIN_ROOT}/examples/sample_script.json`), a text file, or inline text:
```
PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode script --input "${CLAUDE_PLUGIN_ROOT}/examples/sample_script.json" --output "outputs/story.mp4"
PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode script --input "Scene 1: A girl on a rooftop at night in the rain
> I missed the last train.

Scene 2: Sunset over the ocean, camera pans right [duration: 5]
> But the sea was beautiful." --style cel-classic
```
When the user gives only a loose idea, write a short script for them first:
- 3–6 scenes of 3–6 s each.
- One `>` caption line per scene.
- Concrete keywords: setting (field, mountains, forest, city, ocean, sakura), time (dawn, day, sunset, night),
  weather (rain, snow, petals, embers, fireflies, dust) and camera (close-up, reveal, pan right, look up).

Show the script to the user, or run `--storyboard-only` and show the contact sheet, before the full render.
Supported text tags: `[duration: 5] [camera: zoom-in] [time: sunset] [setting: ocean] [particles: rain]`
`[transition: fade] [image: path.png] [video: clip.mp4]`. An `image:` or `video:` tag uses the user's own
art for that scene.

`--use-api` uses external generators only if the user has set `ANIME_IMAGE_API_URL` or `ANIME_VIDEO_API_URL`.
On any failure it falls back to the offline painter. Never send the user's content to an API they did not
configure.

## 5. Audio
- `--voiceover narration.wav` keeps the voice clear. It is padded to the video length.
- `--bgm music.mp3` loops, fades in and out, sits low (`--bgm-volume`, default 0.22) and ducks under the voice.
- In script mode, `--fit-voiceover` stretches the scenes to the narration length.

## 6. Workflow and reporting
1. Confirm the inputs exist. For large jobs, offer a `--preview` draft first. It renders about 4x faster.
2. Run the CLI. Progress is printed to stderr. The last stdout line is JSON:
   `{"output": ".../file.mp4", "duration": 8.0, "size": [1280, 720], "fps": 24, "style": "...", ...}`.
   An `"error"` key means it failed: read the message, fix the inputs or flags, and retry.
3. Tell the user the output path, length and resolution. For script mode, also give the storyboard image path.
4. Offer next tweaks: another style, `--seed` for a different variation, a camera move, `--aspect 9:16` for shorts.

Outputs default to `./outputs/` in the user's current project, never inside `${CLAUDE_PLUGIN_ROOT}`.
