"""Replace ONE aligned 4-byte word of the running SP-16 application's code, through /proc/<pid>/mem (no ptrace stop).

Runs ON THE UNIT (python 2.4; also python 3 for the tests), script on stdin, as root over netdbg SSH:

    sp16ssh 'python - <pid> <va_hex> <expect_hex8> <new_hex8> check' < code_patch.py    # verify only
    sp16ssh 'python - <pid> <va_hex> <expect_hex8> <new_hex8>'       < code_patch.py    # apply
    sp16ssh 'python - <pid> <va_hex> <new_hex8> <expect_hex8>'       < code_patch.py    # revert (bytes swapped)

expect/new are the 4 bytes in memory order (little-endian), e.g. 0520a0e1 for `mov r2, r5`.

Guards (any failure: exit status 2, nothing written):
  * va is 4-aligned and expect/new are 4 bytes each;
  * va lies inside an r-x mapping of a file whose name ends in /EP085_Main_R (override: SP16_APP);
  * the 4 bytes there equal expect.
The kernel's /proc/<pid>/mem write breaks copy-on-write on that one private text page (the file on the unit is not
modified; a restart reverts the patch) and, for an executable mapping, keeps the I-cache coherent for the range.
On a 1.60 unit (kernel 3.0.101, Cortex-A9 SMP) the patched code ran at its next call and the revert likewise
(docs/ramwrite.md); check the effect on your unit rather than trusting this.
"""
import os, sys, binascii

PROC = os.environ.get('SP16_PROC', '/proc')
APP = os.environ.get('SP16_APP', '/EP085_Main_R')


def out(s):
    sys.stdout.write(s + '\n'); sys.stdout.flush()


def hx(b):
    return binascii.hexlify(b).decode('ascii')


def main(argv):
    if len(argv) < 5:
        out(__doc__); return 2
    pid = int(argv[1]); va = int(argv[2], 16)
    try:
        exp = binascii.unhexlify(argv[3]); new = binascii.unhexlify(argv[4])
    except (TypeError, ValueError):
        out('ABORT: expect/new must be hex, nothing written'); return 2
    check = len(argv) > 5 and argv[5] == 'check'
    if va % 4 or len(exp) != 4 or len(new) != 4:
        out('ABORT: va must be 4-aligned and expect/new 4 bytes each, nothing written'); return 2
    ok = 0
    for l in open('%s/%d/maps' % (PROC, pid)):
        p = l.split(); a, b = [int(x, 16) for x in p[0].split('-')]
        if a <= va and va + 4 <= b and p[1].startswith('r-x') and len(p) > 5 and p[-1].endswith(APP): ok = 1
    if not ok:
        out('ABORT: 0x%x is not in the app text mapping, nothing written' % va); return 2
    mode = os.O_RDWR
    if check: mode = os.O_RDONLY
    fd = os.open('%s/%d/mem' % (PROC, pid), mode)
    os.lseek(fd, va, 0); cur = os.read(fd, 4)
    out('0x%x now %s (expect %s)' % (va, hx(cur), hx(exp)))
    if cur != exp:
        out('ABORT: bytes differ, nothing written'); return 2
    if check: return 0
    os.lseek(fd, va, 0); n = os.write(fd, new)
    os.lseek(fd, va, 0); back = os.read(fd, 4)
    out('wrote %d bytes; read back %s' % (n, hx(back)))
    if back != new: return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
