# THE VIDEO ENGINE

ok so this is the thing that makes my youtube videos. You give it a script and a folder of scenes, and it gives you back a finished 8 to 14 minute video plus 2 or 3 Shorts, with a voice, music, sound effects, captions and a bunch of checks that yell at you.

There's no timeline and no Premiere. Every picture is code (React, through [Remotion](https://remotion.dev), the actual goat here). Which sounds insane, until you change one word in a script and the whole video moves itself around it.

*(it does not have taste. that part is still on you, sorry)*

It comes with one tiny made up channel, `demo` (a snail who does sums), so you can watch something move before you set up anything fancy.

## WHAT IT DOES

You run one command and it goes through these in order:

| Step | What happens |
|---|---|
| `voice` | reads your script out loud, several takes a line, then listens to itself with Whisper and picks the good ones |
| `plan` | puts every scene on the real time its line gets said |
| `check` | runs the scene tests for your channel and the shared bits |
| `types` | makes sure the code even compiles |
| `render` | draws the whole video |
| `mix` | puts music and effects under the voice and measures them |
| `shorts` | cuts the vertical ones, with captions |
| `qa` | fails the video if it froze, went black, has the music too loud or too quiet, or is the wrong length |
| `row` | puts it next to your last five videos so you can see if you're repeating yourself, then waits for you to watch it |

If a step fails it stops and tells you which one. Fix it and carry on from there, you don't redo everything.

## WHAT YOU NEED

For the pictures:

- Windows. That's what i run it on. The picture part should work on Linux, i haven't tried it.
- Python 3.12, [`uv`](https://docs.astral.sh/uv/), Node (i use 26) and `ffmpeg` on your PATH

For the voice, on top of that:

- An NVIDIA card. Mine is a 5070 with 12 GB. The voice is the hungry bit.
- [Chatterbox](https://github.com/resemble-ai/chatterbox) Turbo (free, runs on your PC)
- A faster-whisper model (large-v3-turbo)
- A few seconds of a voice you're allowed to use. Yours is fine. Not some random youtuber's bro.

## SETTTUPP

Run all of these from the folder you cloned, in PowerShell or whatever.

1. Python stuff. This pulls the NVIDIA libraries too, so it's big.

```
uv sync
```

2. Video stuff:

```
cd video
npm ci
cd ..
```

3. Make the placeholder sounds and the music loop (they're maths, not downloads):

```
.venv/Scripts/python.exe -I tools/make_sounds.py
```

## SEE IT MOVE (no voice needed)

1. Check the demo's plan:

```
.venv/Scripts/python.exe -I tools/flagship/plan_film.py demo ep01 --check
```

It says there's no recording yet and lists what it can't check until there is one. That's fine.

2. Time it with pretend line lengths, by counting words:

```
.venv/Scripts/python.exe -I tools/flagship/plan_film.py demo ep01 --stand-in
```

3. Render it. The first time, Remotion downloads its own browser. This is the first 15 seconds:

```
cd video
npx remotion render src/styleframes/index.ts Demo ../var/demo.mp4 --frames=0-449
```

Take `--frames` off for the whole thing. The Short is `Demo-short-1`, same command. There's no sound yet, and the snail's mouth is moving to a made up track.

To scrub around in it instead:

```
npx remotion studio src/styleframes/index.ts
```

## THE VOICE

I'm writing down what's on my PC. I did not reinstall it from zero to test these, so if one breaks, their README wins.

1. Chatterbox goes in its own environment, next to this one:

```
git clone https://github.com/resemble-ai/chatterbox
uv venv chatterbox-venv --python 3.12
uv pip install --python chatterbox-venv ./chatterbox
uv pip install --python chatterbox-venv torch==2.9.0 torchaudio==2.9.0 --index-url https://download.pytorch.org/whl/cu128
```

The last line is for newer cards. The version Chatterbox asks for doesn't know what a 50 series is.

2. Get the models, a few GB:

```
uvx --from huggingface_hub hf download ResembleAI/chatterbox-turbo --local-dir models/chatterbox-turbo
uvx --from huggingface_hub hf download mobiuslabsgmbh/faster-whisper-large-v3-turbo --local-dir models/whisper
```

3. Copy `engine.example.toml` to `engine.toml` and fill in the three paths:

```
chatterbox_python = "C:/path/to/chatterbox-venv/Scripts/python.exe"
chatterbox_model = "C:/path/to/models/chatterbox-turbo"
whisper_model = "C:/path/to/models/whisper"
```

`sound_model` is optional (it checks that a `[chuckle]` can actually be heard). `data_dir` moves your voices and renders somewhere else, if your drive is full.

4. Put your voice clip in `var/voices/demo/reference.wav`. Longer than five seconds.

5. Run it:

```
.venv/Scripts/python.exe -I tools/flagship/chain.py run demo ep01
```

6. It stops at `row` and says it needs the final watch. Watch `var/episodes/demo-ep01/render/ep01.mp4`, look at `var/evidence/demo/ep01/sheet.jpg`, then get the sheet's fingerprint:

```
certutil -hashfile var/evidence/demo/ep01/sheet.jpg SHA256
```

and put a `row_verdict.json` next to the sheet:

```
{"verdict": "pass", "reason": "watched it, it's fine", "sheet_sha256": "paste it here"}
```

Then `chain.py run demo ep01 --from row`.

The three holds in the demo are guesses from the pretend timing. With a real voice the `plan` step may tell you one landed in the wrong spot. Nudge its `at` in `film.json` and run `--from plan`.

## THE FOUR THINGS YOU ACTUALLY TOUCH

A "brand" is one channel. It's a short name like `demo`, and everything for it sits in folders with that name.

### 1. The script

`docs/episodes/<date>-<brand>-<ep>-performance.md`. One line is one thing the narrator says.

```
# My Channel ep01: The title

say: Krakow = Krakoff

## Start
{3} How long is a million seconds? //
{4} About eleven and a half days. ///
{3} [wry] Take your time. The snail is in ~no~ rush. [chuckle] //

## S1
(the lines that become your first Short)

## Shorts
{4} S1: The first thing that Short says. //
```

- `{3}` is normal energy, `{4}` and `{5}` are for the big lines. Don't put two big ones in a row, it sounds like a car ad.
- `/`, `//` and `///` are pauses, short to long.
- `[wry]`, `[chuckle]` and friends are acting notes. `[wry]` goes first in its line.
- `~no~` drags the word out, on a `[wry]` line.
- `say:` fixes a name it keeps butchering. One word, no hyphens, or it says it like two people.
- Each `## S1` to `## S3` section turns into a Short, and needs its opening line under `## Shorts`.

### 2. The scenes

`video/src/brands/<brand>/`. Your look lives here: colours, fonts, sets, the mascot, all of it. This is the big part, and the part you should make your own. `video/src/kit/` has the shared bits (motion, mouths, captions).

### 3. The plan

`video/src/brands/<brand>/films/<ep>/film.json`. It says which scene goes on which line.

```json
{"id": "ask", "type": "title", "line": 0, "turn": "cut",
 "props": {"top": "How long is", "big": "1,000,000", "under": "seconds?", "at": ["L0+0.10", "L0+1.00"]}}
```

`L0+2.30` means "2.3 seconds after line 0 starts". Lines count from 0 and don't include the `## Shorts` ones. You never type a real timestamp, so if you record the voice again everything still lands.

`shape` is how long the film has to be: `mini` (45 seconds to 4 minutes, what the demo is), `floor` (8 to 10 minutes) or `spotlight` (10 to 14). There's also `shorts` for a set of Shorts with no long video. Change the numbers in `clipnet/flagship/qa.py` if you want others.

Music goes in here too, and so do the holds (three moments where the picture stops dead. YouTube often grabs a frame from the middle for your thumbnail, so make that one good). A film needs exactly one `setpiece` scene, the one you drew by hand for it.

### 4. The voice, the sounds and the music

- `var/voices/<brand>/reference.wav` is the voice it copies. Put `reference-calm.wav`, `reference-fired.wav` and `reference-wry.wav` next to it if you want `{1}`/`{2}`, `{5}` and `[wry]` lines to sound different.
- `var/voices/<brand>/settings.json` is optional: `say` names for the whole channel, or `{"steady": 2.6}` if the takes are too all over the place.
- `video/src/brands/<brand>/sound.json` is what your channel sounds like when stuff moves. The sounds themselves go in `media/library/sfx/<cue>/*.wav`, or `media/library/sfx/kits/<brand>/<cue>/` for one channel only.
- Music goes in `media/library/music/cc0/<name>.flac`, and it wants a licence note in `media/library/music/LICENSES/<any folder>/<name>.txt` with an `Artist:` line. No note, no render. You name the track in `film.json` under `music`. **No real music comes with this**, only the maths loop from step 3.

## HOW TO MAKE IT YOURS

1. Pick a short name for your channel. Letters, numbers, `-` and `_`.
2. Make `video/src/brands/<yourname>/` and build three or four scenes in it. Look at how `demo` does it, then do your own thing.
3. Drop your voice clip in `var/voices/<yourname>/reference.wav`.
4. Copy the `sound.json` and mess with it.
5. Write a short script. Like two minutes, please don't start with fourteen.
6. Write its `film.json`, with `"composition": "YourName"`.
7. Register the video and its Shorts in `video/src/styleframes/Root.tsx` (`YourName` and `YourName-short-1`), or nothing will find them.
8. Check it before you render anything:

```
.venv/Scripts/python.exe -I tools/flagship/plan_film.py <yourname> ep01 --check
```

9. `--stand-in` it and look at stills. The import in `Root.tsx` needs the files that step writes. Put the frames you want in a file like `var/stills.json`:

```
{"Demo": [30, 300, 900, 1500], "Demo-short-1": [60]}
```

```
.venv/Scripts/python.exe -I tools/stills.py --who me var/stills.json var/sheets
```

10. Run it:

```
.venv/Scripts/python.exe -I tools/flagship/chain.py run <yourname> ep01
```

If it dies halfway, add `--from render` (or whichever step it died on). `chain.py status <yourname> ep01` tells you where it is.

## STUFF THAT WILL BITE YOU

- **It's slow.** A full 8 minute render is around an hour on my card. Look at still pictures first, always.
- **The checks passing doesn't mean the video is good.** I've had one pass everything and still be boring as shit. Watch the thing.
- **Read your captions.** They come from what the computer heard, and it once heard a company name as "Miss Troll".
- **"Free" music can still get claimed.** Upload it private and check before it goes out.
- **Remotion is free for one person or a small team.** Bigger companies need a licence, go read theirs.
- **The code is still called `clipnet` inside.** It's fine. Leave it.

Tests, if you break something:

```
uv run pytest -q
cd video
npx vitest run
npx tsc --noEmit
```

## PLEASE DON'T

Don't ship the snail. Take the engine and make something that looks like you. If you swap the logo and it could be anybody's video, start over.

## BUGS REPORTING

Tell me which step died, paste the last few lines it printed, and say what you changed. If you fix it yourself, send it over and i'll put it in and credit you.

## CREDITS

- Remotion, for the pictures
- Chatterbox by Resemble AI, for the voice
- Whisper, for listening to the voice so i don't have to
- Claude, who wrote a scary amount of this
- Me (i had the ideas and complained a lot)

MIT licence, voidchecksam. The fonts have their own, see `THIRD_PARTY_NOTICES.md`.
