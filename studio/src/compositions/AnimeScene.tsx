import React from "react";
import { AbsoluteFill, Sequence, useCurrentFrame, useVideoConfig, interpolate } from "remotion";
import type { ShotManifest } from "../schema/renderManifest";
import { HybridMediaLayer } from "./HybridMediaLayer";
import { StyleWorld } from "./StyleWorld";
import { useAnimeFrame } from "../hooks/useAnimeFrame";
import { ImpactFrame } from "../fx/ImpactFrame";
import { SpeedLinesCanvas } from "../fx/SpeedLinesCanvas";

export const AnimeScene: React.FC<{
  shot: ShotManifest;
  styleName: string;
  draftOverlay?: boolean;
}> = ({ shot, styleName, draftOverlay }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { held } = useAnimeFrame(2);
  const durFrames = Math.max(1, Math.round((shot.durationMs / 1000) * fps));
  const hasImpact = (shot.impacts || []).some(
    (im) => Math.abs(frame - Math.round(((im.tMs - shot.startMs) / 1000) * fps)) < 2,
  );
  const isAction = ["dash", "impact", "clash", "windup"].includes(shot.role);

  const pan = interpolate(held, [0, durFrames], [0, 24], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill style={{ backgroundColor: "#0d1520" }}>
      {!shot.media && !(shot.layers && shot.layers.length) ? (
        <StyleWorld
          styleName={styleName}
          role={shot.role}
          camera={shot.camera}
          caption={shot.caption}
        />
      ) : (
        <AbsoluteFill style={{ transform: `translateX(${pan * 0.15}px) scale(${1 + pan * 0.0004})` }}>
          <HybridMediaLayer layers={shot.layers} media={shot.media} styleName={styleName} />
        </AbsoluteFill>
      )}
      {isAction ? <SpeedLinesCanvas focusX={0.5} focusY={0.45} intensity={0.7} /> : null}
      {hasImpact ? <ImpactFrame intensity={0.85} /> : null}
      {draftOverlay ? (
        <AbsoluteFill
          style={{
            padding: 16,
            fontFamily: "monospace",
            fontSize: 14,
            color: "rgba(255,255,220,0.85)",
            textShadow: "0 1px 2px #000",
            pointerEvents: "none",
          }}
        >
          {shot.id} · {shot.role} · f{frame}/{durFrames} · {styleName}
        </AbsoluteFill>
      ) : null}
    </AbsoluteFill>
  );
};

export const AnimeSceneSeries: React.FC<{
  shots: ShotManifest[];
  styleName: string;
  draftOverlay?: boolean;
}> = ({ shots, styleName, draftOverlay }) => {
  const { fps } = useVideoConfig();
  let cursor = 0;
  return (
    <AbsoluteFill>
      {shots.map((shot) => {
        const from = Math.round((shot.startMs / 1000) * fps);
        const durationInFrames = Math.max(1, Math.round((shot.durationMs / 1000) * fps));
        const seq = (
          <Sequence key={shot.id} from={from} durationInFrames={durationInFrames} name={shot.id}>
            <AnimeScene shot={shot} styleName={styleName} draftOverlay={draftOverlay} />
          </Sequence>
        );
        cursor = from + durationInFrames;
        return seq;
      })}
    </AbsoluteFill>
  );
};
