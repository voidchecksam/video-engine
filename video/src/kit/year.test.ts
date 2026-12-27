import {describe, expect, it} from 'vitest';
import {yearText} from './year';

describe('yearText', () => {
  it('writes a year from 1 to 2100 exactly as String does, so no existing film changes', () => {
    for (const y of [1, 128, 999, 1884, 1900, 1935, 1999, 2001, 2100]) expect(yearText(y)).toBe(String(y));
  });

  it('writes a negative year as BC, without the minus', () => {
    expect(yearText(-2560)).toBe('2560 BC');
    expect(yearText(-1)).toBe('1 BC');
    expect(yearText(-4000)).toBe('4000 BC');
  });

  it('refuses year 0, which does not exist, and anything that is not a whole year', () => {
    expect(() => yearText(0)).toThrow(/never 0/);
    expect(() => yearText(1.5)).toThrow();
    expect(() => yearText(Number.NaN)).toThrow();
  });
});
