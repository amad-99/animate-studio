import React from "react";
import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { SunsetMeadow } from "../vectors/backgrounds/SunsetMeadow";
import { ToriiGate } from "../vectors/backgrounds/ToriiGate";
import { TitleCard } from "../typography/TitleCard";
import { Letterbox } from "../camera/Letterbox";
import { ShaderCanvas } from "../shaders/ShaderCanvas";

export const TohoRomance: React.FC = () => {
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill>
      <Sequence from={0} durationInFrames={fps * 4}>
        <SunsetMeadow />
      </Sequence>
      <Sequence from={fps * 3} durationInFrames={fps * 4}>
        <ToriiGate />
      </Sequence>
      <Sequence from={fps * 6} durationInFrames={fps * 2}>
        <TitleCard title="twilight letter" subtitle="toho-cinematic" />
      </Sequence>
      <Letterbox ratio={2.39} />
      <ShaderCanvas passes={["shinkai_light", "cinema_lens"]} />
    </AbsoluteFill>
  );
};
