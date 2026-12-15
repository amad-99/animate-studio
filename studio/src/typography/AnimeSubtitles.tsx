import React, { useMemo } from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";

export type SubCue = {
  startMs: number;
  endMs: number;
  text: string;
  textJa?: string;
  speaker?: string;
};

function luminanceGuard(bgGuess: number): { color: string; stroke: string } {
  // bgGuess 0..1 approximate; ensure contrast
  if (bgGuess > 0.55) return { color: "#1a1208", stroke: "rgba(255,255,255,0.75)" };
  return { color: "#fff8e8", stroke: "rgba(20,15,10,0.85)" };
}

export const AnimeSubtitles: React.FC<{
  cues?: SubCue[];
  bilingual?: boolean;
}> = ({ cues = [], bilingual = false }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const tMs = (frame / fps) * 1000;
  const active = cues.find((c) => tMs >= c.startMs && tMs <= c.endMs);
  const style = useMemo(() => luminanceGuard(0.35), []);
  if (!active || !active.text) return null;

  return (
    <AbsoluteFill
      style={{
        justifyContent: "flex-end",
        alignItems: "center",
        paddingBottom: height * 0.08,
        pointerEvents: "none",
      }}
    >
      <div style={{ textAlign: "center", maxWidth: "80%" }}>
        {bilingual && active.textJa ? (
          <div
            style={{
              fontFamily: '"Noto Serif JP", serif',
              fontSize: 18,
              color: style.color,
              WebkitTextStroke: `1px ${style.stroke}`,
              marginBottom: 4,
              opacity: 0.9,
            }}
          >
            {active.textJa}
          </div>
        ) : null}
        <div
          style={{
            fontFamily: '"M PLUS Rounded 1c", "Cinzel", sans-serif',
            fontSize: 28,
            color: style.color,
            textShadow: `0 2px 0 ${style.stroke}`,
            background: "rgba(0,0,0,0.28)",
            padding: "6px 16px",
            borderRadius: 4,
          }}
        >
          {active.text}
        </div>
      </div>
    </AbsoluteFill>
  );
};

/** Translucent narration / monologue box */
export const MonologueBox: React.FC<{ text: string }> = ({ text }) => (
  <AbsoluteFill style={{ justifyContent: "center", alignItems: "flex-start", padding: 48, pointerEvents: "none" }}>
    <div
      style={{
        maxWidth: 420,
        background: "rgba(20,24,36,0.72)",
        color: "#f5f0e6",
        padding: "16px 20px",
        borderLeft: "3px solid #c4a574",
        fontFamily: '"Noto Serif JP", serif',
        fontSize: 20,
        lineHeight: 1.5,
      }}
    >
      {text}
    </div>
  </AbsoluteFill>
);
