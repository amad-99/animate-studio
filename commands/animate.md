---
description: Animate a photo, manga pages, or a text script into an anime-styled MP4 (manga panels get real 2D animation and sound effects)
argument-hint: "[photo|manga|script] <input...> [--style cel-classic|ghibli-painterly|shonen-dramatic] [--anim-model h3max|flux3max|kling4] [--duration N]"
---

# /animate

Create an anime-style video with the **anime-animator** skill. Follow
`${CLAUDE_PLUGIN_ROOT}/skills/anime-animator/SKILL.md` for setup checks, mode details and reporting.

User request: $ARGUMENTS

## Steps

1. **Work out the mode** from the arguments or the conversation:
   - `photo`: image file(s) to animate.
   - `manga`: manga or comic pages, a folder of pages, or panels.
   - `script`: a prompt, story or script file (`.json`, `.txt`, `.md`), or inline text.
   If no mode word is given, infer it: image paths mean photo, unless the user says manga, comic or panels;
   text or a script file means script. If there is no input at all, ask what to animate.
2. **Check the environment once.** Run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --self-test --quick`, using `python` or `py -3` if
   `python3` is unavailable. If FFmpeg, Pillow or NumPy are missing, tell the user the exact install command
   from the skill and wait for approval. For manga, note whether the fal.ai key check passed.
3. **Manga:** follow the skill's plan, look, render workflow. Write the plan with `--plan-out`, read every
   panel image, fill in `motion_prompt`, `sfx` and `ambience` per panel, then render with `--plan`. If
   `FAL_KEY` is not set, explain that the result is offline motion only and how to get real animation.
   Confirm the estimated cost with the user before the first paid render.
4. **Photo / script:** render directly:
   ```
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode <photo|script> --input <input...> \
       [--style <preset>] [--duration <seconds>] [--fps <n>] [--voiceover <file>] [--bgm <file>] \
       [--output outputs/<name>.mp4]
   ```
   Pass through any extra flags the user gave (`--aspect 9:16`, `--preview`, `--motion`, `--storyboard-only` …).
   Run `--list-styles` if the user asks what looks exist. Never add background music unless asked.
5. **Report** from the final JSON line: the output path, duration, resolution and style. For manga, say
   whether panels were AI-animated and what it cost. In script mode, also report the storyboard contact sheet.
   If the JSON contains `"error"`, explain the fix and retry.

## Examples

- `/animate manga ./chapter-01`
- `/animate manga page.png --anim-model flux3max --color-mode anime`
- `/animate photo hero.png --style shonen-dramatic --duration 6`
- `/animate script ${CLAUDE_PLUGIN_ROOT}/examples/sample_script.json`
- `/animate a quiet sunset over the sea, then a rainy neon city at night`
