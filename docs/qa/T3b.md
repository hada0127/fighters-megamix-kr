# T3b QA — Korean glyphs in the original text style

- Date 2026-12-23, host nyarch-pc, Python 3.14 + `.venv` (Pillow only for the local comparison script).
- Decision followed: DECISIONS 2026-12-23 "한글 그래픽 글자는 원본 스타일을 최대한 따른다".
- Inputs (local, not committed, D12): original-disc savestates from P2 `work/evidence/P2/orig/<screen>/s*.state`
  (p2-text checkout), copied to `work/states/<screen>.state`:

| State | sha256 prefix |
|---|---|
| `mode_select` (s001800) | `31abe041f39c8fb6` |
| `records` (s002699) | `ae3159df889d87e8` |
| `options` (s002801) | `f632920e8c01617d` |
| `team_select` (s002699) | `41122b15e4e790e2` |
| `char_select` (s002701) | `e6ae24e6913b522f` |
| `pause` (s004503) | `4d54920653c92a6e` |
| `training_moves` (s004701) | `abe704942790cb33` |

## Built

| File | Role |
|---|---|
| `tools/font/style_analyze.py` | one original text block (state + NBG + dot rect) → measured style; writes `data/styles/<family>.toml` |
| `tools/font/style_families.py` | the block list per family (screen, layer, rect, label) + re-runs the analyzer for all families |
| `tools/font/styled.py` | renders text in a spec: source font choice, skeleton scaling, weight growth, shear, row gradient, outline, shadow |
| `tools/font/render.py` | `--style data/styles/F.toml` added (profiles unchanged); JSON then carries `family` + `baseline` |
| `data/styles/*.toml` | 8 family specs (top level = render values, `[[block]]` = every measurement) |
| `tests/test_font_style.py` | 19 tests: synthetic blocks (metrics, shadow, slant, background, flat text), synthetic skeleton/growth/gradient, committed specs with the real fonts, CLI |

### Measurement (per block, on dot *indices*, so normal/selected palettes share one spec)

outline = index most often next to an empty dot (after a shadow is found; none if the text is one index);
outline size = most common outline run between empty and fill (x, y); shadow = edge index whose dots sit
≥ 90% at one offset (0..3, 0..3) from the other glyph dots; fill = the other indices; letters = 8-connected
fill parts; cap = tallest, x = most common letter height; baseline = most common letter bottom;
fill_rows = most common fill index per row (cap rows → baseline) = gradient; stem = most common horizontal
fill run; bar = most common vertical run through fill runs ≥ 2 stems long; slant = shear in 0.01 steps making
the column histogram sharpest (0 unless ≥ 5% sharper); spacing = most common fill-to-fill gap of neighbour
letters after unshearing, word_gap = median of gaps > 2·spacing+2; weight = area / half perimeter of the fill.
Spec: height = x or cap height (per family), xscale 2 on 704x224 (a dot is ~half a line wide on screen),
`stroke` = Korean stroke fitted to the original weight (candidates measured … +1 stem / +2 bar, a raised value
must keep one empty dot between skeleton lines 3 font px apart), `measured_stroke` kept.

### Rendering (styled.py)

1. Source: Galmuri14 skeleton when its 14-row Hangul needs no shrinking ((height − bar)/13 ≥ 1), else
   Galmuri11-Bold at its own 11 rows and weight, `xscale` dots per pixel.
2. Skeleton scale: each font pixel to (x·fx, y·fy), 4-neighbours (and diagonals with no 4-path) joined by
   lines → connected 1-dot skeleton at any factor.
3. Weight: stems grow right / bars grow up to `stroke`, never into the last empty dot between two strokes
   (diagonal touches allowed only inside one stroke) → dense syllables (뷁, 쀍) keep counters.
4. Layout by ink box + `spacing` (+ `word_gap` for a space); 5. shear `slant` dots/line;
6. fill index per row from `fill_rows` stretched over the Hangul body; outline ring; shadow under.
Unmapped character → `RenderError` / CLI exit 1, no output (no substitution).

## Families (data/styles)

| Family | Source block (screen, NBG, rect) | Height (basis) | Measured stem/bar → Korean | Slant | Gradient fill_rows (top→base) | Outline | Shadow | Spacing / word | Korean source |
|---|---|---|---|---:|---|---|---|---|---|
| `mode_item` | mode select NBG2, "1P MODE" (pal 2 sel) + "SURVIVAL MODE" (pal 3) | 23 (x; caps 31) | 4/1 → 4/2 | 0.25 | 2,2,3,3,4,4,4,5,5,5,6,6,6,6,7×9 | 8, 1x1 | none | 3 / 9 | Galmuri14 fy 1.615 |
| `records_item` | records NBG3, "1P MODE RECORDS" (pal 0) + "SURVIVAL MODE RECORDS" (pal 1) | 9 (x) | 4/1 → 4/1 | 0 | 1,2,3,4,6,7,7,7,7 | 8, 1x1 | none | 3 / 12 | Galmuri11-Bold 11 rows |
| `options_item` | options NBG0, "AUDIO" (pal 2) + "KEY CONFIG" (pal 1) | 10 (cap) | 2/1 → 2/1 | 0 | 2,3,3,4,4,4,5,5,5,5 | 6, 2x1 | none | 6 / 16 | Galmuri11-Bold |
| `heading_box` | team game type NBG3, "GAME TYPE" (pal 2) | 9 (cap) | 3/1 → 3/1 | 0 | 1,2,3,4,5,6,6,6,6 | 7, 1x1 | none | 4 / 12 | Galmuri11-Bold |
| `heading_italic` | char select NBG3, "SELECT YOUR FIGHTER" (pal 1) | 10 (cap) | 4/1 → 4/1 | 0.5 | 1,1,1,2,4,6,8,11,13,13 | 14, 1x1 | none | 5 / — | Galmuri11-Bold |
| `pause_line` | pause NBG2 (bg index 2 = box dither), line 1 (pal 13) + line 2 (pal 1) | 20 (cap) | 2/2 → 2/2 | 0 | 1 ×20 | 3, 2x2 | none | 2 / 9 | Galmuri14 fy 1.385 |
| `movename` | training move list NBG2, "Housui" (pal 12) + "Youzentai" (pal 13) | 15 (cap) | 2/2 → 2/2 | 0 | 1 ×15 | 2, 2x2 | none | 2 / — | Galmuri14 fy 1.0 |
| `screen_title` | mode select NBG2 title bar (bg index 15), "MODE SELECT" | 22 (cap) | 4/3 → 4/3 | 0 | 7 ×22 (flat) | none | none | 3 / 11 | Galmuri14 fy 1.462 |

No measured family has a separate shadow index (the dark lower edge seen on screen is the outline / last
gradient rows); shadow support is tested on synthetic data only.

Mean stroke width (area / half perimeter; `work/t3b/weight.py`, local), original block vs Korean sample:
mode_item 2.26 / 2.55, pause_line 1.69 / 1.83, movename 1.69 / 1.68, screen_title 3.07 / 2.99,
records_item 1.55 / 2.27, options_item 1.22 / 2.04, heading_box 1.54 / 2.34, heading_italic 1.57 / 2.04.

## Deviations from the measured style (facts)

- 224-line families (records, options, heading_box, heading_italic): Korean is **11 lines** (measured 9–10)
  and **heavier** (Galmuri11-Bold: 2 font-px stems = 4 dots, 2-line bars; measured stems 2–4 dots, bars 1).
  Shrinking Galmuri14 below 14 rows merges 뷁-class rows; thinning Galmuri11-Bold (Zhang-Suen, and a
  "drop the right dot of each run" un-bold) was tried and rejected: 호 reads as 코-like shapes, stems thin but
  bars stay 2 lines (local variant images, deleted). No regular 11-px Hangul font is in the repo.
- `mode_item` height basis is the small-cap height (23 = the "25-line" items incl. outline); capitals (31) are
  not imitated. `movename`/`pause_line` use cap height.
- Bars thicker than measured where the weight fit asked (mode_item 1 → 2): Hangul is mostly horizontal strokes,
  so 1-line bars read lighter than the Latin original.
- Growth stops one dot before another stroke, so stems in dense syllables can be thinner than `stroke`.
- Title bar on 704x224 screens (e.g. "OPTIONS") is anti-aliased (indices 2/3/4/7 on 9): not modelled.

## Comparison images (local only, never committed)

Script `work/t3b/compare.py` (local): decodes all NBGs from the state, clears the original text dots of each
block (pause dither / title bar refilled with the background index), draws the Korean `paint_style()` dots
into the same layer with the block's own palette (CRAOF + pattern palette + index), composites, crops.
Top = original, bottom = Korean; 2x zoom (704x224 crops also line-doubled for display aspect). VDP1 sprites
are not drawn; 8bpp backgrounds keep P2's known 8-dot shift. `*_screen.png` = whole screen, original over Korean.

| Family | Korean text | Image | sha256 prefix |
|---|---|---|---|
| mode_item | 1P 모드 / 서바이벌 모드 | `work/evidence/T3b/mode_item.png` | `c1e59b6effca6b40` |
| records_item | 1P 모드 기록 / 서바이벌 모드 기록 | `work/evidence/T3b/records_item.png` | `afbcba0ac9f37399` |
| options_item | 오디오 / 키 설정 | `work/evidence/T3b/options_item.png` | `7845a138e93f03ed` |
| heading_box | 게임 타입 | `work/evidence/T3b/heading_box.png` | `da4ea3ce0b87152e` |
| heading_italic | 파이터를 선택하세요 | `work/evidence/T3b/heading_italic.png` | `e1b0aedfdfab75c3` |
| pause_line | 게임으로 돌아가기 / 선택 화면으로 나가기 | `work/evidence/T3b/pause_line.png` | `be259c593067c31f` |
| movename | 호우스이 뷁쀍 / 요우젠타이 | `work/evidence/T3b/movename.png` | `cb24c4f0e68bee8e` |
| screen_title | 모드 선택 | `work/evidence/T3b/screen_title.png` | `d08c7a14c934e7df` |

Model visual check (not the human review): every sample reads; gradient, outline, slant and size follow
the original block; 뷁쀍 stay legible at movename size.

## Done criteria

| Criterion | Evidence | Result |
|---|---|---|
| Analyzer measures height, stroke, slant, row palette use, outline, shadow, spacing | `style_analyze.py`, `TestMeasure` (synthetic, incl. shadow 9 at (1,1), slant 0.5, dither background) | PASS |
| Specs for mode select (normal/selected), options/char-select 704x240, pause, move names, others | 8 files in `data/styles/` from `style_families.py` (exit 0) | PASS |
| Renderer: scaled height, weight, shear, row gradient, outline, shadow; fails on unmapped glyph | `styled.py`, `render.py --style`; `TestStyled`, `TestSpecs.test_cli_style` (U+1F600 → exit 1, no `.cel`) | PASS |
| Side-by-side images on the real background per family | table above | PASS (human review pending) |
| Synthetic tests for the style mapping | `tests/test_font_style.py` 19 tests | PASS |

## Commands

| Command | Exit | Result |
|---|---:|---|
| `nice -n 15 .venv/bin/python tools/font/style_families.py --states work/states` | 0 | 8 specs written |
| `nice -n 15 .venv/bin/python work/t3b/compare.py work/states work/evidence/T3b` | 0 | 8 families, 16 images |
| `.venv/bin/python tools/font/render.py --style data/styles/mode_item.toml --text '서바이벌 모드' --out work/tmp/x` | 0 | `render: mode_item 20x4 cells, 64 tiles` |
| `.venv/bin/python -m unittest tests.test_font_style` | 0 | `Ran 19 tests` `OK` |
| `.venv/bin/python -m unittest discover -s tests` | 0 | `Ran 105 tests` `OK` |

sha256 prefixes: `style_analyze.py` `d7d443857073ffc2`, `styled.py` `40f3c9a1f168d7e1`,
`style_families.py` `c83d2380ab1717ba`, `render.py` `82e3481f51d3028d`.

## Open

- Human review of the comparison images (style match, legibility).
- Families seen but not specified: "PRESS START FOR OPTIONS" hint (char select), key-config labels (352x224),
  pause HUD ("STAGE 1"), anti-aliased 704x224 title bar.
- Tile cost grows with the larger styled glyphs (e.g. 서바이벌 모드 = 64 tiles vs the 28 spare cels of P2's
  VS item); budgets stay with T4/C1.
