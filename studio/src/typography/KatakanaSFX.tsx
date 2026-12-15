import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";

const PRESETS: Record<string, string> = {
  gogogo: "ゴゴゴ",
  dododo: "ドドド",
  zashu: "ザシュ!",
  don: "ドン!",
};

export const KatakanaSFX: React.FC<{
  kind?: keyof typeof PRESETS | string;
  text?: string;
  x?: number;
  y?: number;
}> = ({ kind = "don", text, x = 0.62, y = 0.35 }) => {
  const frame = useCurrentFrame();
  const label = text || PRESETS[kind] || String(kind);
  const shake = interpolate(frame % 6, [0, 3, 6], [-2, 2, -2]);
  const scale = interpolate(frame, [0, 6], [0.6, 1.15], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div
        style={{
          position: "absolute",
          left: `${x * 100}%`,
          top: `${y * 100}%`,
          transform: `translate(-50%, -50%) rotate(-8deg) scale(${scale}) translateX(${shake}px)`,
          fontFamily: '"Dela Gothic One", "Reggae One", sans-serif',
          fontSize: 72,
          color: "#111",
          WebkitTextStroke: "3px #fff",
          textShadow: "4px 4px 0 #e22, -2px 0 #08f",
          letterSpacing: 4,
        }}
      >
        {label}
      </div>
    </AbsoluteFill>
  );
};
