#!/usr/bin/env python3
"""Run the gate G2 scenario (tools/hires/g2.json) on one disc with tools/run/runner.py.

usage: run.py --disc CUE --out DIR [--offset N] [--align]
  --offset N  the disc reaches each fight state N frames after the original disc (negative = earlier);
              every press and savestate frame from g2.json "fight_entry" on is shifted by N
  --align     instead of the measurement states, save the states around each stage's alignment frame
              (original frame pause - align_before_pause, shifted by -8..+8) for measure.py align

Writes DIR/<stage>/ (runner output: sNNNNNN.state, fNNNNNN_WxH.png, result.json) and DIR/run.json
({offset, align}). Needs $FMM_CORE and $FMM_SYSTEM like runner.py. Exit 1 if any runner run fails."""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, '..', 'run', 'runner.py')
ALIGN_SEARCH = 8


def load(path=os.path.join(HERE, 'g2.json')):
    with open(path) as f:
        return json.load(f)


def shift(frame, g2, offset):
    return frame + offset if frame >= g2['fight_entry'] else frame


def stage_frames(g2, st):
    """Original frames whose savestates measure.py needs for a pause stage."""
    entry = st['pause'] + g2['pause_entry_delay']
    frames = [st['pause'] - g2['align_before_pause']]
    for f in g2['pause_fields'] + [g2['still_field']]:
        frames += [entry + f, entry + f + 1]
    return frames


def scenarios(g2, offset, align):
    """{name: runner scenario dict} for every stage plus the moving-scene run."""
    out = {}
    for name, st in g2['stages'].items():
        presses = st['presses'] + [[st['pause'], st['pause'] + 12, 3]]
        if align:
            base = shift(st['pause'] - g2['align_before_pause'], g2, offset)
            states = list(range(base - ALIGN_SEARCH, base + ALIGN_SEARCH + 1))
        else:
            states = [shift(f, g2, offset) for f in stage_frames(g2, st)]
        out[name] = {'presses': presses, 'states': states, 'shots': {}}
    if not align:
        mv = g2['moving']
        first, count = mv['comb_frames']
        states = [f + d for f, _ in mv['scenes'].values() for d in (0, 1)]
        out['moving'] = {'presses': g2['stages'][mv['stage']]['presses'],
                         'states': [shift(f, g2, offset) for f in states],
                         'shots': {str(shift(first + i, g2, offset)): None for i in range(count)}}
    for sc in out.values():
        sc['presses'] = [[shift(a, g2, offset), shift(b, g2, offset), k] for a, b, k in sc['presses']]
        sc['end'] = max(sc['states'] + [int(k) for k in sc['shots']])
    return out


def main():
    ap = argparse.ArgumentParser(description='Run the G2 scenario on one disc.')
    ap.add_argument('--disc', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--offset', type=int, default=0)
    ap.add_argument('--align', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, 'run.json'), 'w') as f:
        json.dump({'disc': os.path.abspath(a.disc), 'offset': a.offset, 'align': a.align}, f)
    for name, sc in scenarios(load(), a.offset, a.align).items():
        d = os.path.join(a.out, name)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, 'scenario.json')
        with open(path, 'w') as f:
            json.dump(sc, f)
        r = subprocess.run([sys.executable, RUNNER, '--disc', a.disc, '--scenario', path, '--out', d],
                           stdout=subprocess.DEVNULL)
        if r.returncode:
            sys.exit(f'run: runner failed for {name}')
        print(f'{name}: {len(sc["states"])} states, {len(sc["shots"])} shots')


if __name__ == '__main__':
    main()
