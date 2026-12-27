// What the voice is doing with its breath, so the host can do it at the same moment.
import {createContext, useContext} from 'react';
import {useCurrentFrame} from 'remotion';
import {SceneStart} from './episode';

export type ActName = 'laugh' | 'chuckle' | 'cough' | 'clear throat' | 'sigh' | 'gasp' | 'groan';
/** One sound the narrator makes that is not a word, in film frames: the mascot does it at the same moment. */
export interface FilmAct {name: ActName; from: number; to: number}
export interface ActNow {name: ActName; /** 0 at the start of the sound, 1 at its end. */ t: number; /** 0 to 1, eased in and out. */ amount: number; /** Frames since the sound began; negative while easing in. */ f: number}

export const ActsContext = createContext<readonly FilmAct[]>([]);

const EASE_IN = 5;
const EASE_OUT = 10;
const smooth = (x: number): number => {const c = Math.min(1, Math.max(0, x)); return c * c * (3 - 2 * c);};

/** The act under way on this film frame, eased at both ends, or null. */
export const actAt = (acts: readonly FilmAct[], frame: number): ActNow | null => {
  const a = acts.find((x) => frame > x.from - EASE_IN && frame < x.to + EASE_OUT);
  if (!a) return null;
  const amount = Math.min(smooth((frame - a.from + EASE_IN) / EASE_IN), smooth((a.to + EASE_OUT - frame) / EASE_OUT));
  return {name: a.name, t: Math.min(1, Math.max(0, (frame - a.from) / Math.max(1, a.to - a.from))), amount, f: frame - a.from};
};

/** The act under way in this scene now. */
export const useAct = (): ActNow | null => actAt(useContext(ActsContext), useContext(SceneStart) + useCurrentFrame());
