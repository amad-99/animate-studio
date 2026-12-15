# Anime Motion Studio (v3 — code-drawn)

Plain-text prompt → **our** style presets drawn in JS → headless Chrome frames → ffmpeg → local synth audio.

Same *pipeline idea* as Lemo-Opuscar (`render(t)` + Chrome + ffmpeg). **Different drawings:** One Piece Wano, Ghibli, TOHO, David Production — not their skins.

## Once

```bash
cd Animate-Studio/studio
npm install
```

(`package.json` is in **`studio/`**, not the plugin root.)

## In Claude Code

```
/animate Luffy vs Kaido in One Piece style for 30 seconds
```

You do **not** run the CLI yourself. No Luma/fal key required for this path.

## License

MIT
