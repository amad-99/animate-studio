import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { GhibliSky } from "../vectors/GhibliSky";
import { HillsideStation } from "../vectors/backgrounds/HillsideStation";
import { SunsetMeadow } from "../vectors/backgrounds/SunsetMeadow";
import { ToriiGate } from "../vectors/backgrounds/ToriiGate";
import { ShatteredArena } from "../vectors/backgrounds/ShatteredArena";
import { RainyTokyoAlley } from "../vectors/backgrounds/RainyTokyoAlley";
import { SpeedLinesCanvas } from "../fx/SpeedLinesCanvas";
import { ImpactFrame } from "../fx/ImpactFrame";
import { SwordSlash } from "../fx/SwordSlash";
import { WeatherFX } from "../fx/WeatherFX";
import { KatakanaSFX } from "../typography/KatakanaSFX";
import { CutoutRig } from "../characters/CutoutRig";
import { CameraRig, type CameraMove } from "../camera/CameraRig";
import { ShaderCanvas } from "../shaders/ShaderCanvas";

function family(styleName: string): "one-piece" | "ghibli" | "toho" | "david" | "cel" {
  const s = (styleName || "").toLowerCase();
  if (s.includes("one-piece") || s.includes("onepiece")) return "one-piece";
  if (s.includes("ghibli")) return "ghibli";
  if (s.includes("toho")) return "toho";
  if (s.includes("david") || s.includes("jjk") || s.includes("shonen")) return "david";
  return "cel";
}

function cameraFromShot(cam?: string): CameraMove {
  if (cam === "dolly_zoom" || cam === "zoom-in") return "dolly_zoom";
  if (cam === "whip_pan") return "whip_pan";
  if (cam === "crane_up") return "crane_up";
  if (cam === "dutch_tilt") return "dutch_tilt";
  return "pan";
}

/** Deterministic code-drawn world for our style presets (not Lemo-Opuscar skins). */
export const StyleWorld: React.FC<{
  styleName: string;
  role?: string;
  camera?: string;
  caption?: string;
}> = ({ styleName, role = "hold", camera, caption }) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const kind = family(styleName);
  const t = frame / fps;
  const mid = Math.abs(frame - Math.round(durationInFrames * 0.45)) < 3;
  const action = ["dash", "impact", "clash", "windup"].includes(role) || kind === "one-piece";

  let bg: React.ReactNode = <GhibliSky width={width} height={height} />;
  let weather: React.ReactNode = <WeatherFX kind="sakura" density={0.4} />;
  let shaders = ["film_finish"];
  if (kind === "one-piece") {
    bg = <ShatteredArena />;
    weather = <WeatherFX kind="leaves" density={0.5} />;
    shaders = ["cel_outline", "jojo_palette", "film_finish"];
  } else if (kind === "ghibli") {
    bg = <GhibliSky width={width} height={height} timeOfDay="golden-hour" />;
    weather = <WeatherFX kind="sakura" density={0.55} />;
    shaders = ["ghibli_paint", "halation", "film_finish"];
  } else if (kind === "toho") {
    bg = frame / fps < 4 ? <SunsetMeadow /> : <ToriiGate />;
    weather = <WeatherFX kind="fireflies" density={0.4} />;
    shaders = ["shinkai_light", "cinema_lens", "film_finish"];
  } else if (kind === "david") {
    bg = <RainyTokyoAlley />;
    weather = <WeatherFX kind="rain" density={0.7} />;
    shaders = ["cel_outline", "halation"];
  } else {
    bg = <HillsideStation />;
    weather = <WeatherFX kind="none" />;
  }

  const punch = interpolate(t % 3, [0, 0.2, 0.45, 1], [0, 1, 0.2, 0], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill>
      <CameraRig move={cameraFromShot(camera)} intensity={kind === "one-piece" ? 1.2 : 0.7}>
        {bg}
        {weather}
        <CutoutRig showCape={kind === "one-piece" || kind === "david"} />
        {action ? <SpeedLinesCanvas intensity={kind === "one-piece" ? 0.95 : 0.4} /> : null}
        {kind === "one-piece" && punch > 0.4 ? <SwordSlash /> : null}
        {mid || (kind === "one-piece" && punch > 0.7) ? <ImpactFrame intensity={0.9} /> : null}
        {kind === "one-piece" && mid ? <KatakanaSFX kind="don" /> : null}
      </CameraRig>
      <ShaderCanvas passes={shaders} />
      {caption ? (
        <AbsoluteFill
          style={{
            justifyContent: "flex-end",
            alignItems: "center",
            paddingBottom: 48,
            fontFamily: "Georgia, serif",
            fontSize: 22,
            color: "#fff8e8",
            textShadow: "0 2px 4px #000",
          }}
        >
          {caption}
        </AbsoluteFill>
      ) : null}
    </AbsoluteFill>
  );
};
