import React from "react";
import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { GhibliSky } from "../vectors/GhibliSky";
import { HillsideStation } from "../vectors/backgrounds/HillsideStation";
import { TitleCard } from "../typography/TitleCard";
import { ShaderCanvas } from "../shaders/ShaderCanvas";

export const GhibliJourney: React.FC = () => {
  const { fps, width, height } = useVideoConfig();
  return (
    <AbsoluteFill>
      <Sequence from={0} durationInFrames={fps * 3}>
        <GhibliSky width={width} height={height} timeOfDay="golden-hour" />
      </Sequence>
      <Sequence from={fps * 3} durationInFrames={fps * 4}>
        <HillsideStation />
      </Sequence>
      <Sequence from={fps * 6} durationInFrames={fps * 2}>
        <TitleCard title="A Quiet Journey" subtitle="studio-ghibli" />
      </Sequence>
      <ShaderCanvas passes={["halation", "film_finish"]} />
    </AbsoluteFill>
  );
};
