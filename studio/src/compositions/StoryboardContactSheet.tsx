import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { parseManifest, type RenderManifest } from "../schema/renderManifest";
import demo from "../../public/project_manifest.json";

const demoManifest = parseManifest(demo);

export const StoryboardContactSheet: React.FC<Partial<RenderManifest>> = (props) => {
  const manifest = { ...demoManifest, ...props };
  const panels = (manifest.panels || []).slice(0, 12);
  const cols = 4;
  return (
    <AbsoluteFill style={{ background: "#111", padding: 24, display: "flex", flexWrap: "wrap", gap: 12 }}>
      {panels.length === 0
        ? manifest.shots.map((s, i) => (
            <div
              key={s.id}
              style={{
                width: `${100 / cols - 2}%`,
                aspectRatio: "16/9",
                background: "#223",
                color: "#eee",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontFamily: "monospace",
              }}
            >
              {i + 1}. {s.id}
            </div>
          ))
        : panels.map((p) => (
            <div key={String(p.id)} style={{ width: `${100 / cols - 2}%`, aspectRatio: "16/9", overflow: "hidden" }}>
              {p.src ? (
                <Img src={staticFile(String(p.src))} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
              ) : (
                <div style={{ background: "#333", width: "100%", height: "100%" }} />
              )}
            </div>
          ))}
    </AbsoluteFill>
  );
};
