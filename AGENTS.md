# Animate Studio — Hybrid Architecture Rules (Do Not Break v2)

1. **Preserve Upgrades 1–100:** Never delete, gut, or break existing Python modules in `scripts/` (cloud APIs in `api_hooks.py`, offline painterly renderer in `script_storyboard.py`, manga tools, Freesound/free SFX fetchers, or FFmpeg mastering in `audio_mixer.py`).
2. **Additive Hybrid Integration Only:** All new TypeScript, React, Remotion, SVG, and GLSL shader code lives inside `studio/`. Python and TypeScript communicate strictly through a shared JSON contract (`schemas/render_manifest.schema.json` and `studio/public/project_manifest.json`).
3. **Dual-Engine Guarantee:** `scripts/cli.py` MUST keep `--engine python` fully functional alongside `--engine remotion` and `--engine auto`. Both engines read the exact same `styles/*.json` presets and `assets/` audio files.
4. **Plugin Portability:** Keep `${CLAUDE_PLUGIN_ROOT}` for all internal paths in `.claude-plugin/`, `skills/`, and `commands/`.
5. **Regression Gate After Every Phase:** Before finishing any phase, run `pytest -v` (to prove Upgrades 1–100 still pass) AND `cd studio && npm run typecheck` (to prove TypeScript compiles cleanly). Never silence or delete existing failing tests.
