---
name: anime-animator
description: Turn a photo, manga panels/pages, or a short text script into an anime-styled MP4 video. Manga panels get real AI 2D animation (fal.ai image-to-video, original art style kept) with synthesized sound effects and impact frames; photos get Ken Burns and 2.5-D parallax; scripts become painted multi-scene clips with ambience. Use when the user asks to animate an image or artwork, bring a manga page or comic panels to life, make an anime-style clip, AMV-style edit, or a multi-scene anime video from a prompt or script.
---

# Anime Animator

Everything runs through one CLI, `${CLAUDE_PLUGIN_ROOT}/scripts/cli.py` (Python 3 with Pillow and NumPy,
and FFmpeg for MP4). Only real manga animation uses the network (fal.ai, when the user has set `FAL_KEY`).
Everything else, including all sound effects, is generated locally.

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
| Manga pages, a folder of pages, or cropped panels | `--mode manga` | `--plan-out` / `--plan`, `--anim-model`, `--ltr`, `--color-mode` |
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

## 3. Mode (b): manga (real 2D animation + sound effects)

Manga mode turns every panel into an animated anime shot with synchronized sound effects:
- **Real animation (cloud):** with `FAL_KEY` set, each panel is sent to an image-to-video model on fal.ai
  that keeps the original art style (black-and-white stays black-and-white unless `--color-mode anime`).
  Clips are cached in `outputs/.anim_cache/`, so re-renders and tweaks never pay twice.
- **Offline fallback:** without a key, panels get camera moves, speed lines and hand-drawn line boil.
  Always tell the user this is *not* real animation and that a fal.ai key unlocks it.
- **Sound effects, no voices, no music:** punches, slashes, explosions, rumbles, wind, rain and more are
  synthesized offline and placed per panel. Impact frames (inverted flash, camera punch, shake) are synced to
  every hit. Music is only added if the user passes `--bgm`.
- Panels are detected and ordered right-to-left (`--ltr` for Western comics). Page turns get a paper-flip whip.

### Setting up real animation (once)
If `"animation": "offline"` appears in the summary, tell the user:
1. Create a key at https://fal.ai/dashboard/keys and add credit (pay-per-second, about $0.40 per 5 s panel
   with the default `h3max`).
2. Set it for the session: PowerShell `$env:FAL_KEY="..."`, bash `export FAL_KEY=...`
   (or permanently with `setx FAL_KEY "..."` on Windows, then open a new terminal).
3. Optional: `PY -m pip install fal-client` uploads panels via fal's CDN instead of inline data.

Models (`--anim-model`): `h3max` (default, fast, $0.08/s), `h3max-draft` (480p, $0.05/s), `flux3max`
(best quality, $0.17/s), `kling4` (strong anime motion, $0.157/s), `wan3` ($0.10/s), `hailuo23`,
`seedance25` (expensive). `--max-cost` (default $10) aborts before spending more than that.

### The workflow: always plan first, look at every panel, then render
1. **Plan** (free, no API calls):
   `PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode manga --input "chapter1/" --plan-out "outputs/ch1_plan.json"`
   The JSON summary gives `panels_dir`, the panel count and `estimated_cost_usd`.
2. **Look at every panel PNG** in `panels_dir` (Read each image). For each panel entry in the plan JSON, edit:
   - `motion_prompt`: one or two concrete sentences describing what moves in *this* panel. Name the subject,
     the action and secondary motion. Good: "the swordsman lunges forward and slashes diagonally, his coat
     whips behind him, sparks fly off the blade". Bad: "make it move".
     Calm panels need motion too: breathing, blinking, hair in the wind, drifting clouds, flickering light.
   - `camera_prompt` (optional): "slow push-in on her eyes", "camera shakes on impact", "pan up the tower".
   - `sfx`: list of `{"type": ..., "at": seconds into the panel, "gain": 0..1.5}`. Read the onomatopoeia
     drawn in the panel (table below) and what is happening. Put a `swish` about 0.25 s before a hit.
   - `ambience`: list of bed names for the panel's environment (continuous across panels of the same type).
   - `duration` (3–6 s for animated panels), `transition` (`cut` for action, `crossfade` between calm panels,
     `whip` on page turns), `animate: false` for panels that are only text or blank.
   - `mood`: `calm` / `dynamic` / `action` (only used for the default prompt and offline speed lines).
3. **Render** from the plan:
   `PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --plan "outputs/ch1_plan.json" --output "outputs/ch1.mp4"`
   Tell the user the estimated cost before rendering with a key for the first time. For a quick check, add
   `--anim-model h3max-draft --preview`.

### Sound-effect names
One-shots: `impact` (punch/kick), `heavy_impact`, `hit_sting` (the dramatic anime "DON!"), `punch_flurry`,
`slash` (blade cut), `clang` (sword clash / metal), `swish` (fast swing), `whoosh` (movement past camera),
`dash`, `explosion`, `rumble` (menacing "gogogo", ~4 s), `thunder`, `electric`, `charge` (power-up),
`magic`, `sparkle`, `riser` (tension build), `heartbeat`, `footsteps`, `body_fall`, `stomp`, `gunshot`,
`glass`, `splash`, `paper`.
Ambience beds: `wind`, `rain`, `fire`, `crickets` (night), `birds` (day), `city`, `waves`, `rumble`,
`dark_drone` (tense), `room` (quiet interior).

| Onomatopoeia on the page | Sound |
|---|---|
| ドン / DON, ドーン | `hit_sting` |
| ゴゴゴ / GOGOGO, ズズズ | `rumble` |
| バキ / ボキ / BAKI, ドカ, ガッ | `impact` (or `heavy_impact` for big hits) |
| ドゴォ / ドカン / BOOM | `explosion` or `heavy_impact` |
| シュッ / ヒュン / SHU, ビュッ | `swish` |
| ザッ / ダッ (run, dash) | `dash` / `footsteps` |
| ズバッ / ザシュ / SLASH | `slash` |
| キン / ガキン / KIN, CLANG | `clang` |
| ゴロゴロ / ピシャ (thunder) | `thunder` |
| ザーザー (rain) | ambience `rain` |
| ドキドキ / ドクン | `heartbeat` |
| バチバチ / ビリビリ | `electric` |
| ゴォォ (fire, wind, aura) | ambience `fire` / `wind`, or `charge` for an aura |
| キラキラ / ピカッ | `sparkle` / `magic` |
| パリン / ガシャン | `glass` |
| バシャ / ザブン | `splash` |
| バン / パン (gun) | `gunshot` |
| ドサッ (falling body) | `body_fall` |

Quick one-shot render without planning (automatic prompts and SFX from panel analysis):
```
PY "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode manga --input "chapter1/" --style shonen-dramatic --output "outputs/ch1.mp4"
```
Other flags: `--animate off` (force offline), `--animate cloud` (fail if no key), `--color-mode anime`,
`--fx-intensity 0..2` (impact frames and shake), `--boil 0` (no line boil), `--no-sfx`, `--sfx-volume`,
`--speed-lines auto|always|never`, `--establish`, `--duration` (total length).

If the panel count looks wrong, rerun with `--debug-panels` and inspect `<output>_panels/`. Adjust
`--min-panel` (raise it to drop fragments), or pass pre-cropped panels as separate inputs.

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
- Manga and script modes get synthesized sound effects and ambience automatically (no speech, no music).
  `--no-sfx` turns them off, `--sfx-volume` sets their level.
- Do not add background music unless the user asks for it.
- `--voiceover narration.wav` keeps the voice clear. It is padded to the video length.
- `--bgm music.mp3` loops, fades in and out, sits low (`--bgm-volume`, default 0.22) and ducks under the voice.
- In script mode, `--fit-voiceover` stretches the scenes to the narration length.

## 6. Workflow and reporting
1. Confirm the inputs exist. For large jobs, offer a `--preview` draft first. It renders about 4x faster.
2. Run the CLI. Progress is printed to stderr. The last stdout line is JSON:
   `{"output": ".../file.mp4", "duration": 8.0, "size": [1280, 720], "fps": 24, "style": "...", ...}`.
   An `"error"` key means it failed: read the message, fix the inputs or flags, and retry.
3. Tell the user the output path, length and resolution. For script mode, also give the storyboard image path.
   For manga mode, say whether panels were AI-animated (`"animation": "cloud"`, with `estimated_cost_usd`) or
   offline, and mention any `failed_panels`.
4. Offer next tweaks: another style, `--seed` for a different variation, a camera move, `--aspect 9:16` for shorts.

Outputs default to `./outputs/` in the user's current project, never inside `${CLAUDE_PLUGIN_ROOT}`.
