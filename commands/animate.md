---
description: Direct studio-grade 2D anime (Luma/fal cloud or clean offline painterly)
argument-hint: "[photo|manga|sakuga|script] <input...> [--style studio-ghibli|toho-cinematic|…] [--model auto|luma|offline] [--draft]"
---

# /animate

Follow `${CLAUDE_PLUGIN_ROOT}/skills/anime-animator/SKILL.md`.

User request: $ARGUMENTS

## Defaults (keep it clean)

- Prefer `--style studio-ghibli` or `toho-cinematic` unless the user asks for shonen flash.
- **Do not** pass `--impact-frames` or `--auto-sfx` unless the user explicitly wants action flashes / SFX.
- Without API keys → offline painterly is correct; tell the user how to add `LUMA_API_KEY` or `FAL_KEY`.

## 4-step director workflow

1. Script & character notes  
2. Storyboard / plan (`--plan-out` or sakuga work dir)  
3. `--draft` cloud preview if a key exists  
4. Final 1080p / clean offline render  

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/cli.py" --mode sakuga --input <page.png> \
  --style studio-ghibli --output outputs/out.mp4
```

## Examples

- `/animate sakuga page.png --style studio-ghibli`
- `/animate sakuga page.png --model luma --draft`
- `/animate script "sunset over a wind-swept meadow" --style toho-cinematic`
- `/animate photo art.png --style studio-ghibli --duration 8`
