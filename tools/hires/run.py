#!/usr/bin/env python3
"""Run the gate G2 scenario (tools/hires/g2.json) on one disc with tools/run/runner.py.

usage: run.py --disc CUE --out DIR [--offsets JSON] [--align]
  --offsets   file {stage: N, "moving:<scene>": N} (measure.py align output): the disc reaches that
              stage's fight states N frames after the original disc (negative = earlier); every press
              and savestate frame from g2.json "fight_entry" on is shifted by N. The offset changes during
              a fight, so each moving scene ("replay", "lose_pose", "comb" = the
              comb_frames shots) has its own N; the moving run's presses use its stage's N.
  --align     instead of the measurement states, save the states around each alignment frame (-8..+8):
              per stage the original frame pause - align_before_pause, per moving scene its frame

Writes DIR/<stage>/ (runner output: sNNNNNN.state, fNNNNNN_WxH.png, result.json) and DIR/run.json
({offsets, align}). Needs $FMM_CORE and $FMM_SYSTEM like runner.py. Exit 1 if any runner run fails."""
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


def scenarios(g2, offsets, align):
    """{name: runner scenario dict} for every stage plus the moving-scene run."""
    out = {}
    for name, st in g2['stages'].items():
        offset = offsets.get(name, 0)
        presses = [[shift(a, g2, offset), shift(b, g2, offset), k]
                   for a, b, k in st['presses'] + [[st['pause'], st['pause'] + 12, 3]]]
        if align:
            base = shift(st['pause'] - g2['align_before_pause'], g2, offset)
            states = list(range(base - ALIGN_SEARCH, base + ALIGN_SEARCH + 1))
        else:
            states = [shift(f, g2, offset) for f in stage_frames(g2, st)]
        out[name] = {'presses': presses, 'states': states, 'shots': {}}
    mv = g2['moving']
    first, count = mv['comb_frames']
    targets = {name: f for name, (f, _) in mv['scenes'].items()} | {'comb': first}
    presses = [[shift(a, g2, offsets.get(mv['stage'], 0)), shift(b, g2, offsets.get(mv['stage'], 0)), k]
               for a, b, k in g2['stages'][mv['stage']]['presses']]
    if align:
        states = [f + d for f in targets.values() for d in range(-ALIGN_SEARCH, ALIGN_SEARCH + 1)]
        out['moving'] = {'presses': presses, 'states': states, 'shots': {}}
    else:
        off = {k: offsets.get(f'moving:{k}', 0) for k in targets}
        states = [shift(f + d, g2, off[name]) for name, (f, _) in mv['scenes'].items() for d in (0, 1)]
        out['moving'] = {'presses': presses, 'states': states,
                         'shots': {str(shift(first + i, g2, off['comb'])): None for i in range(count)}}
    for sc in out.values():
        sc['end'] = max(sc['states'] + [int(k) for k in sc['shots']])
    return out


def main():
    ap = argparse.ArgumentParser(description='Run the G2 scenario on one disc.')
    ap.add_argument('--disc', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--offsets')
    ap.add_argument('--align', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    offsets = {}
    if a.offsets:
        with open(a.offsets) as f:
            offsets = json.load(f)
    with open(os.path.join(a.out, 'run.json'), 'w') as f:
        json.dump({'disc': os.path.abspath(a.disc), 'offsets': offsets, 'align': a.align}, f)
    for name, sc in scenarios(load(), offsets, a.align).items():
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
