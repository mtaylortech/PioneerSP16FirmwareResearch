#!/usr/bin/env python3
"""Decode an out_sampler.py log (O/I/H/E lines) into one time line of input events and output-frame
field changes, named after output-map.tsv / panel_frames.py.
Usage: out_events.py <capture.log> [out_prefix]
Writes <prefix>.events.txt (time line), <prefix>.fields.txt (per-field change counts and values),
<prefix>.frames.hex (every distinct output frame)."""
import sys, collections
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'panel'))
import panel_frames as pf

PAD_ON = 60
POT_STEP = 4

# What each single LED follows on a real unit (docs/control-panel/real-unit.md, P-F69, P-F70, P-F73); "?" = not yet seen.
SINGLE_HINT = {0: 'TRACK', 1: 'MUTE', 2: 'SLICE', 3: 'SCALE', 5: 'REC', 6: 'PLAY state (2nd = playing)',
               7: 'transport (2nd clears while playing)', 8: 'SCENE', 9: 'PATTERN', 10: 'HOLD',
               11: 'MODE 2nd', 12: 'MODE 1st (default)', 13: 'MODE 3rd', 14: 'MODE 4th', 23: 'ACTIVE (filter on)',
               26: 'BAR 1', 27: 'BAR 2', 28: 'BAR 3', 29: 'BAR 4',
               30: 'bar-1 position', 31: 'bar-2 position', 32: 'bar-3 position', 33: 'bar-4 position', 34: 'OVER'}
for _k in range(15, 23):
    SINGLE_HINT[_k] = 'strip LED %d (1 = bottom)' % (_k - 14)


def rgb_name(k):
    return f'STEP {k+1} (k{k})' if k < 16 else f'PAD {k-15} (k{k})'


def single_name(k):
    (b, bit), sec, prov = pf.SINGLE_LEDS[k]
    h = SINGLE_HINT.get(k, '')
    return f'LED k{k} [{b:#04x} b{bit}] {prov}' + (f' ({h})' if h else '')


def load(path):
    rows = []
    for line in open(path):
        p = line.split()
        if len(p) == 3 and p[0] in 'OI':
            rows.append((p[0], int(p[1]) / 1000.0, bytes.fromhex(p[2])))
        elif p and p[0] in 'EH':
            rows.append((p[0], None, line.strip()))
    return rows


def out_diff(a, b):
    """Field-level differences between two output frames."""
    ev = []
    for k in range(32):
        o = pf.rgb_offset(k)
        if a[o:o + 3] != b[o:o + 3]:
            ev.append((f'rgb{k}', f'{rgb_name(k)} rgb {tuple(a[o:o+3])} -> {tuple(b[o:o+3])}'))
    for k, ((by, bit), sec, _) in sorted(pf.SINGLE_LEDS.items()):
        x, y = a[by] >> bit & 1, b[by] >> bit & 1
        if x != y:
            ev.append((f'on{k}', f'{single_name(k)} on {x} -> {y}'))
        if sec:
            x, y = a[sec[0]] >> sec[1] & 1, b[sec[0]] >> sec[1] & 1
            if x != y:
                ev.append((f'2nd{k}', f'LED k{k} second bit [{sec[0]:#04x} b{sec[1]}] {x} -> {y}'))
    for off, nm in ((0x66, '0x66 (hard mute?)'), (0x67, '0x67'), (0x68, '0x68'), (0x6E, '0x6E level')):
        if a[off] != b[off]:
            ev.append((f'b{off:02x}', f'byte {nm} {a[off]:#04x} -> {b[off]:#04x}'))
    known = set(range(0x01, 0x61)) | {0x61, 0x62, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x6B, 0x6E, 0x7C, 0x7D}
    for i in range(128):
        if i not in known and a[i] != b[i]:
            ev.append((f'x{i:02x}', f'UNMAPPED byte {i:#04x} {a[i]:#04x} -> {b[i]:#04x}'))
    # bits set in 0x61-0x6B that no LED claims
    claimed = collections.defaultdict(int)
    for (by, bit), sec, _ in pf.SINGLE_LEDS.values():
        claimed[by] |= 1 << bit
        if sec: claimed[sec[0]] |= 1 << sec[1]
    for by in (0x61, 0x62, 0x63, 0x64, 0x65, 0x69, 0x6A, 0x6B):
        d = (a[by] ^ b[by]) & ~claimed[by] & 0xFF
        if d:
            ev.append((f'u{by:02x}', f'UNCLAIMED bits {d:#04x} in {by:#04x}: {a[by]:#04x} -> {b[by]:#04x}'))
    return ev


def in_diff(p, q):
    ev = []
    for k in sorted(set(p['buttons']) ^ set(q['buttons'])):
        ev.append(f"button k{k} {pf.BUTTON_NAMES.get(k, f'K{k}')} {'DOWN' if k in q['buttons'] else 'UP'}")
    if p['encoder_push'] != q['encoder_push']:
        ev.append(f"encoder-push {'DOWN' if q['encoder_push'] else 'UP'}")
    for j in range(7):
        d = pf.encoder_delta(p['encoders_raw'][j], q['encoders_raw'][j])
        if d: ev.append(f'encoder {j} {d:+d}')
    for i, v in enumerate(q['volumes_raw']):
        if abs(v - p['volumes_raw'][i]) >= POT_STEP:
            ev.append(f'volume {pf.VOLUME_NAMES[i]} raw {p["volumes_raw"][i]} -> {v}')
    if q['hard_mute'] != p['hard_mute']:
        ev.append(f'hard-mute {q["hard_mute"]}')
    for i in range(16):
        on = PAD_ON <= q['pads_min'][i] <= 0xFFFE or q['pads_max'][i] >= PAD_ON
        was = PAD_ON <= p['pads_min'][i] <= 0xFFFE or p['pads_max'][i] >= PAD_ON
        if on != was:
            ev.append(f'pad PAD {i+1} {"ON" if on else "OFF"} max={q["pads_max"][i]}')
    return ev


def main():
    path = sys.argv[1]
    prefix = sys.argv[2] if len(sys.argv) > 2 else path.rsplit('.', 1)[0]
    rows = load(path)
    ev = []; frames = []; nin = 0; hb = []; info = []
    last_o = last_i = None; fieldcount = collections.Counter(); fieldvals = collections.defaultdict(list)
    for kind, t, data in rows:
        if kind == 'O':
            if not pf.crc_ok(data) or data[0] != 2 or data[0x77] != 0xAA:
                ev.append((t, 'OUT bad frame (crc/type/marker)')); continue
            if last_o is not None:
                for key, txt in out_diff(last_o, data):
                    ev.append((t, 'OUT ' + txt)); fieldcount[key] += 1; fieldvals[key].append(f'{t:.2f}')
            frames.append((t, data)); last_o = data
        elif kind == 'I':
            q = pf.parse_input(data); nin += 1
            if last_i is not None:
                for txt in in_diff(last_i, q):
                    ev.append((t, 'in  ' + txt))
            last_i = q
        elif kind == 'H':
            hb.append(data)
        else:
            info.append(data)
    ev.sort(key=lambda e: e[0])
    # UIThread wake rate from heartbeats: H ms reads bad_o bad_i ctxt
    rate = ''
    hv = [list(map(int, h.split()[1:])) for h in hb]
    if len(hv) >= 2 and hv[0][4] >= 0:
        dt = (hv[-1][0] - hv[0][0]) / 1000.0
        rate = f'UIThread wakes {(hv[-1][4]-hv[0][4])/max(dt,1e-9):.0f}/s (idle reference ~400/s = 333 reads + 66 frames); '
        rate += f'samples {hv[-1][1]} in {hv[-1][0]/1000:.1f} s; torn/bad reads out {hv[-1][2]} in {hv[-1][3]}'
    with open(prefix + '.events.txt', 'w') as f:
        for i in info: f.write(f'# {i}\n')
        f.write(f'# {rate}\n# {len(frames)} distinct output frames, {nin} distinct input records\n')
        if frames:
            p = pf.parse_output(frames[0][1])
            f.write(f'# first frame: on {p["on"]} second {p["second"]} 0x66 {p["b66"]} 0x67 {p["b67"]} 0x68 {p["b68"]} 0x6E {p["b6e"]} unused-nonzero {p["nonzero_unused"]}\n')
            f.write('# first frame rgb: ' + ', '.join(f'{rgb_name(k)}={v}' for k, v in p['rgb'].items() if any(v)) + '\n')
        for t, e in ev: f.write(f'{t:8.3f}  {e}\n')
    with open(prefix + '.fields.txt', 'w') as f:
        f.write('field\tchanges\tfirst times (s)\n')
        for key, n in fieldcount.most_common():
            f.write(f'{key}\t{n}\t{" ".join(fieldvals[key][:12])}\n')
    with open(prefix + '.frames.hex', 'w') as f:
        for t, d in frames: f.write(f'{t:.3f} {d.hex()}\n')
    txt = open(prefix + '.events.txt').read()
    print(txt[:8000] + ('\n... (truncated)' if len(txt) > 8000 else ''))


if __name__ == '__main__':
    sys.exit(main())
