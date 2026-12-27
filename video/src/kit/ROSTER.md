# Roster films

A roster film walks through a list of named entries, one chapter each, from the weakest to the strongest, and
fills in one scoreboard as it goes. The film ends on a verdict. This page says how such a film is written in
`film.json`. The scene types that draw it belong to each brand: the brand's `scenes/roster.json` names them.

## The roster block

The film has a top-level `roster` object with two keys.

- `measure`: what the scoreboard counts.
  - `name`: up to 24 characters, for example "years late".
  - `unit`: up to 12 characters, for example "years".
  - `better`: `"more"` when a bigger score is stronger, `"less"` when a smaller one is.
  - `yardstick` (optional): `{"name", "score"}`, the one thing every entry is measured against.
- `entries`: the entries in ladder order, weakest first. Each entry has:
  - `id`: 1 to 24 of a-z, 0-9 and `-`, unique in the film.
  - `name`: 1 to 40 characters.
  - `year`: a whole year from 1 to 2100. A negative year (BC, -4000 at the earliest, never 0: -2560 is 2560 BC) is
    accepted only for a channel whose `scenes/roster.json` carries `"bc": true`, because only scenes that call
    `yearText` in `video/src/kit/year.ts` ("1935", "2560 BC") can draw one; the other channels draw the year as a
    plain number and the planner refuses a BC year for them.
  - `score`: a number of 0 or more.
  - `facts`: 2 or 3 short strings, each up to 40 characters.
  - `twist` (optional): `true` on the last entry only, when it breaks the ladder on purpose.
  - `extra` (optional): an object for anything a brand's board needs beyond these.

Scores rise down the list when `better` is `"more"` and fall when it is `"less"`. Only the last entry may
break that, and only with `"twist": true`. Every name, year, fact and score is shown on screen, so each one
must be a number or a name the script says.

## The four roster scene types

The brand's `scenes/roster.json` names one scene type for each of four jobs:
`{"open": "<type>", "entry": "<type>", "board": "<type>", "handoff": "<type>"}`.

| Job | What it is | Props that point at the roster |
|---|---|---|
| `open` | the cold open, before the first entry | none |
| `entry` | one entry's chapter | `entry`: the entry's id |
| `board` | the scoreboard filling in that entry | `fill`: the entry's id |
| `handoff` | the line that carries one entry into the next | `from` and `to`: the two ids |

The roster itself is never copied into a scene. Every board scene reads the same rows, so two boards cannot
disagree.

## The order

- Exactly one cold open, and it is the first scene.
- One chapter per entry, in roster order.
- One board per entry, after that entry's chapter and before the next entry's chapter. The last entry's board may come
  back once, after cutaways to the entries it names: a full board left standing for a whole Short is a still picture.
- One hand-off between each board and the next entry's chapter, its `from` and `to` naming those two entries.
- No hand-off after the last board: the film goes from the last board into its verdict.
- Other scenes, the set piece among them, may sit anywhere in between.

Vary the order of the scenes inside each chapter from one film to the next. The row-of-videos gate fails a
film whose scene types run in the same order as the previous film's for more than half its length, and
`plan_film.py --check` warns about that early.

## Counts and times

- A `floor` film has 5 or 6 entries. A `spotlight` film has 6 to 10. A `legacy` film cannot be a roster film.
- The cold open runs at most 45 s, from the start of the film to the first entry's chapter.
- The verdict runs at most 60 s, from the end of the last board to the last spoken word.
- Each of the three designed holds falls inside a board scene: the board's filled state is the hold.

`plan_film.py --check` reports order and count problems at once. The three timing rules need the recording,
so before the voice exists they are listed as unchecked.

## Worked example

The type names below are placeholders: use the four names in the brand's `scenes/roster.json`. Lines, turns
and the rest of the film are left out of the scene skeleton.

```json
{
 "shape": "floor",
 "roster": {
  "measure": {"name": "years late", "unit": "years", "better": "more",
              "yardstick": {"name": "The yardstick", "score": 2.5}},
  "entries": [
   {"id": "first", "name": "The first entry", "year": 2001, "score": 3, "facts": ["shown 2001", "out 2004"]},
   {"id": "second", "name": "The second entry", "year": 1999, "score": 5, "facts": ["shown 1999", "out 2004"]},
   {"id": "third", "name": "The third entry", "year": 2006, "score": 7, "facts": ["shown 2006", "out 2013"]},
   {"id": "fourth", "name": "The fourth entry", "year": 2005, "score": 9, "facts": ["shown 2005", "out 2014"]},
   {"id": "fifth", "name": "The fifth entry", "year": 1997, "score": 1, "twist": true,
    "facts": ["shown 1997", "out 1998", "the one that held its date"]}
  ]
 },
 "scenes": [
  {"id": "open", "type": "open-type"},
  {"id": "ch1", "type": "entry-type", "props": {"entry": "first"}},
  {"id": "board1", "type": "board-type", "props": {"fill": "first"}},
  {"id": "pass1", "type": "handoff-type", "props": {"from": "first", "to": "second"}},
  {"id": "ch2", "type": "entry-type", "props": {"entry": "second"}},
  {"id": "board2", "type": "board-type", "props": {"fill": "second"}},
  {"id": "pass2", "type": "handoff-type", "props": {"from": "second", "to": "third"}},
  {"id": "ch3", "type": "entry-type", "props": {"entry": "third"}},
  {"id": "board3", "type": "board-type", "props": {"fill": "third"}},
  {"id": "pass3", "type": "handoff-type", "props": {"from": "third", "to": "fourth"}},
  {"id": "ch4", "type": "entry-type", "props": {"entry": "fourth"}},
  {"id": "board4", "type": "board-type", "props": {"fill": "fourth"}},
  {"id": "pass4", "type": "handoff-type", "props": {"from": "fourth", "to": "fifth"}},
  {"id": "ch5", "type": "entry-type", "props": {"entry": "fifth"}},
  {"id": "board5", "type": "board-type", "props": {"fill": "fifth"}},
  {"id": "verdict", "type": "setpiece", "component": "TODO"}
 ]
}
```
