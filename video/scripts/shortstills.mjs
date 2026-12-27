// A film's Shorts on one sheet, a row each: the held opener, both sides of the hand-off to playback, a beat
// after it and the last frame. One bundle, one GPU browser.
//   node scripts/shortstills.mjs <Prefix e.g. Demo> <out.jpg> [scale]
import {bundle} from '@remotion/bundler';
import {openBrowser, renderStill, selectComposition} from '@remotion/renderer';
import {execFileSync} from 'node:child_process';
import {mkdirSync, rmSync} from 'node:fs';
import path from 'node:path';

const [prefix, out, scale = '0.25'] = process.argv.slice(2);
const chrome = process.env.CLIPNET_CHROME ?? null;   // null: Remotion's own browser
const chromiumOptions = {gl: 'angle'};
const SCRATCH = path.resolve('..', 'var', 'tmp');
mkdirSync(SCRATCH, {recursive: true});
process.env.TEMP = process.env.TMP = SCRATCH;
const serveUrl = await bundle({entryPoint: path.resolve('src/styleframes/index.ts')});
const browser = await openBrowser('chrome', {browserExecutable: chrome, chromiumOptions});
const dir = `${out}.frames`;
rmSync(dir, {recursive: true, force: true});
mkdirSync(dir, {recursive: true});
let n = 0;
for (let k = 1; k <= 7; k++) {
  const composition = await selectComposition({serveUrl, id: `${prefix}-short-${k}`, puppeteerInstance: browser, browserExecutable: chrome, chromiumOptions, timeoutInMilliseconds: 180000});
  const {from, freeze, coldFrames} = composition.props;
  const hold = coldFrames + freeze - from;
  for (const frame of [5, hold - 1, hold + 1, hold + 24, composition.durationInFrames - 2]) {
    await renderStill({serveUrl, composition, frame, output: path.join(dir, `${String(n++).padStart(4, '0')}.jpg`), imageFormat: 'jpeg', jpegQuality: 88, scale: Number(scale),
      puppeteerInstance: browser, browserExecutable: chrome, chromiumOptions, timeoutInMilliseconds: 180000});
  }
}
await browser.close({silent: true});
execFileSync('ffmpeg', ['-v', 'error', '-y', '-framerate', '1', '-i', path.join(dir, '%04d.jpg'), '-vf', 'tile=5x7:padding=3', '-frames:v', '1', '-q:v', '3', out]);
rmSync(dir, {recursive: true, force: true});
rmSync(serveUrl, {recursive: true, force: true});
process.stdout.write(`${n} frames -> ${out}\n`);
process.exit(0);
