// Remotion CLI config. Applies to `remotion studio`, `remotion compositions`, `remotion render` and `still`.
// Set CLIPNET_CHROME to use an installed Chrome headless shell instead of Remotion's own download.
import {Config} from '@remotion/cli/config';
import path from 'node:path';
import {mkdirSync} from 'node:fs';

// Scratch stays inside the repository. os.tmpdir() reads these at call time.
const SCRATCH = path.resolve(process.cwd(), '..', 'var', 'tmp');
mkdirSync(SCRATCH, {recursive: true});
process.env.TEMP = SCRATCH;
process.env.TMP = SCRATCH;

Config.setBrowserExecutable(process.env.CLIPNET_CHROME ?? null);
// GPU shaders and particles (video/src/kit/gl.tsx) need the real GPU, not SwiftShader.
Config.setChromiumOpenGlRenderer('angle');
Config.setVideoImageFormat('jpeg');
Config.setJpegQuality(92);
Config.setConcurrency(Number(process.env.CLIPNET_CONCURRENCY ?? 6));
Config.setCodec('h264');
Config.setCrf(20);
Config.setPixelFormat('yuv420p');
Config.setAudioBitrate('320k');
Config.setOverwriteOutput(true);
