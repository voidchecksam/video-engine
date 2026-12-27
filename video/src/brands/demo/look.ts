// Slow Sums, the demo channel: a dusk pond, a snail, and sums nobody is in a hurry about. Make your own; do not keep this one.
import {useContext} from 'react';
import {useCurrentFrame} from 'remotion';
import {SceneStart} from '../../kit/episode';
import {HoldContext} from '../../kit/film';

export const C = {sky: '#12343b', deep: '#0b252b', cream: '#f6ecd2', coral: '#ff7a59', moss: '#8ccf7e', shell: '#a98be0', gold: '#ffc857'};
export const TYPE = "'Space Grotesk'";
export const DIGITS = TYPE;

/** The scene's clock with the designed holds taken out: everything driven by it stands still in a hold and carries on
 *  from the same spot afterwards, with no jump. */
export const useT = (): number => {
  const holds = useContext(HoldContext);
  const start = useContext(SceneStart);
  const frame = useCurrentFrame();
  const heldBefore = (at: number): number => holds.reduce((sum, h) => sum + Math.min(Math.max(0, at - h.from), h.to - h.from), 0);
  return frame - (heldBefore(start + frame) - heldBefore(start));
};
