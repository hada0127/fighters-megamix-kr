#!/usr/bin/env python3
"""Re-measure every style family into data/styles/ with style_analyze.py.

usage: style_families.py --states DIR [--files DIR] [--only FAMILY]

--states holds the original-disc savestates (local, never committed; docs/qa/T3b.md lists their source and sha256),
--files the extracted disc files. STATE rects are VDP2 display dots, MAP rects are map dots; end exclusive, one line
of original text each. FIXED holds the render values that are chosen, not measured: the Hangul source font and size."""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
SWOOSH = [9, 10, 11, 12, 13, 14]        # mode-select item swoosh indices share the text layer

# family: (height basis, background indices, [(state, layer, rect, label)])
FAMILIES = {
    'mode_item': ('x', SWOOSH, [('mode_select', 2, (180, 94, 345, 131), 'selected'),
                                ('mode_select', 2, (180, 142, 476, 179), 'normal')]),
    'records_item': ('x', [], [('records', 3, (150, 80, 444, 96), 'selected'),
                               ('records', 3, (152, 120, 568, 136), 'normal')]),
    'options_item': ('cap', [], [('options', 0, (76, 50, 162, 66), 'selected'),
                                 ('options', 0, (76, 66, 242, 82), 'normal')]),
    'heading_box': ('cap', [], [('team_select', 3, (276, 51, 446, 66), 'heading')]),
    'heading_italic': ('cap', [], [('char_select', 3, (156, 24, 545, 40), 'heading')]),
    'pause_line': ('cap', [2], [('pause', 2, (210, 150, 462, 182), 'selected'),
                                ('pause', 2, (210, 206, 510, 234), 'normal')]),
    'screen_title': ('cap', [15], [('mode_select', 2, (240, 10, 470, 38), 'title')]),
    'movename': ('cap', [], [('training_moves', 2, (84, 38, 300, 61), 'normal'),
                             ('training_moves', 2, (92, 110, 228, 133), 'selected')]),
}



def galmuri(rows, stem):
    """Hangul from the 1-dot font of that many rows, at its own height, with stems of the measured width."""
    return {'font': f'Galmuri{rows}.bdf', 'body': rows, 'stroke': [stem, 1]}


# families measured on a map of a catalog block: (screen, height basis, background, [(block, map, rect, label)])
MAP_FAMILIES = {
    'mode_item_small': ('704x448', 'x', SWOOSH, [('G-341-9124', 15738, (24, 8, 144, 36), 'Records')]),
}

FIXED = {
    # the words are shorter than the English ones: the whole word gets the size of the original initial
    'mode_item': {'font': 'Galmuri14.bdf', 'body': 30, 'stroke': [4, 3], 'spacing': 4, 'word_gap': 13},
    'mode_item_small': {'font': 'Galmuri14.bdf', 'body': 24, 'stroke': [4, 2]},
    'records_item': {**galmuri(11, 3), 'spacing': 2, 'word_gap': 10}, 'heading_box': galmuri(11, 3), 'heading_italic': galmuri(11, 4),
    'options_item': galmuri(11, 2),
}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--states', required=True)
    ap.add_argument('--files', default=os.path.join(os.environ.get('FMM_WORK', 'work'), 'files'))
    ap.add_argument('--only', action='append')
    a = ap.parse_args()
    jobs = {}
    for family, (basis, background, blocks) in FAMILIES.items():
        jobs[family] = [f'--height-basis={basis}'] + [f'--background={b}' for b in background]
        for state, layer, rect, label in blocks:
            jobs[family] += ['--block', f'{os.path.join(a.states, state)}.state:{layer}:{",".join(map(str, rect))}:{label}']
    for family, (screen, basis, background, blocks) in MAP_FAMILIES.items():
        jobs[family] = ['--files', a.files, '--screen', screen, f'--height-basis={basis}']
        jobs[family] += [f'--background={b}' for b in background]
        for block, offset, rect, label in blocks:
            jobs[family] += ['--map', f'{block}:{offset}:{",".join(map(str, rect))}:{label}']
    for family, args in jobs.items():
        if a.only and family not in a.only:
            continue
        fixed = [x for k, v in FIXED.get(family, {}).items() for x in ('--set', f'{k} = {json.dumps(v)}')]
        cmd = [sys.executable, os.path.join(ROOT, 'tools', 'font', 'style_analyze.py'), '--family', family,
               '--out', os.path.join(ROOT, 'data', 'styles', family + '.toml'), *args, *fixed]
        if subprocess.run(cmd).returncode:
            sys.exit(f'style_families: {family} failed')


if __name__ == '__main__':
    main()
