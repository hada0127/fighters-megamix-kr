# font/

Bitmap fonts used by `tools/font/render.py` to draw Korean text as VDP2 cels.

| File | Used by profile | sha256 |
|---|---|---|
| `Galmuri14.bdf` | `menu_hi`, `movename` | `316afc1e7b48abf3bbd261b572148610a5fcad9da8e96a7c9de7e910af973bf4` |
| `Galmuri11-Bold.bdf` | `menu_lo` | `a206ee58122d22e71d5691d353933650828b94364d1a427e6380557753195352` |
| `Galmuri11.bdf` | `data/styles` of the 224-line screens (`font =`) | `98716d08aa5762e6ce440d5a757d107cb5d3f32a53861878be06c00aacc23304` |
| `Galmuri7.bdf` | `tiny_*` styles of one-row (8-line) maps | `0ec6b8707e8c47d85995b5b2b507180aed7bcc724792fe5477e998d41f8b075f` |
| `Galmuri11-Condensed.bdf` | `system_glyph` (8-dot letters of the options screens) | `5adbdedb3d118e99cc7e114b746b3cf6f6a46a4642e0ff215d6a431e55901995` |
| `LICENSE` | — (OFL-1.1 text, `LICENSE.txt` from the release) | `86a3ee9495f942f0243f18c103da9faca27adb88142613edb8bb852e56c892c1` |

## Provenance
- Font: Galmuri by Lee Minseo (quiple), https://github.com/quiple/galmuri
- Release: v2.40.4 (published 2026-07-12), `FONT_VERSION "2.404"` in the BDF headers
- Downloaded 2026-12-23 from https://github.com/quiple/galmuri/releases/download/v2.40.4/Galmuri-v2.40.4.zip
  (zip sha256 `c8b3d9861a62ae73c8b1178091401cd79994812437ef386413f6dd54856e60e7`)
- The files above are copied from the zip unchanged (`LICENSE.txt` renamed to `LICENSE`); the other
  sizes and formats in the zip are not kept.

## License
SIL Open Font License 1.1 (see `LICENSE`). Copyright (c) 2019–2025 Lee Minseo. The fonts are bundled
unmodified with this project's tools; rendered cel bitmaps built from them go into the patch.
