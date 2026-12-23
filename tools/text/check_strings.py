#!/usr/bin/env python3
"""Check text/glossary.csv and text/strings/*.csv (plan section 5, build checks 1-3).

usage: check_strings.py [--root DIR] [--measure]     exit 1 on any error; --measure prints the rendered size of every row

  0 structure  headers, states, numbers; every `found` catalog block (move list G-ML/G-MC excepted) has rows
               in the file of one of its screens, no other block has any
  1 glossary   each term once; a term in source_text (longest match first, whole words, any case) has its ko in ko;
               equal source_text = equal ko; no Latin words left in ko except KEEP
  2 limits     every line of ko rendered with tools/font/render.py fits max_cells x rows map cells, and ko has
               at most `lines` lines; a limit above the original map (`orig`) needs a note starting "LAYOUT:"
  3 glyphs     every character exists in the font of the row's style

strings columns: block_id, map (`chunk:offset` of the map stream, `font`, `exe` or `sel` = SEL_DATA.DAT), source_text, ko, state,
max_cells, lines, rows (cell rows per line), orig (WxH cells of the original map or font slot),
zoom (screen dots per cel dot in x), style, note. A line break in source_text/ko is written \\n.
style: a data/styles family, `menu_hi` (render.py profile) or `keep` (original cels stay, ko = source_text)."""
import argparse
import csv
import functools
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GLOSSARY = ['term_id', 'source', 'ko', 'category', 'status', 'alt', 'basis', 'note']
STRINGS = ['block_id', 'map', 'source_text', 'ko', 'state', 'max_cells', 'lines', 'rows', 'orig', 'zoom', 'style', 'note']
CATEGORIES = {'character', 'move', 'mode', 'menu', 'system', 'stage'}
KEEP = {'P', 'CPU', 'VS', 'BGM', 'VF', 'FV', 'AB'}      # 1P/2P, CPU, VS mark, sound term, game-title marks
CELL = 8


def load_styled():
    """tools/font/styled.py, loaded once (render.py --style reloads it and its fonts on every call)."""
    spec = importlib.util.spec_from_file_location('styled', ROOT / 'tools/font/styled.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


styled = load_styled()
render = styled.render


def read_csv(path, header, errors):
    with open(path, encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != header:
            errors.append(f'{path.name}: header {reader.fieldnames}, expected {header}')
            return []
        return list(reader)


def check_glossary(rows, errors):
    """Validate the glossary; returns {casefolded source: ko} of the terms in force."""
    terms, ids = {}, set()
    for r in rows:
        where = f'glossary {r["term_id"]}'
        if r['term_id'] in ids:
            errors.append(f'{where}: duplicate term_id')
        ids.add(r['term_id'])
        if r['category'] not in CATEGORIES or r['status'] not in ('draft', 'approved', 'rejected'):
            errors.append(f'{where}: bad category or status')
        if not (r['source'] and r['ko'] and r['basis']):
            errors.append(f'{where}: empty source, ko or basis')
        if r['status'] == 'rejected':
            continue
        if r['source'].casefold() in terms:
            errors.append(f'{where}: source {r["source"]!r} listed twice')
        terms[r['source'].casefold()] = r['ko']
    return terms


def term_pattern(terms):
    """One regex of all terms, longest first, so a long term hides the shorter ones inside it."""
    alternatives = '|'.join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.compile(rf'(?<![a-z0-9])(?:{alternatives})(?![a-z0-9])') if terms else None


def check_terms(where, row, terms, pattern, errors):
    if pattern:
        for m in pattern.finditer(row['source_text'].casefold()):
            if terms[m.group()] not in row['ko']:
                errors.append(f'{where}: term {m.group()!r} must be {terms[m.group()]!r}')
    for word in re.findall(r'[A-Za-z]{2,}|(?<=\d)[A-Za-z]', row['ko'].replace('\\n', ' ')):
        if word not in KEEP:
            errors.append(f'{where}: untranslated {word!r}')


@functools.cache
def ink_size(text, style):
    """(width, height) in dots of the painted text; the height without outline and shadow, which a map edge may cut."""
    if style == 'menu_hi':
        cels, cmap = render.render(text, style, fg=1, outline=2)
    else:
        cels, cmap, info = styled.render_style(text, styled.load_style(ROOT / f'data/styles/{style}.toml'))
    dots = [(cx * CELL + i % CELL, cy * CELL + i // CELL) for cy, line in enumerate(cmap)
            for cx, c in enumerate(line) for i, v in enumerate(cels[c]) if v]
    xs, ys = [x for x, _ in dots], [y for _, y in dots]
    height = max(ys) - min(ys) + 1 if style == 'menu_hi' else info['body']
    return max(xs) - min(xs) + 1, height


def check_fit(where, row, errors, measured):
    max_cells, lines, rows, zoom = (int(row[k]) for k in ('max_cells', 'lines', 'rows', 'zoom'))
    orig_w, orig_h = map(int, row['orig'].split('x'))
    if (max_cells > orig_w or lines * rows > orig_h) and not row['note'].startswith('LAYOUT:'):
        errors.append(f'{where}: limit above the original {row["orig"]} cells without a LAYOUT: note')
    ko_lines = row['ko'].split('\\n')
    if len(ko_lines) > lines:
        errors.append(f'{where}: {len(ko_lines)} lines, limit {lines}')
    for text in ko_lines:
        try:
            w, h = ink_size(text, row['style'])
        except (render.RenderError, OSError) as e:
            errors.append(f'{where}: {e}')
            continue
        cells, cell_rows = -(-w // (CELL * zoom)), -(-h // CELL)
        measured.append(f'{where}: {text} {cells}x{cell_rows} of {max_cells}x{rows}')
        if cells > max_cells or cell_rows > rows:
            errors.append(f'{where}: {text!r} needs {cells}x{cell_rows} cells, limit {max_cells}x{rows}')


def check_coverage(catalog, seen, errors):
    """Every translatable catalog block has rows, in a file of its own screens, and nothing else has."""
    wanted = {r['block_id']: set(r['screen'].split('|')) for r in catalog
              if r['catalog_state'] in ('found', 'laid_out', 'verified') and not r['block_id'].startswith(('G-ML-', 'G-MC-'))}
    for block in wanted.keys() - seen.keys():
        errors.append(f'{block}: found in the catalog, no strings row')
    for block, screens in seen.items():
        if block not in wanted:
            errors.append(f'{block}: not a translatable catalog block')
        elif not screens <= wanted[block]:
            errors.append(f'{block}: in {sorted(screens)}, catalog screens {sorted(wanted[block])}')


def check(root):
    """(errors, measured lines, counts) for the text/ tree under root."""
    errors, measured, seen, same, keys = [], [], {}, {}, set()
    terms = check_glossary(read_csv(root / 'text/glossary.csv', GLOSSARY, errors), errors)
    pattern = term_pattern(terms)
    counts = {'terms': len(terms), 'rows': 0, 'not approved': 0, 'layout': 0}
    for path in sorted((root / 'text/strings').glob('*.csv')):
        for row in read_csv(path, STRINGS, errors):
            where = f'{path.stem} {row["block_id"]} {row["map"]} {row["source_text"]!r}'
            counts['rows'] += 1
            counts['not approved'] += row['state'] != 'approved'
            counts['layout'] += row['note'].startswith('LAYOUT:')
            seen.setdefault(row['block_id'], set()).add(path.stem)
            key = (row['block_id'], row['map'], row['source_text'])
            if key in keys:
                errors.append(f'{where}: duplicate row')
            keys.add(key)
            if row['state'] not in ('draft', 'reviewed', 'approved') or not row['source_text'] or not row['ko']:
                errors.append(f'{where}: bad state or empty text')
                continue
            if row['style'] == 'keep':
                if row['ko'] != row['source_text']:
                    errors.append(f'{where}: keep row with a different ko')
                continue
            first = same.setdefault(row['source_text'].casefold(), row['ko'])
            if first != row['ko']:
                errors.append(f'{where}: {row["ko"]!r}, but {first!r} elsewhere')
            check_terms(where, row, terms, pattern, errors)
            if not (all(re.fullmatch(r'[1-9]\d*', row[k]) for k in ('max_cells', 'lines', 'rows', 'zoom'))
                    and re.fullmatch(r'\d+x\d+', row['orig'])):
                errors.append(f'{where}: bad max_cells, lines, rows, zoom or orig')
                continue
            check_fit(where, row, errors, measured)
    with open(root / 'text/catalog.csv', encoding='utf-8', newline='') as f:
        check_coverage(csv.DictReader(f), seen, errors)
    return errors, measured, counts


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--measure', action='store_true')
    a = p.parse_args()
    errors, measured, counts = check(a.root)
    if a.measure:
        print('\n'.join(measured))
    for e in errors:
        print(f'ERROR {e}', file=sys.stderr)
    print(f'check_strings: {counts["terms"]} terms, {counts["rows"]} rows, {counts["layout"]} need a layout change, '
          f'{len(errors)} errors' + (f'; development build only ({counts["not approved"]} rows not approved)'
                                     if counts['not approved'] else ''))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
