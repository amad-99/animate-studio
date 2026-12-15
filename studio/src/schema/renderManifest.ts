import { z } from "zod";

export const MediaLayerSchema = z.object({
  kind: z.enum(["image", "video", "svg", "shader"]),
  src: z.string(),
  startMs: z.number().optional().default(0),
  durationMs: z.number().optional().default(0),
});

export const ShotManifestSchema = z.object({
  id: z.string(),
  role: z.string().optional().default("hold"),
  startMs: z.number(),
  durationMs: z.number(),
  transition: z.string().optional().default("crossfade"),
  transitionMs: z.number().optional().default(350),
  media: MediaLayerSchema.optional().nullable(),
  layers: z.array(MediaLayerSchema).optional().default([]),
  impacts: z
    .array(
      z.object({
        tMs: z.number(),
        kind: z.string(),
        intensity: z.number().optional().default(1),
      }),
    )
    .optional()
    .default([]),
  camera: z.string().optional().default("pan"),
  caption: z.string().optional().default(""),
});

export const RenderManifestSchema = z.object({
  manifestVersion: z.literal("3.0"),
  projectId: z.string(),
  title: z.string().optional().default(""),
  fps: z.number().int().positive(),
  width: z.number().int().positive(),
  height: z.number().int().positive(),
  aspect: z.string().optional().default("16:9"),
  durationFrames: z.number().int().positive(),
  style: z.string(),
  engine: z.enum(["remotion", "hybrid", "python"]).optional().default("remotion"),
  draftOverlay: z.boolean().optional().default(false),
  bilingual: z.boolean().optional().default(false),
  hybrid: z.boolean().optional().default(false),
  shaders: z.array(z.string()).optional().default([]),
  shots: z.array(ShotManifestSchema),
  audio: z
    .object({
      bgm: z.string().optional().default(""),
      bgmVolume: z.number().optional().default(0.22),
      voiceover: z.string().optional().default(""),
      cues: z
        .array(
          z.object({
            src: z.string(),
            startMs: z.number(),
            gain: z.number().optional().default(1),
            type: z.string().optional().default(""),
          }),
        )
        .optional()
        .default([]),
    })
    .optional()
    .default({
      bgm: "",
      bgmVolume: 0.22,
      voiceover: "",
      cues: [],
    }),
  subtitles: z
    .array(
      z.object({
        startMs: z.number(),
        endMs: z.number(),
        text: z.string(),
        textJa: z.string().optional().default(""),
        speaker: z.string().optional().default(""),
      }),
    )
    .optional()
    .default([]),
  characters: z.array(z.record(z.string(), z.any())).optional().default([]),
  camera: z.record(z.string(), z.any()).optional().default({}),
  fx: z.array(z.record(z.string(), z.any())).optional().default([]),
  panels: z.array(z.record(z.string(), z.any())).optional().default([]),
});

export type RenderManifest = z.infer<typeof RenderManifestSchema>;
export type ShotManifest = z.infer<typeof ShotManifestSchema>;
export type MediaLayer = z.infer<typeof MediaLayerSchema>;

export function parseManifest(data: unknown): RenderManifest {
  return RenderManifestSchema.parse(data);
}
