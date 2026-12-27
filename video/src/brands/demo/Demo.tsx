// The demo film and its Short: the generated data (episodes/) drawn with this folder's scenes.
import type {FC, ReactNode} from 'react';
import {AbsoluteFill, Audio, Freeze, Sequence, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {Tall} from '../../kit/episode';
import {type FilmScene, FilmStage, type StageParts} from '../../kit/film';
import {loadStyleFonts} from '../../kit/fonts';
import {ramp, springAt} from '../../kit/motion';
import {EP01} from './episodes/ep01';
import {EP01_SHORTS, type ShortProps} from './episodes/ep01-shorts';
import {C, TYPE} from './look';
import {Bars, barsSchema, Count, countSchema, Squares, Title, titleSchema} from './scenes';

const Leaf: FC<{enter: FilmScene['enter']; children: ReactNode}> = ({enter, children}) => {
  const frame = useCurrentFrame();
  const t = ramp(frame, 0, 18);
  return <AbsoluteFill style={enter === 'slide' ? {transform: `translateX(${(1 - t) * 100}%)`} : enter === 'fade' ? {opacity: t} : {}}>{children}</AbsoluteFill>;
};

export const PARTS: StageParts = {
  types: {title: {schema: titleSchema, Scene: Title}, count: {schema: countSchema, Scene: Count}, bars: {schema: barsSchema, Scene: Bars}},
  pieces: {Squares},
  Leaf,
  overlap: 18,
};

export const Demo: FC = () => {
  loadStyleFonts();
  return <AbsoluteFill style={{background: C.deep}}><FilmStage film={EP01} parts={PARTS} /></AbsoluteFill>;
};

/** The film as it looks at one of its own frames, in the middle of a 1080 x 1920 page. */
const Window: FC<{at: number}> = ({at}) => (
  <div style={{position: 'absolute', left: 0, top: 420, width: 1080, height: 1080, overflow: 'hidden'}}>
    <div style={{position: 'absolute', left: -420, width: 1920, height: 1080}}>
      <Freeze frame={at}><Demo /></Freeze>
    </div>
  </div>
);

export const DemoShort: FC<ShortProps> = (props) => {
  loadStyleFonts();
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const {from, freeze, tease, coldFrames, hook, accent, words, audio} = props;
  const held = coldFrames + freeze - from;
  const at = frame < coldFrames ? tease : frame < held ? freeze : from + frame - coldFrames;
  const now = words.findIndex((w) => frame / fps < w.e);
  const first = Math.max(0, now - (now % 4));
  return (
    <AbsoluteFill style={{background: C.deep, fontFamily: TYPE, color: C.cream, textAlign: 'center'}}>
      {audio ? <Audio src={staticFile(audio)} /> : null}
      <Tall.Provider value><Window at={at} /></Tall.Provider>
      <div style={{position: 'absolute', top: 150, left: 60, right: 60, fontSize: 68, fontWeight: 700, lineHeight: 1.15, transform: `scale(${springAt(frame, fps, 0)})`}}>
        {hook}
        <div style={{fontSize: 46, color: C.coral, marginTop: 12}}>{accent}</div>
      </div>
      <Sequence layout="none">
        <div style={{position: 'absolute', top: 1560, left: 60, right: 60, fontSize: 64, fontWeight: 700, lineHeight: 1.3}}>
          {now < 0 ? null : words.slice(first, first + 4).map((w, i) => <span key={first + i} style={{color: first + i === now ? C.gold : C.cream}}>{w.w} </span>)}
        </div>
      </Sequence>
    </AbsoluteFill>
  );
};

export const demoShorts = EP01_SHORTS;
