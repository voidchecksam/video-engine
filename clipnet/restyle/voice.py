"""Numbers spelled out for the voice, and the word check on what Whisper heard back."""
from __future__ import annotations

import re
import unicodedata


ENERGY_EXAGGERATION = {1: 0.3, 2: 0.45, 3: 0.6, 4: 0.75, 5: 0.9}
PACE_CFG = {"slow": 0.3, "normal": 0.5, "fast": 0.6}


UNITS = {w: i for i, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"])}
TENS = {w: 10 * i for i, w in enumerate(["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"], start=2)}
SCALES = {"thousand": 10 ** 3, "million": 10 ** 6, "billion": 10 ** 9, "trillion": 10 ** 12}
NUMBER = re.compile(r"\d+(?:\.\d+)?")

# ---------- numbers spelled out for the voice ----------
# Chatterbox misreads digits ("60.8 cents" comes out "$0.68"), so every number in a line reaches the voice the way a
# narrator reads it. The whisper check still compares against the line.
_UNIT_WORDS = list(UNITS)
_TEN_WORDS = {v: k for k, v in TENS.items()}
_SCALE_WORDS = [(10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (10 ** 3, "thousand")]
_DIGIT_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_AMOUNT = re.compile(r"(?<![\w.])(\$)?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?:\s*(%|¢)|\s+(trillion|billion|million|"
                     r"thousand)\b)?(?![\w])")


def _under_hundred(n: int) -> str:
    if n < 20:
        return _UNIT_WORDS[n]
    tens, unit = divmod(n, 10)
    return _TEN_WORDS[tens * 10] + (f"-{_UNIT_WORDS[unit]}" if unit else "")


def _under_thousand(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    words = [f"{_UNIT_WORDS[hundreds]} hundred"] if hundreds else []
    return " ".join(words + ([_under_hundred(rest)] if rest or not hundreds else []))


def number_words(n: int) -> str:
    """0 to 999 trillion in words: 428215 -> "four hundred twenty-eight thousand two hundred fifteen"."""
    if n < 1000:
        return _under_thousand(n)
    words = []
    for value, name in _SCALE_WORDS:
        if n >= value:
            words.append(f"{_under_thousand(n // value)} {name}")
            n %= value
    return " ".join(words + ([_under_thousand(n)] if n else []))


def _year_words(n: int) -> str:
    if 2000 <= n <= 2009 or n % 100 == 0 and n % 1000 == 0:
        return number_words(n)
    high, low = divmod(n, 100)
    return f"{_under_hundred(high)} " + ("hundred" if low == 0 else
                                          f"oh {_UNIT_WORDS[low]}" if low < 10 else _under_hundred(low))


def _spell(m: re.Match) -> str:
    dollar, whole, frac, sign, scale = m.groups()
    value = int(whole.replace(",", ""))
    is_year = (not dollar and not frac and not sign and not scale and "," not in whole and len(whole) == 4
               and 1100 <= value <= 2099)
    if is_year:
        return _year_words(value)
    head = number_words(value) + (" point " + " ".join(_DIGIT_WORDS[int(d)] for d in frac)
                                  if frac and not (dollar and not scale) else "")
    if dollar and frac and not scale:          # $1.05 -> one dollar and five cents
        cents = int((frac + "0")[:2])
        unit = "dollar" if value == 1 else "dollars"
        return f"{number_words(value)} {unit}" + (f" and {number_words(cents)} cents" if cents else "")
    if scale:
        head += f" {scale}"
    if dollar:
        head += " dollar" if value == 1 and not frac and not scale else " dollars"
    if sign == "%":
        head += " percent"
    elif sign == "¢":
        head += " cents"
    return head


def spoken(text: str) -> str:
    """The line as the voice should read it: every number, amount, percent and year spelled out."""
    return _AMOUNT.sub(_spell, text)


def _is_word_number(token: str) -> bool:
    return token in UNITS or token in TENS


def _read_number(tokens: list[str], i: int) -> tuple[float, int]:
    """Value of the number starting at tokens[i] ("one hundred and fifty", "3 million") and the index after it."""
    total, current, j, prev = 0.0, 0.0, i, None
    opens = (None, "hundred", "scale", "and")            # where a new tens or units word may start
    while j < len(tokens):
        w = tokens[j]
        if j == i and NUMBER.fullmatch(w):
            current, prev = float(w), "unit"
        elif w in TENS and prev in opens:
            current, prev = current + TENS[w], "ten"
        elif w in UNITS and (prev in opens or (prev == "ten" and UNITS[w] < 10)):   # "twenty one", not "one two"
            current, prev = current + UNITS[w], "unit"
        elif w == "hundred" and prev == "unit":
            current, prev = current * 100, "hundred"
        elif w in SCALES and prev in ("unit", "ten", "hundred"):
            total, current, prev = total + current * SCALES[w], 0.0, "scale"
        elif (w == "and" and prev in ("hundred", "scale") and j + 1 < len(tokens)
              and _is_word_number(tokens[j + 1])):
            prev = "and"                  # "one hundred and fifty"
        else:
            break
        j += 1
    return total + current, j


_KEEP_ONE = {"every", "any", "some", "no", "each"}      # "every one" stays words, so it can join to "everyone"
_ROMAN = {"ii": "the second", "iii": "the third", "iv": "the fourth"}   # whisper's "Ramesses III"


def _numbers_to_digits(tokens: list[str]) -> list[str]:
    """Whisper writes "$30" for a spoken "thirty dollars": fold number words (and "3 million") into digits."""
    out, i = [], 0
    while i < len(tokens):
        t = tokens[i]
        scaled_digit = NUMBER.fullmatch(t) and i + 1 < len(tokens) and tokens[i + 1] in SCALES
        keep_one = t == "one" and bool(out) and out[-1] in _KEEP_ONE
        if (_is_word_number(t) and not keep_one) or scaled_digit:
            value, i = _read_number(tokens, i)
            out.append(str(int(value)) if value == int(value) else str(value))
        else:
            out.append("dollars" if t == "dollar" else t)
            i += 1
    return out


def _strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def _normalize(text: str) -> list[str]:
    t = _strip_accents(text).lower().replace("’", "'")
    t = re.sub(r"(?<=\d)\s*,\s*(?=\d{3}\b)", "", t)          # 1,000 and whisper's "1 ,000" -> 1000
    t = re.sub(r"(?<=\d)\s+\.(?=\d)", ".", t)                # whisper's "13 .7" -> 13.7
    t = re.sub(r"\bu\s*\.\s*s\b\.?", "us", t)                  # whisper's "U .S." -> us
    t = re.sub(r"\$0?\.(\d+)", r"\1 cents", t)               # whisper's "$0.64" for "64 cents"
    t = re.sub(r"(?<=\d)\s*-\s*(?=\d)", " to ", t)           # whisper's "20 -30" for "20 to 30"
    t = re.sub(r"\b(ii|iii|iv)\b", lambda m: _ROMAN[m.group(1)], t)
    t = re.sub(r"\ba (hundred|thousand|million|billion|trillion)\b", r"a one \1", t)   # "a hundred" = whisper's "a 100"
    t = re.sub(r"\$(\d+(?:\.\d+)?)", r"\1 dollars", t)       # $100 -> 100 dollars
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"\1 percent", t)    # 50% -> 50 percent
    t = re.sub(r"(?<=[a-z])'s\b", "", t)                     # possessives: whisper hears "the farm slice"
    t = t.replace("'", "")
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", t)                # periods, except decimal points
    t = re.sub(r"[^a-z0-9.\s]", " ", t)
    return _numbers_to_digits(t.split())


SPELLINGS = {"archaeology": "archeology", "archaeologist": "archeologist", "archaeologists": "archeologists",
             "archaeological": "archeological", "grey": "gray", "colour": "color", "tonnes": "tons", "tonne": "ton",
             "metres": "meters", "metre": "meter", "kilometres": "kilometers", "kilometre": "kilometer",
             "centre": "center", "theatre": "theater", "favourite": "favorite", "st": "saint"}
IGNORED = {"dollars", "cents", "percent"}   # whisper drops or adds "$", "$0." and "%": the number is checked

# Whisper spells rare names its own way ("Tjarks" for "Tiarks", "Renton mark" for "Rentenmark") and swaps homophones
# ("ours" for "hours"). Words are compared by a consonant skeleton, so the check judges what was said, not the spelling.
_SOUND_RULES = (("ght", "t"), ("ph", "f"), ("ck", "k"), ("sch", "sk"), ("ch", "k"), ("sh", "s"), ("th", "t"),
                ("qu", "k"), ("q", "k"), ("x", "ks"), ("z", "s"), ("c", "k"), ("v", "f"), ("j", "y"), ("w", ""),
                ("h", ""))
SOUND_NEAR_LEN = 5     # a name's skeleton this long may differ by one consonant ("Verendrye" / "Verangerie")


def _sound(word: str) -> str:
    """Consonant skeleton of a word: first letter (any vowel -> "a"), then consonants, doubles collapsed.
    Numbers come back unchanged, so a wrong number is always an error."""
    if not word.isalpha():
        return word
    w = word
    for a, b in _SOUND_RULES:
        w = w.replace(a, b)
    if not w:
        return word
    head = "a" if w[0] in "aeiouy" else w[0]
    return re.sub(r"(.)\1+", r"\1", head + re.sub("[aeiouy]", "", w[1:]))


def _one_edit(a: str, b: str) -> str | None:
    """'indel' or 'sub' when a and b differ by exactly one letter, else None."""
    if len(a) == len(b):
        return "sub" if sum(x != y for x, y in zip(a, b)) == 1 else None
    if abs(len(a) - len(b)) != 1:
        return None
    short, long_ = sorted((a, b), key=len)
    return "indel" if any(long_[:i] + long_[i + 1:] == short for i in range(len(long_))) else None


def _proper_nouns(text: str) -> set[str]:
    """Capitalized words that do not start a sentence: names, the words whisper is most likely to misspell."""
    names: set[str] = set()
    for sentence in re.split(r"[.!?:]\s+", _strip_accents(text)):
        for word in sentence.split()[1:]:
            if word[:1].isupper():
                names.update(_normalize(word))
    return names


def _same(r: str, h: str, names: set[str]) -> bool:
    if r == h:
        return True
    if not (r.isalpha() and h.isalpha()):
        return False
    rs, hs = _sound(r), _sound(h)
    if rs == hs:
        return True
    edit = _one_edit(rs, hs) if r in names else None
    return edit == "indel" and len(rs) >= 3 or edit == "sub" and len(rs) >= SOUND_NEAR_LEN


def _join_compounds(words: list[str], other: list[str]) -> list[str]:
    """ "hook up" -> "hookup" when the other side wrote it as one word (whisper drops hyphens both ways), also when
    only the sound matches ("Renton mark" for "Rentenmark")."""
    joined, sounds, out, i = set(other), {_sound(w) for w in other if w.isalpha()}, [], 0
    while i < len(words):
        pair = words[i] + words[i + 1] if i + 1 < len(words) else ""
        by_sound = pair.isalpha() and _sound(pair) in sounds and _sound(words[i]) not in sounds
        if pair and words[i] not in joined and (pair in joined or by_sound):
            out.append(pair)
            i += 2
        else:
            out.append(words[i])
            i += 1
    return out


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Word-level edit distance over the reference length, after normalizing case, punctuation, $ and %. Words that
    sound the same count as the same word; a capitalized name may also differ by one consonant."""
    ref, hyp = ([SPELLINGS.get(w, w) for w in _normalize(x) if w not in IGNORED] for x in (reference, hypothesis))
    ref, hyp = _join_compounds(ref, hyp), _join_compounds(hyp, ref)
    names = {SPELLINGS.get(w, w) for w in _proper_nouns(reference)}
    if not ref:
        return 0.0 if not hyp else 1.0
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (not _same(r, h, names)))
        prev = cur
    return prev[-1] / len(ref)
