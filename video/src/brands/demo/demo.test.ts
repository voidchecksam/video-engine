import {describe, expect, it} from 'vitest';
import {filmProblems} from '../../kit/film';
import {PARTS} from './Demo';
import {EP01} from './episodes/ep01';

describe('the demo film', () => {
  it('can be drawn: every scene type, set piece and prop is there', () => {
    expect(filmProblems(EP01, PARTS)).toEqual([]);
  });
});
