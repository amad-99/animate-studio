import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";

export type WeatherKind = "rain" | "sakura" | "fireflies" | "leaves" | "none";

/** Depth-layered weather: rain+splashes, sakura petals, fireflies, autumn leaves. */
export const WeatherFX: React.FC<{ kind?: WeatherKind; density?: number }> = ({
  kind = "sakura",
  density = 0.6,
}) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  if (kind === "none") return null;
  const n = Math.floor(20 + density * 40);

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg width={width} height={height}>
        {Array.from({ length: n }, (_, i) => {
          const seed = i * 97;
          const x = (seed * 13 + frame * (kind === "rain" ? 4 : 1.5)) % width;
          const y = (seed * 7 + frame * (kind === "rain" ? 14 : 2 + (i % 3))) % height;
          if (kind === "rain") {
            return (
              <g key={i}>
                <line x1={x} y1={y} x2={x - 3} y2={y + 16} stroke="#9ab" strokeWidth="1" opacity={0.45} />
                {y > height - 40 ? (
                  <ellipse cx={x} cy={height - 8} rx={4} ry={2} fill="#9ab" opacity={0.25} />
                ) : null}
              </g>
            );
          }
          if (kind === "fireflies") {
            const op = 0.3 + 0.5 * Math.abs(Math.sin((frame + i) * 0.1));
            return <circle key={i} cx={x} cy={y} r={2} fill="#d6ff8a" opacity={op} />;
          }
          if (kind === "leaves") {
            return (
              <ellipse
                key={i}
                cx={x}
                cy={y}
                rx={5}
                ry={3}
                fill="#c45a20"
                opacity={0.7}
                transform={`rotate(${(frame + i * 10) % 360} ${x} ${y})`}
              />
            );
          }
          // sakura
          return <circle key={i} cx={x} cy={y} r={3 + (i % 3)} fill="#f5b8c8" opacity={0.75} />;
        })}
      </svg>
    </AbsoluteFill>
  );
};
