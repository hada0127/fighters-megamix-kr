#!/usr/bin/env python3
"""Check text/movelist/*.csv against the game's own move data and the Korean term table.

usage: check_movelist.py [--exe 1ST_READ.DAT] [--fmm DIR] [--text DIR] [--style TOML]

Checks (any failure is printed and the exit code is 1):
  - one CSV per character that has a list in the game; row count, move_id and input tokens equal the game's
  - ko_name = source_name with every word replaced from movelist_terms.csv (hyphens dropped)
  - the same condition note always has the same Korean; condition and condition_ko are filled together
  - source and state hold allowed values
  - every character has a glyph and the rendered text fits (names 44 cells, conditions 64 cells)
Also prints, per character, the widest name and the distinct name tiles (information only)."""
import argparse
import csv
import importlib.util
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
FIELDS = ['move_id', 'source_name', 'ko_name', 'input', 'condition', 'condition_ko', 'source', 'state']
TERM_FIELDS = ['term', 'ko', 'lang', 'basis', 'note']
WORD = re.compile(r"[A-Za-z']+")
NAME_CELLS, COND_CELLS = 44, 64


def load(name, path):
    sys.path.insert(0, str(path.parent))    # styled.py imports its sibling render.py
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def slug(name):
    """File name and move_id prefix of a character: 'B.M.' -> 'bm'."""
    return re.sub(r'[^a-z0-9]', '', name.lower())


def read_csv(path, fields):
    with open(path, encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != fields:
            raise ValueError(f'{path}: header {reader.fieldnames}, expected {fields}')
        return list(reader)


def read_terms(path):
    rows = read_csv(path, TERM_FIELDS)
    terms = {r['term']: r['ko'] for r in rows}
    if len(terms) != len(rows):
        raise ValueError(f'{path}: duplicate term')
    return terms


def korean(source_name, terms):
    """The only accepted Korean for a move name; KeyError on a word missing from the table."""
    return WORD.sub(lambda m: terms[m[0]], source_name).replace('-', '')


def check_game(char, rows, inputs):
    """Rows of one character against the game's input strings (one bytes object per move)."""
    errors = []
    if len(rows) != len(inputs):
        errors.append(f'{char}: {len(rows)} rows, the game has {len(inputs)} moves')
    for k, (row, raw) in enumerate(zip(rows, inputs)):
        if row['move_id'] != f'{char}-{k:03d}':
            errors.append(f'{char} row {k}: move_id {row["move_id"]!r}')
        if row['input'] != raw.hex(' '):
            errors.append(f'{row["move_id"]}: input {row["input"]!r}, game {raw.hex(" ")!r}')
    return errors


def check_text(rows, terms, conditions):
    """Term table, condition pairs and fixed values. conditions: {source: (ko, move_id)}, filled here."""
    errors = []
    for r in rows:
        mid = r['move_id']
        try:
            want = korean(r['source_name'], terms)
            if r['ko_name'] != want or not want:
                errors.append(f'{mid}: ko_name {r["ko_name"]!r}, terms give {want!r}')
        except KeyError as e:
            errors.append(f'{mid}: word {e} not in movelist_terms.csv')
        if bool(r['condition']) != bool(r['condition_ko']):
            errors.append(f'{mid}: condition and condition_ko must be filled together')
        ko, first = conditions.setdefault(r['condition'], (r['condition_ko'], mid))
        if ko != r['condition_ko']:
            errors.append(f'{mid}: condition_ko {r["condition_ko"]!r}, {first} has {ko!r}')
        if r['source'] not in ('game', 'manual') or r['state'] not in ('draft', 'reviewed', 'approved'):
            errors.append(f'{mid}: source {r["source"]!r} state {r["state"]!r}')
    return errors


def check_render(rows, render):
    """render(text, max_cells) -> (cels, map), raises ValueError. Returns (errors, widest, tile count)."""
    errors, tiles, widest = [], set(), 0
    for r in rows:
        for text, limit in ((r['ko_name'], NAME_CELLS), (r['condition_ko'], COND_CELLS)):
            if not text:
                continue
            try:
                cels, cmap = render(text, limit)
            except ValueError as e:
                errors.append(f'{r["move_id"]}: {text!r}: {e}')
                continue
            if limit == NAME_CELLS:
                tiles.update(map(tuple, cels))
                widest = max(widest, len(cmap[0]))
    return errors, widest, len(tiles)


def styled_renderer(style_path):
    styled = load('styled', ROOT / 'tools/font/styled.py')
    style = styled.load_style(style_path)
    cache = {}

    def render(text, max_cells):
        if (text, max_cells) not in cache:
            try:
                cache[text, max_cells] = styled.render_style(text, style, max_cells)[:2]
            except styled.RenderError as e:
                raise ValueError(e) from e
        return cache[text, max_cells]
    return render


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--exe', type=Path, default=ROOT / 'work/files/1ST_READ.DAT')
    ap.add_argument('--fmm', type=Path, default=ROOT / 'work/fmm')
    ap.add_argument('--text', type=Path, default=ROOT / 'text')
    ap.add_argument('--style', type=Path, default=ROOT / 'data/styles/movename.toml')
    a = ap.parse_args()
    movelist = load('movelist', ROOT / 'tools/pausecmd/movelist.py')
    exe, render = a.exe.read_bytes(), styled_renderer(str(a.style))
    errors, conditions, total, known = [], {}, 0, set()
    terms = read_terms(a.text / 'movelist_terms.csv')
    print('char       moves widest_cells distinct_name_tiles')
    for c, name in enumerate(movelist.FIGHTERS):
        game = movelist.character(exe, a.fmm, c)
        if game['chunk'] is None:
            continue
        char = slug(name)
        known.add(f'{char}.csv')
        path = a.text / 'movelist' / f'{char}.csv'
        if not path.exists():
            errors.append(f'{char}: {path} missing')
            continue
        rows = read_csv(path, FIELDS)
        errors += check_game(char, rows, game['inputs']) + check_text(rows, terms, conditions)
        bad, widest, tiles = check_render(rows, render)
        errors += bad
        total += len(rows)
        print(f'{char:<10} {len(rows):5d} {widest:12d} {tiles:19d}')
    errors += [f'{p.name}: no such character in the game data'
               for p in sorted((a.text / 'movelist').glob('*.csv')) if p.name not in known]
    for e in errors:
        print('ERROR', e, file=sys.stderr)
    print(f'{total} moves, {len(terms)} terms, {len(errors)} errors')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
