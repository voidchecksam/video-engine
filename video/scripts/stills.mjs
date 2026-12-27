// Render chosen frames of a composition quickly (one bundle, one GPU browser) and tile them into a contact sheet.
//   node scripts/stills.mjs <compositionId> <out.jpg> <frame,frame,...|every:N> [cols] [scale]
import {bundle} from '@remotion/bundler';
import {openBrowser, renderStill, selectComposition} from '@remotion/renderer';
import {execFileSync} from 'node:child_process';
import {mkdirSync, rmSync} from 'node:fs';
import path from 'node:path';

const [id, out, spec, cols = '4', scale = '0.4'] = process.argv.slice(2);
const chrome = process.env.CLIPNET_CHROME ?? null;   // null: Remotion's own browser
const chromiumOptions = {gl: 'angle'};
const SCRATCH = path.resolve('..', 'var', 'tmp');
mkdirSync(SCRATCH, {recursive: true});
process.env.TEMP = process.env.TMP = SCRATCH;
const serveUrl = await bundle({entryPoint: path.resolve('src/styleframes/index.ts')});
const browser = await openBrowser('chrome', {browserExecutable: chrome, chromiumOptions});
const composition = await selectComposition({serveUrl, id, puppeteerInstance: browser, browserExecutable: chrome, chromiumOptions, timeoutInMilliseconds: 180000});
const frames = spec.startsWith('every:')
  ? Array.from({length: Math.floor(composition.durationInFrames / Number(spec.slice(6)))}, (_, i) => i * Number(spec.slice(6)) + Math.floor(Number(spec.slice(6)) / 2))
  : spec.split(',').map(Number);
const dir = `${out}.frames`;
rmSync(dir, {recursive: true, force: true});
mkdirSync(dir, {recursive: true});
for (const [i, frame] of frames.entries()) {
  await renderStill({serveUrl, composition, frame, output: path.join(dir, `${String(i).padStart(4, '0')}.jpg`), imageFormat: 'jpeg', jpegQuality: 90, scale: Number(scale),
    puppeteerInstance: browser, browserExecutable: chrome, chromiumOptions, timeoutInMilliseconds: 180000,
    onBrowserLog: (l) => { if (l.type === 'error' || /shader|link:/.test(l.text)) console.log(l.text.slice(0, 900)); }});
}
await browser.close({silent: true});
const rows = Math.ceil(frames.length / Number(cols));
execFileSync('ffmpeg', ['-v', 'error', '-y', '-framerate', '1', '-i', path.join(dir, '%04d.jpg'), '-vf', `tile=${cols}x${rows}`, '-frames:v', '1', '-q:v', '3', out]);
rmSync(dir, {recursive: true, force: true});
rmSync(serveUrl, {recursive: true, force: true});
process.stdout.write(`${frames.length} frames -> ${out}\n`);
process.exit(0);
