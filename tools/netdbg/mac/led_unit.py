# Runs ON THE SP-16 under python 2.4, script on stdin:  python - <command> [args]
#
# Sends our own LED frames to the control panel while the stock application is FROZEN (SIGSTOP), and reads the
# panel and touch-strip devices meanwhile. It never changes a driver setting: the application has already set up
# /dev/subucom_spi0.1 and /dev/cdc_spi2.0 (word size, record length, polling timer), and the driver keeps that set-up
# while the application is stopped. This script only
#   - passes one 128-byte frame with SUBUCOM_IOC_MESSAGE(1) (0x40107000), as PanelMicon::send does, and
#   - read()s 128-byte input records / 4-byte strip messages.
# The driver keeps the last frame and re-sends it on every transfer, so a frame stays lit until the next one. When the
# application is continued (SIGCONT) its own next frame (every ~15 ms) replaces ours.
#
# Commands (all print to stdout, nothing is written on the unit):
#   send <pid> <hold_s> <hex>   refuse unless every thread of <pid> is stopped; refuse unless byte 0 == 2; set 0xAA at
#                               0x77 and the CRC; send; then read input records for <hold_s> s and print each change:
#                                 I <ms> <hex>   input record (CRC-valid only)
#   strip <pid> <secs>          read /dev/cdc_spi2.0 for <secs> s:  S <ms> <hex4>
#   appframe <pid> <obj_hex>    print the application's current output frame [obj+0xe0] (read-only /proc/<pid>/mem)
import fcntl, os, select, struct, sys, time, array

MESSAGE = 0x40107000          # SUBUCOM_IOC_MESSAGE(1) = _IOW('p', 0, char[16])
TAB = []
for n in range(256):
    c = n
    for k in range(8):
        if c & 1: c = (c >> 1) ^ 0x8408
        else: c >>= 1
    TAB.append(c)

def crc(vals):
    c = 0xFFFF
    for v in vals:
        c = (c >> 8) ^ TAB[(c ^ v) & 0xFF]
    return c ^ 0xFFFF

def ok(s, typ):
    v = [ord(ch) for ch in s]
    return len(v) == 128 and v[0] == typ and crc(v[:124]) == (v[124] | (v[125] << 8))

def hexs(s):
    return ''.join(['%02x' % ord(ch) for ch in s])

def all_stopped(pid):
    n = 0
    for t in os.listdir('/proc/%d/task' % pid):
        st = ''
        for l in open('/proc/%d/task/%s/status' % (pid, t)):
            if l.startswith('State:'): st = l.split()[1]
        if st != 'T': return 0
        n = n + 1
    return n

def die(msg):
    print 'E ' + msg
    sys.stdout.flush()
    sys.exit(2)

cmd = sys.argv[1]
t0 = time.time()
def ms(): return int((time.time() - t0) * 1000)

if cmd == 'send':
    pid = int(sys.argv[2]); hold = float(sys.argv[3]); hx = sys.argv[4]
    if hold > 120: hold = 120
    if len(hx) != 256: die('frame must be 128 bytes of hex')
    v = [int(hx[i:i + 2], 16) for i in range(0, 256, 2)]
    # GUARD: PANELCOM2 latches into update mode on byte 0 >= 0xF0 until power-off. Only type 2 is ever sent.
    if v[0] != 2: die('refused: byte 0 must be 2 (got 0x%02x)' % v[0])
    if not all_stopped(pid): die('refused: application %d is not fully stopped' % pid)
    v[0x77] = 0xAA
    c = crc(v[:124]); v[124] = c & 0xFF; v[125] = c >> 8
    if v[0] >= 0xF0: die('refused')            # belt and braces
    buf = array.array('B', v)
    addr = buf.buffer_info()[0]
    desc = struct.pack('<BBBBIQ', 0, 0, 0, 1, 128, addr)
    fd = os.open('/dev/subucom_spi0.1', os.O_RDWR)
    try:
        fcntl.ioctl(fd, MESSAGE, desc)
        print 'E sent %s' % ''.join(['%02x' % x for x in v])
        sys.stdout.flush()
        p = select.poll(); p.register(fd, select.POLLIN)
        last = None; n = bad = 0
        end = time.time() + hold
        while time.time() < end:
            if not p.poll(50): continue
            r = os.read(fd, 128)
            n = n + 1
            if not ok(r, 1):
                bad = bad + 1; continue
            if r != last:
                print 'I %d %s' % (ms(), hexs(r)); sys.stdout.flush()
                last = r
        print 'E done records %d bad %d' % (n, bad)
    finally:
        os.close(fd)

elif cmd == 'strip':
    pid = int(sys.argv[2]); secs = float(sys.argv[3])
    if secs > 120: secs = 120
    if not all_stopped(pid): die('refused: application %d is not fully stopped' % pid)
    fd = os.open('/dev/cdc_spi2.0', os.O_RDWR)
    try:
        p = select.poll(); p.register(fd, select.POLLIN)
        end = time.time() + secs; n = 0; last = None; reps = 0
        while time.time() < end:
            if not p.poll(50): continue
            r = os.read(fd, 4); n = n + 1
            if r == last:
                reps = reps + 1; continue
            print 'S %d %s rep %d' % (ms(), hexs(r), reps); sys.stdout.flush()
            last = r; reps = 0
        print 'E done messages %d' % n
    finally:
        os.close(fd)

elif cmd == 'appframe':
    pid = int(sys.argv[2]); obj = int(sys.argv[3], 16)
    fd = os.open('/proc/%d/mem' % pid, os.O_RDONLY)
    os.lseek(fd, obj + 0xd8, 0)
    rx, rxn, tx, txn = struct.unpack('<IIII', os.read(fd, 16))
    if txn != 128: die('bad object')
    os.lseek(fd, tx, 0); fr = os.read(fd, 128)
    print 'O %s %s' % (ok(fr, 2) and 'ok' or 'bad', hexs(fr))
    os.close(fd)
else:
    die('unknown command')
