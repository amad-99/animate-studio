# Anime Motion Studio (v3.0 Hybrid)

Claude Code plugin (`anime-motion-studio`) that **directs** studio-quality 2D anime video.

**Dual engine:**

| Engine | Flag | What runs |
|---|---|---|
| **Python** (Upgrades 1–100) | `--engine python` | Pillow painterly / Ken Burns / sakuga + FFmpeg |
| **Remotion** (Upgrades 101–200) | `--engine remotion` | `studio/` React + SVG + GLSL shaders |
| **Auto** | `--engine auto` (default) | Remotion if Node + `studio/` ready, else Python |

Heavy AI animation still runs on cloud APIs (**Luma Ray**, **fal.ai**, Kling, Vidu) — **zero local GPU**.
Without keys, offline painterly **or** Remotion SVG/GLSL showcase still works.

```
┌─────────────┐     StoryboardProject      ┌──────────────────┐
│  scripts/   │ work/<id>/storyboard.json  │ remotion_bridge  │
│  cli.py     │ ─────────────────────────► │ → project_       │
│  api_hooks  │   raw clips + SFX paths    │   manifest.json  │
│  sfx/audio  │                            └────────┬─────────┘
└──────┬──────┘                                     │
       │ --engine python                            ▼
       ▼                               ┌────────────────────────┐
 Pillow encode + audio_mixer           │ studio/ (Remotion)     │
                                       │ AnimeEpisode + shaders │
                                       └────────────────────────┘
```

Shared contract: `schemas/render_manifest.schema.json` (Pydantic + Zod).
Rules: see `AGENTS.md`. Spec: `docs/UPGRADES_101_200.md`.

## Quick start (offline, clean Python)

```bash
cd Animate-Studio
py -3 -m pip install -r requirements.txt
py -3 scripts/cli.py --mode sakuga --input outputs/_test/page01.png \
  --style studio-ghibli --engine python --output outputs/clean.mp4
```

## Remotion hybrid

```bash
py -3 scripts/dev.py install          # pip + npm in studio/
py -3 scripts/cli.py --doctor
py -3 scripts/cli.py --mode sakuga --input page.png --engine remotion --remotion-preview
py -3 scripts/dev.py preview          # npx remotion studio
```

`node_modules` is gitignored. For Claude Code plugin data caches, `${CLAUDE_PLUGIN_DATA}` may be used for persistent installs.

## Cloud (zero local GPU)

Copy `.env.example` → `.env` and set one of:

| Key | Provider |
|---|---|
| `LUMA_API_KEY` | Luma Dream Machine |
| `FAL_KEY` | fal.ai gateway |
| `KLING_API_KEY` / `VIDU_API_KEY` | Direct providers |
| `FREESOUND_API_KEY` | Real CC0 SFX |
| `REMOTION_LAMBDA_FUNCTION` / `CLOUD_RUN_RENDER_URL` | Optional remote Remotion |

MCP / Claude Code can drop stills and clips into `studio/public/media/` — the bridge and `<HybridMediaLayer />` pick them up via the manifest.

## Styles

`studio-ghibli` · `toho-cinematic` · `david-production` · `cel-classic` · `ghibli-painterly` · `shonen-dramatic` · `sakuga-jjk` · `sakuga-onepiece`

## Claude Code

```
claude --plugin-dir .
/animate sakuga ./page.png --style studio-ghibli --engine auto
```

## Tests

```bash
py -3 -m pytest -v
cd studio && npm run typecheck && npm test
py -3 scripts/cli.py --self-test --quick --keep
```

## License

MIT
