"""Directed narration: a performance script says how every line is acted and how long the silence after it is.

One line is one take:   {energy[ slow|fast][ mute]} text [/ | // | ///]
Energy runs 1 (flat) to 5 (excited). Slashes are the written pause after the line; a blank line is a paragraph breath.
`say: Name = sound it out` lines teach the voice a name and let whisper spell it its own way.
A `[tag]` inside a line is acted, not read: a sound (`[laugh]`, `[sigh]`...) or a manner (`[whispering]`). Captions, timing and
the word check see the line without it.
`mute` drops the music for that line (a punchline lands in silence). Lines without a direction are rejected, so
nothing is read flat by accident. Takes are chosen by how much the voice moves, among those that match the words.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from typing import Any

import numpy as np

from clipnet.restyle.voice import ENERGY_EXAGGERATION, IGNORED, PACE_CFG, number_words, word_error_rate

GAPS = {"": 0.16, "/": 0.30, "//": 0.55, "///": 0.95, "paragraph": 0.45}
MAX_SPREAD_ST = 6.0            # more pitch movement than this is a glitch or a squeak, not acting
CPS_RANGE = (7.0, 20.0)        # characters per second a person could plausibly speak
CPS_COMFORT = 15.5             # faster than this starts to sound rushed
RUSH_PENALTY = 0.35            # semitones of liveliness given up per extra character per second
LIFT_COMFORT_ST = 3.0          # a big line may sit this far above the narrator's usual pitch before it sounds shouted
STEADY_SPREAD_ST = 2.6         # what a steady voice may move for free
SHOUT_PENALTY = 0.6            # semitones of liveliness given up per semitone above that
F0_RANGE = (70.0, 300.0)
SAY = re.compile(r"^say:\s*(\w+)\s*=\s*(.+?)\s*$", re.I)
NAME_LIKENESS = 0.6            # how alike whisper's spelling of a listed name must be to count as that name
NAME_WORDS = 3                 # whisper may hear one name as this many words
LINE = re.compile(r"^\{(?P<dir>[^}]*)\}\s*(?P<text>.*?)\s*(?P<pause>/{0,3})$")
SHORTS_BEAT = "shorts"         # the last section: one cold line per Short, "S1: text"
COLD_LINE = re.compile(r"^(S[1-7]):\s*(.+)$")
# Big lines: a boom is a {5} line or a {4 slow} line, and the episode line before it is its setup. The setup pulls back a
# notch and waits an extra beat, the boom hits hard. A loud take sometimes swallows a word, so a boom gets extra takes.
# Chatterbox Turbo has no energy setting: it copies the delivery of its reference clip, so a voice has a calm, a normal
# and a fired-up clip and the line's energy picks one (`clip_for`).
SETUP_BEAT = 0.25             # seconds added after the setup, before the hit
BOOM_EXTRA_TAKES = 3
CLIPS = ("calm", "normal", "fired")

# The tags Turbo acts; sarcastic, angry, sniff and shush change nothing. The value is what the voice is given: a bare
# laugh, cough or groan is heard in few takes, these wordings in more.
SOUNDS: dict[str, tuple[str, ...]] = {
    "laugh": ("[laugh] [laugh]", "[laugh] Ha ha ha!"), "chuckle": ("[chuckle] [laugh]",), "cough": ("[cough] [cough]",),
    "clear throat": ("[clear throat] Ahem.",), "sigh": ("[sigh]",), "gasp": ("[gasp]",), "groan": ("[groan] Ugh.",),
}
MANNERS = ("whispering", "surprised", "happy")
SOUND_EXTRA_TAKES = 4
# A sarcastic quip is a `[wry]` line: Turbo reads it from the voice's sarcastic clip. `~word~` is the word to draw out. The
# voice gets the word spelled normally ("suuure" comes out "sewer"); it is stretched in the picked take.
WRY = "wry"
DRAWN = re.compile(r"~(\w+)~")
SCOFF = re.compile(r"\s*\b(?:pf+t|psh+)\b[.!?,]*", re.I)
SOUND_HEARD = 0.1             # the sound listener's score from which a sound counts as there
SOUND_ENOUGH = 0.35           # above this a take is not better for being louder
TAG = re.compile(r"\[([^\]]*)\]")
VOICED_SOUND = re.compile(r"\b(?:a?ha(?:ha)*h?|hah|heh(?:eh)*|he(?=[ -]he\b)|(?<=he[ -])he|ahem|ugh+|uh|huh|oh|ah+|hmm*|mm+)\b[-,.!?]*\s*", re.I)


@dataclass(frozen=True)
class Take:
    beat: str
    text: str
    energy: int
    pace: str
    mute: bool
    gap: float
    cold: str = ""          # "S1".."S7" for a Short's cold line (the `## Shorts` section), "" for an episode line
    role: str = ""          # "boom", "setup" or ""
    said: str = ""          # the line with its tags, for the voice only
    act: str = ""           # the sound in it, one of SOUNDS
    wry: bool = False       # a quip, read from the sarcastic clip

    def __post_init__(self) -> None:
        if not self.said:
            object.__setattr__(self, "said", self.text)


@dataclass(frozen=True)
class TakeScore:
    take: int
    wer: float
    spread: float
    cps: float
    strays: int = 0         # words heard before the script's first word or after its last (see stray_words)
    shift: float = 0.0      # semitones this take's pitch sits above the narrator's usual pitch
    named: bool = True      # the listed names were heard the way the script writes them
    sound: float | None = None     # how surely the line's sound was heard, 0 to 1; None when the line has none


def _direction(spec: str, lineno: int) -> tuple[int, str, bool]:
    energy, pace, mute = 3, "normal", False
    for word in spec.split():
        if word.isdigit() and int(word) in ENERGY_EXAGGERATION:
            energy = int(word)
        elif word in PACE_CFG:
            pace = word
        elif word == "mute":
            mute = True
        else:
            raise ValueError(f"line {lineno}: unknown direction {word!r}")
    return energy, pace, mute


def untag(text: str) -> str:
    """The words of a line without its tags."""
    return re.sub(r"\s+", " ", TAG.sub(" ", text)).strip()


def _act(text: str, lineno: int) -> str:
    """The sound a line asks for, "" when none. A tag Turbo does not act is refused: it would only cost a take."""
    tags = TAG.findall(text)
    for t in tags:
        if t not in SOUNDS and t not in MANNERS:
            raise ValueError(f"line {lineno}: the voice cannot act [{t}]; it can {', '.join([*SOUNDS, *MANNERS])}")
    sounds = [t for t in tags if t in SOUNDS]
    if len(sounds) > 1:
        raise ValueError(f"line {lineno}: one sound a line, this has {len(sounds)}")
    if tags and not re.search(r"\w", untag(text)):
        raise ValueError(f"line {lineno}: a tag with no words: {text!r}")
    return sounds[0] if sounds else ""


def _wry(text: str, lineno: int) -> tuple[str, bool]:
    """A quip's words with their marks, and whether the line is one."""
    if f"[{WRY}]" not in text:
        if DRAWN.search(text):
            raise ValueError(f"line {lineno}: ~word~ is for a [{WRY}] line: {text[:60]!r}")
        return text, False
    body = text.removeprefix(f"[{WRY}]").strip()
    if not text.startswith(f"[{WRY}]") or not body:
        raise ValueError(f"line {lineno}: [{WRY}] stands first in its line: {text[:60]!r}")
    if "~" in DRAWN.sub("", body):
        raise ValueError(f"line {lineno}: a drawn-out word is written ~word~: {text[:60]!r}")
    return body, True


def stretch_after(take: Take) -> list[str]:
    """The words of a quip that are drawn out once the take is picked."""
    return [w.lower() for w in DRAWN.findall(take.said)]


def scored_text(take: Take) -> str:
    """The words whisper has to hear. It almost never writes a scoff down."""
    return SCOFF.sub("", take.text).strip() if take.wry else take.text


def parse_performance(script: str) -> list[Take]:
    takes: list[Take] = []
    beat = ""
    for lineno, raw in enumerate(script.splitlines(), 1):
        line = raw.strip()
        if line.startswith("#"):
            if beat == SHORTS_BEAT:
                raise ValueError(f"line {lineno}: the Shorts section must be last")
            beat = line.lstrip("#").strip().lower()
            continue
        if SAY.match(line):
            continue
        if not line:
            if takes:
                takes[-1] = replace(takes[-1], gap=max(takes[-1].gap, GAPS["paragraph"]))
            continue
        m = LINE.match(line)
        if not m or not m["text"]:
            raise ValueError(f"line {lineno}: every line needs a {{direction}}: {line[:50]!r}")
        if "{" in m["text"]:
            raise ValueError(f"line {lineno}: one direction a line, start a new line: {line[:60]!r}")
        energy, pace, mute = _direction(m["dir"], lineno)
        text, cold = m["text"], ""
        if beat == SHORTS_BEAT:
            c = COLD_LINE.match(text)
            if not c:
                raise ValueError(f"line {lineno}: a Shorts line starts with its Short, S1-S7: {line[:50]!r}")
            cold, text = c[1], c[2]
        text, wry = _wry(text, lineno)
        act = _act(text, lineno)
        shown = DRAWN.sub(r"\1", text)
        takes.append(Take(beat, untag(shown) if "[" in shown else shown, energy, pace, mute, GAPS[m["pause"]], cold, said=text, act=act, wry=wry))
    return _with_passion(takes)


def _is_boom(take: Take) -> bool:
    return not take.cold and (take.energy >= 5 or (take.energy >= 4 and take.pace == "slow"))


def _with_passion(takes: list[Take]) -> list[Take]:
    out = [replace(t, role="boom") if _is_boom(t) else t for t in takes]
    for i in range(1, len(out)):
        prev = out[i - 1]
        if out[i].role == "boom" and not prev.role and not prev.cold and prev.beat == out[i].beat:
            out[i - 1] = replace(prev, role="setup", gap=prev.gap + SETUP_BEAT)
    return out


def clip_for(take: Take) -> str:
    """Which clip of the voice this line copies."""
    if take.wry:
        return "wry"
    if take.energy >= 5:
        return "fired"
    return "calm" if take.energy <= 2 else "normal"


def say_versions(take: Take) -> list[str]:
    """What the voice is given for this line; the takes share the wordings out between them."""
    said = DRAWN.sub(r"\1", take.said)
    if not take.act:
        return [said]
    return [said.replace(f"[{take.act}]", w) for w in SOUNDS[take.act]]


def take_count(take: Take, base: int) -> int:
    return base + max(BOOM_EXTRA_TAKES if take.role == "boom" else 0, SOUND_EXTRA_TAKES if take.act else 0)


def heard_words(take: Take, heard: str) -> str:
    """What whisper heard, without the laugh or groan this line asked for."""
    if take.wry:
        heard = SCOFF.sub("", heard).strip()
    if not take.act:
        return heard
    return re.sub(r"\s+", " ", VOICED_SOUND.sub(" ", heard)).strip()


def act_words(take: Take, words: list[tuple[str, float, float]], seconds: float) -> tuple[float, float]:
    """Where in a take its sound is: from the end of the word before the tag to the start of the word after it. Whisper
    stretches the word beside a sound over it, so that word is held to a plausible length. `words`: (word, start, end)."""
    before = len(_tokens(untag(take.said.split(f"[{take.act}]")[0])))
    want = [_letters(w) for w in _tokens(take.text)]
    got = [_letters(w) for w, _, _ in words]
    pair = {m.a + n: m.b + n for m in SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks() for n in range(m.size)}
    left = max((pair[n] for n in pair if n < before), default=None)
    right = min((pair[n] for n in pair if n >= before), default=None)
    a = 0.0 if left is None else words[left][1] + min(0.42, words[left][2] - words[left][1])
    b = seconds if right is None else words[right][2] - min(0.3, words[right][2] - words[right][1])
    return a, max(b, min(seconds, a + 0.2))


def split_cold(takes: list[Take]) -> tuple[list[Take], dict[str, int]]:
    """The episode's own takes, in order, and where each Short's cold line sits in `takes`."""
    return [t for t in takes if not t.cold], {t.cold: i for i, t in enumerate(takes) if t.cold}


def _act_row(take: Take, span: tuple[float, float]) -> dict[str, Any]:
    return {"name": take.act, "from": round(span[0], 3), "to": round(span[1], 3)}


def cold_manifest(takes: list[Take], cold: Mapping[str, int], seconds: Mapping[int, float], words: Mapping[int, list[dict[str, Any]]],
                  acts: Mapping[int, tuple[float, float]] | None = None) -> dict[str, dict[str, Any]]:
    """cold.json: for each Short, its picked cold-line take, the line, its length, its words (seconds from its start) and
    where its sound is, when it has one."""
    return {s: {"file": f"takes2/{i:03d}.wav", "text": takes[i].text, "seconds": seconds[i], "words": words[i],
                **({"act": _act_row(takes[i], acts[i])} if takes[i].act and acts and i in acts else {})}
            for s, i in sorted(cold.items())}


def word_rows(segments: Iterable[Any]) -> list[dict[str, Any]]:
    """words.json rows (and a cold line's words): each word whisper heard, trimmed, with its start and end
    rounded to the millisecond."""
    return [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)} for s in segments for w in s.words]


def parse_says(script: str) -> dict[str, str]:
    """The `say: Name = sound it out` lines of a performance script."""
    return {m[1]: m[2] for m in (SAY.match(x.strip()) for x in script.splitlines()) if m}


def sayable(text: str, says: Mapping[str, str]) -> str:
    """The line as the voice should read it: listed names written the way they sound, and pause marks as an ellipsis (the
    voice reads a slash out loud)."""
    for name, sound in says.items():
        text = re.sub(rf"\b{re.escape(name)}\b", sound, text)
    return re.sub(r"[.,]?\s*/+\s*", "... ", text).strip()


def timeline(takes: list[Take], seconds: list[float], acts: Mapping[int, tuple[float, float]] | None = None) -> list[dict[str, Any]]:
    """Absolute start/end of every take once its recorded length is known. `acts`: where in its take a line's sound is, in
    seconds from the line's start, so the mascot can do it at the same moment."""
    rows, t = [], 0.0
    for i, (take, length) in enumerate(zip(takes, seconds, strict=True)):
        rows.append({"i": i, "beat": take.beat, "text": take.text, "start": round(t, 3), "end": round(t + length, 3),
                     "gap": take.gap, "mute": take.mute, "energy": take.energy})
        if take.act and acts and i in acts:
            rows[-1]["act"] = _act_row(take, acts[i])
        t += length + take.gap
    return rows


def _f0(frame: np.ndarray, sr: int) -> float:
    """Autocorrelation pitch of one frame, 0 when it isn't voiced."""
    x = frame - frame.mean()
    energy = float(np.dot(x, x))
    if energy < 1e-3 * len(x) * 0.05:
        return 0.0
    n = len(x)
    spec = np.fft.rfft(x, 2 * n)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    lo, hi = int(sr / F0_RANGE[1]), min(n - 1, int(sr / F0_RANGE[0]))
    lag = lo + int(np.argmax(ac[lo:hi]))
    return sr / lag if ac[lag] > 0.45 * ac[0] else 0.0


def _voiced(audio: np.ndarray, sr: int) -> np.ndarray:
    win, hop = int(0.04 * sr), int(0.02 * sr)
    f0 = np.array([_f0(audio[a:a + win], sr) for a in range(0, max(1, len(audio) - win), hop)])
    return f0[f0 > 0]


def median_pitch(audio: np.ndarray, sr: int) -> float:
    """The take's usual pitch in Hz, 0 when too little of it is voiced."""
    f0 = _voiced(audio, sr)
    return float(np.median(f0)) if len(f0) >= 8 else 0.0


def pitch_spread(audio: np.ndarray, sr: int) -> float:
    """How much the voice moves: the standard deviation of voiced pitch in semitones (octave slips ignored)."""
    f0 = _voiced(audio, sr)
    if len(f0) < 8:
        return 0.0
    st = 12 * np.log2(f0 / np.median(f0))
    return float(np.std(st[np.abs(st) < 11]))


def _liveliness(s: TakeScore, pace: str) -> float:
    """How much a take moves, less what it loses by rushing or shouting. Turbo has no pace setting, so a `slow` line leans to
    the slower read and a `fast` one to the quicker."""
    over = {"slow": s.cps - CPS_RANGE[0], "fast": -s.cps}.get(pace, max(0.0, s.cps - CPS_COMFORT))
    return min(s.spread, MAX_SPREAD_ST) - RUSH_PENALTY * over - SHOUT_PENALTY * max(0.0, s.shift - LIFT_COMFORT_ST)


def _evenness(s: TakeScore, pace: str, room: float) -> float:
    """How close a take stays to the narrator's usual pitch and movement, less what it loses by rushing."""
    over = {"slow": s.cps - CPS_RANGE[0], "fast": -s.cps}.get(pace, max(0.0, s.cps - CPS_COMFORT))
    return -abs(s.shift) - max(0.0, s.spread - room) - RUSH_PENALTY * over


def choose_take(scores: list[TakeScore], max_wer: float, pace: str = "normal", steady: bool = False,
                room: float = STEADY_SPREAD_ST, wry: bool = False) -> TakeScore:
    """The liveliest take that says the line and nothing else. A sound tacked onto either end (a boom's "MAAA!") moves the
        pitch too, so it would look livelier: such a take is only ever a last resort. A take pitched far above the narrator is
        a shout and gives up liveliness for it. A line with a sound in it is chosen by that sound first; a laugh is slow and
        jumps in pitch, so its limits on both do not apply. A `steady` voice takes the most even take instead of the
        liveliest; `room` is how far it may move for free. A `wry` line is read from another clip, so the take nearest the
        narrator's usual pitch keeps it one person."""
    ok = [s for s in scores if s.wer <= max_wer and not s.strays and s.cps <= CPS_RANGE[1]
          and (s.sound is not None or (s.spread <= MAX_SPREAD_ST and s.cps >= CPS_RANGE[0]))]
    ok = [s for s in ok if s.named] or ok
    if ok:
        there = lambda s: min(s.sound, SOUND_ENOUGH) if s.sound is not None and s.sound >= SOUND_HEARD else 0.0
        if wry:
            return max(ok, key=lambda s: (there(s), -abs(s.shift)))
        return max(ok, key=lambda s: (there(s), _evenness(s, pace, room) if steady else _liveliness(s, pace)))
    return min(scores, key=lambda s: (s.strays > 0, s.wer))


def misread(best: TakeScore, max_wer: float) -> bool:
    """Even the best take of a line got it wrong: a word, a name, a word too many, or the laugh that never came."""
    return best.wer > max_wer or best.strays > 0 or not best.named or (best.sound is not None and best.sound < SOUND_HEARD)


def trim_silence(audio: np.ndarray, sr: int, floor_db: float = -42.0, pad: float = 0.05) -> np.ndarray:
    """Cut dead air at both ends so the written pauses are the only pauses."""
    win = int(0.01 * sr)
    n = len(audio) // win
    if not n:
        return audio
    rms = np.sqrt((audio[: n * win].reshape(n, win) ** 2).mean(axis=1)) + 1e-9
    loud = np.flatnonzero(20 * np.log10(rms / rms.max()) > floor_db)
    if not len(loud):
        return audio
    a, b = max(0, int(loud[0] * win - pad * sr)), min(len(audio), int((loud[-1] + 1) * win + pad * sr))
    return audio[a:b]


DECADES = {"10": "tens", "20": "twenties", "30": "thirties", "40": "forties", "50": "fifties", "60": "sixties", "70": "seventies",
           "80": "eighties", "90": "nineties"}


ORDINALS = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}


def _ordinal(n: int) -> str:
    head, _, last = number_words(n).replace("-", " ").rpartition(" ")
    word = ORDINALS.get(last) or (f"{last[:-1]}ieth" if last.endswith("y") else f"{last}th")
    return f"{head} {word}".strip()


OH_YEAR = re.compile(r"\b\w+teen oh[ -]\w+", re.IGNORECASE)      # "eighteen oh-two": the line says a year this way


def _plain(text: str, oh_years: bool = False) -> str:
    """Write money, decades and big numbers out the way a person says them, so whisper's digits compare as words.
    `oh_years` is for a line that says a year as "eighteen oh-two": whisper's 1802 is then read the same way."""
    text = text.replace("\u2019", "'")
    if oh_years:
        text = re.sub(r"(?<![$.\d])\b(1[1-9])0([1-9])\b(?![.,]?\d)", lambda m: f"{number_words(int(m[1]))} oh {number_words(int(m[2]))}", text)
    text = re.sub(r"\b(1[0-8])(\d0)s\b", lambda m: f"{number_words(int(m[1]))} {DECADES[m[2]]}" if m[2] in DECADES else m[0], text)   # 1840s
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", lambda m: _ordinal(int(m[1])), text)
    text = re.sub(r"(?<=\w)'s\b", "s", text)
    text = re.sub(r"\$0\.(\d\d)\b", lambda m: f"{number_words(int(m[1]))} cents", text)
    text = re.sub(r"\b(?:19|20)?(\d0)s\b", lambda m: DECADES.get(m[1], m[0]), text)
    text = re.sub(rf"\b(?:nineteen|twenty)[ -]({'|'.join(DECADES.values())})\b", r"\1", text, flags=re.IGNORECASE)   # the century is dropped on both sides
    text = re.sub(r"\$(\d+(?:\.\d+)?) (thousand|million|billion|trillion)\b", r"\1 \2 dollars", text)
    point = lambda m: f"{number_words(int(m[1]))} point " + " ".join(number_words(int(d)) for d in m[2])
    text = re.sub(r"\b(\d+)\.(\d+)(?=\s*%)", point, text)               # 0.06% is zero point zero six percent
    text = re.sub(r"\b(\d+)\.(\d)\b", point, text)                      # 19.9 is nineteen point nine
    text = re.sub(r"\$?\b(\d+)\.(\d\d)\b", lambda m: f"{number_words(int(m[1]))} {number_words(int(m[2]))}", text)  # 4.50: four fifty
    text = re.sub(r"\$(\d+)\b", lambda m: f"{number_words(int(m[1]))} dollars", text)
    text = text.replace("%", " percent")
    text = re.sub(r"\b\d+\b", lambda m: number_words(int(m[0])), text).lower().replace("-", " ")
    text = re.sub(r"\ba dollar (?=\w+ty\b)", "one ", text)
    text = re.sub(r"\ba (hundred|thousand)\b", r"one \1", text)
    text = re.sub(r"\band a half (percent|thousand|million|billion|trillion)\b", r"point five \1", text)   # whisper's 21.5 billion, 99.5%
    return re.sub(r"\b(hundred|thousand) and\b", r"\1", text)


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def _hear_names(want: str, heard: str, says: Mapping[str, str]) -> str:
    """Whisper's text with its own spellings of the line's listed names put back to the script's."""
    words = heard.split()
    for name, sound in says.items():
        for _ in re.findall(rf"\b{re.escape(name)}\b", want):
            spans = [(i, n) for n in range(1, NAME_WORDS + 1) for i in range(len(words) - n + 1)]
            if not spans:
                break
            like = {(i, n): max(SequenceMatcher(None, _letters(" ".join(words[i:i + n])).removesuffix("s"), _letters(x)).ratio() for x in (name, sound)) for i, n in spans}
            (i, n), best = max(like.items(), key=lambda kv: kv[1])
            if best < NAME_LIKENESS:
                continue
            tail = "'s" if f"{name}'s" in want and words[i + n - 1].lower().rstrip(".,!?").endswith("s") else ""
            words = [*words[:i], name + tail + re.sub(r"[\w']", "", words[i + n - 1]), *words[i + n:]]
    return " ".join(words)


def _tokens(text: str) -> list[str]:
    return [t for t in (re.sub(r"[^\w']", "", w) for w in text.split()) if t]


def stray_words(want: str, heard: str, says: Mapping[str, str] | None = None) -> int:
    """How many words were heard before the line's first word or after its last: sounds the voice tacked on ("Oh, ...",
    "... pool. MAAA!"). An end only counts when the line's own first or last word was heard there, so a number whisper
    writes differently at the end of a line is never mistaken for one. Its own "dollars" after a $ amount is not one either."""
    a = [w for w in _tokens(_plain(want)) if w not in IGNORED]
    b = [w for w in _tokens(_plain(_hear_names(want, heard, says or {}))) if w not in IGNORED]
    blocks = [m for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks() if m.size]
    if not a or not blocks:
        return 0
    first, last = blocks[0], blocks[-1]
    lead = first.b if first.a == 0 else 0
    tail = len(b) - (last.b + last.size) if last.a + last.size == len(a) else 0
    return lead + tail


DIGIT_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
               "eight": "8", "nine": "9"}
_DIGIT = "|".join(DIGIT_WORDS)
DIGIT_RUN = re.compile(rf"\b(?:{_DIGIT})(?: (?:{_DIGIT}))+\b")      # "two four eight": a number said digit by digit
YEAR = re.compile(r"(?<![$.,\d])\b(1[1-9]|20)([1-9]\d)\b(?![.,]?\d)")
DECIMAL = re.compile(r"(?<![$.,\d])\b(\d+) ?\.(\d+)\b(?![.,]?\d)")
MONTH_DAY = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2})\b(?![.,]?\d)")
GPT_NAME = re.compile(r"\bGPT ?-? ?(\d)(o?)\b", re.IGNORECASE)      # GPT4O, GPT-4o, GPT -4


def _as_said(want: str, heard: str) -> str:
    """Whisper's digits written the way the line says them. A line that says "Room two four eight" is heard as
        "Room 248", one that says "twenty twelve" as "2012", and "nine point one one" as "9.11": the digits are split the
        same way, and only when the line says exactly that, so a wrong number still counts as an error."""
    said = re.sub(r"[^a-z ]+", " ", want.lower())
    said = re.sub(r" +", " ", said)
    whole = re.sub(rf"\bpoint(?: (?:{_DIGIT}))+\b", "point", said)      # "point one one" must not split an "11" elsewhere
    for run in DIGIT_RUN.findall(whole):
        digits = "".join(DIGIT_WORDS[w] for w in run.split())
        heard = re.sub(rf"(?<![$.,\d])\b{digits}\b(?![.,]?\d)", " ".join(digits), heard)

    def decimal(m: re.Match[str]) -> str:
        words = f"{number_words(int(m[1]))} point ".replace("-", " ") + " ".join(number_words(int(d)) for d in m[2])
        return words if re.search(rf"\b{words}\b", said) else m[0]

    def day(m: re.Match[str]) -> str:
        return f"{m[1]} {m[2]}th" if re.search(rf"\b{m[1].lower()} {_ordinal(int(m[2]))}\b".replace("-", " "), said) else m[0]

    heard = MONTH_DAY.sub(day, heard)                                   # "April 29" for "April twenty ninth"
    heard = DECIMAL.sub(decimal, heard)
    heard = GPT_NAME.sub(lambda m: f"G.P.T. {m[1]}{' oh' if m[2] else ''}", heard)

    def pair(m: re.Match[str]) -> str:
        words = f"{number_words(int(m[1]))} {number_words(int(m[2]))}".replace("-", " ")
        return f"{m[1]} {m[2]}" if re.search(rf"\b{words}\b", said) else m[0]

    return YEAR.sub(pair, heard)


def line_error(want: str, heard: str, says: Mapping[str, str] | None = None) -> float:
    """Word error rate of a take, with money and numbers compared as spoken and listed names by sound."""
    oh = bool(OH_YEAR.search(want))
    return word_error_rate(_plain(want, oh), _plain(_as_said(want, _hear_names(want, heard, says or {})), oh))
