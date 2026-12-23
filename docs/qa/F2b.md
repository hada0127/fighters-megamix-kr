# F2b — archive.py consumes A1 pointer kinds and limits

- Date 2026-12-23, host nyarch-pc, `.venv/bin/python` (3.14), Pillow 13.0. Every emulator/build run used `nice -n 15`, `OMP_NUM_THREADS=2`.
- Inputs (A1, unchanged): `data/fmm_pointers.csv` (656 rows), `data/fmm_limits.toml`, `docs/qa/A1.md`.
- Local evidence `work/evidence/F2b/` and helper scripts `work/tmp/` (git-ignored): `sweep.py` (sha256 `55e66d8d…`), `mkcomp.py` (`b45aca4c…`), `runbuild.py` (`62fcf387…`).

## What changed
| Item | Behaviour |
|---|---|
| `abs_vdp1` | u32 = `0x05C63000` + stream offset, relocated like `abs_lwram` (base table `POINTER_BASES`). |
| `chunk_table` | Never moves (`cannot move` with force). A larger member is written in place only when every byte after the old member up to the chunk end is zero; otherwise `no room`. |
| `stage_seq_u16` | Header `0x060821E0+56*s` (file `0x7E1E0+56*s`), walk order `13,16,10,15,18,12,14,17,11,25,21,19,26` (A1). Checks that the CSV field is walked, that the sum of earlier fields equals the stream offset and that the field equals the gzip size; then rewrites the field, shifts everything up to the end of the walk by the delta, zero-fills a freed end. Bytes after the walk end absorb growth; > 65535 or past the chunk end is refused. |
| `stream_align` | Relocation start = tail rounded up to the largest `stream_align` of the chunk's consumers (2 when no limits file); the in-slot fallback slides by that alignment. |
| limits | Compressed growth needs a confirmed consumer with `max_compressed`, and the chunk length must stay within every non-zero `max_compressed`. Decompressed growth is refused while any consumer of the chunk is unresolved, or any `max_decompressed`/`max_upload` is 0 or smaller. A chunk no consumer lists stays "unresolved". |
| `build.py` | An `FMM:` write may carry `move = true` (forces relocation through the pointer path). `build.json` gets `cold_boot_required` = every re-packed stream, and `build.py` prints a `note:` line: the inflate work area is unresolved, so each recompressed stream needs a cold-boot check. This is a note, not a gate. |

## Unit tests (synthetic fixtures only)
`.venv/bin/python -m unittest discover -s tests` → exit 0, `Ran 58 tests ... OK`. New in `tests/test_fmm.py`: stream_align 1/2/4, compressed growth vs `max_compressed` (exceeded / 0 / allowed beside an unresolved inflate consumer), decompressed growth inside and outside a confirmed limit, `abs_vdp1` pointer update + LWRAM-valued mismatch, `chunk_table` in-place growth / no move / no overwrite, `stage_seq_u16` shrink (following streams shift, freed end zeroed, bytes after the old end untouched), growth into unwalked bytes, second stream, unwalked field, sum mismatch, no room. `tests/test_build.py`: `move = true` relocates an `abs_vdp1` stream, without it the stream stays in place.

## Real-data checks
| # | Command / check | Exit | Result |
|---|---|---:|---|
| 1a | `archive.py rebuild --exe work/files/1ST_READ.DAT --archive work/files/FMM_DATA.DAT --out work/f2b_unchanged.dat` | 0 | both `a65eae07a6845b55198918df712ecf5e75ccf5a6482709f9181cebd3a9bc47d3` (byte-identical) |
| 1b | `build.py --rom <rom> --work work/b0 --out work/b0/out --components` | 0 | Track 01 `5d2778200cfea7089893617db0ffd4a880c8679d3f244b67131fc8079eb07fda` = source |
| sweep | `work/tmp/sweep.py`: every stage/vdp1/chunk_table stream re-packed with its own content (forced move except chunk_table), then every stream of that chunk decoded at its walked/pointed offset | 0 | `stage_seq_u16 ok 234`, `abs_vdp1 ok 164`, `chunk_table ok 74`, `chunk_table refused 5` (chunks 73, 77, 126, 138, 142: zlib -9 is larger and the chunk tail is not zero → `no room`, the conservative rule) |
| 2 | Component `FMM:281:53692` (stage 3 = the `fight` scenario's rooftop stage, identified by matching HWRAM `0x060A7000` in a fight savestate to chunk 281), same 16 bytes written, no force: 6539 → 6632 bytes (+93, odd shift of every later stream, palette and raw block). `runbuild.py <rom> stage281` | 0 | derived writes: `1ST_READ.DAT+0x7E2A9` (field 0x7E2A8 low byte) + FMM_DATA ranges; `cold_boot_required ['FMM:281:53692']`; Track 01 `cace2335fdf265211a0fba5fe2663cdc93426f4f2d4aeff3b1821eef08032dc8`; `rebuild.py --verify` → `sectors 25254 edc/ecc mismatch 0`, exit 0 |
| 2 run | `runner.py --scenario tools/run/scenarios/fight.json` on that disc, twice | 0, 0 | f004202 704x480 `e35e4c9fd75a9f5b…` both runs (deterministic). Original `0868b8325d533d49…` (= F4 baseline). **Not equal**: same stage, fighters and HUD, but the round timer reads 40"29 instead of 40"31 and the poses differ (61181 px, bbox (0,42)-(704,464)) |
| 2 detail | Frame sweep 3640-3760 (every frame), both discs | 0, 0 | Frames 3640-3664 identical (load/black). From the first fight frame (3665) on, the f2b disc's fade-in is ahead; no f2b frame matches any original frame in 3640-3760. Savestate @3900: VDP2 VRAM holds decompressed 281:53692 at `0x20000`, and the shifted streams 281:0 / 60359 / 68307 at `0x60000` / `0x10000` / `0x8000` byte-identical in both runs; VDP2 VRAM differs only in blocks `0x40100-0x403FF`, `0x43900-0x43AFF`, `0x5FF00` |
| 2 neg | Same files with field `0x7E2A8` put back to 6539 (streams shifted, field not fixed), `rebuild.py`; Track 01 `f8debc3aa6d46395990c30aa355f95dbfc6480d30a2d6e5a3326af91dd3724ae` | 1 | f003900 and f004202 are 352x240 single colour (`f0858bda…`): the game never reaches the fight |
| 3 | Component `FMM:342:7874` with `move = true`, same 16 bytes. `runbuild.py <rom> vdp1_342` | 0 | derived writes: `1ST_READ.DAT+0x808AB` (pointer 0x808A8, A1's `0x05C64EC2` → `+2`) + FMM_DATA ranges; `cold_boot_required ['FMM:342:7874']`; Track 01 `79e086223bf2b086751001746fe7facf7f43aa903a37844a9e0469481e66f8a8`; `--verify` mismatch 0, exit 0 |
| 3 run | `runner.py --scenario tools/run/scenarios/char_select.json` | 0 | f002701 704x240 `ab6fcd34e892ad526dab9a08544720f5b5445416721479bbfac6b8264008f22d` = original (pixel-identical). A1's negative for the same stream (pointer not fixed) changes the portrait grid. |

## Verdict
- 1, 3, unit tests: **PASS**.
- 2: **not met as written** (screenshot at the fixed frame differs). Facts: the rebuilt stage loads and plays the same scene; the replaced and shifted stage data are byte-identical in VDP2 VRAM; the negative crashes. The difference is timing: the fight starts at a different point in the frame sequence on the f2b disc, which matches a different inflate run time for the recompressed member (candidate cause, not traced). Any recompressed stage stream is expected to do the same, so a fixed-frame fight screenshot cannot be the equality check for stage streams; a static menu shot (check 3) can.
- Open: chunk_table growth is refused when the chunk tail after the member is not zero (5 of 79 with plain zlib -9); whether those tail bytes are free is not established. Bytes after a stage walk end are treated as free (A1: the walker reads only summed fields); the +93 growth into them ran cold boot to the fight without a fault.
