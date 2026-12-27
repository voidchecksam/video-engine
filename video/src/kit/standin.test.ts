import {expect, test} from 'vitest';
import {LEADS, TAIL, sceneStartFrame, standInFilm} from './standin';

// A small roster film.json as a brand's gallery would write it: cues in the props, the roster block at the top.
const GALLERY_JSON = {
  brand: 'x', ep: 'gallery', shape: 'floor', composition: 'XGallery', lines: 12,
  roster: {
    measure: {name: 'years late', unit: 'years', better: 'more'},
    entries: [
      {id: 'e1', name: 'One', year: 1991, score: 1, facts: ['a', 'b']},
      {id: 'e2', name: 'Two', year: 1992, score: 2, facts: ['a', 'b']},
    ],
  },
  scenes: [
    {id: 'open', type: 'open-type', line: 0, turn: 'cut', props: {title: 'Hello', at: 'L0+1'}},
    {id: 'x1', type: 'entry-type', line: 2, turn: 'slide', props: {entry: 'e1', notes: [{at: 'L3', text: 'L9 is a cue', label: 'not a cue'}]}},
    {id: 'b1', type: 'board-type', line: 4, turn: 'fade', props: {fill: 'e1', at: 'L4e+0.5'}},
    {id: 'h1', type: 'handoff-type', line: 5, turn: 'cut', props: {from: 'e1', to: 'e2'}},
    {id: 'x2', type: 'entry-type', line: 6, turn: 'slide', props: {entry: 'e2'}},
    {id: 'b2', type: 'board-type', line: 8, turn: 'slide', props: {fill: 'e2'}},
    {id: 'piece', type: 'setpiece', line: 10, turn: 'fade', component: 'Piece'},
  ],
  holds: [{at: 'L4+1', seconds: 4.5, words: 'the first board'}],
};

test('scene starts lead their line by the turn, as the planner does', () => {
  expect(sceneStartFrame(2, 'slide', 4)).toBe(Math.round((8 - LEADS.slide) * 30));
  expect(sceneStartFrame(5, 'cut', 4)).toBe(Math.round((20 - LEADS.cut) * 30));
  expect(sceneStartFrame(0, 'fade', 4)).toBe(0);
});

test('standInFilm resolves cues and carries the roster timeline', () => {
  const f = standInFilm(GALLERY_JSON, 4);
  expect(f.scenes[1].start).toBe(sceneStartFrame(GALLERY_JSON.scenes[1].line, 'slide', 4));
  expect(f.scenes[0].start).toBe(0);
  expect(f.roster?.timeline.length).toBe(GALLERY_JSON.roster.entries.length);
  expect(f.roster?.entries).toEqual(GALLERY_JSON.roster.entries);
});

test('each scene ends where the next starts and the last ends with the film', () => {
  const f = standInFilm(GALLERY_JSON, 4);
  f.scenes.slice(0, -1).forEach((s, i) => expect(s.end).toBe(f.scenes[i + 1].start));
  expect(f.scenes.at(-1)?.end).toBe(f.durationInFrames);
  expect(f.durationInFrames).toBe(Math.round((11 * 4 + 3 + TAIL) * 30));
  expect(f.scenes.map((s) => s.enter)).toEqual(['cut', 'slide', 'fade', 'cut', 'slide', 'slide', 'fade']);
  expect(f.scenes[6].component).toBe('Piece');
});

test('cues become frames counted from the scene start; other strings stay', () => {
  const f = standInFilm(GALLERY_JSON, 4);
  const x1 = f.scenes[1];
  expect(x1.props).toEqual({entry: 'e1', notes: [{at: 12 * 30 - x1.start, text: 'L9 is a cue', label: 'not a cue'}]});
  expect((f.scenes[0].props as {at: number}).at).toBe(30);
  expect((f.scenes[2].props as {at: number}).at).toBe(Math.round((16 + 3 + 0.5) * 30) - f.scenes[2].start);
});

test('lines, holds and the timeline are in film frames', () => {
  const f = standInFilm(GALLERY_JSON, 4);
  expect(f.lines[3]).toEqual([360, 450]);
  expect(f.lines).toHaveLength(12);
  expect(f.holds).toEqual([{from: 17 * 30, to: Math.round((17 + 4.5) * 30)}]);
  const [one, two] = f.roster?.timeline ?? [];
  expect(one).toEqual({id: 'e1', entry: [f.scenes[1].start, f.scenes[1].end], fill: [f.scenes[2].start, f.scenes[2].end],
    handoff: [f.scenes[3].start, f.scenes[3].end]});
  expect(two.handoff).toBeNull();
  expect(f.mouth).toBe('');
});

test('a film without a roster has none', () => {
  const {roster: _, ...plain} = GALLERY_JSON;
  expect(standInFilm(plain).roster).toBeUndefined();
});

test('a film.json that is not a film is refused with a sentence', () => {
  expect(() => standInFilm(null)).toThrow(/film\.json/);
  expect(() => standInFilm({lines: 3, scenes: [{id: 'a', type: 't', line: 0, turn: 'spin'}]})).toThrow(/turn/);
});
