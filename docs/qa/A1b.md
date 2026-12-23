# A1b — how far the menu UI graphics can grow

- Date 2026-12-23, host nyarch-pc, `.venv/bin/python` (3.14), core `$FMM_CORE` mednafen_saturn, fixed RTC (runner.py).
  Every emulator run used `nice -n 15`, at most 4 at once.
- Inputs: source `1ST_READ.DAT` / `FMM_DATA.DAT` (`discfs.py` + `archive.py extract` into `work/`), `data/fmm_pointers.csv`,
  A1 / P2 / F2b reports. SH-2 addresses, exe base `0x06004000`.
- Local helpers (git-ignored, `work/a1b/`): `trace.py` (sha256 `62c6f5ae…`, runs a runner scenario and samples memory every
  N frames: LWRAM chunk id, staging pointer, allocator nodes, VDP2 used ranges, 4 KiB block hashes of HWRAM `0x060A0000-0x06100000`,
  LWRAM, 1 KiB hashes of VDP2 VRAM and VDP1 `0x58000-0x80000`; `--poke frame:addr:fill:len` writes a canary through a modified
  savestate and reports bytes that differ from it at every later sample), `vram_life.py` (`8ec3e8c9…`), `summ.py` (`55e04a05…`),
  `blocks.py` (`628832e9…`), `mkpoc.py` (`ffc22b97…`), `imgdiff.py` (`5816d897…`), `st.py` (`ff385311…`).
  Evidence `work/evidence/A1b/` (traces, screenshots, states; not committed).
- Scenarios: `tools/run/scenarios/options.json` / `pause.json` and `work/sc/*.json` (same presses; extra shots/states):
  mode select → options; → Records (down x5, B); → Team Battle (down x3, B; then team character select);
  → Survival (down, B = character select); 1P (B) → character select → course select → fight → pause.

## Answers

### 1. Where each menu stream inflates, what follows, real maximum

Code (static):
- All menu cel streams go through the descriptor walker `0x0603994C` inside the allocator `0x0603988C(desc, bank)`.
  Descriptor = `{u32 id<<16, u32 size, u32 map-table ptr, u32 src}`. gzip (`0x1F8B` at src) → `inflate(src, staging, work)`
  with staging = `*(0x06094CFC)` and work = `*(0x06094C10)` (= `0x060A5000`), then `memcpy(staging, VRAM, desc.size)`
  (`0x0603998A-0x0603999E`, memcpy `0x0605BC30`). Only when `*(0x06094CFC)` is 0 does it inflate straight into VRAM
  (never seen on a menu). Non-gzip (pause cels) → `memcpy(src, VRAM, desc.size)`.
- Maps take the second path `0x06039DEA` / `0x06039E84`: inflate to the same staging, then `0x0600B630` writes the map into VRAM.
- Inflate output is unbounded; the copy to VRAM is exactly `desc.size`. So the limit of a stream's decompressed size is the
  free space after the staging address on every screen that inflates it.

Runtime (traces; staging and LWRAM chunk read from RAM at every sample):

| Screen | LWRAM 0x00200000 | Staging `*(0x06094CFC)` | Largest original inflate there | Free after staging (lifetime) |
|---|---|---|---|---|
| Title (f1005 load) | 341 | `0x060B7000` (load), `0x0026E000` (idle map inflates, LWRAM) | 341@17720 = 98368 → `0x060CF040` | load: ≥ 98368 (the original writes it); idle `0x0026E000`: not measured |
| Mode select | 341 | `0x060B7000` | 341@9124 = 15872 → `0x060BAE00` | to `0x060E1000` = **172032** |
| Options | 341 (+342 in VDP1) | `0x060B7000` | 342@79686 = 7392 | to `0x060E1000` |
| Records | 341 | `0x060B7000` | small | to `0x060E1000` |
| Team game type / team char select | 344 | `0x060B7000` | 344@0 = 5216 | to `0x060E1000` |
| Survival / 1P char select, course select | 341 / 344 | `0x060A7000` | 342@7874 = 77760 → `0x060B9FC0` | to `0x060E1000` = 237568 |
| Fight HUD, pause | 340 | `0x060A7000` | 340@76544 = 20672 | **not free**: the fight writes `0x060A0000-0x060BB000`, `0x060C7000-…` (stage data) |
| Character-name screen (349), staff roll (351) | - | - | - | not reached (see Open) |

Below staging: work `0x060A5000` (Huffman tables, bump-allocated; the offset `0x06083810` is zeroed at 8 sites from `0x06030C92`, per-block reset inferred, not traced; sampled maximum `0x18B8`, so only
`0x2000` bytes when staging is `0x060A7000`) and a buffer at `0x060B3000-0x060B6FFF` that changes on cursor moves on the
`0x060B7000` screens. Above: `0x060E1000` changes every frame (game state).

Lifetime proof (canary = `0xA5` written into RAM through a modified savestate before the screen loads; compared with the same
scenario without canary):

| Run | Canary | Frames covered | Bytes changed in canary | Screenshots vs no-canary |
|---|---|---|---|---|
| `d_options` / `d_team` / `d_records` | HW `0x060BAE00-0x060E1000` at f1240 | mode select load → options / records / team game type + team char select (to f3000/f3600) | 202 at `0x060BB000-0x060BB0E9` at f1265-1270 (mode select load), then none | identical (9 / 7 / 4 shots) |
| `c_options` / `c_team` / `c_records` | HW `0x060BC000-0x060E1000` at f1240 | same | 0 | identical |
| `d_survival` / `c_survival` | HW `0x060B9FC0-` / `0x060BA000-0x060E1000` at f2640 | survival char select to f3600 | 0 | identical (5 shots) |
| `c_pause` | HW `0x060BA000-0x060E1000` at f2440; LW `0x0021B000-0x0023A000` at f3370 | 1P char select, course select; fight + pause | HW: 0 until the fight load (f3360, expected); LW: 0 through f4503 | identical (8 shots) |
| `l_options` / `l_team` / `l_survival` / `l_pause` | LW `0x0021F000-0x0023A000` at f800 | title … fight + pause | only 344's own chunk load (`0x0021F000-0x00222FFF`) | identical |

The 202 bytes at `0x060BB000` are a table of pointers into staging written once while mode select loads. A grown 341@9124
(24064 B, PoC below) overwrites it; the whole mode select / options / records sequence is then the original sequence delayed by
2 frames (dense comparison: 199 of 201 frames equal to original frame f-2, every frame present in the original), so the
table is not read after the load.

Real maximum decompressed size per stream (= free staging span on every screen that inflates it):
- 342, 344: **172032** (`0x060B7000-0x060E1000`; `0x060A7000` screens have more).
- 341: **98368** — its title streams are inflated during the title load, before any canary; the bound is what the original
  itself writes there (341@17720). Mode select and later 341 screens alone would allow 172032.
- 340: original size (HUD streams inflate over live fight data). Pause cels are raw (not inflated).
- 349, 351: original size (screens not reached).

Compressed side (chunk read to LWRAM `0x00200000`): free to `0x0023A000` (fight character-texture inflate buffer, A1) on every
measured path → 237568 B = 116 sectors for 340 / 341 / 344. Chunk 342 lives in VDP1 VRAM `0x05C63000-0x05C7B000`; after it
VDP1 `0x05C7C000-0x05C7EFFF` is written at f870, `0x05C7FC00` at f690 and `0x05C7F000` in fights, so 342 cannot grow.

### 2. Free VDP2 VRAM over each screen's lifetime, and who uploads

Uploader: the allocator `0x0603988C`. Per screen the game sets up to five bank bases with `0x0603931C` (table `0x06095A60`,
char base `0x06094C80`; callers `0x060276F2`, `0x06029E30`, `0x0602ACC6`, `0x0602F762`, `0x06033438`, `0x060336CC`, `0x06035BA4`,
`0x0603A56E`, `0x0603B3B8`, `0x0603EF1C`). Each bank is a first-fit list from its base (`0x06094C40[bank]`, node
`{u32 offset, u32 size, u16 used, …, u32 next}`): it reuses a free node that is large enough or appends at the end of the
last node. There is **no upper bound check**. It returns `(bank base - char base + offset) >> 5`, and the game builds the maps
from that returned char number (PoC: maps moved with the node).

Used = union over every sample of the window: chars + map pages of enabled NBGs (vdp2.py model; no line/vertical-scroll,
line-colour tables on these screens, back screen `0x5FFFE`), every allocator node, every 1 KiB VRAM block that changed
inside the window. Gap = from the bank's highest node end to the next used byte.

| Screen (frames) | Bank: base, highest end → gap (4bpp cells) |
|---|---|
| Title (f1010-1250) | b0 `0x20000`, end `0x38040` → `0x7FC0` (1022); b2 `0x00000`, end `0x04420` → `0x1BBE0` (3551) |
| Mode select (f1280-2640) | b0 `0x20000`, end `0x20400` → `0x1FC00` (4064); **b2 `0x00000`, end `0x06180` → `0x19E80` (3316)** |
| Options (f2660-3000) | b0 end `0x232C0` → `0x1CD40`; b1 `0x10000` end `0x10280` → `0xFD80`; b2 end `0x03840` → `0xC7C0` (1598) |
| Records (f2660-3600) | b1 `0x3C000` end `0x3C280` → `0x3D80` (492); b2 end `0x03620` → `0xC9E0`; b3 `0x10000` end `0x11280` → `0xED80` |
| Team game type (f2050-2750) | b1 → `0x3D80`; b2 end `0x02FC0` → `0xD040` (1666); b3 end `0x11A80` → `0xE580` (1836) |
| Team char select (f2760-3600) | b0 `0x20040` end `0x34DC0` → `0x7240`; b1 → `0x3D80`; b2 → `0xD040`; b3 end `0x15960` → `0xA6A0` |
| Survival char select (f2670-3600) | b0 end `0x33000` → `0x9000`; b1 → `0x3D80`; b2 end `0x01CE0` → `0xE320`; b3 end `0x17240` → `0x8DC0` |
| 1P char + course select (f2490-3320) | b0 end `0x34DC0` → `0x7240`; b1 → `0x3D80`; b2 → `0xE320`; b3 end `0x16EA0` → `0x9160` |
| Fight HUD (f3370-4300) | b2 end `0x05B00` → `0x2500` (next = stage cels at `0x08000`, bank literal `0x0602F89C`) |
| Pause (f4310-4503) | b2 end `0x06BC0` → `0x1440` (162 cells) |

Streams identified in VRAM by content (`work/a1b/vram_streams.txt`): mode select b2 = 341@0 (raw), 341@9124, 341@16108, b0 =
341@16844; options b2 342@79686, b0 342@84600 / 342@85850, b1 342@56676; team game type b2 344@0, b3 342@73266 / 344@1938;
character selects b0 342@7874 and b3 thirteen 342 streams; fight / pause b2 340@49796 / 340@50234, pause cels at `0x05020`.

P2's per-frame free counts are consistent; the gaps above are the parts that are free for the whole window **and** reachable
by the allocator without code changes (a bank only grows upward from its last node).

### 3. Is the upload size fixed in code?

It is a per-stream constant in data: the descriptor's `size` word (`desc+4`), copied with `memcpy(staging, VRAM, desc.size)`.
It is not derived from the stream. Proof (PoC): growing the stream without patching the field uploads exactly the old size
(VRAM identical to the original); patching it uploads the new size. Size-field addresses (`1ST_READ.DAT` file offset =
address - `0x06004000`; 351 = LWRAM address inside chunk 351, i.e. chunk offset = address - `0x00200000`), original value:

| Chunk | stream offset : size field = original size |
|---|---|
| 340 | 49796:`06084c2c`=0x5c0, 50234:`06084c40`=0x5c0, 59114 (raw pause cels):`06084ce0`=0x1ba0, 76544:`06084d34`=0x50c0, 105592:`06085ba0`=0x7a0, 106256:`06085bb4`=0x780, 107038:`06085b8c`=0x640, 107596:`06085b60`=0x6c0, 108310:`06085b74`=0x13a0 |
| 341 | 0 (raw):`060845dc`=0x1800, 9124:`06084608`=0x3e00, 16108:`0608461c`=0xb80, 16844:`06084630`=0x400, 17720:`06084658`=0x18040, 52780:`06084644`=0xda0, 54002:`0608466c`=0x11c0, 55336:`06084680`=0xcc0, 87166:`06085670`=0xc80, 100178:`060856b0`=0x300, 100760:`060856c4`=0x100, 101014:`06085758`=0x3680 |
| 342 | 1132:`06084734`=0x620, 1692:`06084748`=0x9c0, 2588:`0608475c`=0x680, 3208:`06084770`=0xa80, 4120:`06084784`=0x660, 4714:`060846a8`=0xc00, 7874:`060848a0`=0x12fc0, 53224:`060846e0`=0xd80, 54778:`060846f8`=0xa00, 55494:`06084874`=0xb20, 56274:`0608470c`=0x180, 56676:`06084720`=0x280, 56994:`060848e8`=0x920, 58212:`06084904`=0xe00, 59630:`06084920`=0x5e0, 60446:`0608493c`=0xbe0, 61670:`060848cc`=0x100, 62324:`06084958`=0x6c0, 65552:`060847fc`=0x4e0, 66174:`06084810`=0xb00, 67346:`06084828`=0x180, 67630:`0608496c`=0x140, 67886:`0608485c`=0x19c0, 71070:`06084980`=0x200, 71366:`0608499c`=0x3c0, 71958:`060849b0`=0xd00, 73266:`0608488c`=0xf00, 74832:`06084a40`=0xea0, 76464:`06084a58`=0x300, 76862:`060849d4`=0x960, 77958:`060849f0`=0x380, 78484:`06084a14`=0x5c0, 79286:`06084a6c`=0x420, 79686:`06084a8c`=0x1ce0, 82364:`06084aa0`=0x220, 82820:`06085450`=0xfe0, 84600:`06085478`=0xb60, 85850:`0608548c`=0x1780, 86842:`060854a0`=0x720, 87342:`06085538`=0x4e0, 87672:`06085584`=0x1300, 90962:`060855f4`=0xdc0, 95868:`06085608`=0x9a0, 96698:`0608561c`=0xe0 |
| 344 | 0:`06085840`=0x1460, 1938:`06085870`=0xb80, 120004:`06085a98`=0x720, 121088:`06085ad8`=0x1720, 124346:`06085af8`=0xee0, 140828:`06085b4c`=0x200 |
| 349 | 0 (raw):`060851f8`=0xd00, 18488:`0608524c`=0xc80, 31500:`0608528c`=0x300, 32082:`060852a0`=0x100, 32336:`06085334`=0x3680 |
| 351 | 11904:`00203684`=0x1660, 13968:`00204548`=0x2180, 17748:`00204f94`=0x1400, 20384:`00205ec8`=0x2380, 24276:`00206b9c`=0x1b60, 27560:`00207a5c`=0x21c0, 31336:`00208598`=0x1840, 34212:`002090c8`=0x19e0 |

Rule used to list them: the A1 pointer is `desc+12`, `desc+0` has a zero low half and id 1..0x40, and the size is ≥ the raw
size (raw blocks 341@0 / 344@0 / 349@0 / 340@59114 found by `src`). The fields of 341@9124/16108/16844 are confirmed at runtime
(node sizes), the rest by the same structure only. Map streams have no size field (map path, size from their own `{w,h}`).

### 4. Proposal: simplest way to give each menu enough cells

Grow the cel stream at its end and patch its size word; nothing else in code changes.
1. Append the new Korean cells after the last original cell of the stream (existing cell numbers stay valid), point the
   changed map entries at them (map stream = `{u16 w, u16 h, u16 cell - base}`).
2. Patch `desc+4` (table above) to the new raw size, rounded up to 32. The allocator then reserves the larger node and
   moves the later nodes of that bank; their maps follow automatically (PoC).
3. Keep within: new raw ≤ max_decompressed (341: 98368; 342/344: 172032), per-bank growth ≤ that screen's gap (table in
   §2; the sum over all grown streams of one bank on one screen), char numbers within the 12-bit pattern-name window
   (check each layer's window with `vdp2.py usage`; not checked per bank here). Compressed: the stream must still fit its slot, or the chunk must grow (≤ 116 sectors for
   340/341/344, needs P5/G1: no menu chunk has a zero tail, and `archive.py` already refuses `no room`).
   With `libdeflate-gzip -12` the PoC stream (+256 cells) still fit its 5266-byte slot (5009 B); zlib -9 did not (5339 B).

Budget for the text screens (cells that can be added by this method):

| Screen | Stream to grow | Size field | Extra cells (bank gap) |
|---|---|---|---|
| Mode select items | 341@9124 (496 cells) | `0x06084608` | up to 2578 (staging 98368 B) of the 3316-cell gap |
| Options | 342@79686 / 342@84600 / 342@85850 | `0x06084a8c` / `0x06085478` / `0x0608548c` | b2 1598, b0 3690 (342 cap 16384 B per stream, see limits) |
| Team game type | 344@0 (b2) / 344@1938 (b3) | `0x06085840` / `0x06085870` | 1666 / 1836 |
| Character / course select | 342 streams in b3 | table §3 | 1134 (survival) / 1163 (1P) |
| Pause | raw cels 340@59114 (221 cells) | `0x06084ce0` | 162 (1P fight; HUD-dependent) + chunk relayout (raw data is followed by the pause maps at +66186) |

If a screen needs more than its bank gap (pause, fight HUD), the next step is code: move the bank base or the stage bank
(`0x05E08000` literal `0x0602F89C`), not covered here.

## PoC — grown stream + patched size, cold boot (D13)

- `work/a1b/mkpoc.py work/poc/<v>/files work/poc/g256.ld.gz patch|nopatch`: 341@9124 raw 15872 → 24064 B (+256 cells of
  colour i%15+1, raw sha `12f2917d…`), gzip by `libdeflate-gzip -12` = 5009 B written in place (slot 5266). `patch` also sets
  `0x06084608` = `0x5E00`. Then `rebuild.py` (exit 0) and `rebuild.py --verify` → `sectors 25254 edc/ecc mismatch 0`.
  Track 01: patch `a2a45e6e6c7ef20a7ddec7a705d1fa61a3b5dd12a9308e78f3e017d3776dfcc5`, nopatch
  `f1de6a09f77e385eab2861574ad66bbc034d61eaac3b0e4fa1b70e94ae4b968f`.
- Cold boot traces (`trace.py`, options / team / records scenarios, all exit 0):

| Check | patch | nopatch |
|---|---|---|
| bank2 nodes at mode select | `0x1800+0x5E00`, `0x7600+0xB80` (16108 moved) | `0x1800+0x3E00`, `0x5600+0xB80` (original) |
| VRAM `0x1800-0x7600` / `0x7600` (state f1801) | = grown stream / = 341@16108 | = original 9124 / 16108 at `0x5600` |
| VRAM vs original disc (f1801) | differs only `0x5600-0x8180` and map words `0x40080-0x42240` (new char numbers) | identical, CRAM and registers identical |
| Screenshots patch vs nopatch | identical on all 20 shots (mode select, options, records, team) | |
| Screenshots vs original | 2-frame delay: 199/201 frames f1700-1900 equal original f-2 (records f3100-3300 same) | same |

The delay is load time (larger inflate); the original-disc rerun reproduces the original exactly (`ddec777a…` at f1801 = P2).

## Limits file changes (`data/fmm_limits.toml`)

| Entry | max_compressed | max_decompressed | max_upload | Basis |
|---|---|---|---|---|
| menu_lwram_340 | 110592 → 237568 | 0 | 0 | LW canary fight + pause; HUD inflate stays forbidden |
| menu_lwram_341 | 124928 → 237568 | 0 → 98368 | 0 → 109056 | canaries, title original inflate, PoC; b2 gap `0x19E80` + `0xB80` |
| menu_vdp1_342 | 98304 (VDP1 tail in use) | 0 → 172032 | 0 → 16384 | canaries; b1 gap `0x3D80` + 342@56676 `0x280` |
| menu_lwram_344 | 143360 → 237568 | 0 → 172032 | 0 → 58528 | canaries; b2 gap `0xD040` + 344@0 `0x1460` |
| menu_lwram_349 / 351 | unchanged | 0 | 0 | not reached |
| menu_inflate_dest | - | - | - | chunks narrowed to 340 / 349 / 351, still unresolved |

`max_upload` rule (header comment): min over every (screen, bank) holding the chunk's gzip streams of (gap + smallest such
stream), so one stream at the cap grows by at most its bank's gap. archive.py checks one stream at a time; the shared-bank sum
and the `desc+4` patch are not checked by any tool yet.
`.venv/bin/python -m unittest discover -s tests` → exit 0, `Ran 72 tests … OK`.

## Open (not PASS)

- **349 / 351 BLOCKED (runtime)**: 349 = character-name list screen (32 name maps + box; same resources as 341@105094-107570),
  351 = staff roll (8 full-screen pages, descriptors inside chunk 351). Neither appeared in 1P/survival runs to f14000
  (no course cleared); no savestate exists. Code path is the same walker, staging unknown.
- 340 HUD gzip streams: staging `0x060A7000` overlaps live fight data, not resolved. Pause gap measured on the 1P rooftop fight
  only; other modes' HUDs may end higher (unverified).
- Title idle map inflates use staging `0x0026E000` (LWRAM, inside the static block `0x00262000-0x00294000`); not measured.
- Inflate work area (`inflate_work`) stays unresolved: with staging `0x060A7000` only `0x2000` bytes; every recompressed stream
  still needs a cold-boot check.
- Chunk growth itself (sector counts, FMM relayout) is P5/G1; the menu chunks have no zero tail.
