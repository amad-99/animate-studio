import React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

type Panel = { id: string; src?: string; box?: number[]; focus?: number[] };

export const MangaTour: React.FC<{
  pageSrc?: string;
  panels?: Panel[];
  rtl?: boolean;
}> = ({ pageSrc, panels = [], rtl = true }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const ordered = rtl ? [...panels].reverse() : panels;
  const shotLen = Math.max(1, Math.round(fps * 1.8));
  const idx = Math.min(ordered.length - 1, Math.floor(frame / shotLen));
  const local = frame % shotLen;
  const panel = ordered[idx] || ordered[0];
  const zoom = interpolate(local, [0, shotLen], [1.05, 1.2], { extrapolateRight: "clamp" });

  if (!pageSrc && panel?.src) {
    return (
      <AbsoluteFill>
        <Img
          src={staticFile(panel.src)}
          style={{ width: "100%", height: "100%", objectFit: "cover", transform: `scale(${zoom})` }}
        />
      </AbsoluteFill>
    );
  }

  const box = panel?.box || [0, 0, width, height];
  const [x0, y0, x1, y1] = box;
  const cx = (x0 + x1) / 2;
  const cy = (y0 + y1) / 2;

  return (
    <AbsoluteFill style={{ background: "#000", overflow: "hidden" }}>
      {pageSrc ? (
        <Img
          src={pageSrc.startsWith("http") ? pageSrc : staticFile(pageSrc)}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "contain",
            transform: `scale(${zoom}) translate(${(0.5 - cx / Math.max(x1, 1)) * 20}%, ${(0.45 - cy / Math.max(y1, 1)) * 20}%)`,
          }}
        />
      ) : (
        <AbsoluteFill style={{ background: "#222", color: "#fff", justifyContent: "center", alignItems: "center" }}>
          Manga tour · panel {panel?.id || "—"}
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};
