"""SP-16 panel-input injector: the agent that runs ON THE UNIT (its python 2.4; also python 3 for the tests).

inject.py copies it to /tmp on the unit and starts it over the netdbg SSH link. It reads commands on stdin:

    python /tmp/sp16inj_agent.py PID HOOK_VA HOOK_ORIG HOOK_NEW CAVE_VA CAVE_ORIG CAVE_NEW DATA_VA DATA_LEN [WATCHDOG_S]
    python /tmp/sp16inj_agent.py @ARGFILE          (the same arguments from a file: dropbear limits the command length)

Values are hex except PID, DATA_LEN and WATCHDOG_S. CAVE_ORIG may be `from-exe`: the original cave bytes are then read
from the running application's own executable (/proc/PID/exe), at the file offset that /proc/PID/maps gives for the
cave address (the r-x mapping is page-granular, so its tail maps file bytes past the text segment).
It writes only through /proc/PID/mem (RAM only: an application restart or a power cycle undoes everything; the file on
the unit is never changed).

Commands (one per line; every reply is one line starting OK or ERR):
  PING                      -> OK
  STATE                     -> OK clean|installed|partial HOOK CAVE DATA   (each orig/new/other, data zero/dirty)
  STATUS                    -> OK threads=N R=.. S=.. armed=.. cnt_all=.. cnt_inj=.. uithread=..
  R VA LEN                  -> OK <hex>      (read anything readable)
  W VA HEX                  -> OK            (only inside [DATA_VA, DATA_VA+DATA_LEN), and only while installed)
  INSTALL                   -> OK installed  (guards: process, mappings, hook==orig, cave==orig, data all zero)
  REVERT                    -> OK reverted   (disarm, restore hook, wait 300 ms, restore cave, zero data)
  QUIT                      -> revert if needed, then exit
On EOF of stdin (ssh dropped, host script died): revert, then exit.
Watchdog: if installed and no command for WATCHDOG_S seconds (default 60): disarm (armed=0, masks cleared), keep the
hook in place (pure pass-through), and say so on stdout.

Settings for the tests: SP16_PROC (default /proc), SP16_APP (default /EP085_Main_R, the end of the executable path).
"""
import os, sys, time, select, binascii, struct

PROC = os.environ.get('SP16_PROC', '/proc')
APP = os.environ.get('SP16_APP', '/EP085_Main_R')


def out(s):
    sys.stdout.write(s + '\n'); sys.stdout.flush()


def hx(b):
    return binascii.hexlify(b).decode('ascii')


def unhex(s):
    return binascii.unhexlify(s)


def text(b):
    """bytes -> str on python 3; unchanged on python 2"""
    if not isinstance(b, str):
        b = b.decode('ascii')
    return b


def err():
    return sys.exc_info()[1]


class Agent:
    def __init__(self, argv):
        if len(argv) == 2 and argv[1].startswith('@'):
            f = open(argv[1][1:]); argv = [argv[0]] + f.read().split(); f.close()
        self.pid = int(argv[1])
        self.hook_va = int(argv[2], 16); self.hook_orig = unhex(argv[3]); self.hook_new = unhex(argv[4])
        self.cave_va = int(argv[5], 16); self.cave_new = unhex(argv[7])
        if argv[6] == 'from-exe':
            self.cave_orig = self.exe_bytes(self.cave_va, len(self.cave_new))
        else:
            self.cave_orig = unhex(argv[6])
        if len(self.cave_orig) != len(self.cave_new):
            raise Exception('cave orig/new lengths differ')
        self.data_va = int(argv[8], 16); self.data_len = int(argv[9])
        self.watchdog = 60.0
        if len(argv) > 10: self.watchdog = float(argv[10])
        self.zeros = unhex('00' * self.data_len)
        self.fd = None

    def exe_bytes(self, va, n):
        """the file's bytes behind va, as the kernel maps them: offset field of the app's r-x mapping + (va - start)"""
        exe = '%s/%d/exe' % (PROC, self.pid)
        if not os.readlink(exe).endswith(APP): raise Exception('pid %d is not the app' % self.pid)
        off = None
        for l in open('%s/%d/maps' % (PROC, self.pid)):
            p = l.split(); a, b = [int(x, 16) for x in p[0].split('-')]
            if a <= va and va + n <= b and p[1].startswith('r-x') and len(p) > 5 and p[-1].endswith(APP):
                off = int(p[2], 16) + (va - a)
        if off is None:
            raise Exception('0x%x is not in the app r-x mapping' % va)
        f = open(exe, 'rb')
        try:
            f.seek(off); b = f.read(n)
        finally:
            f.close()
        if len(b) != n:
            raise Exception('short read from the executable')
        return b

    # ---- guards
    def maps(self):
        res = []
        for l in open('%s/%d/maps' % (PROC, self.pid)):
            p = l.split(); a, b = [int(x, 16) for x in p[0].split('-')]
            name = ''
            if len(p) > 5: name = p[-1]
            res.append((a, b, p[1], name))
        return res

    def in_map(self, va, n, perm, namecheck):
        for a, b, pm, name in self.maps():
            if a <= va and va + n <= b and pm.startswith(perm) and namecheck(name): return 1
        return 0

    def guard_process(self):
        exe = os.readlink('%s/%d/exe' % (PROC, self.pid))
        if not exe.endswith(APP): raise Exception('pid %d is %s, not the app' % (self.pid, exe))
        isapp = lambda n: n.endswith(APP)
        if not self.in_map(self.hook_va, 4, 'r-x', isapp): raise Exception('hook not in app text')
        if not self.in_map(self.cave_va, len(self.cave_new), 'r-x', isapp): raise Exception('cave not in app text')
        if not self.in_map(self.data_va, self.data_len, 'rw', lambda n: n == '[heap]' or n.endswith(APP)):
            raise Exception('data not in an app rw or heap mapping')
        if (self.data_va & ~0xfff) != ((self.data_va + self.data_len - 1) & ~0xfff): raise Exception('data crosses a page')

    def open(self):
        if self.fd is None: self.fd = os.open('%s/%d/mem' % (PROC, self.pid), os.O_RDWR)

    def rd(self, va, n):
        self.open(); os.lseek(self.fd, va, 0); return os.read(self.fd, n)

    def wr(self, va, data):
        self.open(); os.lseek(self.fd, va, 0)
        n = os.write(self.fd, data)
        if n != len(data): raise Exception('short write %d/%d at 0x%x' % (n, len(data), va))
        if self.rd(va, len(data)) != data: raise Exception('read-back mismatch at 0x%x' % va)

    def state(self):
        h = self.rd(self.hook_va, 4); c = self.rd(self.cave_va, len(self.cave_new)); d = self.rd(self.data_va, self.data_len)
        hs = 'other'; cs = 'other'
        if h == self.hook_orig: hs = 'orig'
        if h == self.hook_new: hs = 'new'
        if c == self.cave_orig: cs = 'orig'
        if c == self.cave_new: cs = 'new'
        ds = 'dirty'
        if d == self.zeros: ds = 'zero'
        st = 'partial'
        if hs == 'orig' and cs == 'orig' and ds == 'zero': st = 'clean'
        if hs == 'new' and cs == 'new': st = 'installed'
        return st, hs, cs, ds

    def status(self):
        cnt = {}
        tdir = '%s/%d/task' % (PROC, self.pid)
        tids = os.listdir(tdir)
        for t in tids:
            try:
                for l in open('%s/%s/status' % (tdir, t)):
                    if l.startswith('State:'):
                        s = l.split()[1]; cnt[s] = cnt.get(s, 0) + 1
            except IOError:
                pass
        armed, all_, inj = struct.unpack('<III', self.rd(self.data_va, 12))
        ut, = struct.unpack('<I', self.rd(self.data_va + 0x1c, 4))
        keys = list(cnt.keys()); keys.sort()
        return 'threads=%d %s armed=%d cnt_all=%d cnt_inj=%d uithread=0x%x' % (
            len(tids), ' '.join(['%s=%d' % (k, cnt[k]) for k in keys]), armed, all_, inj, ut)

    def install(self):
        self.guard_process()
        st, hs, cs, ds = self.state()
        if st == 'installed': return 'already installed'
        if not (hs == 'orig' and cs == 'orig' and ds == 'zero'):
            raise Exception('not clean: hook=%s cave=%s data=%s, nothing written' % (hs, cs, ds))
        self.wr(self.cave_va, self.cave_new)      # cave first (read back), so the branch never reaches a half-written cave
        self.wr(self.hook_va, self.hook_new)      # one aligned word: the old or the new instruction runs, never a mix
        return 'installed'

    def disarm(self):
        self.wr(self.data_va, unhex('00' * 4))
        self.wr(self.data_va + 0x20, unhex('00' * 0x100))

    def revert(self):
        st, hs, cs, ds = self.state()
        if hs == 'new' or cs == 'new':
            self.disarm(); time.sleep(0.05)
        if hs == 'new': self.wr(self.hook_va, self.hook_orig)
        elif hs != 'orig': raise Exception('hook bytes unknown, not touched')
        time.sleep(0.3)   # let any thread inside the cave leave it
        if cs == 'new': self.wr(self.cave_va, self.cave_orig)
        elif cs != 'orig': raise Exception('cave bytes unknown, not touched')
        if self.rd(self.data_va, self.data_len) != self.zeros: self.wr(self.data_va, self.zeros)
        return 'reverted ' + ' '.join(self.state())

    def handle(self, line):
        p = line.split()
        if not p: return 'OK'
        c = p[0].upper()
        if c == 'PING': return 'OK'
        if c == 'STATE': return 'OK ' + ' '.join(self.state())
        if c == 'STATUS': return 'OK ' + self.status()
        if c == 'R':
            return 'OK ' + hx(self.rd(int(p[1], 16), int(p[2])))
        if c == 'W':
            va = int(p[1], 16); data = unhex(p[2])
            if va < self.data_va or va + len(data) > self.data_va + self.data_len: return 'ERR outside data area'
            if self.state()[0] != 'installed': return 'ERR not installed'
            self.wr(va, data); return 'OK'
        if c == 'INSTALL': return 'OK ' + self.install()
        if c == 'REVERT': return 'OK ' + self.revert()
        return 'ERR unknown command'

    def run(self):
        self.guard_process()
        out('OK agent pid=%d state=%s' % (self.pid, ' '.join(self.state())))
        last = time.time(); dog_fired = 0
        buf = ''
        while 1:
            r, w, e = select.select([0], [], [], 1.0)
            if not r:
                if not dog_fired and time.time() - last > self.watchdog and self.state()[0] == 'installed':
                    try:
                        self.disarm(); out('WATCHDOG disarmed after %.0f s idle' % self.watchdog)
                    except Exception:
                        out('WATCHDOG error %s' % err())
                    dog_fired = 1
                continue
            chunk = os.read(0, 65536)
            if not chunk:
                try: out('EOF ' + self.revert())
                except Exception: out('EOF revert error %s' % err())
                return
            buf = buf + text(chunk)
            while '\n' in buf:
                line, buf = buf.split('\n', 1)
                last = time.time(); dog_fired = 0
                if line.strip().upper() == 'QUIT':
                    try: out('OK quit ' + self.revert())
                    except Exception: out('ERR quit revert %s' % err())
                    return
                try:
                    out(self.handle(line))
                except Exception:
                    out('ERR %s' % err())


if __name__ == '__main__':
    try:
        a = Agent(sys.argv)
    except Exception:
        out('ERR start %s' % err()); sys.exit(2)
    a.run()
