#!/usr/bin/env python3
"""Re-measure every style family into data/styles/ with style_analyze.py.

usage: style_families.py --states DIR [--only FAMILY]

DIR holds the original-disc savestates (local, never committed; docs/qa/T3b.md lists their source
and sha256). Block rects are VDP2 display dots, end exclusive, one line of original text each."""
import argparse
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--states', required=True)
    ap.add_argument('--only')
    a = ap.parse_args()
    for family, (basis, background, blocks) in FAMILIES.items():
        if a.only and family != a.only:
            continue
        cmd = [sys.executable, os.path.join(ROOT, 'tools', 'font', 'style_analyze.py'), '--family', family,
               '--height-basis', basis, '--out', os.path.join(ROOT, 'data', 'styles', family + '.toml')]
        cmd += [f'--background={b}' for b in background]
        for state, layer, rect, label in blocks:
            cmd += ['--block', f'{os.path.join(a.states, state)}.state:{layer}:{",".join(map(str, rect))}:{label}']
        if subprocess.run(cmd).returncode:
            sys.exit(f'style_families: {family} failed')


if __name__ == '__main__':
    main()
