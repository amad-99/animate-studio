# Anime Motion Studio (v2.1 Studio Grade)

Claude Code plugin (`anime-motion-studio`) that **directs** studio-quality 2D anime video.
Heavy animation runs on cloud APIs (**Luma Ray**, **fal.ai**, Kling, Vidu) — **zero local GPU**.
Without keys, you get a clean **offline painterly** path (Ghibli/TOHO skies, soft parallax) — never strobe flashes or robot beeps.

| Mode | What you get |
|---|---|
| **sakuga** | Manga → clean panels → soft Ken Burns / cloud I2V. Impact frames & synth SFX are **opt-in**. Default style: `studio-ghibli` |
| **manga** | Plan + optional fal I2V, offline boil fallback |
| **photo** | Ken Burns + parallax |
| **script** | Storyboard + painterly multi-plane scenes |

## Quick start (offline, clean)

```bash
cd Animate-Studio
py -3 -m pip install -r requirements.txt
py -3 scripts/cli.py --mode sakuga --input outputs/_test/page01.png --style studio-ghibli --output outputs/clean.mp4
```

## Cloud (zero local GPU)

Copy `.env.example` → `.env` and set one of:

| Key | Provider |
|---|---|
| `LUMA_API_KEY` | [Luma Dream Machine](https://lumalabs.ai/dream-machine/api) (Ray / draft flash) |
| `FAL_KEY` | [fal.ai](https://fal.ai/dashboard/keys) gateway (Wan / Kling / Seedance / …) |
| `KLING_API_KEY` / `VIDU_API_KEY` | Direct providers |
| `FREESOUND_API_KEY` | Real CC0 SFX previews |

```bash
py -3 scripts/cli.py --mode sakuga --input fight.png --model luma --draft   # cheap preview
py -3 scripts/cli.py --mode sakuga --input fight.png --model auto --style toho-cinematic
```

Startup prints `[cloud]` or `[offline]` so you always know which path is active.

## Styles

`studio-ghibli` · `toho-cinematic` · `david-production` · `cel-classic` · `ghibli-painterly` · `shonen-dramatic` · `sakuga-jjk` · `sakuga-onepiece`

## What v2.1 fixed

- Impact frames / RGB split / debris **off by default** (`--impact-frames` to opt in; ink flashes, not photo invert)
- Soft cinema camera (bezier + breathing), not random jitter
- Synth SFX **off by default** — use `--bgm` or Freesound assets
- Frame sanity guard (rejects black/NaN frames)
- Float32 grading + ordered dither (less banding); soft overlay grain
- Painterly offline landscapes instead of geometric blobs

## Claude Code

```
claude --plugin-dir .
/animate sakuga ./page.png --style studio-ghibli
```

Skill: `${CLAUDE_PLUGIN_ROOT}/skills/anime-animator/SKILL.md` — Script & Character Bible → Storyboard → Draft → Final.

## Self-test

```bash
py -3 scripts/cli.py --self-test --quick --keep
```

## License

MIT
