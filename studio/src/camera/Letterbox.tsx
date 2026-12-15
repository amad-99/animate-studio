import React from "react";
import { AbsoluteFill, useVideoConfig } from "remotion";

export const Letterbox: React.FC<{ ratio?: number }> = ({ ratio = 2.39 }) => {
  const { width, height } = useVideoConfig();
  const targetH = width / ratio;
  const bar = Math.max(0, (height - targetH) / 2);
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: bar, background: "#000" }} />
      <div style={{ position: "absolute", bottom: 0, left: 0, right: 0, height: bar, background: "#000" }} />
    </AbsoluteFill>
  );
};
