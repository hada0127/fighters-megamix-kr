# C1b — pause command list in Korean, with inputs (2026-12-23)

> **Changed (2026-12-24, D1):** the code no longer sits at `0x060369A0`. A resident part of 200 bytes is at `0x060063D0`,
> the rest is loaded with the lists into LWRAM `0x00234000`; see `docs/qa/D1.md`.
>
> **Changed (2026-12-24):** the list opens from the second line of the pause box and START, A, B or C closes it; A no longer
> opens it directly (`docs/qa/D1.md`, section 11).

Any fight: START, then A opens the list of the player who paused. LEFT/RIGHT (or UP/DOWN) turn pages, START or A closes.
Every move shows Korean name, input icons and condition on an opaque dark panel with a header (character, page) and a
one-line key guide; 11 lines per page.

## How it works

| Part | File |
|---|---|
| Runtime (load, open, page, close) | `tools/pausecmd/pausecmd.src`, cave `0x060369A0`, 1272 of 3048 bytes, same three hooks as C1a |
| List blocks (text, icons, page tables) | `tools/pausecmd/lists.py`, from `text/movelist/**.csv`, `text/glossary.csv`, `data/styles/movename.toml` (outline off) |
| Placement and Expected Writes | `tools/pausecmd/mkwrites.py`; `patches/pausecmd/generate.py` = `generate(files)` for the build hook of T4 |

- **No committed game or rendered data.** `patches/pausecmd/writes.toml` is generated and git-ignored. Until `build.py`
  calls `generate.py` (T4, commit 45ad883), run `tools/pausecmd/mkwrites.py` before `build.py`.
- **Blocks on disc:** each move chunk has 120 map slots for names and conditions but only as many moves as the character
  has. The slots behind the last move hold one filler value; mkwrites checks that and puts the 32 blocks there. File sizes
  do not change. The cave table holds {sectors, first sector} per character, so each fight reads only what it needs.
- **Icons** are the training mode's own (chunk 347: 3x3 cell maps at `22896 + 18 * (token - 0x61)`, tiles at 17278),
  read from the disc at build time. The third button is **D**, as in training mode, not G.
- **Tile budget:** a block shares glyphs, one per syllable. Largest: DURAL, 7 slices = 1008 of 1152 characters.
  No name is shortened (tests/test_pausecmd.py builds all 32).
- **Panel is opaque, not half transparent.** The glyphs borrow VDP2 characters 0xB80-0xFFF, which some stages use, so the
  stage must be hidden while the list is open (same as C1a).
- **Two list variants:** `0x0609FB5C` selects the second flag list (without the guard attacks) as training does.

## Red and yellow arrows: confirmed

Yellow = tap, red = hold. The current move number of 1P is the u16 at `0x0606556C`; training compares it with the
record table (`0x06024228`). The same direction and button started different moves, and the numbers match the records of
the yellow and the red row (`tools/pausecmd/movetest.py`, VS fight):

| Fighter | Tap | Hold |
|---|---|---|
| SARAH | ↓K 036e Jack-Knife Kick | ↓K 084d Low Kick |
| JACKY | ↓K 036d Toe Kick | ↓K 02a4 Low Kick |
| BAHN | →P 06c1 Tetsu Hiji | →P 06f3 Choushuu Kareito |
| TOKIO | →K 06da Snap Knee | →K 06dd Long Roll Kick |
| RAXEL | →K 036f Kick Away | →K 06e9 Back Off Kick |

Check of the tool on AKIRA: 39 of 42 inputs reached their record (missed: 01c6, 007c, 08bd; probably input timing of the
tool).

## The 10 characters without game data (`text/movelist/external/`)

Inputs come from the GameFAQs "Undocumented Moves List" (5168) as noted in the research files. The page itself refuses
automated reading (HTTP 403), so lost structure was settled by testing.
`state = verified`: the input started its own move number in the emulator. `unverified`: not tested or not reached.
Names: a game list's name only when the move number **and** the input equal that list's record; "Uppercut", "Straight Kick"
and "Super Straight" of URA BAHN from FAQ 5167; all other rows carry a plain category noun and an empty `source_name`.

| File | Rows | Verified | Unverified | Names reused from |
|---|---|---|---|---|
| deku | 31 | 28 | 3 | sanman.csv |
| bean | 37 | 34 | 3 | - |
| bark | 34 | 32 | 2 | - |
| urabahn | 41 | 36 | 5 | bahn.csv |
| hornet | 48 | 48 | 0 | bahn.csv (without armour) |
| siba | 39 | 36 | 3 | bahn.csv |
| rentahero | 48 | 45 | 3 | tokio.csv |
| janet | 47 | 47 | 0 | - |
| kidsakira | 62 | 37 | 25 | akira.csv (all rows) |
| kidssarah | 81 | 58 | 23 | sarah.csv (all rows) |

- JANET: Aoi is not in this game, so there is no list to reuse; her rows come from the emulator tests.
- BEAN and BARK: throws start only against small opponents (tested BEAN/BARK against each other and against TOKIO).
- Moves "while running" of DEKU, SIBA, RENT-A-HERO and HORNET were not reached and are left out.
- FAQ entries listed as a second or third plain `P+G` had lost their condition and are left out.
- These files sit in a subfolder because `tools/text/check_movelist.py` treats `text/movelist/*.csv` as game lists.

## Evidence

Product: `tools/pausecmd/mkwrites.py`, then `build.py --rom $FMM_ROM --components pausecmd unlock` → 43 writes, Track 01
`a0c7ed219ba7e7ae95a2d9754cf7c3210739f58dd0c80f7a0f784f226da05244`. Every run is a cold boot of that cue on the
deterministic-RTC runner. The move tests of the 10 characters ran on the C1a product (the moves are not touched).

| Command | Result |
|---|---|
| `check32.py --disc CUE --files work/files --out OUT` | exit 0, **32/32 OK**: block in RAM = built block, page count, stop at the last page, first and last page equal a drawing made from the block, dot for dot |
| `check_modes.py --disc CUE --out OUT` (each scenario with and without the list) | exit 0. arcade 8/8, survival 3/3, team 6/6, vs 6/6 shots equal after closing and after resume; frame counter and random number equal in 697, 303, 584 and 705 of as many frames |
| `runner.py --scenario training_moves.json` | exit 0, 4701 = `adda4f18285e75e3…` as on the original disc |
| `python -m unittest discover -s tests` | 144 tests, OK |
| `rebuild.py --verify "…(Track 01).bin"` | edc/ecc mismatch 0 |
| `check_movelist.py --exe … --fmm …` | 1732 moves, 0 errors |
| `load_writes` of the T4 `build.py` (45ad883) on this component | 36 writes, identical to writes.toml |

`arcade` also closes the list with START (round 2); `vs` covers 2P and 1P pauses on the beach stage; `team` covers a
changed fighter. Audio was measured in C1a and not again.

**Fight-start delay** (scenario of C1a: AKIRA against TOKIO, counter `0x0606E7B8` every 4 frames up to 4300): the loading
stall is 320 frames, against 300 without the component and 340 in C1a. That is **+20 frames = 0.33 s** (C1a 0.67 s). This
pair reads 5 + 6 sectors; the largest pair (DURAL, KUMACHAN: 7 + 7) was not measured.

## Open points

- `text/movelist/sanman.csv` and `movelist_terms.csv` still say 샌맨, but DECISIONS (2026-12-23) says 산만. Both files and
  the glossary have to change together; not done here (the terms file belongs to T4).
- Navigation is by page; the one-line scrolling of C1a is gone.
- Closed in [C2](C2.md): the hint "A 기술표" in the pause box, and Korean names in the training mode's own list.
