// Frame-driven motion helpers shared by every brand. Everything is a pure function of the frame (no CSS transitions).
import {Easing, interpolate, spring} from 'remotion';

/** 0..1 ramp between frames a and b, eased (cubic out by default), clamped. */
export const ramp = (frame: number, a: number, b: number, easing = Easing.out(Easing.cubic)): number =>
  interpolate(frame, [a, b], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing});

/** Spring from 0 to 1 starting at `start`; settles without a visible pop. */
export const springAt = (frame: number, fps: number, start: number, damping = 14, mass = 0.7): number =>
  frame < start ? 0 : spring({frame: frame - start, fps, config: {damping, mass}});

/** Fast-in, slow-out bump (0..1..0) lasting `len` frames from `start`. */
export const bump = (frame: number, start: number, len: number): number =>
  frame < start || frame >= start + len ? 0 : Math.sin(((frame - start) / len) * Math.PI);

export const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;
