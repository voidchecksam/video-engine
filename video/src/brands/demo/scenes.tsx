// Three scene types (title, count, bars) and one set piece (the thousand squares). Each takes its cues from film.json.
// A Short shows only the middle 1080 px (x 420 to 1500) of the 1920 frame, so every scene has a `tall` layout.
import type {FC, ReactNode} from 'react';
import {AbsoluteFill, Easing, useVideoConfig} from 'remotion';
import {z} from 'zod';
import {useTall} from '../../kit/episode';
import {ramp, springAt} from '../../kit/motion';
import {C, DIGITS, TYPE, useT} from './look';
import {Snail} from './Snail';

const Pond: FC<{children: ReactNode}> = ({children}) => {
  const t = useT();
  return (
    <AbsoluteFill style={{background: `linear-gradient(${C.deep}, ${C.sky} 70%)`, fontFamily: TYPE, color: C.cream}}>
      <svg viewBox="0 0 1920 1080" style={{position: 'absolute', width: '100%', height: '100%'}}>
        <circle cx={1760 - t * 0.35} cy={150} r={86} fill={C.gold} />
        {Array.from({length: 26}, (_, i) => (
          <circle key={i} cx={(i * 263 + t * (1 + (i % 3))) % 2000 - 40} cy={80 + ((i * 137) % 620) + Math.sin((t + i * 40) / 22) * 14} r={4 + (i % 3) * 2} fill={C.cream} opacity={0.25 + 0.2 * Math.sin((t + i * 30) / 9)} />
        ))}
        <path d={`M0 930 Q480 ${895 + Math.sin(t / 20) * 16} 960 930 T1920 930 L1920 1080 L0 1080 Z`} fill={C.deep} />
      </svg>
      {children}
    </AbsoluteFill>
  );
};

const cue = z.number();

export const titleSchema = z.object({top: z.string(), big: z.string(), under: z.string(), at: z.tuple([cue, cue])});
export const Title: FC<{props: z.infer<typeof titleSchema>}> = ({props}) => {
  const t = useT();
  const {fps} = useVideoConfig();
  const [a, b] = props.at;
  const pop = springAt(t, fps, a);
  const tall = useTall();
  return (
    <Pond>
      <div style={{position: 'absolute', left: 0, right: 0, top: 150, textAlign: 'center'}}>
        <div style={{fontSize: 70, fontWeight: 500, opacity: ramp(t, a, a + 12)}}>{props.top}</div>
        <div style={{fontFamily: DIGITS, fontWeight: 700, fontVariantNumeric: 'tabular-nums', fontSize: 170, color: C.gold, transform: `scale(${0.4 + 0.6 * pop})`, opacity: ramp(t, a, a + 6)}}>{props.big}</div>
        <div style={{fontSize: 70, fontWeight: 700, color: C.coral, opacity: ramp(t, b, b + 10), transform: `translateY(${(1 - ramp(t, b, b + 14)) * 40}px)`}}>{props.under}</div>
      </div>
      <div style={{position: 'absolute', bottom: 80, left: (tall ? 320 : -420) + ramp(t, 0, 90) * (tall ? 380 : 780) + t * 0.4}}><Snail size={460} look={0.6} /></div>
    </Pond>
  );
};

export const countSchema = z.object({label: z.string(), to: z.number(), digits: z.number().default(0), unit: z.string(), note: z.string(), at: z.tuple([cue, cue, cue]), beats: z.array(z.any()).optional()});
export const Count: FC<{props: z.infer<typeof countSchema>}> = ({props}) => {
  const t = useT();
  const {fps} = useVideoConfig();
  const [show, land, note] = props.at;
  const value = props.to * ramp(t, show, land, Easing.inOut(Easing.cubic));
  const thump = springAt(t, fps, land, 9);
  const tall = useTall();
  return (
    <Pond>
      <div style={{position: 'absolute', left: tall ? 420 : 170, top: tall ? 90 : 170, width: tall ? 1080 : 1100, textAlign: tall ? 'center' : 'left'}}>
        <div style={{fontSize: 66}}>{props.label}</div>
        <div style={{fontFamily: DIGITS, fontWeight: 700, fontVariantNumeric: 'tabular-nums', fontSize: tall ? 230 : 260, lineHeight: 1.1, color: C.gold, transform: `scale(${1 + 0.08 * (t >= land ? 1 - thump : 0)})`, transformOrigin: tall ? 'center' : 'left center'}}>
          {value.toLocaleString('en-US', {minimumFractionDigits: props.digits, maximumFractionDigits: props.digits})}
        </div>
        <div style={{fontSize: 130, fontWeight: 700}}>{props.unit}</div>
        <div style={{fontSize: 58, marginTop: 40, color: C.coral, opacity: ramp(t, note, note + 12), transform: `translateX(${(1 - ramp(t, note, note + 18)) * -60}px)`}}>{props.note}</div>
      </div>
      <div style={{position: 'absolute', right: tall ? 720 : 90, bottom: tall ? 40 : 90}}><Snail size={tall ? 420 : 560} look={-1} /></div>
    </Pond>
  );
};

const bar = z.object({name: z.string(), value: z.number(), shown: z.string()});
export const barsSchema = z.object({heading: z.string(), bars: z.array(bar).min(2), at: z.array(cue), beats: z.array(z.any()).optional()});
export const Bars: FC<{props: z.infer<typeof barsSchema>}> = ({props}) => {
  const t = useT();
  const top = Math.max(...props.bars.map((b) => b.value));
  const tall = useTall();
  const left = tall ? 470 : 170;
  const widest = tall ? 620 : 1150;
  return (
    <Pond>
      <div style={{position: 'absolute', left, top: 130, fontSize: 76, fontWeight: 700, opacity: ramp(t, 0, 12)}}>{props.heading}</div>
      {props.bars.map((b, i) => {
        const grow = ramp(t, props.at[i] ?? 0, (props.at[i] ?? 0) + 45, Easing.inOut(Easing.cubic));
        return (
          <div key={b.name} style={{position: 'absolute', left, top: 310 + i * 250, width: 1600, textAlign: 'left'}}>
            <div style={{fontSize: 54, marginBottom: 14, opacity: ramp(t, (props.at[i] ?? 0) - 6, (props.at[i] ?? 0) + 6)}}>{b.name}</div>
            <div style={{display: 'flex', alignItems: 'center', gap: 28}}>
              <div style={{height: 110, width: Math.max(6, (b.value / top) * widest) * grow, background: i === 0 ? C.moss : C.coral, borderRadius: 14}} />
              <div style={{fontFamily: DIGITS, fontSize: 64, color: C.gold, opacity: grow}}>{b.shown}</div>
            </div>
          </div>
        );
      })}
      <div style={{position: 'absolute', right: tall ? 500 : 60, bottom: 40}}><Snail size={330} look={-1} /></div>
    </Pond>
  );
};

/** The set piece: a thousand squares, each one a million seconds. They arrive in a wave, then the first one is spent. */
export const Squares: FC = () => {
  const t = useT();
  const spent = ramp(t, 150, 170);
  const tall = useTall();
  const x0 = tall ? 461 : 345;
  const pitch = tall ? 20 : 25;
  return (
    <Pond>
      <svg viewBox="0 0 1920 1080" style={{position: 'absolute', width: '100%', height: '100%'}}>
        {Array.from({length: 1000}, (_, i) => {
          const col = i % 50;
          const row = Math.floor(i / 50);
          const here = ramp(t, col * 1.4 + row, col * 1.4 + row + 14);
          const glint = 0.75 + 0.25 * Math.sin((t - col * 3 - row * 5) / 11);
          return <rect key={i} x={x0 + col * pitch} y={250 + row * 30 + (1 - here) * 24} width={pitch - 5} height={23} rx={4} fill={i === 0 && spent > 0.5 ? C.coral : C.moss} opacity={here * (i === 0 ? 1 : glint)} />;
        })}
        <circle cx={x0 + (pitch - 5) / 2} cy={261} r={20 + 26 * (1 - spent)} fill="none" stroke={C.coral} strokeWidth={6} opacity={spent} />
      </svg>
      <div style={{position: 'absolute', left: 0, right: 0, top: 140, textAlign: 'center', fontSize: tall ? 54 : 70, fontWeight: 700}}>1,000 squares = 1 billion seconds</div>
      <div style={{position: 'absolute', left: x0, top: 880, fontSize: 48, color: C.coral, opacity: spent}}>one square: 11.6 days</div>
      <div style={{position: 'absolute', right: tall ? 500 : 30, bottom: 20}}><Snail size={270} look={-1} /></div>
    </Pond>
  );
};
