# Runs ON THE SP-16 under python 2.4:  python - <pid> <ioctl_arg_hex>   (script on stdin). Read-only.
# Given the stack address of PanelMicon::send's transfer descriptor (the ioctl 0x40107000 argument, from a
# short strace), scan +-16 KB of UIThread's stack for a pointer to the UIThread object: the object that holds
# rx buffer/len at +0xd8/+0xdc and tx buffer/len at +0xe0/+0xe4 (both len 128), whose tx buffer holds a
# CRC-valid type-2 frame. Prints "OBJ 0x<addr> rx 0x.. tx 0x.." per hit.
import struct, sys, os
pid = int(sys.argv[1]); near = int(sys.argv[2], 16)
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
def ok(fr, typ):
    return len(fr) == 128 and ord(fr[0]) == typ and crc(fr[:124]) == (ord(fr[124]) | (ord(fr[125]) << 8))
maps = []
for l in open('/proc/%d/maps' % pid):
    a, b = [int(x, 16) for x in l.split()[0].split('-')]
    maps.append((a, b, l))
fd = os.open('/proc/%d/mem' % pid, os.O_RDONLY)
def rd(a, n):
    try:
        os.lseek(fd, a, 0); return os.read(fd, n)
    except OSError: return ''
def mapped(v):
    for a, b, l in maps:
        if a <= v < b - 0x100: return 1
    return 0
st = [(a, b) for a, b, l in maps if a <= near < b]
if not st: print 'E address not mapped'; sys.exit(2)
lo = max(st[0][0], near - 0x4000); hi = min(st[0][1], near + 0x4000)
buf = rd(lo, hi - lo); seen = {}
for i in range(0, len(buf) - 4, 4):
    v = struct.unpack('<I', buf[i:i+4])[0]
    if v in seen or not mapped(v): continue
    seen[v] = 1
    w = rd(v + 0xd8, 16)
    if len(w) != 16: continue
    rx, rxn, tx, txn = struct.unpack('<IIII', w)
    if rxn == 128 and txn == 128 and mapped(tx) and ok(rd(tx, 128), 2):
        print 'OBJ 0x%x rx 0x%x tx 0x%x' % (v, rx, tx)
