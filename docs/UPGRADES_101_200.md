# Upgrades 101–200 — Hybrid Python + TypeScript/Remotion + GLSL

See the implementation plan and `AGENTS.md` for dual-engine rules.

## Batch A — Phases 11–14 (101–140)

### Phase 11: Hybrid monorepo foundation (101–110)
Scaffold `studio/`, shared `schemas/render_manifest.schema.json`, `scripts/remotion_bridge.py`,
`--engine [remotion|python|auto]`, task runner, self-test Node preflight, TS style loader, gitignore.

### Phase 12: Remotion composition engine (111–120)
`AnimeEpisode`, live Studio preview, `AnimeScene` / `HybridMediaLayer`, `useAnimeFrame`,
anime easing, contact sheet, draft overlay, single-shot preview, codec presets.

### Phase 13: SVG / Canvas / GSAP FX (121–130)
Vector backgrounds, stroke-draw, sword slash, speed lines, GSAP bridge, weather,
GhibliSky, ImpactFrame, AnimeSmoke, Lottie overlay.

### Phase 14: WebGL / GLSL shaders (131–140)
`ShaderCanvas` + cel_outline, halation, shinkai_light, water_ripple, wind_foliage,
ghibli_paint, jojo_palette, cinema_lens, film_finish.

## Batch B — Phases 15–17 (141–170)

### Phase 15: 2.5D camera (141–150)
Stage25D, depth_estimator, CameraRig, Letterbox, MangaTour, CutIn, motion-blur, safe zones.

### Phase 16: Character cutouts (151–160)
CutoutRig, lip-sync, subject_segmenter, emotes, cloth, CharacterCard.

### Phase 17: Typography (161–170)
Japanese fonts, KatakanaSFX, AnimeSubtitles, SRT/ASS, TitleCard, CreditsRoll, bilingual.

## Batch C — Phases 18–20 (171–200)

### Phase 18: Cloud + MCP hybrid (171–180)
Luma/UNI → HybridMediaLayer, `--hybrid`, SmartClip, SFX/BGM into Remotion + LUFS, Edge-TTS.

### Phase 19: Director tools (181–190)
Studio controls, frame_inspector, director_compiler, templates, beat sync, fork-project, presets.

### Phase 20: QA & v3 (191–200)
cloud_render, SwiftShader fallback, Vitest, test_hybrid_bridge, `--doctor`, README, v3.0.0.
