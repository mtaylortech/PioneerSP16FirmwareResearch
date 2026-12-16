"""Set the SP-16 1.60 project tempo in the running application, through the ClockManager's pending-tempo cell.

Runs ON THE UNIT (python 2.4; also python 3 for the tests), script on stdin, as root over netdbg SSH:

    sp16ssh 'python - <pid> find'                 < tempo_write.py    # locate only, read-only (~15 s scan)
    sp16ssh 'python - <pid> 100'                  < tempo_write.py    # set 100.0 BPM
    sp16ssh 'python - <pid> 100 at=<cm_hex>'      < tempo_write.py    # reuse the address an earlier run printed (<1 s)
    sp16ssh 'python - <pid> 100 vt=<vtable_hex>'  < tempo_write.py    # other build: ClockManager vtable VA

<pid> is `pidof EP085_Main_R`. Nothing is attached (no ptrace): it reads and writes /proc/<pid>/mem.

How (docs/ramwrite.md, docs/sequencer/tempo.md S-F027):
  * Find the ClockManager: scan the app's [heap] and anonymous rw mappings for its vtable word (1.60: 0x860ebc), keep
    candidates whose clamp bounds at +0xa0/+0xa8 read 60.0/220.0, require exactly one. With at=, check only that address.
  * Require the pending cell CM+0xe0 to be 0.0 (no request in flight) and 60 <= bpm <= 220.
  * Write ONE little-endian double to CM+0xe0. The app's own ClockManager::processBlock clamps it, writes projectBpm,
    refreshes CM+0xc8/+0xd0/+0xd8 and clears the cell, on its next audio block -- the same path as the BPM encoder.
  * Read back every 50 ms for 0.5 s.
Any failed check aborts with exit status 2 and nothing written.
"""
import os, sys, struct, time

PROC = os.environ.get('SP16_PROC', '/proc')      # tests point this at a fake tree
VT_160 = 0x860ebc
OFF_CLAMP, OFF_COPIES, OFF_PENDING = 0xa0, 0xc8, 0xe0
CHUNK = 4 << 20


def out(s):
    sys.stdout.write(s + '\n'); sys.stdout.flush()


def main(argv):
    pid = int(argv[1]); arg = argv[2]
    vt = VT_160; at = None
    for x in argv[3:]:
        if x.startswith('at='): at = int(x[3:], 16)
        elif x.startswith('vt='): vt = int(x[3:], 16)
        else:
            out('ABORT: unknown option %s, nothing written' % x); return 2
    bpm = None
    if arg != 'find':
        bpm = float(arg)
        if not (60.0 <= bpm <= 220.0):
            out('ABORT: bpm outside 60..220, nothing written'); return 2
    mem = '%s/%d/mem' % (PROC, pid)
    mode = os.O_RDWR
    if bpm is None: mode = os.O_RDONLY       # (x and O_RDONLY or ..) would be wrong: O_RDONLY is 0
    fd = os.open(mem, mode)

    def rd(a, n):
        os.lseek(fd, a, 0); return os.read(fd, n)

    def is_cm(obj):
        try:
            return (struct.unpack('<I', rd(obj, 4))[0] == vt and
                    struct.unpack('<dd', rd(obj + OFF_CLAMP, 16)) == (60.0, 220.0))
        except (OSError, struct.error):
            return False

    cands = []
    if at is not None:
        if is_cm(at): cands = [at]
    else:
        pat = struct.pack('<I', vt)
        for l in open('%s/%d/maps' % (PROC, pid)):
            p = l.split()
            if 'rw' not in p[1] or (len(p) > 5 and p[5] != '[heap]'): continue
            a, b = [int(x, 16) for x in p[0].split('-')]
            pos = a
            while pos < b:
                try: d = rd(pos, min(CHUNK, b - pos))
                except OSError: d = pat[:0]
                i = d.find(pat)
                while i >= 0:
                    if i % 4 == 0 and is_cm(pos + i): cands.append(pos + i)
                    i = d.find(pat, i + 1)
                pos += CHUNK
    if len(cands) != 1:
        out('ABORT: %d ClockManager candidates %s, nothing written' % (len(cands), [hex(c) for c in cands])); return 2
    cm = cands[0]; pend_a = cm + OFF_PENDING
    pend = struct.unpack('<d', rd(pend_a, 8))[0]
    c = struct.unpack('<ddd', rd(cm + OFF_COPIES, 24))
    out('ClockManager 0x%x pending 0x%x = %g; +c8/d0/d8 = %g %g %g' % (cm, pend_a, pend, c[0], c[1], c[2]))
    if bpm is None: return 0
    if pend != 0.0:
        out('ABORT: pending cell not empty, nothing written'); return 2
    os.lseek(fd, pend_a, 0); n = os.write(fd, struct.pack('<d', bpm))
    out('wrote %d bytes: pending = %g' % (n, bpm))
    for i in range(10):
        time.sleep(0.05)
        p = struct.unpack('<d', rd(pend_a, 8))[0]; c = struct.unpack('<ddd', rd(cm + OFF_COPIES, 24))
        out('t+%dms pending %g +c8/d0/d8 %g %g %g' % ((i + 1) * 50, p, c[0], c[1], c[2]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
