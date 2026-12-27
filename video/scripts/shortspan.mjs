// Candidate teaser frames: eight frames across the first 70% of each given Short (after its held opener), a row each,
// and the episode frame each one shows.   node scripts/shortspan.mjs <out.jpg> <ShortId> [ShortId ...]
import {bundle} from '@remotion/bundler';
import {openBrowser, renderStill, selectComposition} from '@remotion/renderer';
import {execFileSync} from 'node:child_process';
import {mkdirSync, rmSync} from 'node:fs';
import path from 'node:path';

const [out, ...ids] = process.argv.slice(2);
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
for (const id of ids) {
  const composition = await selectComposition({serveUrl, id, puppeteerInstance: browser, browserExecutable: chrome, chromiumOptions, timeoutInMilliseconds: 180000});
  const {from, freeze, coldFrames} = composition.props;
  const hold = coldFrames + freeze - from, span = 0.7 * composition.durationInFrames - hold;
  const picks = Array.from({length: 8}, (_, i) => Math.round(hold + 20 + (span - 20) * i / 7));
  process.stdout.write(`${id}: episode frames ${picks.map((f) => from + f - coldFrames).join(',')}\n`);
  for (const frame of picks) {
    await renderStill({serveUrl, composition, frame, output: path.join(dir, `${String(n++).padStart(4, '0')}.jpg`), imageFormat: 'jpeg', jpegQuality: 88, scale: 0.18,
      puppeteerInstance: browser, browserExecutable: chrome, chromiumOptions, timeoutInMilliseconds: 180000});
  }
}
await browser.close({silent: true});
execFileSync('ffmpeg', ['-v', 'error', '-y', '-framerate', '1', '-i', path.join(dir, '%04d.jpg'), '-vf', `tile=8x${ids.length}:padding=3`, '-frames:v', '1', '-q:v', '3', out]);
rmSync(dir, {recursive: true, force: true});
rmSync(serveUrl, {recursive: true, force: true});
process.stdout.write(`${n} frames -> ${out}\n`);
process.exit(0);
