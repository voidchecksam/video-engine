// What every episode's stage shares: where a scene starts, cues from the recorded narration, tall windows for Shorts, shots that
// dissolve, and keyframes. Each brand keeps its own host and chapter turn.
import type {FC, ReactNode} from 'react';
import {createContext, useContext} from 'react';
import {AbsoluteFill, Easing, interpolate} from 'remotion';
import {ramp} from './motion';

export const FPS = 30;
export const SceneStart = createContext(0);
export const Tall = createContext(false);
export const useTall = (): boolean => useContext(Tall);
export const io = Easing.inOut(Easing.sin);
export const cubic = Easing.inOut(Easing.cubic);

export interface Cue {at: (line: number, sec?: number) => number; end: (line: number, sec?: number) => number}
/** Frames inside the current scene at which narration lines start and end. */
/** An episode other than the one a brand's stage was written for: its narration lines and mouth track. */
export const EpisodeOverride = createContext<{lines: ReadonlyArray<readonly [number, number]>; mouth: string} | null>(null);
/** The mouth track to follow: the override episode's, else the stage's own. */
export const useEpisodeMouth = (fallback: string): string => useContext(EpisodeOverride)?.mouth ?? fallback;
/** The narration lines to cue from: the override episode's, else the stage's own. */
export const useEpisodeLines = (fallback: ReadonlyArray<readonly [number, number]>): ReadonlyArray<readonly [number, number]> => useContext(EpisodeOverride)?.lines ?? fallback;
export const cueHook = (own: ReadonlyArray<readonly [number, number]>) => (): Cue => {
  const start = useContext(SceneStart);
  const lines = useEpisodeLines(own);
  return {at: (i, sec = 0) => Math.round(lines[i][0] - start + sec * FPS), end: (i, sec = 0) => Math.round(lines[i][1] - start + sec * FPS)};
};
/** In a Short the middle 1080 px is all there is: pull a 1920-wide x towards the centre. */
export const useX = (): ((x: number) => number) => {
  const tall = useTall();
  return (x) => (tall ? 960 + (x - 960) * 0.52 : x);
};
export const hold = (frame: number, a: number, b: number, fade = 12): number => Math.min(ramp(frame, a, a + fade, io), 1 - ramp(frame, b - fade, b, io));
export const key = (frame: number, keys: ReadonlyArray<readonly [number, number]>, ease: (n: number) => number = io): number =>
  interpolate(frame, keys.map((k) => k[0]), keys.map((k) => k[1]), {easing: ease, extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});

/** Shots inside one scene: each dissolves in over the one before, so nothing ever dips to black. */
export const Shots: FC<{f: number; cuts: readonly number[]; shot: (k: number) => ReactNode; len?: number}> = ({f, cuts, shot, len = 12}) => {
  const k = cuts.filter((c) => f >= c).length;
  const t = k > 0 ? ramp(f, cuts[k - 1], cuts[k - 1] + len, io) : 1;
  return (
    <AbsoluteFill>
      {t < 1 ? <AbsoluteFill key={k - 1}>{shot(k - 1)}</AbsoluteFill> : null}
      <AbsoluteFill key={k} style={{opacity: t}}>{shot(k)}</AbsoluteFill>
    </AbsoluteFill>
  );
};
