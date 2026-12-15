import React from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { useAnimeFrame } from "../hooks/useAnimeFrame";
import { useLipSync, type MouthShape } from "./useLipSync";
import { stepRibbon, createRibbon } from "../fx/ClothRibbon";

export const CutoutRig: React.FC<{
  bodySrc?: string;
  headSrc?: string;
  mouthClosed?: string;
  mouthHalf?: string;
  mouthOpen?: string;
  showCape?: boolean;
}> = ({ bodySrc, headSrc, mouthClosed, mouthHalf, mouthOpen, showCape = true }) => {
  const { heldT } = useAnimeFrame(2);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const mouth: MouthShape = useLipSync();
  const breath = Math.sin(heldT * 2.2) * 3;
  const blink = frame % Math.round(fps * 3.2) < 2;
  const mouthSrc =
    mouth === "open" ? mouthOpen : mouth === "half" ? mouthHalf : mouthClosed;

  const cape = React.useMemo(() => createRibbon({ x: 200, y: 120 }, 7, 14), []);
  const capeNow = stepRibbon(cape, { x: 200, y: 120 + breath }, { x: 0.2, y: 0.05 });

  const img = (src: string | undefined, style: React.CSSProperties) =>
    src ? <Img src={src.startsWith("http") ? src : staticFile(src)} style={style} /> : null;

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg width="100%" height="100%" viewBox="0 0 400 480" style={{ position: "absolute", inset: 0 }}>
        {showCape && (
          <polyline
            points={capeNow.points.map((p) => `${p.x},${p.y}`).join(" ")}
            fill="none"
            stroke="#6a3a8a"
            strokeWidth="10"
            strokeLinecap="round"
          />
        )}
        {/* body placeholder */}
        <ellipse cx="200" cy="300" rx="55" ry="90" fill="#4a6a9a" transform={`translate(0 ${breath})`} />
        <circle cx="200" cy="160" r="48" fill="#f0d0b0" />
        {/* eyes */}
        {!blink && (
          <>
            <ellipse cx="182" cy="155" rx="8" ry="10" fill="#222" />
            <ellipse cx="218" cy="155" rx="8" ry="10" fill="#222" />
            <circle cx="185" cy="152" r="2" fill="#fff" />
            <circle cx="221" cy="152" r="2" fill="#fff" />
          </>
        )}
        {blink && (
          <>
            <line x1="174" y1="155" x2="190" y2="155" stroke="#222" strokeWidth="2" />
            <line x1="210" y1="155" x2="226" y2="155" stroke="#222" strokeWidth="2" />
          </>
        )}
        {/* mouth */}
        {mouth === "closed" && <line x1="190" y1="180" x2="210" y2="180" stroke="#833" strokeWidth="2" />}
        {mouth === "half" && <ellipse cx="200" cy="182" rx="8" ry="4" fill="#833" />}
        {mouth === "open" && <ellipse cx="200" cy="184" rx="9" ry="8" fill="#522" />}
        {/* ground shadow */}
        <ellipse cx="200" cy="420" rx="50" ry="10" fill="rgba(0,0,0,0.25)" />
      </svg>
      {img(bodySrc, { position: "absolute", inset: 0, objectFit: "contain", transform: `translateY(${breath}px)` })}
      {img(headSrc, { position: "absolute", left: "25%", top: "8%", width: "50%", objectFit: "contain" })}
      {img(mouthSrc, { position: "absolute", left: "40%", top: "28%", width: "20%" })}
    </AbsoluteFill>
  );
};
