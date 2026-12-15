import React from "react";
import { AbsoluteFill, Img, OffthreadVideo, staticFile } from "remotion";
import type { MediaLayer } from "../schema/renderManifest";

function resolveSrc(src: string): string {
  if (!src) return "";
  if (src.startsWith("http://") || src.startsWith("https://") || src.startsWith("data:")) {
    return src;
  }
  try {
    return staticFile(src);
  } catch {
    return src;
  }
}

export const HybridMediaLayer: React.FC<{
  layers?: MediaLayer[] | null;
  media?: MediaLayer | null;
  fallbackColor?: string;
  styleName?: string;
}> = ({ layers, media, fallbackColor = "#1a2838" }) => {
  const list = (layers && layers.length ? layers : media ? [media] : []) as MediaLayer[];

  if (!list.length) {
    return (
      <AbsoluteFill
        style={{
          background: `linear-gradient(160deg, ${fallbackColor} 0%, #3d5a4a 45%, #c4a574 100%)`,
        }}
      />
    );
  }

  return (
    <AbsoluteFill>
      {list.map((layer, i) => {
        const src = resolveSrc(layer.src);
        if (!src) return null;
        if (layer.kind === "video") {
          return (
            <AbsoluteFill key={`${layer.src}-${i}`}>
              <OffthreadVideo src={src} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
            </AbsoluteFill>
          );
        }
        return (
          <AbsoluteFill key={`${layer.src}-${i}`}>
            <Img src={src} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
          </AbsoluteFill>
        );
      })}
    </AbsoluteFill>
  );
};
