import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";

export const TitleCard: React.FC<{
  title?: string;
  subtitle?: string;
  eyecatch?: boolean;
}> = ({ title = "EPISODE", subtitle = "", eyecatch = false }) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 12, 60, 72], [0, 1, 1, 0], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill
      style={{
        background: eyecatch
          ? "linear-gradient(135deg, #1a1020 0%, #3a2040 50%, #0a1828 100%)"
          : "rgba(8,12,20,0.55)",
        justifyContent: "center",
        alignItems: "center",
        opacity,
      }}
    >
      <div
        style={{
          fontFamily: '"Cinzel", "Noto Serif JP", serif',
          fontSize: eyecatch ? 42 : 56,
          color: "#f5e6c8",
          letterSpacing: 6,
          textAlign: "center",
        }}
      >
        {title}
      </div>
      {subtitle ? (
        <div style={{ marginTop: 16, fontFamily: '"M PLUS Rounded 1c", sans-serif', color: "#c4b8a0", fontSize: 22 }}>
          {subtitle}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
