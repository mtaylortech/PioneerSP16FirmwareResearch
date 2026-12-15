# Runs ON THE SP-16 under python 2.4:  python - <pid> <uithread_obj_hex> <secs> [hz]   (script on stdin)
# Read-only. Samples the app's panel send buffer [obj+0xe0] (last output frame) and receive buffer
# [obj+0xd8] (last input record) through /proc/<pid>/mem. No ptrace, no signals: the app is never stopped.
# Prints to stdout (streamed to the Mac; nothing is written on the unit):
#   O <ms> <hex>   output frame, only when it changed (CRC-valid copies only)
#   I <ms> <hex>   input record, only when it changed (CRC-valid copies only)
#   H <ms> <reads> <bad_out> <bad_in> <uithread voluntary ctxt switches>   once a second
#   E <msg>        error / end
import struct, sys, time, os
pid = int(sys.argv[1]); obj = int(sys.argv[2], 16); secs = float(sys.argv[3])
hz = 100.0
if len(sys.argv) > 4: hz = float(sys.argv[4])
if secs > 600: secs = 600
if hz > 200: hz = 200

TAB = []
for n in range(256):
    c = n
    for k in range(8):
        if c & 1: c = (c >> 1) ^ 0x8408
        else: c >>= 1
    TAB.append(c)

def crc(d):
    # CRC-16/X-25, table driven
    c = 0xFFFF
    for ch in d:
        c = (c >> 8) ^ TAB[(c ^ ord(ch)) & 0xFF]
    return c ^ 0xFFFF

def ok(fr, typ):
    return len(fr) == 128 and ord(fr[0]) == typ and crc(fr[:124]) == (ord(fr[124]) | (ord(fr[125]) << 8))

uit = None
import os
for t in os.listdir('/proc/%d/task' % pid):
    try:
        if open('/proc/%d/task/%s/comm' % (pid, t)).read().strip() == 'UIThread': uit = t
    except IOError: pass

def ctxt():
    if uit is None: return -1
    for l in open('/proc/%d/task/%s/status' % (pid, uit)):
        if l.startswith('voluntary_ctxt_switches'): return int(l.split()[1])
    return -1

# unbuffered: a buffered file object would hand back stale bytes from its read-ahead
fd = os.open('/proc/%d/mem' % pid, os.O_RDONLY)
def rd(a, n):
    os.lseek(fd, a, 0); return os.read(fd, n)

rx, rxn, tx, txn = struct.unpack('<IIII', rd(obj + 0xd8, 16))
if txn != 128 or rxn != 128:
    print 'E bad object: rx 0x%x/%d tx 0x%x/%d' % (rx, rxn, tx, txn); sys.exit(2)
print 'E start pid %d obj 0x%x rx 0x%x tx 0x%x uithread %s hz %g secs %g' % (pid, obj, rx, tx, uit, hz, secs)
sys.stdout.flush()
t0 = time.time(); per = 1.0 / hz; nxt = t0; hb = t0
last_o = last_i = None; reads = bad_o = bad_i = 0
while 1:
    now = time.time()
    if now - t0 >= secs: break
    ms = int((now - t0) * 1000)
    o = rd(tx, 128); i = rd(rx, 128); reads += 1
    if o != last_o:
        if ok(o, 2):
            print 'O %d %s' % (ms, o.encode('hex')); last_o = o
        else: bad_o += 1
    if i != last_i:
        if ok(i, 1):
            print 'I %d %s' % (ms, i.encode('hex')); last_i = i
        else: bad_i += 1
    if now - hb >= 1.0:
        hb = now
        # the buffer pointers must not move
        if struct.unpack('<II', rd(obj + 0xd8, 8))[0] != rx or struct.unpack('<I', rd(obj + 0xe0, 4))[0] != tx:
            print 'E buffer pointer moved'; break
        print 'H %d %d %d %d %d' % (ms, reads, bad_o, bad_i, ctxt())
    sys.stdout.flush()
    nxt += per
    d = nxt - time.time()
    if d > 0: time.sleep(d)
    else: nxt = time.time()
print 'H %d %d %d %d %d' % (int((time.time() - t0) * 1000), reads, bad_o, bad_i, ctxt())
print 'E end'
