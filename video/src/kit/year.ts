// A roster entry's year as it is drawn on screen (ROSTER.md): 1935 is "1935", -2560 is "2560 BC". A year from 1 on prints
// exactly as String(year) does, so a film that only has such years looks the same as before. There is no year 0.
export const yearText = (year: number): string => {
  if (!Number.isInteger(year) || year === 0) throw new Error(`a roster year is a whole number and never 0, got ${year}`);
  return year < 0 ? `${-year} BC` : String(year);
};
