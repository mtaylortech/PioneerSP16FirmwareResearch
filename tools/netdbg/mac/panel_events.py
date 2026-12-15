#!/usr/bin/env python3
"""panel_events.py — decode a panel_capture.sh trace (strace of the SP-16 application's UIThread) into a list of
control changes: buttons, encoders, pads, volumes, the 0x2C/0x2E fields, hard-mute and touch-strip messages.

  panel_events.py <capture.strace> [out_prefix]

Writes <out_prefix>.events.txt (time-stamped changes) and <out_prefix>.records.hex (every 128-byte record).
The panel and strip file descriptors come from the capture header written by panel_capture.sh (6 and 7 on the
unit that was measured, the default if no header is found). Uses tools/panel/panel_frames.py for the record layout.
Thresholds are the ones that separated use from idle noise on one real unit (see docs/control-panel/real-unit.md).
"""
import collections
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "panel"))
import panel_frames as pf  # noqa: E402

PAD_ON = 60          # the application's press gate on the pad min value (input-record.md)
POT_STEP = 4         # idle volume jitter on the measured unit was <= 3 counts
TOUCH_STEP = 20      # idle jitter of the 0x2C/0x2E fields was 2..8 counts
HEADER = re.compile(r"^# pid \d+ UIThread \d+ panel_fd (\d*) strip_fd (\d*)")
PID = re.compile(r"^\[pid +\d+\] ")


def fds(path):
    with open(path) as fh:
        for line in fh:
            m = HEADER.match(line)
            if m:
                return int(m.group(1) or 6), int(m.group(2) or 7)
    return 6, 7


def load(path, panel_fd, strip_fd):
    rec_rx = re.compile(r'(\S+) read\(%d, "((?:\\x[0-9a-f]{2})*)"(?:\.\.\.)?, 128\)\s+= 128' % panel_fd)
    strip_rx = re.compile(r'(\S+) read\(%d, "((?:\\x[0-9a-f]{2})*)", 4\) = 4' % strip_fd)
    recs, strip = [], []
    with open(path) as fh:
        for line in fh:
            line = PID.sub("", line)
            m = rec_rx.match(line)
            if m:
                b = bytes.fromhex(m.group(2).replace("\\x", ""))
                recs.append((m.group(1), (b + bytes(128))[:128]))  # strace shows 126 of 128 bytes; 0x7E-0x7F are outside the CRC
                continue
            m = strip_rx.match(line)
            if m:
                strip.append((m.group(1), pf.parse_strip(bytes.fromhex(m.group(2).replace("\\x", "")))))
    return recs, strip


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    path = sys.argv[1]
    prefix = sys.argv[2] if len(sys.argv) > 2 else path.rsplit(".", 1)[0]
    recs, strip = load(path, *fds(path))
    if not recs:
        print("no panel records found")
        return 1
    t0 = datetime.datetime.strptime(recs[0][0], "%H:%M:%S.%f")

    def rel(t):
        return (datetime.datetime.strptime(t, "%H:%M:%S.%f") - t0).total_seconds()

    ev, prev, enc_tot, pad_peak, bad = [], None, collections.Counter(), {}, 0
    for t, r in recs:
        p = pf.parse_input(r)
        if not p["crc_ok"]:
            bad += 1
            continue
        if prev:
            for k in sorted(set(p["buttons"]) ^ set(prev["buttons"])):
                name = pf.BUTTON_NAMES.get(k, "K%d" % k)
                ev.append((rel(t), "button k%d %s %s" % (k, name, "DOWN" if k in p["buttons"] else "UP")))
            if p["encoder_push"] != prev["encoder_push"]:
                ev.append((rel(t), "encoder-push %s" % ("DOWN" if p["encoder_push"] else "UP")))
            for j in range(7):
                d = pf.encoder_delta(prev["encoders_raw"][j], p["encoders_raw"][j])
                if d:
                    enc_tot[j] += d
                    ev.append((rel(t), "encoder %d %+d (counter %d)" % (j, d, p["encoders_raw"][j])))
            for i, v in enumerate(p["volumes_raw"]):
                if abs(v - prev["volumes_raw"][i]) >= POT_STEP:
                    ev.append((rel(t), "volume %d raw %d -> %d (app %d)" % (i, prev["volumes_raw"][i], v, p["volumes_app"][i])))
            if any(abs(a - b) >= TOUCH_STEP for a, b in zip(p["touch"], prev["touch"])):
                ev.append((rel(t), "0x2C/0x2E %s -> %s" % (prev["touch"], p["touch"])))
            if p["hard_mute"] != prev["hard_mute"]:
                ev.append((rel(t), "hard-mute %s" % p["hard_mute"]))
            for i in range(16):
                on = PAD_ON <= p["pads_min"][i] <= 0xFFFE or p["pads_max"][i] >= PAD_ON
                was = PAD_ON <= prev["pads_min"][i] <= 0xFFFE or prev["pads_max"][i] >= PAD_ON
                if on:
                    pad_peak[i] = max(pad_peak.get(i, 0), p["pads_max"][i])
                if on != was:
                    ev.append((rel(t), "pad %d (PAD %d) %s max=%d min=%d%s" % (
                        i, i + 1, "ON" if on else "OFF", p["pads_max"][i], p["pads_min"][i],
                        (" peak=%d" % pad_peak.pop(i, 0)) if not on else "")))
        prev = p
    for t, s in strip:
        ev.append((rel(t), "strip pos %d %s (app value %d)" % (s["position"], "down" if s["touching"] else "RELEASE", s["app_value"])))
    ev.sort()
    span = rel(recs[-1][0])
    with open(prefix + ".events.txt", "w") as fh:
        fh.write("%d records over %.2f s (%.0f/s), CRC bad %d; %d strip messages\n"
                 % (len(recs), span, len(recs) / max(span, 1e-9), bad, len(strip)))
        fh.write("encoder totals: %s\n" % dict(enc_tot))
        for t, e in ev:
            fh.write("%8.3f  %s\n" % (t, e))
    with open(prefix + ".records.hex", "w") as fh:
        for t, r in recs:
            fh.write("%s %s\n" % (t, r.hex()))
    print(open(prefix + ".events.txt").read()[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
