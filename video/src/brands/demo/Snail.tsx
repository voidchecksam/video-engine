// The host. Separate parts (foot, shell, head, two eyestalks), breathing, blinking, a mouth that follows the voice, and a
// bounce when the voice laughs.
import {type FC, useContext} from 'react';
import {useCurrentFrame} from 'remotion';
import {useAct} from '../../kit/cast';
import {SceneStart, useEpisodeMouth} from '../../kit/episode';
import {Mouth, talkAt} from '../../kit/mouth';
import {C, useT} from './look';

const Eye: FC<{x: number; y: number; look: number; shut: boolean}> = ({x, y, look, shut}) => (
  <g>
    <circle cx={x} cy={y} r={34} fill={C.cream} stroke={C.deep} strokeWidth={8} />
    {shut ? <path d={`M${x - 24} ${y} Q${x} ${y + 12} ${x + 24} ${y}`} stroke={C.deep} strokeWidth={8} fill="none" strokeLinecap="round" />
      : <><circle cx={x + look} cy={y + 4} r={15} fill={C.deep} /><circle cx={x + look + 5} cy={y - 2} r={5} fill={C.cream} /></>}
  </g>
);

/** Drawn in a 600 x 520 box. `look` moves the pupils, -1 left to 1 right. */
export const Snail: FC<{size?: number; look?: number}> = ({size = 600, look = 0}) => {
  const t = useT();
  const mouth = useEpisodeMouth('');
  const at = useContext(SceneStart) + useCurrentFrame();
  const act = useAct();
  const talk = talkAt(mouth, at);
  const breathe = Math.sin(t / 17) * 5;
  const bounce = act ? Math.abs(Math.sin(act.f / 3)) * 18 * act.amount : 0;
  const sway = Math.sin(t / 23) * 8 + talk * 6;
  const blink = t % 97 < 5;
  return (
    <svg width={size} height={(size * 520) / 600} viewBox="0 0 600 520" style={{overflow: 'visible'}}>
      <g transform={`translate(0 ${-bounce})`}>
        <path d="M40 470 Q120 420 250 430 L430 430 Q480 420 470 330 L540 330 Q580 470 470 490 L90 495 Q30 496 40 470 Z" fill={C.moss} stroke={C.deep} strokeWidth={10} strokeLinejoin="round" />
        <g transform={`translate(230 ${300 + breathe}) scale(${1 + breathe / 500})`}>
          <circle r={160} fill={C.shell} stroke={C.deep} strokeWidth={10} />
          <path d="M0 0 C40 -10 45 45 0 50 C-65 55 -75 -50 0 -70 C95 -90 130 40 60 95 C-30 165 -160 70 -125 -40" fill="none" stroke={C.deep} strokeWidth={10} strokeLinecap="round" />
        </g>
        <g transform={`rotate(${sway / 3} 500 340)`}>
          <path d="M478 350 Q450 250 430 170" stroke={C.deep} strokeWidth={40} fill="none" strokeLinecap="round" />
          <path d="M478 350 Q450 250 430 170" stroke={C.moss} strokeWidth={24} fill="none" strokeLinecap="round" />
          <path d="M512 350 Q540 250 560 170" stroke={C.deep} strokeWidth={40} fill="none" strokeLinecap="round" />
          <path d="M512 350 Q540 250 560 170" stroke={C.moss} strokeWidth={24} fill="none" strokeLinecap="round" />
          <ellipse cx={500} cy={370} rx={88} ry={78} fill={C.moss} stroke={C.deep} strokeWidth={10} />
          <Eye x={428} y={158} look={look * 12} shut={blink} />
          <Eye x={562} y={158} look={look * 12} shut={blink} />
          <Mouth id="snail" cx={505} cy={380} half={34} smile={18} talk={talk} ink={C.deep} tongue={C.coral} stroke={8} />
        </g>
      </g>
    </svg>
  );
};
