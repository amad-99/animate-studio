---
description: Direct studio-grade 2D anime (Luma/fal cloud or clean offline painterly + Remotion hybrid)
argument-hint: "[photo|manga|sakuga|script] <input...> [--style studio-ghibli|toho-cinematic|…] [--engine auto|python|remotion] [--model auto|luma|offline] [--draft] [--preview]"
---

# /animate

Follow `${CLAUDE_PLUGIN_ROOT}/skills/anime-animator/SKILL.md`.

User request: $ARGUMENTS

## Defaults (keep it clean)

- Prefer `--style studio-ghibli` or `toho-cinematic` unless the user asks for shonen flash.
- **Do not** pass `--impact-frames` or `--auto-sfx` unless the user explicitly wants action flashes / SFX.
- Without API keys → offline painterly / Remotion SVG+GLSL is correct; tell the user how to add `LUMA_API_KEY` or `FAL_KEY`.
- Engine: `--engine auto` (Remotion when Node+studio ready, else python). Force `--engine python` to skip Node.

## 4-step director workflow

1. Script & character notes  
2. Storyboard / plan (`--plan-out` or sakuga work dir)  
3. `--draft` cloud preview **or** `--remotion-preview` for live Studio scrubbing  
4. Final 1080p / clean offline / Remotion export (`--preset youtube-1080p`)

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode sakuga --input <page.png> \
  --style studio-ghibli --engine auto --output outputs/out.mp4
```

Live Remotion Studio:

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode sakuga --input <page.png> \
  --engine remotion --remotion-preview
```

## Examples

- `/animate sakuga page.png --style studio-ghibli`
- `/animate sakuga page.png --engine remotion --hybrid --style toho-cinematic`
- `/animate sakuga page.png --model luma --draft`
- `/animate script "sunset over a wind-swept meadow" --style toho-cinematic --engine python`
- `/animate photo art.png --style studio-ghibli --duration 8`
