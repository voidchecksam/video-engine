import {describe, expect, it} from 'vitest';
import {cuts, insetHidesAll, intersect, mergeRuns, type Box} from './edge';

const WINDOW: Box = {left: 0, top: 200, right: 1080, bottom: 1280};
const box = (left: number, top: number, w: number, h: number): Box => ({left, top, right: left + w, bottom: top + h});

describe('intersect', () => {
  it('gives the shared area of two boxes', () => {
    expect(intersect(box(0, 0, 100, 100), box(50, 20, 100, 100))).toEqual({left: 50, top: 20, right: 100, bottom: 100});
  });

  it('gives null when the boxes do not overlap', () => {
    expect(intersect(box(0, 0, 100, 100), box(100, 0, 50, 50))).toBeNull();
  });
});

describe('cuts', () => {
  it('reports nothing for text fully inside the window', () => {
    expect(cuts(box(100, 400, 300, 80), WINDOW)).toEqual([]);
  });

  it('reports the side and the pixels lost when text crosses the right edge', () => {
    expect(cuts(box(900, 400, 300, 80), WINDOW)).toEqual([{side: 'right', px: 120}]);
  });

  it('reports the left edge', () => {
    expect(cuts(box(-212, 400, 500, 80), WINDOW)).toEqual([{side: 'left', px: 212}]);
  });

  it('reports top and bottom', () => {
    expect(cuts(box(100, 150, 300, 80), WINDOW)).toEqual([{side: 'top', px: 50}]);
    expect(cuts(box(100, 1250, 300, 80), WINDOW)).toEqual([{side: 'bottom', px: 50}]);
  });

  it('reports every side a box crosses', () => {
    expect(cuts(box(-10, 150, 1200, 80), WINDOW)).toEqual([{side: 'left', px: 10}, {side: 'right', px: 110}, {side: 'top', px: 50}]);
  });

  it('ignores text nobody can see because it is fully outside', () => {
    expect(cuts(box(1200, 400, 300, 80), WINDOW)).toEqual([]);
    expect(cuts(box(100, 1300, 300, 80), WINDOW)).toEqual([]);
  });

  it('ignores an overhang within the tolerance', () => {
    expect(cuts(box(1076, 400, 8, 80), WINDOW, 4)).toEqual([]);
    expect(cuts(box(1070, 400, 15, 80), WINDOW, 4)).toEqual([{side: 'right', px: 5}]);
  });

  it('ignores an empty box', () => {
    expect(cuts(box(1000, 400, 0, 0), WINDOW)).toEqual([]);
  });
});

describe('insetHidesAll', () => {
  it('is true for a write-on that has not started, whatever its overscan', () => {
    expect(insetHidesAll('inset(-30% 100% -30% -3%)')).toBe(true);
    expect(insetHidesAll('inset(0% 100% 0% 0%)')).toBe(true);
    expect(insetHidesAll('inset(0px 0px 100% 0px)')).toBe(true);
  });

  it('is false once any of the box shows', () => {
    expect(insetHidesAll('inset(-30% 96% -30% -3%)')).toBe(false);
    expect(insetHidesAll('inset(-30% -3% -30% -3%)')).toBe(false);
    expect(insetHidesAll('inset(10%)')).toBe(false);
  });

  it('is false for anything it cannot read', () => {
    expect(insetHidesAll('none')).toBe(false);
    expect(insetHidesAll('polygon(0 0, 100% 0, 100% 100%)')).toBe(false);
    expect(insetHidesAll('inset(20px 40px)')).toBe(false);
  });

  it('reads the two- and one-value forms and ignores a round part', () => {
    expect(insetHidesAll('inset(0% 50%)')).toBe(true);
    expect(insetHidesAll('inset(50% round 8px)')).toBe(true);
    expect(insetHidesAll('inset(0% 49%)')).toBe(false);
  });
});

describe('mergeRuns', () => {
  const f = (frame: number, ...findings: [string, 'left' | 'right' | 'top' | 'bottom', number][]) =>
    ({frame, findings: findings.map(([text, side, px]) => ({text, side, px}))});

  it('joins the same text on the same side over consecutive samples', () => {
    const runs = mergeRuns('Short-1', [f(0), f(15, ['flowing east', 'right', 40]), f(30, ['flowing east', 'right', 90]), f(45, ['flowing east', 'right', 20]), f(60)], 15);
    expect(runs).toEqual([{id: 'Short-1', text: 'flowing east', side: 'right', px: 90, from: 15, to: 45, samples: 3, still: 1}]);
  });

  it('starts a new run after a gap', () => {
    const runs = mergeRuns('S', [f(0, ['a wall', 'left', 10]), f(15), f(30, ['a wall', 'left', 12])], 15);
    expect(runs.map((r) => [r.from, r.to])).toEqual([[0, 0], [30, 30]]);
  });

  it('keeps sides and texts apart', () => {
    const runs = mergeRuns('S', [f(0, ['a', 'left', 10], ['a', 'top', 6], ['b', 'left', 3])], 15);
    expect(runs.map((r) => `${r.text}/${r.side}`)).toEqual(['a/left', 'a/top', 'b/left']);
  });

  it('takes samples in frame order whatever order they arrive in', () => {
    const runs = mergeRuns('S', [f(30, ['x', 'right', 5]), f(0, ['x', 'right', 9]), f(15, ['x', 'right', 7])], 15);
    expect(runs).toEqual([{id: 'S', text: 'x', side: 'right', px: 9, from: 0, to: 30, samples: 3, still: 3}]);
  });

  it('counts the longest stretch of samples where the cut stays the same, which tells a held shot from a pan', () => {
    const pan = mergeRuns('S', [f(0, ['x', 'left', 10]), f(15, ['x', 'left', 60]), f(30, ['x', 'left', 110])], 15);
    expect(pan[0].still).toBe(1);
    const held = mergeRuns('S', [f(0, ['x', 'left', 10]), f(15, ['x', 'left', 60]), f(30, ['x', 'left', 61]), f(45, ['x', 'left', 60]), f(60, ['x', 'left', 90])], 15);
    expect(held[0].still).toBe(3);
  });

  it('counts a text once per frame when it appears twice there', () => {
    const runs = mergeRuns('S', [f(0, ['x', 'right', 5], ['x', 'right', 11])], 15);
    expect(runs).toEqual([{id: 'S', text: 'x', side: 'right', px: 11, from: 0, to: 0, samples: 1, still: 1}]);
  });
});
