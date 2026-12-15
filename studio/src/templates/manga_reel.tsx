import React from "react";
import { AbsoluteFill } from "remotion";
import { MangaTour } from "../compositions/MangaTour";
import { SafeZoneGuides } from "../camera/SafeZoneGuides";

export const MangaReel: React.FC = () => (
  <AbsoluteFill>
    <MangaTour rtl panels={[{ id: "p1" }, { id: "p2" }, { id: "p3" }]} />
    <SafeZoneGuides aspect="9:16" />
  </AbsoluteFill>
);
