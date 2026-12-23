#!/usr/bin/env python3
"""Gate G2 measurements (task P1) on savestates written by tools/hires/run.py.

usage:
  measure.py align ORIG_DIR ALIGN_DIR OUT.json frame offset of the patched disc per stage and moving
                                               scene -> {stage: N, "moving:<scene>": N} (exit 1 if a
                                               stage has no single matching frame or a scene none)
  measure.py baseline ORIG_DIR OUT.json        thresholds from the original disc only
  measure.py check ORIG_DIR PATCH_DIR BASE.json [OUT.json]
                                               G2 criteria 1-3 on the patched disc; exit 1 if any fails

Framebuffers are VDP1 buffers in 224-row units (FB row y). A double-interlace field of parity p holds
448-line row 2y+p in FB row y; the weave W interleaves the DIL=0 and DIL=1 fields.
Pixel classes: "object" = RGB pixel (bit 15) with R+G+B >= 12 of 93 (characters, not the black clear
colour, palette-mode fences or dark shadows). Every compared original/patched pair must have the same
game state: equal VDP1 command X coordinates (the Y projection never changes X)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mstate import State  # noqa: E402
import run  # noqa: E402

ROWS = 224


def obj(p):
    return bool(p & 0x8000) and (p & 31) + (p >> 5 & 31) + (p >> 10 & 31) >= 12


def chans(p):
    return (p & 31, p >> 5 & 31, p >> 10 & 31)


def state(d, frame):
    return State(os.path.join(d, f's{frame:06d}.state'))


def box_px(box):
    x0, y0, x1, y1 = box
    return [(x, y) for y in range(y0, y1) for x in range(x0, x1)]


def diff_rate(a, b, box):
    """Fraction of box pixels where row images a and b differ."""
    px = box_px(box)
    return sum(a[y][x] != b[y][x] for x, y in px) / len(px)


def mean_chan_diff(a, b, box):
    px = box_px(box)
    return sum(abs(u - v) for x, y in px for u, v in zip(chans(a[y][x]), chans(b[y][x]))) / (3 * len(px))


def shifted(rows):
    """rows moved down by one (row y shows row y-1): the 1-line misplacement threshold."""
    return [rows[0]] + rows[:-1]


def bbox_rows(rows, box, scale=1):
    """First and last row (in 224-row units) with an object pixel in the box columns, searching
    10 rows beyond the box."""
    x0, y0, x1, y1 = box
    lo, hi = max(0, (y0 - 10) * scale), min(len(rows), (y1 + 10) * scale)
    hit = [y for y in range(lo, hi) if any(obj(rows[y][x]) for x in range(x0, x1))]
    return (hit[0] // scale, hit[-1] // scale) if hit else None


def edge_xs(rows, x0, x1, ys):
    """Leftmost object pixel x per row (None when the row has none)."""
    return [next((x for x in range(x0, x1) if obj(rows[y][x])), None) for y in ys]


def jumps(xs):
    """Rows whose edge x sticks out past both neighbours (odd/even zigzag)."""
    return sum(1 for a, b, c in zip(xs, xs[1:], xs[2:])
               if None not in (a, b, c) and (b - a) * (b - c) > 0)


def weave(s0, s1):
    """(W, registers) from two consecutive patched field states; fails unless DIE and DIL alternate."""
    r0, r1 = s0.regs(), s1.regs()
    dil = [r['VDP1_FBCR'] >> 2 & 1 for r in (r0, r1)]
    if not all(r['VDP1_FBCR'] & 8 for r in (r0, r1)) or dil[0] == dil[1]:
        raise ValueError(f'not alternating double interlace: FBCR {r0["VDP1_FBCR"]:#x} {r1["VDP1_FBCR"]:#x}')
    f0, f1 = s0.next_fb()[:ROWS], s1.next_fb()[:ROWS]
    even, odd = (f0, f1) if dil[0] == 0 else (f1, f0)
    return [r for pair in zip(even, odd) for r in pair], even, odd, (r0, r1)


def averaged(w):
    """448-row weave averaged 2:1 per channel back to 224 rows (RGB555 values, MSB set)."""
    out = []
    for y in range(ROWS):
        a, b = w[2 * y], w[2 * y + 1]
        out.append([0x8000 | sum(((u + v) // 2) << (5 * i) for i, (u, v) in enumerate(zip(chans(p), chans(q))))
                    for p, q in zip(a, b)])
    return out


def still_base(rows, box, edge_rows):
    ys = range(*edge_rows)
    return {'adj_rate': diff_rate(rows, rows[1:] + rows[-1:], box),
            'shift1_diff': mean_chan_diff(rows, shifted(rows), box),
            'bbox': bbox_rows(rows, box),
            'edge_x': edge_xs(rows, box[0], box[2], ys),
            'jumps': jumps(edge_xs(rows, box[0], box[2], ys))}


def pause_frames(g2, st):
    entry = st['pause'] + g2['pause_entry_delay']
    return {f'P+{f}': entry + f for f in g2['pause_fields']} | {'still': entry + g2['still_field']}


def matches(orig_dir, frame, align_dir):
    """Offsets N such that align_dir/s(frame+N) has the same VDP1 command X coordinates."""
    want = state(orig_dir, frame).command_xs()
    return [int(f[1:7]) - frame for f in sorted(os.listdir(align_dir)) if f.endswith('.state')
            and abs(int(f[1:7]) - frame) <= run.ALIGN_SEARCH and state(align_dir, int(f[1:7])).command_xs() == want]


def cmd_align(orig, align_dir, out):
    """A stage needs exactly one match. A moving scene may be static (lose pose: several equal frames);
    then the match nearest its stage's offset is taken (all of them show the same state)."""
    g2, offsets = run.load(), {}
    for name, st in g2['stages'].items():
        hits = matches(os.path.join(orig, name), st['pause'] - g2['align_before_pause'], os.path.join(align_dir, name))
        print(f'{name}: offsets {hits}')
        if len(hits) != 1:
            sys.exit(f'align: {name} has no single matching frame')
        offsets[name] = hits[0]
    mv = g2['moving']
    targets = {k: f for k, (f, _) in mv['scenes'].items()} | {'comb': mv['comb_frames'][0]}
    for name, frame in targets.items():
        hits = matches(os.path.join(orig, 'moving'), frame, os.path.join(align_dir, 'moving'))
        print(f'moving:{name}: offsets {hits}')
        if not hits:
            sys.exit(f'align: moving {name} has no matching frame')
        offsets[f'moving:{name}'] = min(hits, key=lambda h: abs(h - offsets[mv['stage']]))
    with open(out, 'w') as f:
        json.dump(offsets, f)


def cmd_baseline(orig, out):
    g2, base = run.load(), {'stages': {}, 'moving': {}}
    for name, st in g2['stages'].items():
        d = os.path.join(orig, name)
        base['stages'][name] = {k: still_base(state(d, f).next_fb()[:ROWS], st['box'], st['edge_rows'])
                                for k, f in pause_frames(g2, st).items()}
    d = os.path.join(orig, 'moving')
    for name, (frame, box) in g2['moving']['scenes'].items():
        rows = state(d, frame).next_fb()[:ROWS]
        base['moving'][name] = {'adj_rate': diff_rate(rows, rows[1:] + rows[-1:], box),
                                'shift1_diff': mean_chan_diff(rows, shifted(rows), box),
                                'bbox': bbox_rows(rows, box)}
    with open(out, 'w') as f:
        json.dump(base, f, indent=1)
    print(f'baseline -> {out}')


def same_state(od, pd, frame, offset):
    return state(od, frame).command_xs() == state(pd, frame + offset).command_xs()


def check_still(od, pd, frame, offset, st, base, full):
    """Criteria 2(a)-(d) (full) or 2(a)-(c) for the field pair at original frame `frame`."""
    w, even, odd, regs = weave(state(pd, frame + offset), state(pd, frame + offset + 1))
    box, ys = st['box'], range(st['edge_rows'][0] * 2, st['edge_rows'][1] * 2)
    fd = diff_rate(even, odd, box)
    bb = bbox_rows(w, box, scale=2)
    md = mean_chan_diff(averaged(w), state(od, frame).next_fb()[:ROWS], box)
    jw = jumps(edge_xs(w, box[0], box[2], ys))
    r = {'same_state': same_state(od, pd, frame, offset) and same_state(od, pd, frame + 1, offset),
         'a_field_diff': fd, 'a_pass': fd >= 0.5 * base['adj_rate'],
         'b_bbox': bb, 'b_bbox_orig': base['bbox'],
         'b_bbox_pass': bb is not None and base['bbox'] is not None
         and all(abs(u - v) <= 2 for u, v in zip(bb, base['bbox'])),
         'b_mean_diff': md, 'b_limit': base['shift1_diff'], 'b_diff_pass': md <= base['shift1_diff'],
         'c_jumps': jw, 'c_jumps_orig': base['jumps'], 'c_pass': jw <= base['jumps'],
         'fbcr': [x['VDP1_FBCR'] for x in regs], 'odd': [x['Odd'] for x in regs]}
    if full:
        r['d_pair_equal'] = 1 - fd
        r['d_pass'] = 1 - fd < 0.5
    return r


def check_moving(od, pd, frame, offset, box, base):
    """Each field of a moving scene shows its own frame (no stale or missing field)."""
    r = {'same_state': same_state(od, pd, frame, offset) and same_state(od, pd, frame + 1, offset)}
    fields = []
    for f in (frame, frame + 1):
        s, o = state(pd, f + offset), state(od, f)
        rows = s.next_fb()[:ROWS]
        orig_rows = o.next_fb()[:ROWS]
        md = mean_chan_diff(rows, orig_rows, box)
        bb, bo = bbox_rows(rows, box), bbox_rows(orig_rows, box)
        fields.append({'frame': f, 'fbcr': s.regs()['VDP1_FBCR'], 'mean_diff': md,
                       'limit': mean_chan_diff(orig_rows, shifted(orig_rows), box), 'bbox': bb, 'bbox_orig': bo})
        fields[-1]['pass'] = md <= fields[-1]['limit'] and bb is not None and bo is not None \
            and all(abs(u - v) <= 2 for u, v in zip(bb, bo))
    a, b = (state(pd, f + offset).next_fb()[:ROWS] for f in (frame, frame + 1))
    r['fields'] = fields
    r['a_field_diff'] = diff_rate(a, b, box)
    r['a_pass'] = r['a_field_diff'] >= 0.5 * base['adj_rate']
    return r


def passed(r):
    return all(v for k, v in r.items() if k.endswith('pass') or k == 'same_state') and \
        all(f['pass'] for f in r.get('fields', []))


def cmd_check(orig, patch, base_path, out=None):
    g2 = run.load()
    with open(base_path) as f:
        base = json.load(f)
    with open(os.path.join(patch, 'run.json')) as f:
        offsets = json.load(f)['offsets']
    res, ok = {'offsets': offsets, 'stages': {}, 'moving': {}}, True
    for name, st in g2['stages'].items():
        offset = offsets[name]
        od, pd = os.path.join(orig, name), os.path.join(patch, name)
        res['stages'][name] = {}
        for k, frame in pause_frames(g2, st).items():
            r = check_still(od, pd, frame, offset, st, base['stages'][name][k], k == 'still')
            res['stages'][name][k] = r
            ok &= passed(r)
            print(f'{name:7} {k:6} {"PASS" if passed(r) else "FAIL"} fd={r["a_field_diff"]:.3f} '
                  f'bbox={r["b_bbox"]}/{r["b_bbox_orig"]} md={r["b_mean_diff"]:.2f}<={r["b_limit"]:.2f} '
                  f'jumps={r["c_jumps"]}<={r["c_jumps_orig"]} same={r["same_state"]}')
        still = state(pd, pause_frames(g2, st)['still'] + offset).regs()
        res['stages'][name]['registers'] = still
    od, pd = os.path.join(orig, 'moving'), os.path.join(patch, 'moving')
    for name, (frame, box) in g2['moving']['scenes'].items():
        r = check_moving(od, pd, frame, offsets[f'moving:{name}'], box, base['moving'][name])
        res['moving'][name] = r
        ok &= passed(r)
        print(f'moving  {name:9} {"PASS" if passed(r) else "FAIL"} fd={r["a_field_diff"]:.3f} same={r["same_state"]} '
              + ' '.join(f'[{f["frame"]} md={f["mean_diff"]:.2f}<={f["limit"]:.2f} bbox={f["bbox"]}/{f["bbox_orig"]}]'
                         for f in r['fields']))
    res['pass'] = bool(ok)
    if out:
        with open(out, 'w') as f:
            json.dump(res, f, indent=1)
    print('G2 criteria 1-3:', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


def main(argv):
    try:
        if argv[1:2] == ['align'] and len(argv) == 5:
            return cmd_align(*argv[2:])
        if argv[1:2] == ['baseline'] and len(argv) == 4:
            return cmd_baseline(argv[2], argv[3])
        if argv[1:2] == ['check'] and len(argv) in (5, 6):
            return cmd_check(*argv[2:])
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f'measure: {e}')
    sys.exit(__doc__)


if __name__ == '__main__':
    sys.exit(main(sys.argv))
