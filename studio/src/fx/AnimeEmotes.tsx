import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";

export type EmoteKind = "sweat" | "shock" | "flare" | "sparkle";

export const AnimeEmotes: React.FC<{ kind?: EmoteKind; x?: number; y?: number }> = ({
  kind = "sweat",
  x = 0.72,
  y = 0.28,
}) => {
  const frame = useCurrentFrame();
  const bob = interpolate(frame % 24, [0, 12, 24], [0, 8, 0]);
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg width="100%" height="100%" viewBox="0 0 100 100">
        {kind === "sweat" && (
          <path
            d={`M ${x * 100} ${y * 100 + bob * 0.2} q 2 6 0 10 q -3 -4 0 -10`}
            fill="#8ec8ff"
            opacity={0.9}
          />
        )}
        {kind === "shock" &&
          [0, 1, 2, 3].map((i) => {
            const a = (i / 4) * Math.PI * 2;
            return (
              <line
                key={i}
                x1={x * 100}
                y1={y * 100}
                x2={x * 100 + Math.cos(a) * 12}
                y2={y * 100 + Math.sin(a) * 12}
                stroke="#fff"
                strokeWidth="1.2"
              />
            );
          })}
        {kind === "flare" && (
          <ellipse cx={x * 100} cy={y * 100} rx="6" ry="3" fill="#fff" opacity={0.85} />
        )}
        {kind === "sparkle" && (
          <g fill="#ffe08a">
            <circle cx={x * 100} cy={y * 100} r="1.5" />
            <circle cx={x * 100 + 5} cy={y * 100 - 4} r="1" />
            <circle cx={x * 100 - 4} cy={y * 100 + 3} r="0.8" />
          </g>
        )}
      </svg>
    </AbsoluteFill>
  );
};
