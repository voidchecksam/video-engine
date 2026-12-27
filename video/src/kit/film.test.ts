import {createElement, type FC, type ReactElement, type ReactNode} from 'react';
import {expect, test, vi} from 'vitest';
import {z} from 'zod';
import {FilmStage, filledBefore, filmProblems, useInHold, useRoster, type Film, type FilmScene, type Roster, type StageParts} from './film';

const parts: StageParts = {types: {sheet: {schema: z.object({view: z.string()}), Scene: () => null}}, pieces: {Walk: () => null}, Leaf: ({children}) => children, overlap: 22};

const film = (scenes: FilmScene[]): Film => ({durationInFrames: 300, lines: [], mouth: '', holds: [], scenes});

test('names every scene the stage cannot draw', () => {
  const film = {durationInFrames: 300, lines: [], mouth: '', holds: [], scenes: [
    {id: 'a', type: 'sheet', start: 0, end: 100, enter: 'cut', props: {view: 7}},
    {id: 'b', type: 'globe', start: 100, end: 200, enter: 'cut', props: {}},
    {id: 'c', type: 'setpiece', start: 200, end: 300, enter: 'cut', component: 'Swim'}]} as Film;
  const got = filmProblems(film, parts);
  expect(got[0]).toMatch(/^a: view/);
  expect(got.slice(1)).toEqual(["b: no scene type 'globe'", "c: no set piece 'Swim'"]);
});

test('a film the parts can draw has no problems', () => {
  const got = filmProblems(film([
    {id: 'a', type: 'sheet', start: 0, end: 100, enter: 'slide', props: {view: 'north'}},
    {id: 'b', type: 'setpiece', start: 100, end: 300, enter: 'fade', component: 'Walk'}]), parts);
  expect(got).toEqual([]);
});

test('a set piece with no component says so', () => {
  const got = filmProblems(film([{id: 'c', type: 'setpiece', start: 0, end: 100, enter: 'cut'}]), parts);
  expect(got).toEqual(['c: set piece has no component']);
});

test('two bad props in one scene give two strings, one per issue', () => {
  const two: StageParts = {...parts, types: {pair: {schema: z.object({name: z.string(), count: z.number()}), Scene: () => null}}};
  const got = filmProblems(film([{id: 'p', type: 'pair', start: 0, end: 100, enter: 'cut', props: {name: 1, count: 'x'}}]), two);
  expect(got).toHaveLength(2);
  expect(got[0]).toMatch(/^p: name: \S/);
  expect(got[1]).toMatch(/^p: count: \S/);
});

test('an issue with no path leaves the path out of the string', () => {
  const bare: StageParts = {...parts, types: {word: {schema: z.string(), Scene: () => null}}};
  const got = filmProblems(film([{id: 'w', type: 'word', start: 0, end: 100, enter: 'cut', props: 5}]), bare);
  expect(got).toHaveLength(1);
  expect(got[0]).toMatch(/^w: [^:\s]/);
});

test('a repeated id is named', () => {
  const got = filmProblems(film([
    {id: 'a', type: 'sheet', start: 0, end: 100, enter: 'cut', props: {view: 'x'}},
    {id: 'a', type: 'sheet', start: 100, end: 200, enter: 'cut', props: {view: 'y'}}]), parts);
  expect(got).toEqual(['a: used twice']);
});

test('props left out are checked as an empty object, so defaults fill in', () => {
  const dflt: StageParts = {...parts, types: {tag: {schema: z.object({size: z.number().default(3)}), Scene: () => null}}};
  expect(filmProblems(film([{id: 't', type: 'tag', start: 0, end: 100, enter: 'cut'}]), dflt)).toEqual([]);
  expect(filmProblems(film([{id: 't', type: 'sheet', start: 0, end: 100, enter: 'cut'}]), parts)).toHaveLength(1);
});

test('names that exist on every object are not scene types or set pieces', () => {
  const got = filmProblems(film([
    {id: 'a', type: 'constructor', start: 0, end: 100, enter: 'cut'},
    {id: 'b', type: 'setpiece', start: 100, end: 200, enter: 'cut', component: 'toString'}]), parts);
  expect(got).toEqual(["a: no scene type 'constructor'", "b: no set piece 'toString'"]);
});

// --- the roster and the holds, read by the scenes through the film stage ---

const clock = vi.hoisted(() => ({frame: 0}));
vi.mock('remotion', async (original) => ({
  ...(await original<typeof import('remotion')>()),
  useCurrentFrame: () => clock.frame,
  Sequence: ({children}: {children: ReactNode}) => children,
}));

const ROSTER: Roster = {
  measure: {name: 'years late', unit: 'years', better: 'more'},
  entries: [
    {id: 'e1', name: 'One', year: 1991, score: 1, facts: ['a', 'b']},
    {id: 'e2', name: 'Two', year: 1992, score: 2, facts: ['a', 'b']},
    {id: 'e3', name: 'Three', year: 1993, score: 3, facts: ['a', 'b'], twist: true},
  ],
  timeline: [
    {id: 'e1', entry: [30, 60], fill: [60, 90], handoff: [90, 120]},
    {id: 'e2', entry: [120, 150], fill: [150, 180], handoff: [180, 210]},
    {id: 'e3', entry: [210, 240], fill: [240, 300], handoff: null},
  ],
};

// react-dom ships no types here (no @types/react-dom), so the server renderer is loaded by name and typed by hand
const markup = async (el: ReactElement): Promise<string> => {
  const server = 'react-dom/server';
  const {renderToStaticMarkup} = (await import(/* @vite-ignore */ server)) as {renderToStaticMarkup: (e: ReactElement) => string};
  return renderToStaticMarkup(el);
};

const Probe: FC = () => {
  const roster = useRoster();
  return createElement('i', {'data-hold': String(useInHold()), 'data-roster': roster === null ? 'none' : roster.entries.length});
};
const probeParts: StageParts = {types: {probe: {schema: z.object({}), Scene: Probe}}, pieces: {}, Leaf: ({children}) => children, overlap: 0};
const probeFilm = (roster?: Roster): Film => ({durationInFrames: 300, lines: [], mouth: '', holds: [{from: 100, to: 220}], roster,
  scenes: [{id: 'p', type: 'probe', start: 60, end: 300, enter: 'cut', props: {}}]});

const probeAt = async (frame: number, roster?: Roster): Promise<string> => {
  clock.frame = frame;
  return markup(createElement(FilmStage, {film: probeFilm(roster), parts: probeParts}));
};

test('useInHold is true only inside a hold, in film frames', async () => {
  expect(await probeAt(39)).toContain('data-hold="false"');
  expect(await probeAt(40)).toContain('data-hold="true"');
  expect(await probeAt(160)).toContain('data-hold="true"');
  expect(await probeAt(161)).toContain('data-hold="false"');
});

test('useRoster hands the scenes the film roster, or null', async () => {
  expect(await probeAt(0, ROSTER)).toContain('data-roster="3"');
  expect(await probeAt(0)).toContain('data-roster="none"');
});

test('filledBefore lists the entries whose fill has started', () => {
  expect(filledBefore(ROSTER, 0)).toEqual([]);
  expect(filledBefore(ROSTER, ROSTER.timeline[0].fill[0] - 1)).toEqual([]);
  expect(filledBefore(ROSTER, ROSTER.timeline[1].fill[0])).toEqual(['e1', 'e2']);
  expect(filledBefore(ROSTER, 10_000)).toEqual(['e1', 'e2', 'e3']);
});
