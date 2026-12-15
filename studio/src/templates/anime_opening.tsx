import React from "react";
import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { RainyTokyoAlley } from "../vectors/backgrounds/RainyTokyoAlley";
import { CutoutRig } from "../characters/CutoutRig";
import { TitleCard } from "../typography/TitleCard";
import { CreditsRoll } from "../typography/CreditsRoll";
import { KatakanaSFX } from "../typography/KatakanaSFX";

export const AnimeOpening: React.FC = () => {
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill>
      <RainyTokyoAlley />
      <Sequence from={fps} durationInFrames={fps * 4}>
        <CutoutRig />
      </Sequence>
      <Sequence from={fps * 3} durationInFrames={fps}>
        <KatakanaSFX kind="gogogo" x={0.3} y={0.6} />
      </Sequence>
      <Sequence from={fps * 5} durationInFrames={fps * 2}>
        <TitleCard title="ANIMATE STUDIO" subtitle="OPENING" eyecatch />
      </Sequence>
      <Sequence from={fps * 7} durationInFrames={fps * 3}>
        <CreditsRoll lines={["Created with Hybrid Remotion", "Zero local GPU"]} />
      </Sequence>
    </AbsoluteFill>
  );
};
