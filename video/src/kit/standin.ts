// A Film from a film.json before any narration is recorded, for galleries and film tests. Timing only, no drawing.
// Line n starts at n × lineSeconds and lasts lineSeconds - 1 (the convention of the brands' readme tests). Scene starts lead
// their line by the turn as the planner's LEADS do, and every cue in the props becomes a frame counted from the scene's start,
// as the planner's resolve() does. A roster block gets its timeline from those scene frames: an entry's chapter is the scene
// whose props say `entry: <id>`, its board the one with `fill: <id>`, its hand-off the one with `from: <id>` and a `to`.
import type {Film, FilmHold, FilmScene, Roster, RosterEntry, RosterMeasure, RosterSpan} from './film';

type Turn = FilmScene['enter'];
// Mirrors LEADS and TAIL in clipnet/flagship/planner.py (tests/test_flagship_roster_film.py reads these two literals).
export const LEADS = {slide: 0.7, fade: 0.4, cut: 0.2};
export const TAIL = 3.6;
const FPS = 30;
const CUE = /^L([0-9]{1,5})(e?)([+-][0-9]{1,4}(?:\.[0-9]{1,3})?)?$/;

interface JsonScene {id: string; type: string; line: number; turn: Turn; props?: unknown; component?: string}
interface JsonFilm {lines: number; scenes: JsonScene[]; holds?: {at: string; seconds: number}[]; roster?: {measure: RosterMeasure; entries: RosterEntry[]}}

const frame = (sec: number): number => Math.round(sec * FPS);
const isTurn = (t: unknown): t is Turn => typeof t === 'string' && Object.hasOwn(LEADS, t);

/** The frame a scene starts at when its line is `line`: the line's start less the turn's lead, never before 0. */
export const sceneStartFrame = (line: number, turn: Turn, lineSeconds: number): number => Math.max(0, frame(line * lineSeconds - LEADS[turn]));

const cueSeconds = (cue: string, lineSeconds: number): number | null => {
  const m = CUE.exec(cue);
  if (m === null) return null;
  return Number(m[1]) * lineSeconds + (m[2] === 'e' ? lineSeconds - 1 : 0) + Number(m[3] ?? 0);
};

const resolve = (node: unknown, lineSeconds: number, start: number): unknown => {
  if (Array.isArray(node)) return node.map((v) => resolve(v, lineSeconds, start));
  if (typeof node === 'string') {
    const sec = cueSeconds(node, lineSeconds);
    return sec === null ? node : frame(sec) - start;
  }
  if (node !== null && typeof node === 'object') return Object.fromEntries(Object.entries(node).map(([k, v]) => [k, resolve(v, lineSeconds, start)]));
  return node;
};

const asFilm = (json: unknown): JsonFilm => {
  const f = json as Partial<JsonFilm> | null;
  if (f === null || typeof f !== 'object' || typeof f.lines !== 'number' || !Array.isArray(f.scenes) || f.scenes.length === 0) {
    throw new Error('standInFilm: film.json needs a line count and at least one scene');
  }
  for (const s of f.scenes) {
    if (!isTurn(s.turn)) throw new Error(`standInFilm: scene '${String(s.id)}' has turn '${String(s.turn)}' (slide, fade or cut)`);
  }
  return f as JsonFilm;
};

const propOf = (s: FilmScene, key: string): unknown => (s.props !== null && typeof s.props === 'object' ? (s.props as Record<string, unknown>)[key] : undefined);

const timeline = (scenes: FilmScene[], entries: RosterEntry[]): RosterSpan[] => {
  const span = (s: FilmScene | undefined): [number, number] | null => (s === undefined ? null : [s.start, s.end]);
  return entries.flatMap((e) => {
    const entry = span(scenes.find((s) => propOf(s, 'entry') === e.id));
    const fill = span(scenes.find((s) => propOf(s, 'fill') === e.id));
    const handoff = span(scenes.find((s) => propOf(s, 'from') === e.id && typeof propOf(s, 'to') === 'string'));
    return entry === null || fill === null ? [] : [{id: e.id, entry, fill, handoff}];
  });
};

/** The Film a planner would write for this film.json with stand-in line times. Throws a sentence when it is not a film. */
export const standInFilm = (json: unknown, lineSeconds = 4): Film => {
  const f = asFilm(json);
  const lines: [number, number][] = Array.from({length: f.lines}, (_, n) => [frame(n * lineSeconds), frame(n * lineSeconds + lineSeconds - 1)]);
  const durationInFrames = frame(f.lines * lineSeconds - 1 + TAIL);
  const starts = f.scenes.map((s, i) => (i === 0 ? 0 : sceneStartFrame(s.line, s.turn, lineSeconds)));
  const scenes: FilmScene[] = f.scenes.map((s, i) => {
    const out: FilmScene = {id: s.id, type: s.type, start: starts[i], end: starts[i + 1] ?? durationInFrames, enter: s.turn};
    return {...out, ...(s.props === undefined ? {} : {props: resolve(s.props, lineSeconds, starts[i])}), ...(s.component === undefined ? {} : {component: s.component})};
  });
  const holds: FilmHold[] = (f.holds ?? []).map((h) => {
    const at = cueSeconds(h.at, lineSeconds) ?? 0;
    return {from: frame(at), to: frame(at + h.seconds)};
  });
  const roster: Roster | undefined = f.roster === undefined ? undefined : {...f.roster, timeline: timeline(scenes, f.roster.entries)};
  return {durationInFrames, lines, scenes, mouth: '', holds, ...(roster === undefined ? {} : {roster})};
};
