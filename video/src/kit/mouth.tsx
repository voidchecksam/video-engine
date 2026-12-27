// The mascots' mouth: a smile line when quiet, an open shape with a tongue when the narration is loud. Driven by the
// per-frame digits from clipnet/flagship/mouth.py, so it is the same on every brand and always in time.
import type {FC} from 'react';

/** How open the mouth is on an episode frame, eased over its neighbours so it never steps. */
export const talkAt = (mouth: string | undefined, frame: number): number => {
  if (!mouth) return 0;
  const at = (f: number): number => Number(mouth[f] ?? 0) / 9;
  return 0.2 * at(frame - 1) + 0.6 * at(frame) + 0.2 * at(frame + 1);
};

export interface MouthProps {
  /** Must be unique per mascot on screen (clip path id). */
  id: string;
  cx: number;
  cy: number;
  /** Half the mouth's width. */
  half: number;
  /** How far the closed smile dips; negative frowns. */
  smile: number;
  /** 0 shut, 1 wide open. */
  talk: number;
  ink: string;
  tongue: string;
  stroke: number;
}

const CLOSED = 0.06;
const GAPE = 1.5;              // an open jaw drops this many half-widths

export const Mouth: FC<MouthProps> = ({id, cx, cy, half, smile, talk, ink, tongue, stroke}) => {
  if (talk < CLOSED) {
    return <path d={`M${cx - half} ${cy} Q${cx} ${cy + smile} ${cx + half} ${cy}`} stroke={ink} strokeWidth={stroke} fill="none" strokeLinecap="round" />;
  }
  const w = half * (1 - 0.15 * talk);
  const jaw = (smile + talk * half * GAPE) * 0.62;
  const d = `M${cx - w} ${cy} Q${cx} ${cy + smile * 0.55} ${cx + w} ${cy} Q${cx + w * 0.95} ${cy + jaw * 0.97} ${cx} ${cy + jaw} Q${cx - w * 0.95} ${cy + jaw * 0.97} ${cx - w} ${cy} Z`;
  return (
    <g>
      <clipPath id={`mouth-${id}`}><path d={d} /></clipPath>
      <path d={d} fill={ink} stroke={ink} strokeWidth={stroke} strokeLinejoin="round" />
      <ellipse cx={cx} cy={cy + jaw + half * 0.15} rx={w * 0.6} ry={half * (0.2 + 0.25 * talk)} fill={tongue} clipPath={`url(#mouth-${id})`} />
    </g>
  );
};
