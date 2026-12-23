# T2m — move list transcription and Korean names (2026-12-23)

Verdict: **1732 moves of the 22 characters with game data are transcribed and transliterated; the checker
reports 0 errors.** No name exceeds 44 cells (widest 25). Two characters exceed 1152 distinct name tiles:
KUMACHAN 1220 and DURAL 1162. All rows are `state=draft`.

## ① Files

| file | content |
|---|---|
| `text/movelist/<char>.csv` (22) | plan §5 columns plus `condition_ko` after `condition`. `move_id` = `<char>-NNN`, NNN = name-map slot (0-based). `input` = raw token bytes in hex |
| `text/movelist_terms.csv` | every word used in a name (922: 410 English, 512 Japanese) → Korean, basis, note |
| `tools/text/check_movelist.py` | checker; exit 1 on any failure |
| `tests/test_check_movelist.py` | synthetic cases + the committed CSVs without game data |

## ② Transcription

- The 1732 moves use 1356 distinct name images and 77 distinct condition images (identical images read once).
- The names were not all read by eye. The font is deterministic: a letter is always the same dots. Sheet 0
  (70 names) was read by eye, the 54 letter shapes it did not cover were labelled by eye in context, and
  the other names were read by exact dot match against that table. No shape was left unmatched, and no
  shape stood for two different letters in sheet 0.
- All 77 condition images were read by eye, then compared with the same table: 0 mismatches.
- **Sample check:** random 10% per character, rounded up (seed 20261223), read by eye from sheets without
  the text and compared by script. **184 names, 0 errors** (7–10 names per character).
- Kept as printed, including odd spellings (`Jab Straight Back Knuckle`, `Haichutai`, `adds 1 drinks`).
  Normalised: repeated spaces, and spacing around commas and after `c.` in conditions. The accent-shaped
  mark in `Rai´in` is written `'`.
- `kumachan-061` has input icons inside its condition image; they are written `→↘↓↙←P+D`.

## ③ Korean rules

- English words: National Institute of Korean Language (NIKL) English rules; established forms are marked
  `굳은 관용 표기` in `basis`.
- Japanese words (user decision 2026-12-23): written close to the actual pronunciation, not by the NIKL
  Japanese rules. Voiceless k/t/ch are aspirated everywhere, also word-initially (`Kage` 카게, `Toukyaku`
  토캬쿠, `Chisentai` 치센타이); tsu = 츠 (`Hashitsutai` 하시츠타이); g/d/j/z stay plain (`Gekihousui`
  게키호스이); long vowels are not written; double consonant = ㅅ, moraic n = ㄴ; `-chan` = 짱 (`Kumachan`
  쿠마짱). Derived again from the romanized terms. 158 of the 512 Japanese terms changed, no English term did.
- Checks after the change: 60 random Japanese terms read by eye (seed 60), 0 errors; every term that starts
  with another term also starts with that term's Korean (script: 114 pairs; the only
  5 differences are `Renka` 렌카 against `Renkan…` 렌칸…, a different word)
- `ko_name` is always the word-by-word replacement of `source_name`; hyphens are dropped (`Jack-Knife`
  잭나이프); digits, `&`, `•`, `!`, `/` and brackets stay. The checker enforces this.
- Conditions are translated as noun phrases (61 distinct texts, on 666 moves).

Readings that are **candidates** (see `note` in the terms file): `Genyou` 겐요, `Tanyokuchou` 탄요쿠초,
`Hienyoushuu` 히엔요슈, `Seninshou` 세닌쇼, `Fan An` 팬 안, `Dotomuse` 도토무세.

## ④ Input tokens

Runtime check on the original disc: Akira's input strings were replaced in a training savestate
(`p3-pause` `orig_train/s004250.state`) with strings holding every token used in the game, and the
training screen drew them. Evidence: `work/evidence/T2m/tok/f000040…f000540` (not committed).

| token | drawn as | token | drawn as |
|---|---|---|---|
| `61` | ↙ yellow | `6b` | ↘ red |
| `62` | ↓ yellow | `6c` | ← red |
| `63` | ↘ yellow | `6d` | → red |
| `64` | ← yellow | `6f` | ↑ red |
| `65` | → yellow | `70` | ↗ red |
| `66` | ↖ yellow | `71` | `+` |
| `67` | ↑ yellow | `72` | P (blue) |
| `68` | ↗ yellow | `73` | K (red) |
| `69` | ↙ red | `74` | D (green) |
| `6a` | ↓ red | `76` | `or` |
| | | `77` | `rel.` |

- Fact: the drawn icon of all 21 tokens used by the 1732 inputs. This corrects P3: `63` is ↘, not back,
  and `74` is labelled D, not G.
- Candidates: red = hold and yellow = tap (fits `6a 72` low punch and `6f 73` jump kick, not tested with
  the pad); `rel.` = release the button. `6e` and `75` never occur in the data and were not drawn.

## ⑤ Fit (style `data/styles/movename.toml`)

Distinct tiles = the character's whole Korean name pool, blank included. "original" is from P3.

| char | moves | widest cells | tiles | original |
|---|---:|---:|---:|---:|
| grace | 76 | 20 | 879 | 931 |
| bahn | 63 | 19 | 869 | 927 |
| raxel | 73 | 20 | 863 | 974 |
| tokio | 90 | 19 | 992 | 1069 |
| sanman | 77 | 21 | 1052 | 1035 |
| jane | 75 | 21 | 963 | 1056 |
| candy | 89 | 23 | 998 | 1024 |
| picky | 81 | 19 | 939 | 1014 |
| mahler | 73 | 22 | 1009 | 1075 |
| kumachan | 79 | 22 | 1220 | 1212 |
| bm | 76 | 22 | 988 | 1062 |
| akira | 62 | 18 | 668 | 718 |
| pai | 72 | 16 | 656 | 743 |
| lau | 75 | 16 | 700 | 694 |
| wolf | 76 | 25 | 1001 | 1103 |
| jeffry | 80 | 21 | 955 | 1040 |
| kage | 83 | 19 | 821 | 860 |
| sarah | 81 | 18 | 932 | 981 |
| jacky | 93 | 21 | 1006 | 1032 |
| shun | 85 | 20 | 782 | 707 |
| lion | 74 | 18 | 754 | 702 |
| dural | 99 | 21 | 1162 | 1147 |

- Overflow of the 44-cell name field: **none**. Conditions also fit their 64 cells.
- **Over 1152 tiles: KUMACHAN 1220, DURAL 1162.** Uploading the whole pool at once does not work for these
  two in today's window; C1 needs per-page upload or a larger area.

## ⑥ Verification

| command | exit | result |
|---|---:|---|
| `.venv/bin/python tools/text/check_movelist.py` | 0 | `1732 moves, 922 terms, 0 errors` |
| same, `--text` = copy with one wrong token, one wrong name, one row removed | 1 | exactly those 3 errors |
| `.venv/bin/python -m unittest discover -s tests` | 0 | `Ran 119 tests` / `OK` |
| `tools/run/runner.py` (token strip, original disc) | 0 | `OK 6 shots` |

Input: `1ST_READ.DAT` sha256 `799aa9ff17a3d7ffa47fd3c5757b330f00baa93891378ef777a26b01f01558ee`; chunks are the
P3 extract, identical to the T1 and C1a extracts.

## ⑦ Open

- `text/glossary.csv` did not exist yet. The words `Kage` 카게, `Kumachan` 쿠마짱, `Sanman` 샌맨 and
  `Candy` 캔디 are also character names; if T2 chooses another spelling, change it in the terms file and
  the CSVs together.
- The 10 characters without game data are not covered here.
