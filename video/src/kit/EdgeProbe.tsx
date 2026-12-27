// Edge probe: on every rendered frame, measure each piece of visible text against the box it is shown through
// (a Short's window, the frame) and log the ones that are partly cut off. Off unless the render is started with
// the input prop `edgeProbe: true` (scripts/edgeprobe.mjs); when off, `probed` hands back the component untouched.
import {type ComponentType, type FC, useLayoutEffect} from 'react';
import {continueRender, delayRender, getInputProps, useCurrentFrame, useVideoConfig} from 'remotion';
import {cuts, insetHidesAll, intersect, type Box, type Finding} from './edge';
import {loadStyleFonts, useFontsReady} from './fonts';

export const EDGE_PROBE_TAG = 'EDGE_PROBE ';
const MIN_OPACITY = 0.5;
const NOTHING: Box = {left: 0, top: 0, right: 0, bottom: 0};

type Seen = {opacity: number; unrevealed: boolean; clip: Box; ignored: boolean};

const scan = (width: number, height: number): Finding[] => {
  const frameBox: Box = {left: 0, top: 0, right: width, bottom: height};
  const cache = new Map<Element, Seen>();
  const see = (el: Element | null): Seen => {
    if (!el || el === document.documentElement) return {opacity: 1, unrevealed: false, clip: frameBox, ignored: false};
    const hit = cache.get(el);
    if (hit) return hit;
    const up = see(el.parentElement);
    const cs = getComputedStyle(el);
    const clips = cs.overflowX !== 'visible' || cs.overflowY !== 'visible';
    const r = clips ? el.getBoundingClientRect() : null;
    const seen: Seen = {
      opacity: up.opacity * Number(cs.opacity || 1),
      unrevealed: up.unrevealed || insetHidesAll(cs.clipPath),
      clip: r ? intersect(up.clip, {left: r.left, top: r.top, right: r.right, bottom: r.bottom}) ?? NOTHING : up.clip,
      ignored: up.ignored || el.hasAttribute('data-edge-ignore'),
    };
    cache.set(el, seen);
    return seen;
  };

  const found: Finding[] = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = (node.textContent ?? '').replace(/\s+/g, ' ').trim();
    const parent = node.parentElement;
    if (text.length < 2 || !parent || parent.closest('script,style,noscript')) continue;
    const seen = see(parent);
    if (seen.ignored || seen.unrevealed || seen.opacity < MIN_OPACITY || getComputedStyle(parent).visibility !== 'visible') continue;
    range.selectNodeContents(node);
    const rects = [...range.getClientRects()].filter((r) => r.width > 0 && r.height > 0);
    if (!rects.length) continue;
    const box: Box = {
      left: Math.min(...rects.map((r) => r.left)), top: Math.min(...rects.map((r) => r.top)),
      right: Math.max(...rects.map((r) => r.right)), bottom: Math.max(...rects.map((r) => r.bottom)),
    };
    for (const cut of cuts(box, seen.clip)) found.push({text: text.slice(0, 80), side: cut.side, px: cut.px});
  }
  return found;
};

const EdgeProbe: FC = () => {
  loadStyleFonts();
  const fontsReady = useFontsReady();
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  useLayoutEffect(() => {
    // Before the faces arrive the text is set in a fallback with other widths; the font loader holds the frame until then.
    if (!fontsReady) return undefined;
    const handle = delayRender(`edge probe ${frame}`);
    let live = true;
    const report = () => {
      if (!live) return;
      // eslint-disable-next-line no-console -- the script reads these lines from the browser log
      console.log(EDGE_PROBE_TAG + JSON.stringify({frame, findings: scan(width, height)}));
      continueRender(handle);
    };
    void document.fonts.ready.then(() => requestAnimationFrame(() => requestAnimationFrame(report)));
    return () => {
      live = false;
      continueRender(handle);
    };
  }, [frame, width, height, fontsReady]);
  return null;
};

const wrapped = new WeakMap<object, ComponentType<never>>();

/** The component itself, or (only in a probe run) the component with the probe mounted beside it. */
export const probed = <P extends object>(Component: ComponentType<P>): ComponentType<P> => {
  if (getInputProps().edgeProbe !== true) return Component;
  const known = wrapped.get(Component);
  if (known) return known as unknown as ComponentType<P>;
  const WithProbe: FC<P> = (props) => (
    <>
      <Component {...props} />
      <EdgeProbe />
    </>
  );
  wrapped.set(Component, WithProbe as unknown as ComponentType<never>);
  return WithProbe;
};
