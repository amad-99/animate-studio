import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";

export const CharacterCard: React.FC<{
  name?: string;
  title?: string;
}> = ({ name = "PROTAGONIST", title = "登場" }) => {
  const frame = useCurrentFrame();
  const x = interpolate(frame, [0, 10], [-80, 0], { extrapolateRight: "clamp" });
  const opacity = interpolate(frame, [0, 8], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "flex-start", padding: 48, pointerEvents: "none" }}>
      <div
        style={{
          transform: `translateX(${x}px)`,
          opacity,
          background: "linear-gradient(90deg, rgba(180,40,60,0.9), rgba(20,20,30,0.85))",
          padding: "14px 28px",
          borderLeft: "4px solid #ffe08a",
          color: "#fff",
        }}
      >
        <div style={{ fontFamily: '"Dela Gothic One", sans-serif', fontSize: 14, letterSpacing: 4, opacity: 0.8 }}>
          {title}
        </div>
        <div style={{ fontFamily: '"Noto Serif JP", serif', fontSize: 36 }}>{name}</div>
      </div>
    </AbsoluteFill>
  );
};
