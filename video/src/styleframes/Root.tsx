// Every film and Short the engine can render is registered here. Add yours: the film under film.json's `composition`, each
// Short under `<composition>-<short id>`.
import type {FC} from 'react';
import {Composition} from 'remotion';
import {Demo, DemoShort, demoShorts} from '../brands/demo/Demo';
import {EP01} from '../brands/demo/episodes/ep01';
import {probed} from '../kit/EdgeProbe';

export const Root = () => (
  <>
    <Composition id="Demo" component={probed(Demo)} durationInFrames={EP01.durationInFrames} fps={30} width={1920} height={1080} />
    {demoShorts.map((s) => (
      <Composition key={s.id} id={`Demo-${s.id}`} component={probed(DemoShort as unknown as FC<Record<string, unknown>>)} defaultProps={s} durationInFrames={s.coldFrames + s.to - s.from} fps={30} width={1080} height={1920} />
    ))}
  </>
);
