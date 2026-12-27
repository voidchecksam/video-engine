// Find on-screen text that is cut off by the edge of a Short's window or of the frame, without rendering pictures.
//   node scripts/edgeprobe.mjs <compositionId | Prefix> <out.json> [every]
// A Prefix checks every `<Prefix>-short-<n>` composition. `every` is the frame step (default 15).
// Prints one line per run of frames and writes all runs to <out.json>. Exit 0 nothing cut, 1 something cut, 2 bad input.
import {bundle} from '@remotion/bundler';
import {getCompositions, openBrowser, renderFrames} from '@remotion/renderer';
import {mkdirSync, rmSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {mergeRuns} from '../src/kit/edge.ts';

const TAG = 'EDGE_PROBE ';
const [target, out, everyArg = '15'] = process.argv.slice(2);
const every = Number(everyArg);
if (!target || !out || !Number.isInteger(every) || every < 1) {
  process.stderr.write('usage: node scripts/edgeprobe.mjs <compositionId | Prefix> <out.json> [every]\n');
  process.exit(2);
}
const chrome = process.env.CLIPNET_CHROME ?? null;   // null: Remotion's own browser
const chromiumOptions = {gl: 'angle'};
const SCRATCH = path.resolve('..', 'var', 'tmp');
mkdirSync(SCRATCH, {recursive: true});
process.env.TEMP = process.env.TMP = SCRATCH;   // nothing on C:
const inputProps = {edgeProbe: true};
const shared = {browserExecutable: chrome, chromiumOptions, timeoutInMilliseconds: 180000};

let serveUrl = null;
let browser = null;
let code = 0;
try {
  serveUrl = await bundle({entryPoint: path.resolve(process.env.STILLS_ENTRY ?? 'src/styleframes/index.ts')});
  browser = await openBrowser('chrome', {browserExecutable: chrome, chromiumOptions});
  const all = await getCompositions(serveUrl, {inputProps, puppeteerInstance: browser, ...shared});
  const short = new RegExp(`^${target.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}-short-\\d+$`);
  const picked = all.filter((c) => c.id === target).concat(all.filter((c) => short.test(c.id)));
  if (!picked.length) {
    process.stderr.write(`no composition is called ${target} or ${target}-short-<n>\n`);
    code = 2;
  }
  const runs = [];
  for (const composition of picked) {
    const samples = [];
    await renderFrames({
      serveUrl, composition, inputProps, outputDir: null, imageFormat: 'none', everyNthFrame: every, concurrency: 1, puppeteerInstance: browser, ...shared,
      onStart: () => undefined,
      onFrameUpdate: () => undefined,
      onBrowserLog: (log) => {
        if (log.text.startsWith(TAG)) samples.push(JSON.parse(log.text.slice(TAG.length)));
        else if (log.type === 'error') process.stderr.write(`${composition.id}: ${log.text.slice(0, 300)}\n`);
      },
    });
    const expected = Math.ceil(composition.durationInFrames / every);
    if (samples.length !== expected) {
      process.stderr.write(`${composition.id}: the probe answered on ${samples.length} of ${expected} frames\n`);
      code = 2;
    }
    const mine = mergeRuns(composition.id, samples, every);
    for (const r of mine) process.stdout.write(`${r.id} "${r.text}" cut ${r.side} ${r.px} px, frames ${r.from}-${r.to}, held ${(((r.still - 1) * every) / composition.fps).toFixed(1)} s\n`);
    if (!mine.length) process.stdout.write(`${composition.id} nothing cut (${samples.length} frames looked at)\n`);
    runs.push(...mine);
  }
  if (code === 0) {
    mkdirSync(path.dirname(path.resolve(out)), {recursive: true});
    writeFileSync(out, JSON.stringify({target, every, compositions: picked.map((c) => c.id), runs}, null, 1));
    code = runs.length ? 1 : 0;
  }
} finally {
  if (browser) await browser.close({silent: true}).catch(() => undefined);
  if (serveUrl) rmSync(serveUrl, {recursive: true, force: true});
}
process.exit(code);
