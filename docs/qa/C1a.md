# C1a — pause move list, structure (2026-12-23)

Verdict: **pass, with one deviation** (fight-start delay is about 0.67 s, not the planned ~0.5 s; see "Open issues").
In a normal pause, A opens the move list of the player who paused. It works in 1P arcade, VS (1P and 2P),
survival and team battle (the list follows the current fighter). It works for all 32 characters. There is no
truncation, and after resume the game is frame-identical to a control run. The training list has not regressed.
Text and graphics are the original English, with no translation yet (C1b).

Product build: `build.py --rom $FMM_ROM --components pausecmd unlock` →
Track 01 sha256 `8a3d3149ebafab95bcfa95b8bae1f7450b5b9396ee308a154cfbe6cc7a6b853f`
(`patches/pausecmd/writes.toml` 11 writes total with unlock; cave code+data **1214 of 3048 bytes**).
Every run below is a cold boot of that cue on the deterministic-RTC runner (`tools/pausecmd/pcrun.py`, which is
`tools/run/runner.py` plus pad 2 and RAM reads from savestates). Each run exited 0 and closed its core.
Screenshots and savestates are in the ignored `work/x/`.

## Design (as built)

| Hook (literal) | Original | Cave routine | Job |
|---|---|---|---|
| `0x060433E8` (jsr at `0x0604336C`, fight init) | `0x0602E338` | `load_hook` | after the original asset load, read both fighters' lists |
| `0x06042E24` (jsr at `0x06042DF2`, paused frame) | `0x06042E28` | `pause_hook` | list input and drawing, otherwise the original menu |
| `0x06042E10` (jsr at `0x06042DA4`, its only load) | `0x06020144` | `start_gate` | skips the START toggle while the list is open or being restored |

- **Load**: fight init runs again for every new fighter, including each team-battle switch (RAM check below).
  For P1 (`0x060E103C`) and P2 (`0x060E103D`), `loadlist` reads the first 33 sectors of the character's move chunk.
  It uses the game's chunk reader `0x0602DF54`, with the sector count in the chunk table patched for the call.
  P1 goes to LWRAM `0x00224000` and P2 to `0x00234800`, which is dead during fights (P3).
  Chunk pointers assume `0x00224000`, so P2 pointers are shifted.
  The 33-sector prefix holds the flags, tiles and maps of every game list (largest: DURAL, `0x100B0` bytes).
- **Who paused**: `0x060E1007` (1 = 1P, 2 = 2P) selects the record and the pad (`0x06094914` / `0x0609492C`).
  `open` refuses a record whose character is not the fighter on screen.
- **Input**: A (Saturn B, `0x0100`) opens the list. UP/DOWN scroll by 1, LEFT/RIGHT by 8 (a page).
  A or START closes the list.
  `start_gate` stops START from unpausing until the stage graphics are back, so START closes the list first.
  Training (mode 5) and modes other than pause go straight to the original handler.
- **VRAM**: every visible cell has its own character (8 names × 3 rows × 48 cells = 1152 characters at
  VRAM `0x17000-0x1FFFF`, `0xB80-0xFFF`). The pool size per character does not matter, so KUMACHAN's 1212 name tiles
  are no problem (point (3)). On some stages these characters belong to the stage (VS beach:
  `0x1ED85` is the highest used byte below `0x20000`). So, while the list is open:
  - only NBG2 is shown, through the game's BGON buffer `0x060FFCE0`;
  - each 144-character row is saved to LWRAM `0x00246C00` before its first use;
  - after closing, one row per frame is put back and then BGON is restored.
  NBG2 uses 1-word pattern names with 12-bit character numbers, so its characters can only live in
  `0x00000-0x1FFFF`. On the VS beach stage that range has less than 16 KB free, which is why the list borrows stage characters.
- **Frame time**: opening and changing page clear the box in one frame. After that, each paused frame draws
  one name, and saves one row before its first use.
  Drawing a whole page in one frame, or restoring 36 KB in one frame, made the game lose one main-loop pass.
  The per-frame counter `0x0606E7B8` and the RNG `0x060FFF3C` then ran one step behind after resume, so every
  later frame differed from control (found with the old design and with a START-while-open test; see below).

### External move-list data (the 10 characters without game data)

Characters 9 DEKU, 11 BEAN, 12 BARK, 13 URABAHN, 14 HORNET, 27 KIDS AKIRA, 28 KIDS SARAH, 29 SIBA,
30 RENTAHERO and 31 JANET have object 0 and chunk `0xFFFF`. For them the cave table `chunks` (32 `.word`s
at the end of `pausecmd.src`) holds `0xFFFF`, which shows an **empty list**. That list opens, scrolls and closes
safely (check32 below: listed 0/0).

To supply data, the build adds a chunk and puts its number in `chunks[c]`. `mkwrites.py` accepts any number
for an object-0 character and checks that every game character keeps its own chunk. The chunk layout, with all
pointers absolute for load base `0x00224000`:

| Offset | Content |
|---|---|
| `+0` | u32 pointer to the flag list: one byte per move, non-zero = listed, `0xFF` ends it |
| `+4` | u32 pointer to the name map of move 0. Each move has `0x120` bytes = 3 rows × 48 u16 entries, where entry = tile index into the pool (the game's own map format) |
| `+8` | u32 pointer to the 4bpp tile pool (32 bytes per tile, 2-byte aligned is enough) |

The whole list must fit in the first 33 sectors (`0x10800` bytes) of the chunk. Palette: NBG2 palette 5
(the game's list colours).

### Why no 4th pause menu item (point (1))

Not feasible in C1a. The pause box (`0x06033BC0`) draws exactly 3 items at rows 19/26/33 from pre-rendered cels
(chunk 340, map list `0x06085FF8`), and fight data has no "command list" label graphic or font. A 4th item needs
a new label image and a taller box, which is the Korean pause rendering work (T4/C1b). Code points for that:
- cursor clamp `0x06042E80/86` (`mov #2`);
- highlight loop `0x06033BF4`;
- item rows `0x06033C00/16/2C`;
- confirm branch `0x06042EBC`.

**The A button is kept.**

> **Changed (2026-12-24):** the box now has a 4th item and the button shortcut is gone; see `docs/qa/D1.md`, section 11.

## Evidence

Tools: `.venv/bin/python tools/pausecmd/pcrun.py --disc out/disc/*.cue --scenario S --out D`, scenarios in
`tools/pausecmd/scenarios/`. "=" means the PNG sha256 equals the control run at the same frame.

### All 32 characters, first and last page (point (2) for 1P, points (3) and (4))

`tools/pausecmd/check32.py --disc out/disc/*.cue --exe work/files/1ST_READ.DAT --fmm work/fmm --labels LABELS --out work/x/c32f --jobs 2`
→ **exit 0, 32/32 OK**. Every cell paused at START 4303. For each cell it checks:
- the open record is the fighter on screen;
- the record's pointers are that character's list in its slot;
- the listed count equals the dump (e.g. AKIRA 62, TOKIO 90, JACKY 93, DURAL 99, KUMACHAN 79, MAHLER 73, B.M. 76);
- the 10 external characters show 0/0;
- the last page is reached at top = max(count − 8, 0) and one more DOWN leaves it unchanged.

Widest names are shown in full, with no truncation, at 48 cells: KUMACHAN p1 "Salmon Lover (Bamboo Lover)",
JACKY top 48 "Spinning Slant Back Knuckle", DURAL p1 "Combo Elbow Somersault" / "Jab Straight Back Knuckle",
MAHLER and B.M. top 8 (`work/x/widest.png`).

### Modes (point (2))

| Scenario | Result |
|---|---|
| `arcade` vs `arcade_ctl` (R1 pause → list → page → A close → START; R2 pause → list → close) | 4390 =, 4540 = (menu back), 4672 = and 4900 = (after resume), 6260 =, 6400 =, 6492 =, 6700 = (round 2 re-entry and resume). Only the list frames 4430/4470/6330 differ |
| `vs` vs `vs_ctl` (beach stage; 2P pauses, then 1P) | 2P list = Tokio ("Justice Jab…"), 1P list = Akira. 4392 = and 4792 = (menu back, stage characters restored), 4474 = and 4874 = (after resume) |
| `team` (Akira/Pai alternating) | 5690 list = Akira (chars `10 14`); 9690 list = Pai after the switch (chars `11 14`). Menu after close = menu before open (5790 = 5640, 9790 = 9640) |
| `survival` | list = Akira, mode 2; menu after close differs from before only in the blinking "1P PAUSE" label (bbox 291,424–416,448) |
| `arcade_startopen` vs `arcade_startopen_ctl` (START while the list is open, then START again) | START closes the list; the fight stays paused. 4700 =, 4900 =, 6520 =, 6700 =; counter/RNG equal (`09d6`/`47c3c4ff`). Only the blink label differs while paused |

### Resume state (point (5))

- Per-frame counter `0x0606E7B8`, sampled each frame 4392–4519 across open, page change and close
  (`counter` vs `counter_ctl`, 128 samples): **0 differences**.
- BGM, audio energy per frame (local `arun.py`, `arcade` vs `arcade_ctl`):
  - 3400–4303: 0 frames differ;
  - after resume 4600–6230: 0 frames differ (sum 2913016 = 2913016);
  - after the R2 resume 6420–6700: 0 frames differ;
  - while paused: 1 and 2 frames differ by 1 unit (sample-batch rounding); BGM keeps playing as in control.
- Timer and health: covered by the "=" frames after resume above (whole-screen sha256).
- Training: `tools/run/runner.py … --scenario tools/run/scenarios/training_moves.json` → exit 0,
  4701 `adda4f18285e75e3…` = the original disc (P3/F4). Not regressed; the cave leaves mode 5 alone.

### Fight-start delay

Scenario `arcade_ctl` cut at 4300, with `0x0606E7B8` sampled every 4 frames. Product versus an unlock-only build
(`--components unlock --out work/ctlout`, Track 01 `87b10a79…`):
- the loading stall is 340 frames versus 300 frames, so **+40 frames ≈ 0.67 s** (counter 2118 vs 2160 at 4300);
- cause: two 33-sector reads (66 sectors) plus seeks.

### Other checks

- `.venv/bin/python -m unittest discover -s tests` → `Ran 75 tests … OK`, exit 0.
- `tools/disc/rebuild.py --verify "out/disc/Fighters Megamix (USA) (Track 01).bin"` → `edc/ecc mismatch 0`, exit 0.
- `tools/pausecmd/mkwrites.py` asserts the cave `chunks` table matches the exe character table (field +14) for
  every game character.

## Open issues

- The fight-start delay of 0.67 s is above the planned ~0.5 s. It could be reduced by reading each
  character's exact prefix size (a 32-byte sector table) instead of 33 sectors (not measured).
- While the list is open, stage background layers are hidden (VDP1 fighters and the HUD stay). This is intended
  but not reviewed by the user.
- During the up to 8 frames after closing (stage rows being restored), START is ignored.
- The 2P pause was tested in VS only (the arcade/survival/team runs pause with 1P). The 2P path is the same code.
- External list data is designed but no external chunk exists yet, so a non-empty external list is untested.
