import React from "react";
import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { ShatteredArena } from "../vectors/backgrounds/ShatteredArena";
import { SwordSlash } from "../fx/SwordSlash";
import { KatakanaSFX } from "../typography/KatakanaSFX";
import { ImpactFrame } from "../fx/ImpactFrame";
import { SpeedLinesCanvas } from "../fx/SpeedLinesCanvas";
import { CharacterCard } from "../typography/CharacterCard";

export const ShonenDuel: React.FC = () => {
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill>
      <ShatteredArena />
      <SpeedLinesCanvas intensity={0.9} />
      <Sequence from={fps} durationInFrames={fps}>
        <SwordSlash />
      </Sequence>
      <Sequence from={fps * 1.2} durationInFrames={8}>
        <ImpactFrame intensity={1} />
      </Sequence>
      <Sequence from={fps * 1.3} durationInFrames={fps}>
        <KatakanaSFX kind="don" />
      </Sequence>
      <Sequence from={0} durationInFrames={fps * 2}>
        <CharacterCard name="RIKU" title="挑戦者" />
      </Sequence>
    </AbsoluteFill>
  );
};
