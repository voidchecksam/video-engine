// Geometry for the edge probe: is a piece of on-screen text cut off by the box it is shown through?
// A Short shows a window onto the wide scene, so a note placed for the wide film can lose letters at the window's side.

export type Box = {left: number; top: number; right: number; bottom: number};
export type Side = 'left' | 'right' | 'top' | 'bottom';
export type Cut = {side: Side; px: number};
export type Finding = {text: string; side: Side; px: number};
export type FrameFindings = {frame: number; findings: Finding[]};
/** `still` is the longest stretch of samples over which the cut stayed the same: long in a held shot, 1 in a pan. */
export type Run = {id: string; text: string; side: Side; px: number; from: number; to: number; samples: number; still: number};
const STILL_PX = 2;

/** The shared area of two boxes, or null when they do not overlap. */
export const intersect = (a: Box, b: Box): Box | null => {
  const box = {left: Math.max(a.left, b.left), top: Math.max(a.top, b.top), right: Math.min(a.right, b.right), bottom: Math.min(a.bottom, b.bottom)};
  return box.right > box.left && box.bottom > box.top ? box : null;
};

/**
 * The sides of `clip` that cut `rect`, with the pixels lost on each. Empty when `rect` is inside, and also when it
 * is fully outside: text nobody sees is not a defect, only text that is partly visible is.
 */
export const cuts = (rect: Box, clip: Box, tol = 4): Cut[] => {
  if (!intersect(rect, clip)) return [];
  const lost: Cut[] = [
    {side: 'left', px: clip.left - rect.left},
    {side: 'right', px: rect.right - clip.right},
    {side: 'top', px: clip.top - rect.top},
    {side: 'bottom', px: rect.bottom - clip.bottom},
  ];
  return lost.filter((c) => c.px > tol).map((c) => ({side: c.side, px: Math.round(c.px)}));
};

/**
 * True when an `inset(...)` clip-path given in percentages leaves none of the box showing: a write-on that has not
 * started. The reveal may overscan (`inset(-30% 100% -30% -3%)`), so what counts is what is left inside the box.
 */
export const insetHidesAll = (clipPath: string): boolean => {
  const m = /^inset\(([^)]*)\)/.exec(clipPath.trim());
  if (!m) return false;
  const parts = m[1].split(/\s+round\s+/)[0].trim().split(/\s+/);
  if (!parts.length || !parts.every((p) => /^-?[\d.]+%$/.test(p) || /^-?0(px)?$/.test(p))) return false;   // a zero length is 0%
  const [top, right = top, bottom = top, left = right] = parts.map((p) => parseFloat(p));
  const shown = (from: number, to: number): number => Math.min(100, 100 - to) - Math.max(0, from);
  return shown(left, right) <= 0.5 || shown(top, bottom) <= 0.5;
};

/** Per-frame findings joined into runs: the same text cut on the same side over consecutive sampled frames. */
export const mergeRuns = (id: string, samples: FrameFindings[], step: number): Run[] => {
  const open = new Map<string, Run>();
  const steady = new Map<string, {px: number; count: number}>();
  const done: Run[] = [];
  for (const sample of [...samples].sort((a, b) => a.frame - b.frame)) {
    const worst = new Map<string, Finding>();
    for (const f of sample.findings) {
      const key = `${f.text}\u0000${f.side}`;
      const seen = worst.get(key);
      if (!seen || f.px > seen.px) worst.set(key, f);
    }
    for (const [key, run] of open) {
      if (worst.has(key) && sample.frame - run.to <= step) continue;
      done.push(run);
      open.delete(key);
    }
    for (const [key, f] of worst) {
      const run = open.get(key);
      const last = run ? steady.get(key) : undefined;
      const count = last && Math.abs(f.px - last.px) <= STILL_PX ? last.count + 1 : 1;
      steady.set(key, {px: f.px, count});
      open.set(key, run
        ? {...run, to: sample.frame, px: Math.max(run.px, f.px), samples: run.samples + 1, still: Math.max(run.still, count)}
        : {id, text: f.text, side: f.side, px: f.px, from: sample.frame, to: sample.frame, samples: 1, still: 1});
    }
  }
  return [...done, ...open.values()].sort((a, b) => a.from - b.from || a.text.localeCompare(b.text) || a.side.localeCompare(b.side));
};
