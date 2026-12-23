#!/usr/bin/env python3
"""Prove that opening the pause command list leaves no trace: every scenario is run with and without the list.

usage: check_modes.py --disc CUE --out DIR [--jobs 2] [NAME ...]      (default: every scenarios/*.json)
Scenario keys (frames as in pcrun.py):
  presses / presses2  pad windows of both runs; the control run gets only these
  list / list2        the extra presses of the run that opens, pages and closes the list
  look                shots of the open list (only in the list run, for the eye)
  same                shots that must be identical in both runs
  counter             [[first, last]] frame ranges where the game's frame counter 0x0606E7B8 and random number
                      0x060FFF3C must be identical in every frame
Writes OUT/<name>_list and OUT/<name>_control (pcrun output); exit 1 on any difference."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
STATE = [[0x0606E7B8, 4], [0x060FFF3C, 4]]


def run(disc, out, name, kind):
    s = json.loads((HERE / 'scenarios' / f'{name}.json').read_text())
    extra = kind == 'list'
    d = out / f'{name}_{kind}'
    d.mkdir(parents=True, exist_ok=True)
    scenario = {'end': s['end'],
                'presses': s['presses'] + (s['list'] if extra else []),
                'presses2': s.get('presses2', []) + (s.get('list2', []) if extra else []),
                'shots': {str(n): None for n in s['same'] + (s['look'] if extra else [])},
                'peek': {str(n): STATE for a, b in s['counter'] for n in range(a, b + 1)}}
    (d / 'scenario.json').write_text(json.dumps(scenario))
    with open(d / 'run.log', 'w') as log:
        subprocess.run(['nice', '-n', '15', sys.executable, str(HERE / 'pcrun.py'), '--disc', disc, '--scenario',
                        str(d / 'scenario.json'), '--out', str(d)], stdout=log, stderr=subprocess.STDOUT)
    result = json.loads((d / 'result.json').read_text())
    if result['error']:
        raise RuntimeError(f"{name} {kind}: {result['error']}")
    return s, {x['frame']: x['sha256'] for x in result['shots']}, result['peeks']


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--disc', required=True)
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('names', nargs='*')
    a = ap.parse_args()
    names = a.names or sorted(p.stem for p in (HERE / 'scenarios').glob('*.json'))
    with ThreadPoolExecutor(a.jobs) as pool:
        runs = {(n, k): pool.submit(run, a.disc, a.out, n, k) for n in names for k in ('list', 'control')}
    bad = 0
    for n in names:
        s, shots, state = runs[n, 'list'].result()
        _, shots0, state0 = runs[n, 'control'].result()
        diff = [f for f in s['same'] if shots.get(f) is None or shots.get(f) != shots0.get(f)]
        frames = [f for f in state0 if state.get(f) != state0[f]]
        bad += bool(diff or frames or not state0)
        print(f"{n}: shots {len(s['same']) - len(diff)}/{len(s['same'])} equal"
              f"{' (differ: ' + str(diff) + ')' if diff else ''}, counter+random {len(state0) - len(frames)}/{len(state0)}"
              f" frames equal{' (first ' + frames[0] + ')' if frames else ''}")
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
