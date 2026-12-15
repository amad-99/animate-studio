---
description: Direct cloud 2D anime from a plain-text prompt (Luma/fal — no local offline render)
argument-hint: "<plain text prompt…>"
---

# /animate

Follow `${CLAUDE_PLUGIN_ROOT}/skills/anime-animator/SKILL.md`.

User request: $ARGUMENTS

## Cloud only

1. Do **not** ask for audio files, JSON, or offline flags.
2. Require `LUMA_API_KEY` or `FAL_KEY` in `.env` — never run Pillow offline encode.
3. Detect `one-piece` style + duration (max 300s) from the prompt.
4. Run:

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --input "<USER PROMPT>" --model luma --use-api
```
