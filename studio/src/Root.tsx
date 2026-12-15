import React from "react";
import { Composition } from "remotion";
import { AnimeEpisode, animeEpisodeSchema } from "./compositions/AnimeEpisode";
import { StoryboardContactSheet } from "./compositions/StoryboardContactSheet";
import { MangaTour } from "./compositions/MangaTour";
import { BeforeAfter } from "./compositions/BeforeAfter";
import { CreditsRoll } from "./typography/CreditsRoll";
import { TitleCard } from "./typography/TitleCard";
import { GhibliJourney } from "./templates/ghibli_journey";
import { ShonenDuel } from "./templates/shonen_duel";
import { TohoRomance } from "./templates/toho_romance";
import { MangaReel } from "./templates/manga_reel";
import { AnimeOpening } from "./templates/anime_opening";
import demo from "../public/project_manifest.json";

const fps = demo.fps || 24;
const width = demo.width || 1280;
const height = demo.height || 720;
const durationInFrames = demo.durationFrames || fps * 8;

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="AnimeEpisode"
        component={AnimeEpisode}
        durationInFrames={durationInFrames}
        fps={fps}
        width={width}
        height={height}
        schema={animeEpisodeSchema}
        defaultProps={demo as never}
      />
      <Composition
        id="StoryboardContactSheet"
        component={StoryboardContactSheet}
        durationInFrames={1}
        fps={fps}
        width={3840}
        height={2160}
      />
      <Composition id="MangaTour" component={MangaTour} durationInFrames={fps * 8} fps={fps} width={width} height={height} />
      <Composition id="BeforeAfter" component={BeforeAfter} durationInFrames={fps * 4} fps={fps} width={width} height={height} />
      <Composition id="CreditsRoll" component={CreditsRoll} durationInFrames={fps * 12} fps={fps} width={width} height={height} />
      <Composition id="TitleCard" component={TitleCard} durationInFrames={fps * 3} fps={fps} width={width} height={height} />
      <Composition id="ghibli-journey" component={GhibliJourney} durationInFrames={fps * 8} fps={fps} width={width} height={height} />
      <Composition id="shonen-duel" component={ShonenDuel} durationInFrames={fps * 8} fps={fps} width={width} height={height} />
      <Composition id="toho-romance" component={TohoRomance} durationInFrames={fps * 8} fps={fps} width={width} height={height} />
      <Composition id="manga-reel" component={MangaReel} durationInFrames={fps * 8} fps={fps} width={width} height={height} />
      <Composition id="anime-opening" component={AnimeOpening} durationInFrames={fps * 10} fps={fps} width={width} height={height} />
    </>
  );
};
