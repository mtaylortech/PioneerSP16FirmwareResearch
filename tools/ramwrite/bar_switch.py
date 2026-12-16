# bar_switch.py -- ON THE UNIT (python 2.4 only), script on stdin, as root over netdbg SSH:
#   python - <pid> <uithread_obj_hex> <clockmanager_hex> <switches> <bpmA> <bpmB> <restore_bpm> [max_secs]
# Watches the app's last output frame ([obj+0xe0], CRC-checked) at ~200 Hz. When the bar-position LEDs
# (0x61 b0..b3 = bars 1..4) move to bar 1 from another bar (the pattern wrapping), it writes the next tempo
# (A, B, A, B, ..., and <restore_bpm> as the last of the <switches> writes) into the ClockManager pending cell, re-checking vtable 0x860ebc, clamp 60/220 and pending == 0
# before every write. After <switches> writes, or max_secs, or on any failed check, it writes <restore_bpm> and stops.
# <uithread_obj_hex>: from ../netdbg/mac/out_findobj.py (or out_capture.sh's cache); <clockmanager_hex>: from tempo_write.py find.
# Output (unit clock, ms):  F <ms> <bars bits> <playhead step or -1>  on change;  W <ms> <bpm> <edge_ms> <applied_ms|-1>;
#                     A <msg> (abort);  E <msg>.
import os, sys, struct, time
pid = int(sys.argv[1]); obj = int(sys.argv[2], 16); CM = int(sys.argv[3], 16)
NSW = int(sys.argv[4]); A = float(sys.argv[5]); B = float(sys.argv[6]); REST = float(sys.argv[7])
MAXS = 240.0
if len(sys.argv) > 8: MAXS = float(sys.argv[8])
for v in (A, B, REST):
    if not (60.0 <= v <= 220.0): sys.stdout.write('A bpm out of range\n'); sys.exit(2)
TAB = []
for n in range(256):
    c = n
    for k in range(8):
        if c & 1: c = (c >> 1) ^ 0x8408
        else: c >>= 1
    TAB.append(c)
def crc(d):
    c = 0xFFFF
    for ch in d: c = (c >> 8) ^ TAB[(c ^ ord(ch)) & 0xFF]
    return c ^ 0xFFFF
fd = os.open('/proc/%d/mem' % pid, os.O_RDWR)
def rd(a, n):
    os.lseek(fd, a, 0); return os.read(fd, n)
def ms(): return int(time.time() * 1000)
def out(s):
    sys.stdout.write(s + '\n'); sys.stdout.flush()
rx, rxn, tx, txn = struct.unpack('<IIII', rd(obj + 0xd8, 16))
if txn != 128: out('A bad uithread object'); sys.exit(2)
def guard():
    return (struct.unpack('<I', rd(CM, 4))[0] == 0x860ebc and struct.unpack('<dd', rd(CM + 0xa0, 16)) == (60.0, 220.0)
            and struct.unpack('<d', rd(CM + 0xe0, 8))[0] == 0.0)
def write(v):
    if not guard(): return 0
    os.lseek(fd, CM + 0xe0, 0); os.write(fd, struct.pack('<d', v)); return 1
if not guard(): out('A guard failed at start, nothing written'); sys.exit(2)
out('E start pid %d obj 0x%x cm 0x%x tx 0x%x switches %d %g/%g restore %g' % (pid, obj, CM, tx, NSW, A, B, REST))
t_end = time.time() + MAXS; last = None; lastbar = None; n = 0; pend = None  # pend = (bpm, edge, wrote)
while time.time() < t_end and n < NSW or pend:
    if time.time() > t_end + 5: break
    fr = rd(tx, 128)
    if ord(fr[0]) != 2 or crc(fr[:124]) != (ord(fr[124]) | (ord(fr[125]) << 8)):
        time.sleep(0.002); continue
    now = ms()
    bars = ord(fr[0x61]) & 0x0f
    ph = -1
    for k in range(16):
        if fr[0x31 + 3 * k:0x34 + 3 * k] in ('\x12\x12\x12', '\x4a\x4a\x4a'): ph = k
    key = (bars, ph)
    if key != last: out('F %d %d %d' % (now, bars, ph)); last = key
    if pend:
        if struct.unpack('<d', rd(CM + 0xe0, 8))[0] == 0.0:
            out('W %d %g %d %d' % (pend[2], pend[0], pend[1], now)); pend = None
        elif now - pend[2] > 1000:
            out('A pending not consumed after 1 s'); break
    cur = None
    for b in range(4):
        if bars & (1 << b): cur = b + 1
    if cur is not None:
        if cur == 1 and lastbar is not None and lastbar != 1 and n < NSW and not pend:
            v = (n % 2 == 0) and A or B
            if n == NSW - 1: v = REST     # last switch: restore at the wrap instead of a short final phase
            if not write(v): out('A guard failed before write %d' % (n + 1)); break
            pend = (v, now, ms()); n += 1
        lastbar = cur
    time.sleep(0.004)
time.sleep(0.05)
if struct.unpack('<d', rd(CM + 0xe0, 8))[0] != 0.0: time.sleep(0.5)
ok = (n >= NSW) or write(REST)
out('E restore %g %s at %d; switches done %d' % (REST, ok and 'written' or 'NOT WRITTEN (guard)', ms(), n))
time.sleep(0.2)
out('E final copies %g %g %g' % struct.unpack('<ddd', rd(CM + 0xc8, 24)))
