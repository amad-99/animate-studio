# Anime Motion Studio (v3.0 — cloud director)

Claude Code plugin that directs **cloud** 2D anime (Luma Ray / fal.ai / Kling / Vidu).  
Local machine: storyboard + audio mux only — **not** offline Pillow frame rendering.

## Setup

1. Copy `.env.example` → `.env` and set **`LUMA_API_KEY`** or **`FAL_KEY`**.
2. `py -3 -m pip install -r requirements.txt`
3. Remotion workspace (optional hybrid UI):

```bash
cd studio
npm install
```

(`package.json` is inside **`studio/`**, not the plugin root.)

## Plain text → video

```bash
py -3 scripts/cli.py --input "Luffy vs Kaido in One Piece style for 30 seconds" --model luma --use-api
```

Style / duration (max 300s) / BGM+SFX are automatic. Requires a cloud video key.

| Key | Provider |
|---|---|
| `LUMA_API_KEY` | Luma Dream Machine |
| `FAL_KEY` | fal.ai |
| `FREESOUND_API_KEY` | Optional real SFX (else synth) |

## Claude Code

```
claude --plugin-dir .
/animate Luffy vs Kaido in One Piece style for 45 seconds
```

## License

MIT
