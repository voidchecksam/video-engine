import {describe, expect, it} from 'vitest';
import {actAt} from './cast';

const ACTS = [{name: 'laugh', from: 100, to: 130}, {name: 'sigh', from: 300, to: 320}] as const;

describe('actAt', () => {
  it('is nothing away from a sound', () => {
    expect(actAt(ACTS, 50)).toBeNull();
    expect(actAt(ACTS, 200)).toBeNull();
    expect(actAt([], 100)).toBeNull();
  });
  it('is full while the sound is heard and says how far through it is', () => {
    expect(actAt(ACTS, 115)).toEqual({name: 'laugh', t: 0.5, amount: 1, f: 15});
    expect(actAt(ACTS, 310)?.name).toBe('sigh');
  });
  it('never jumps: neighbouring frames differ by less than half', () => {
    for (let f = 90; f < 145; f++) expect(Math.abs((actAt(ACTS, f)?.amount ?? 0) - (actAt(ACTS, f + 1)?.amount ?? 0))).toBeLessThan(0.5);
  });
});
