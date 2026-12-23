# textpoc — TEMPORARY (task P2 PoC, remove when T3/T4 land)

Not a product component. Kept only so the P2 evidence in `docs/qa/P2.md` can be reproduced.

- `make_writes.py` writes `writes.toml` (git-ignored) that puts a Korean test word on the mode-select
  "VS MODE" item. It needs a local font file (never committed) and `data/fmm_pointers.csv` +
  `data/fmm_limits.toml` (task A1) at build time. Without `writes.toml` the default `build.py` ignores
  this folder.
- `roundtrip_screen.py`, `diffbox.py`, `scenarios/*.json`: evidence helpers for P2 done criteria 1 and 2,
  and the move-list scroll capture for G6.
