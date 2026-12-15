---
description: Animate a photo, manga pages, fight panels (sakuga), or a text script into an anime-styled MP4
argument-hint: "[photo|manga|sakuga|script] <input...> [--style sakuga-jjk|sakuga-onepiece|cel-classic|…] [--model auto|wan|kling|seedance|offline] [--intensity shonen] [--draft]"
---

# /animate

Create an anime-style video with the **anime-animator** skill. Follow
`${CLAUDE_PLUGIN_ROOT}/skills/anime-animator/SKILL.md` for setup checks, mode details and reporting.

User request: $ARGUMENTS

## Steps

1. **Work out the mode** from the arguments or the conversation:
   - `photo`: image file(s) to animate.
   - `manga`: manga or comic pages (panel plan + optional cloud I2V).
   - `sakuga`: fight / action panels → Anticipation→Impact→Aftermath choreography, impact frames, VFX, SFX.
   - `script`: a prompt, story or script file (`.json`, `.txt`, `.md`), or inline text.
   If the user says fight, clash, sakuga, JJK, One Piece action, or choreography → prefer `sakuga`.
2. **Check the environment once.** Run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --self-test --quick`, using `python` or `py -3` if
   `python3` is unavailable. Install from `requirements.txt` if needed. Note whether `FAL_KEY` is set.
3. **Sakuga (fights):** act as Sakuga Director — inspect panels, propose the shot breakdown, pick model per shot
   (`--draft` / Wan for cheap timing, Kling for action, Seedance for multi-character, `offline` without keys).
   Confirm cost before paid renders.
   ```
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode sakuga --input <page.png> \
       --style sakuga-jjk --intensity shonen --model auto --impact-frames --auto-sfx \
       [--draft] [--motion-ref duel.mp4] [--char-ref hero.png] [--bgm battle.mp3] \
       --output outputs/fight.mp4
   ```
4. **Manga:** plan → look → render with `--plan-out` / `--plan` as in the skill.
5. **Photo / script:** render directly with the matching `--mode`.
6. **Report** the final JSON: output path, duration, shots/panels, style, model, cost.

## Examples

- `/animate sakuga ./fight-page.png --style sakuga-jjk --intensity shonen`
- `/animate sakuga page.png --draft --model wan`
- `/animate sakuga duel.png --model kling --motion-ref ./kick.mp4 --char-ref hero.png`
- `/animate manga ./chapter-01`
- `/animate manga page.png --anim-model flux3max --color-mode anime`
- `/animate photo hero.png --style shonen-dramatic --duration 6`
- `/animate script ${CLAUDE_PLUGIN_ROOT}/examples/sample_script.json`
