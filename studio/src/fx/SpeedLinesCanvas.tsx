import React, { useEffect, useRef } from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";

export const SpeedLinesCanvas: React.FC<{
  focusX?: number;
  focusY?: number;
  intensity?: number;
}> = ({ focusX = 0.5, focusY = 0.45, intensity = 0.6 }) => {
  const ref = useRef<HTMLCanvasElement>(null);
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, width, height);
    const cx = focusX * width;
    const cy = focusY * height;
    const n = Math.floor(40 + intensity * 60);
    for (let i = 0; i < n; i++) {
      const seed = (i * 1103515245 + frame * 17) >>> 0;
      const ang = ((seed % 3600) / 3600) * Math.PI * 2;
      const len = 40 + (seed % 180) * intensity;
      const r0 = 30 + (seed % 80);
      ctx.strokeStyle = `rgba(255,255,255,${0.08 + intensity * 0.2})`;
      ctx.lineWidth = 1 + (seed % 3);
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(ang) * r0, cy + Math.sin(ang) * r0);
      ctx.lineTo(cx + Math.cos(ang) * (r0 + len), cy + Math.sin(ang) * (r0 + len));
      ctx.stroke();
    }
  }, [frame, width, height, focusX, focusY, intensity]);

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <canvas ref={ref} style={{ width: "100%", height: "100%" }} />
    </AbsoluteFill>
  );
};
