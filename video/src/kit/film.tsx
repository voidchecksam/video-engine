// The stage that draws a Film: the data a planner writes for one film (scene types with props, or a hand-drawn set piece by name).
// It lays the scenes on the timeline the way each brand's Episode.tsx does and nothing else: the brand's own film component
// wraps it with the scene size, the background and the grain. It also hands every scene the film's roster (useRoster) and
// whether the frame is inside a designed hold (useInHold).
import type {FC, ReactNode} from 'react';
import {createContext, useContext, useMemo} from 'react';
import {Sequence, useCurrentFrame} from 'remotion';
import type {z} from 'zod';
import {ActsContext, type FilmAct} from './cast';
import {EpisodeOverride, SceneStart} from './episode';

export interface FilmScene {id: string; type: string; start: number; end: number; enter: 'slide' | 'fade' | 'cut'; props?: unknown; component?: string}
export interface FilmHold {from: number; to: number}

// A roster film: what the scoreboard measures, the entries in ladder order, and each entry's chapter, board fill
// and hand-off in film frames. The planner writes it once; every scene that draws the board reads the same rows.
export interface RosterEntry {id: string; name: string; year: number; score: number; facts: string[]; twist?: boolean; extra?: Record<string, unknown>}
export interface RosterMeasure {name: string; unit: string; better: 'more' | 'less'; yardstick?: {name: string; score: number}}
export interface RosterSpan {id: string; entry: [number, number]; fill: [number, number]; handoff: [number, number] | null}
export interface Roster {measure: RosterMeasure; entries: RosterEntry[]; timeline: RosterSpan[]}

export interface Film {durationInFrames: number; lines: [number, number][]; scenes: FilmScene[]; mouth: string; holds: FilmHold[]; roster?: Roster; acts?: FilmAct[]}
export type SceneType<P> = FC<{props: P}>;
export interface StageParts {
  types: Record<string, {schema: z.ZodType; Scene: SceneType<never>}>;
  pieces: Record<string, FC>;
  Leaf: FC<{enter: FilmScene['enter']; children: ReactNode}>;
  overlap: number;
}

const SET_PIECE = 'setpiece';

export const RosterContext = createContext<Roster | null>(null);
/** The film's roster, or null when the film is not a roster film. */
export const useRoster = (): Roster | null => useContext(RosterContext);
/** The ids of the entries whose board fill has started by this film frame, in ladder order. */
export const filledBefore = (roster: Roster, filmFrame: number): string[] =>
  roster.timeline.filter((span) => span.fill[0] <= filmFrame).map((span) => span.id);

export const HoldContext = createContext<readonly FilmHold[]>([]);
/** True while the film frame (the scene's start plus the current frame) is inside one of the film's designed holds, ends included:
 *  a scene stops its own weave, flicker or drift there so the hold is a still picture. */
export const useInHold = (): boolean => {
  const at = useContext(SceneStart) + useCurrentFrame();
  return useContext(HoldContext).some((h) => h.from <= at && at <= h.to);
};
const NO_ACTS: readonly FilmAct[] = [];
const has = (table: object, name: string): boolean => Object.hasOwn(table, name);

/** What stops a scene being drawn, one string per problem; empty when the scene can be drawn. */
const sceneProblems = (s: FilmScene, parts: StageParts): string[] => {
  if (has(parts.types, s.type)) {
    const parsed = parts.types[s.type].schema.safeParse(s.props ?? {});
    if (parsed.success) return [];
    return parsed.error.issues.map((issue) => {
      const path = issue.path.map(String).join('.');
      return path === '' ? `${s.id}: ${issue.message}` : `${s.id}: ${path}: ${issue.message}`;
    });
  }
  if (s.type !== SET_PIECE) return [`${s.id}: no scene type '${s.type}'`];
  if (s.component === undefined || s.component === '') return [`${s.id}: set piece has no component`];
  return has(parts.pieces, s.component) ? [] : [`${s.id}: no set piece '${s.component}'`];
};

/** Everything that would make the stage draw a wrong picture: unknown type, missing set piece, props the type's schema refuses, a repeated id. Scenes in film order. */
export const filmProblems = (film: Film, parts: StageParts): string[] => {
  const seen = new Set<string>();
  return film.scenes.flatMap((s) => {
    const repeated = seen.has(s.id) ? [`${s.id}: used twice`] : [];
    seen.add(s.id);
    return [...repeated, ...sceneProblems(s, parts)];
  });
};

interface Drawn {scene: FilmScene; node: ReactNode}

/** The scene elements, built once per film: props parsed once, not on every frame. Only called when filmProblems is empty. */
const drawScenes = (film: Film, parts: StageParts): Drawn[] =>
  film.scenes.map((scene) => {
    if (has(parts.types, scene.type)) {
      const {schema, Scene} = parts.types[scene.type];
      const Typed = Scene as SceneType<unknown>;
      return {scene, node: <Typed props={schema.parse(scene.props ?? {})} />};
    }
    const Piece = parts.pieces[scene.component ?? ''];
    return {scene, node: <Piece />};
  });

export const FilmStage: FC<{film: Film; parts: StageParts}> = ({film, parts}) => {
  const ready = useMemo(() => {
    const problems = filmProblems(film, parts);
    return {problems, drawn: problems.length === 0 ? drawScenes(film, parts) : [], episode: {lines: film.lines, mouth: film.mouth},
      roster: film.roster ?? null};
  }, [film, parts]);
  if (ready.problems.length > 0) throw new Error('film cannot be drawn:\n' + ready.problems.join('\n'));
  const {Leaf, overlap} = parts;
  return (
    <EpisodeOverride.Provider value={ready.episode}>
      <RosterContext.Provider value={ready.roster}>
        <HoldContext.Provider value={film.holds}>
          <ActsContext.Provider value={film.acts ?? NO_ACTS}>
          {ready.drawn.map(({scene, node}) => (
            <Sequence key={scene.id} from={scene.start} durationInFrames={scene.end - scene.start + overlap}>
              <SceneStart.Provider value={scene.start}><Leaf enter={scene.enter}>{node}</Leaf></SceneStart.Provider>
            </Sequence>
          ))}
          </ActsContext.Provider>
        </HoldContext.Provider>
      </RosterContext.Provider>
    </EpisodeOverride.Provider>
  );
};
