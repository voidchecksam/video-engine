// The fonts the videos use (SIL Open Font License, texts in public/fonts). Add your channel's faces here. Each is loaded once
// inside delayRender, so no frame renders with a fallback face.
import {useEffect, useState} from 'react';
import {cancelRender, continueRender, delayRender, staticFile} from 'remotion';

const FACES: ReadonlyArray<{family: string; file: string; weight?: string; style?: string}> = [
  {family: 'Space Grotesk', file: 'SpaceGrotesk-Variable.ttf', weight: '300 700'},
];

let started = false;
let ready = false;
const waiting = new Set<() => void>();

/** True once every face is loaded: canvas text sampling must wait for it. */
export const useFontsReady = (): boolean => {
  const [ok, setOk] = useState(ready);
  useEffect(() => {
    if (ready) {
      setOk(true);
      return;
    }
    const cb = () => setOk(true);
    waiting.add(cb);
    return () => {
      waiting.delete(cb);
    };
  }, []);
  return ok;
};

export const loadStyleFonts = (): void => {
  if (started) return;
  started = true;
  const handle = delayRender('style-frame fonts', {timeoutInMilliseconds: 120000});
  Promise.all(
    FACES.map(async ({family, file, weight, style}) => {
      const face = new FontFace(family, `url("${staticFile(`fonts/${file}`)}")`, {
        weight: weight ?? '400',
        style: style ?? 'normal',
      });
      await face.load();
      document.fonts.add(face);
    }),
  )
    .then(() => {
      ready = true;
      waiting.forEach((cb) => cb());
      requestAnimationFrame(() => continueRender(handle));
    })
    .catch((err: unknown) => cancelRender(err instanceof Error ? err : new Error(String(err))));
};

/** Film-like grain: a fixed turbulence texture, blended over the frame. */
export const grainSvg = (opacity: number, seed = 3): string =>
  `url("data:image/svg+xml;utf8,${encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' width='400' height='400'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='3' seed='${seed}' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 ${opacity} 0'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>`,
  )}")`;
