---
description: Direct code-drawn 2D anime from a plain-text prompt (Remotion Chrome frames + local synth audio)
argument-hint: "<plain text prompt…>"
---

# /animate

Follow `${CLAUDE_PLUGIN_ROOT}/skills/anime-animator/SKILL.md`.

User request: $ARGUMENTS

Do **not** ask for Luma/fal keys, JSON, or audio files.

Run (Claude runs this; the user does not):

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --input "<USER PROMPT>"
```

Frames are drawn in `studio/` JS (`StyleWorld`) for **our** presets (`one-piece`, `studio-ghibli`, `toho-cinematic`, …), screenshot by headless Chrome, muxed with synthesized BGM/SFX. Not a Lemo-Opuscar style replica.
