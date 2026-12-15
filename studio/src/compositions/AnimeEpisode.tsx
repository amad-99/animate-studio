import React, { useMemo } from "react";
import { AbsoluteFill, Audio, staticFile } from "remotion";
import { z } from "zod";
import { parseManifest, RenderManifestSchema, type RenderManifest } from "../schema/renderManifest";
import { loadStyle } from "../styles/loader";
import { AnimeSceneSeries } from "./AnimeScene";
import { AnimeSubtitles } from "../typography/AnimeSubtitles";
import { Letterbox } from "../camera/Letterbox";
import { ShaderCanvas } from "../shaders/ShaderCanvas";
import demoManifest from "../../public/project_manifest.json";

export const animeEpisodeSchema = RenderManifestSchema.partial().extend({
  manifestVersion: z.literal("3.0").optional(),
  projectId: z.string().optional(),
  fps: z.number().optional(),
  width: z.number().optional(),
  height: z.number().optional(),
  durationFrames: z.number().optional(),
  style: z.string().optional(),
  shots: z.array(z.any()).optional(),
});

export type AnimeEpisodeProps = z.infer<typeof animeEpisodeSchema>;

function loadDefaultManifest(): RenderManifest {
  try {
    return parseManifest(demoManifest);
  } catch {
    return parseManifest({
      manifestVersion: "3.0",
      projectId: "fallback",
      fps: 24,
      width: 1280,
      height: 720,
      durationFrames: 96,
      style: "studio-ghibli",
      shots: [
        {
          id: "s1",
          startMs: 0,
          durationMs: 4000,
          role: "establish",
          layers: [],
          impacts: [],
        },
      ],
    });
  }
}

export const AnimeEpisode: React.FC<AnimeEpisodeProps> = (props) => {
  const manifest = useMemo(() => {
    const base = loadDefaultManifest();
    const merged = { ...base, ...props, shots: props.shots?.length ? props.shots : base.shots };
    try {
      return parseManifest(merged);
    } catch {
      return base;
    }
  }, [props]);

  const style = loadStyle(manifest.style);
  const letterbox = manifest.aspect === "2.39:1";
  const shaders = manifest.shaders || [];

  return (
    <AbsoluteFill style={{ backgroundColor: "#000" }}>
      <AnimeSceneSeries
        shots={manifest.shots}
        styleName={manifest.style}
        draftOverlay={manifest.draftOverlay}
      />
      {shaders.length ? <ShaderCanvas passes={shaders} styleName={style.name} /> : null}
      {letterbox ? <Letterbox ratio={2.39} /> : null}
      <AnimeSubtitles cues={manifest.subtitles || []} bilingual={manifest.bilingual} />
      {manifest.audio?.bgm ? (
        <Audio src={staticFile(manifest.audio.bgm)} volume={manifest.audio.bgmVolume ?? 0.22} />
      ) : null}
      {manifest.audio?.voiceover ? <Audio src={staticFile(manifest.audio.voiceover)} /> : null}
      {(manifest.audio?.cues || []).map((c, i) => (
        <Audio
          key={`${c.src}-${i}`}
          src={staticFile(c.src)}
          volume={c.gain ?? 1}
          startFrom={0}
        />
      ))}
    </AbsoluteFill>
  );
};
