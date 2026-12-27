// Contact sheets for many compositions from ONE bundle and one browser (stills.mjs bundles once per call).
//   node scripts/stillsbatch.mjs <jobs.json> <outdir> [cols=4] [scale=0.4]
// STILLS_ENTRY picks another entry file (look tests: looks/<brand>/index.tsx).
// jobs.json is {"<compositionId>": [frame, frame, ...], ...}. Writes <outdir>/<compositionId>.jpg, tiles in the
// order given (left to right, top to bottom), and prints that order. Exit 0 all written, 1 a composition failed
// (the others are still written), 2 bad input.
import {bundle} from '@remotion/bundler';
import {openBrowser, renderFrames, selectComposition} from '@remotion/renderer';
import {execFileSync} from 'node:child_process';
import {copyFileSync, mkdirSync, readFileSync, readdirSync, rmSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const [jobsFile, outDir, cols = '4', scale = '0.4'] = process.argv.slice(2);
if (!jobsFile || !outDir) {
  process.stderr.write('usage: stillsbatch.mjs <jobs.json> <outdir> [cols] [scale]\n');
  process.exit(2);
}
let jobs;
try {
  jobs = Object.entries(JSON.parse(readFileSync(jobsFile, 'utf8')));
} catch (err) {
  process.stderr.write(`cannot read ${jobsFile}: ${err.message}\n`);
  process.exit(2);
}
if (jobs.some(([, frames]) => !Array.isArray(frames) || frames.length === 0 || frames.some((f) => !Number.isInteger(f) || f < 0))) {
  process.stderr.write('every composition needs a list of whole frame numbers\n');
  process.exit(2);
}

const chrome = process.env.CLIPNET_CHROME ?? null;   // null: Remotion's own browser
const chromiumOptions = {gl: process.env.CLIPNET_GL ?? 'angle'};      // a machine with no graphics card sets swangle
os.setPriority(os.constants.priority.PRIORITY_LOW);      // the browser inherits it: the voices come first (one ran at half speed beside pictures)
const PAGES = 2;      // 1, 4 and 8 pages took 18, 16 and 18 s for 60 pictures: more only takes the processor from the voices
const SCRATCH = path.resolve('..', 'var', 'tmp');
mkdirSync(SCRATCH, {recursive: true});
mkdirSync(outDir, {recursive: true});
process.env.TEMP = process.env.TMP = SCRATCH;   // nothing on C:
const shared = {browserExecutable: chrome, chromiumOptions, timeoutInMilliseconds: 180000};

let serveUrl;
let browser;
let failed = 0;
try {
  serveUrl = await bundle({entryPoint: path.resolve(process.env.STILLS_ENTRY ?? 'src/styleframes/index.ts')});
  browser = await openBrowser('chrome', {browserExecutable: chrome, chromiumOptions});
  for (const [id, frames] of jobs) {
    const dir = path.join(outDir, `${id}.frames`);
    try {
      const composition = await selectComposition({serveUrl, id, puppeteerInstance: browser, ...shared});
      rmSync(dir, {recursive: true, force: true});
      mkdirSync(dir, {recursive: true});
      const inside = frames.map((f) => Math.min(f, composition.durationInFrames - 1));
      // One call for the whole list: its pages stay open. A new page per picture took 3.1 s each, this 0.3.
      const raw = path.join(dir, 'raw');
      mkdirSync(raw);
      await renderFrames({serveUrl, composition, inputProps: {}, frames: [...new Set(inside)].sort((a, b) => a - b), outputDir: raw,
        imageFormat: 'jpeg', jpegQuality: 90, scale: Number(scale), concurrency: PAGES, muted: true, onStart: () => undefined,
        onFrameUpdate: () => undefined, puppeteerInstance: browser, ...shared});
      const drawn = new Map(readdirSync(raw).map((name) => [Number(name.match(/(\d+)\.jpe?g$/)[1]), name]));
      for (const [i, frame] of inside.entries()) {
        if (!drawn.has(frame)) throw new Error(`frame ${frame} was not drawn`);
        copyFileSync(path.join(raw, drawn.get(frame)), path.join(dir, `${String(i).padStart(4, '0')}.jpg`));
      }
      const rows = Math.ceil(inside.length / Number(cols));
      const out = path.join(outDir, `${id}.jpg`);
      execFileSync('ffmpeg', ['-v', 'error', '-y', '-framerate', '1', '-i', path.join(dir, '%04d.jpg'),
        '-vf', `tile=${cols}x${rows}`, '-frames:v', '1', '-q:v', '3', out]);
      process.stdout.write(`${out}: ${inside.join(' ')}\n`);
    } catch (err) {
      failed += 1;
      process.stdout.write(`${id}: FAILED ${String(err.message).slice(0, 300)}\n`);
    } finally {
      rmSync(dir, {recursive: true, force: true});
    }
  }
} finally {
  if (browser) await browser.close({silent: true});
  if (serveUrl) rmSync(serveUrl, {recursive: true, force: true});
}
process.exit(failed ? 1 : 0);
