/**
 * Load the same styles/*.json presets Python uses (Animate-Studio/styles/).
 * Remotion bundles from studio/; we fetch relative JSON at runtime via staticFile
 * when mirrored, or accept an inline style name from the manifest.
 */

export type StylePreset = {
  name: string;
  display_name?: string;
  description?: string;
  grading?: Record<string, unknown>;
  stylization?: Record<string, unknown>;
  atmosphere?: Record<string, unknown>;
  motion?: Record<string, unknown>;
  sakuga?: Record<string, unknown>;
  captions?: Record<string, unknown>;
  [key: string]: unknown;
};

const FALLBACK: StylePreset = {
  name: "studio-ghibli",
  display_name: "Studio Ghibli",
  atmosphere: { particle_type: "petals", particle_density: 0.45, bloom_glow: 0.28, light_rays: 0.35 },
  motion: { fps: 24, camera_speed: 0.7, transition_type: "crossfade", parallax: 0.85 },
  stylization: { grain_amount: 0.018 },
};

/** Built-in mirrors of key presets so Remotion works without filesystem access. */
const BUILTIN: Record<string, StylePreset> = {
  "studio-ghibli": {
    ...FALLBACK,
    name: "studio-ghibli",
  },
  "toho-cinematic": {
    name: "toho-cinematic",
    display_name: "TOHO Cinematic",
    atmosphere: { particle_type: "dust", particle_density: 0.3, bloom_glow: 0.35, light_rays: 0.45 },
    motion: { fps: 24, camera_speed: 0.55, transition_type: "crossfade", parallax: 0.7 },
    stylization: { grain_amount: 0.02 },
  },
  "david-production": {
    name: "david-production",
    display_name: "David Production",
    atmosphere: { particle_type: "embers", particle_density: 0.5, bloom_glow: 0.4 },
    motion: { fps: 24, camera_speed: 1.1, transition_type: "wipe", parallax: 0.5 },
    stylization: { grain_amount: 0.025 },
  },
  "sakuga-jjk": {
    name: "sakuga-jjk",
    atmosphere: { particle_type: "embers", particle_density: 0.7 },
    motion: { fps: 24, camera_speed: 1.3 },
    stylization: { grain_amount: 0.03 },
    sakuga: { intensity: "shonen", impact_frames: true },
  },
  "cel-classic": {
    name: "cel-classic",
    atmosphere: { particle_type: "none", particle_density: 0 },
    motion: { fps: 24, camera_speed: 0.9 },
    stylization: { grain_amount: 0.015 },
  },
  "one-piece": {
    name: "one-piece",
    display_name: "One Piece (Wano)",
    atmosphere: { particle_type: "embers", particle_density: 0.75, light_rays: 0.28 },
    motion: { fps: 24, camera_speed: 1.7, shake: 0.012 },
    stylization: { grain_amount: 0.02, edge_thickness: 3 },
    sakuga: { intensity: "shonen", impact_frames: true, haki_lightning: true },
  },
};

export function loadStyle(name: string): StylePreset {
  const key = (name || "studio-ghibli").replace(/\.json$/i, "");
  return BUILTIN[key] || { ...FALLBACK, name: key };
}

export function listBuiltinStyles(): string[] {
  return Object.keys(BUILTIN);
}
