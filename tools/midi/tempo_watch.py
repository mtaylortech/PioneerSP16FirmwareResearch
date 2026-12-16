# ON THE UNIT (python 2.4), read-only: python - <pid> <cm_hex> <secs>
# Prints 'T <unit_ms> <CM+0xd0 raw tempo> <CM+0xd8 clock tempo>' whenever either changes (polled every 10 ms).
import os, sys, struct, time
pid = int(sys.argv[1]); cm = int(sys.argv[2], 16); secs = float(sys.argv[3])
fd = os.open('/proc/%d/mem' % pid, os.O_RDONLY)
def rd(a, n):
    os.lseek(fd, a, 0); return os.read(fd, n)
if struct.unpack('<I', rd(cm, 4))[0] != 0x860ebc: sys.stdout.write('A not a ClockManager\n'); sys.exit(2)
last = None; end = time.time() + secs
while time.time() < end:
    v = struct.unpack('<dd', rd(cm + 0xd0, 16))
    if v != last:
        sys.stdout.write('T %d %.3f %.3f\n' % (int(time.time() * 1000), v[0], v[1])); sys.stdout.flush(); last = v
    time.sleep(0.01)
