---
description: Animate a photo, manga pages, or a text script into an anime-styled MP4
argument-hint: "[photo|manga|script] <input...> [--style cel-classic|ghibli-painterly|shonen-dramatic] [--duration N] [--voiceover f] [--bgm f]"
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
   from the skill and wait for approval.
3. **Render:**
   ```
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode <photo|manga|script> --input <input...> \
       [--style <preset>] [--duration <seconds>] [--fps <n>] [--voiceover <file>] [--bgm <file>] \
       [--output outputs/<name>.mp4]
   ```
   Pass through any extra flags the user gave (`--aspect 9:16`, `--preview`, `--motion`, `--ltr`,
   `--speed-lines`, `--storyboard-only` …). Run `--list-styles` if the user asks what looks exist.
4. **Report** from the final JSON line: the output path, duration, resolution and style. In script mode,
   also report the storyboard contact sheet. If JSON contains `"error"`, explain the fix and retry.

## Examples

- `/animate photo hero.png --style shonen-dramatic --duration 6`
- `/animate manga ./chapter-01 --speed-lines always`
- `/animate script ${CLAUDE_PLUGIN_ROOT}/examples/sample_script.json --voiceover narration.wav --bgm theme.mp3`
- `/animate a quiet sunset over the sea, then a rainy neon city at night`
