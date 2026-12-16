#!/usr/bin/env python3
"""Synthetic control-panel input for a Pioneer SP-16 on stock 1.60, over the netdbg root SSH. RAM only.

    from inject import Injector
    with Injector() as sp:               # installs the hook (disarmed until the first action); reverts on exit
        sp.press("HOME")                 # names from input-map.tsv (also "k1", "STEP 1", "PLAY", ...)
        sp.hold("SHIFT"); sp.encoder(1, +1); sp.release("SHIFT")
        sp.pad(1, 600, ms=150)           # pad 1-16, raw pressure 0-1023
        sp.encoder("push", -2)           # encoders 1-6, "push" = the push encoder
        sp.knob("MAIN OUT", 512); sp.knob_release("MAIN OUT")   # override (jumps back to the real knob on release)
        sp.grab("shot.png"); sp.leds()   # screen PNG; decoded LED output frame

CLI:  inject.py press HOME | hold SHIFT 500 | pad 1 600 | encoder 1 +3 | touch 600 60 | grab out.png | leds | status
      | state | revert
Settings: SP16_KEY (default ~/.ssh/sp16_netdbg), SP16_HOST (default 10.16.16.2), as for ../netdbg/mac/sp16ssh.
Design and evidence: docs/input-injection.md. The unit agent (agent.py) reverts by itself if this script dies or the
link drops. Firmware 1.60 only: the agent compares every byte it will replace before it writes anything.
"""
import atexit, csv, json, os, signal, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
KEY = os.path.expanduser(os.environ.get("SP16_KEY", "~/.ssh/sp16_netdbg"))
HOST = "root@" + os.environ.get("SP16_HOST", "10.16.16.2")
CTL = "/tmp/sp16-ssh-%C"      # shared with ../screen/fbgrab.py; short (Unix socket path limit; macOS $TMPDIR is too long)
SSH = ["ssh", "-i", KEY, "-o", "IdentitiesOnly=yes", "-o", "KexAlgorithms=+diffie-hellman-group1-sha1",
       "-o", "HostKeyAlgorithms=+ssh-rsa", "-o", "PubkeyAcceptedAlgorithms=+ssh-rsa",
       # netdbg makes a new host key at every boot; use a direct cable only (docs/upd-agent-guide/NETDBG.md#safety)
       "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
       "-o", "LogLevel=ERROR", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
       "-o", "ControlMaster=auto", "-o", "ControlPath=" + CTL, "-o", "ControlPersist=120", HOST]
INPUT_MAP = os.path.join(REPO, "docs", "control-panel", "data", "input-map.tsv")
sys.path.insert(0, os.path.join(REPO, "tools", "screen"))
sys.path.insert(0, os.path.join(REPO, "tools", "panel"))
ENC_FIELDS = [0x30, 0x32, 0x34, 0x36, 0x38, 0x3a, 0x3c]          # encoders 1-6, then push encoder (index 6)
VOL_FIELDS = {0: 0x26, 1: 0x28, 2: 0x2a}


def load_names():
    """name/alias (upper case) -> (offset, bit) for buttons; volumes by name -> id"""
    buttons, vols = {}, {}
    for r in csv.DictReader(open(INPUT_MAP), delimiter="\t"):
        f = r["field"]
        if f == "button":
            off, bit = int(r["offset"], 16), int(r["bit_or_width"][1:])
            name = r["name"].upper(); k = int(r["id"])
            for alias in {name, name.split(" (")[0], "K%d" % k}:
                buttons[alias] = (off, bit)
            if "TEST MODE:" in name:
                buttons[name.split("TEST MODE: ")[1].rstrip(")")] = (off, bit)
        elif f == "encoder push":
            buttons["ENCODER PUSH"] = buttons["PUSH"] = (int(r["offset"], 16), int(r["bit_or_width"][1:]))
        elif f == "volume":
            vid = int(r["id"]); name = r["name"].upper()
            for alias in {name, name.split(" (")[0], str(vid)}:
                vols[alias] = vid
            if "TEST MODE:" in name:
                vols[name.split("TEST MODE: ")[1].rstrip(")")] = vid
    return buttons, vols


BUTTONS, VOLUMES = load_names()


def find_pid():
    cmd = "for d in /proc/[0-9]*; do [ \"$(cat $d/comm 2>/dev/null)\" = EP085_Main_R ] && echo ${d#/proc/}; done; true"
    pids = subprocess.run(SSH + [cmd], stdout=subprocess.PIPE, check=True, text=True).stdout.split()
    if len(pids) != 1:
        raise SystemExit("expected one EP085_Main_R, found %r" % pids)
    return int(pids[0])


# 1.60 UITouchPanel calibration as read from one unit's live object (2026-12-16). Read your own with touch_params().
TOUCH_160 = {"cx": 940, "cy": 87, "sx": 0.82949, "sy": 0.51990, "xmin": 45, "xmax": 967, "ymin": 45, "ymax": 908}


def raw_to_px(p, x, y):
    """what the app does with record fields 0x2C/0x2E (UITouchPanel::update 0x55d7b4, mapping at 0x55d958-0x55d9b4)"""
    return int(round((p["cx"] - x) * p["sx"])) + 40, int(round((y - p["cy"]) * p["sy"])) + 29


def px_to_raw(p, px, py):
    """inverse of raw_to_px: the raw x/y to put in the record so the app reports screen pixel (px, py)"""
    x = int(round(p["cx"] - (px - 40) / p["sx"])); y = int(round(p["cy"] + (py - 29) / p["sy"]))
    if not (p["xmin"] <= x <= p["xmax"] and p["ymin"] <= y <= p["ymax"]):
        raise ValueError("(%d,%d) -> raw (%d,%d) outside the valid touch range" % (px, py, x, y))
    return x, y


class Injector:
    def __init__(self, watchdog=60, verbose=False, install=True, shots="shots"):
        self.patch = json.load(open(os.path.join(HERE, "patch.json")))
        self.D = int(self.patch["data"]["va"], 16); self.L = self.patch["data"]["len"]; self.lay = self.patch["layout"]
        self.verbose = verbose; self.shots = shots
        self.mask = bytearray(128); self.val = bytearray(128)
        self.enc_req = [0] * 7
        self.pid = find_pid()
        p = self.patch
        args = "%d %s %s %s %s %s %s %s %d %d\n" % (
            self.pid, p["hook"]["va"][2:], p["hook"]["orig"], p["hook"]["new"], p["cave"]["va"][2:], "from-exe",
            p["cave"]["new"], p["data"]["va"][2:], self.L, watchdog)
        subprocess.run(SSH + ["cat > /tmp/sp16inj_agent.py"], input=open(os.path.join(HERE, "agent.py"), "rb").read(), check=True)
        subprocess.run(SSH + ["cat > /tmp/sp16inj_args"], input=args.encode(), check=True)
        self.proc = subprocess.Popen(SSH + ["python /tmp/sp16inj_agent.py @/tmp/sp16inj_args"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, bufsize=1)
        hello = self.proc.stdout.readline().strip()
        self.log("agent:", hello)
        if not hello.startswith("OK agent"):
            raise SystemExit("agent failed: %r" % hello)
        self.closed = False
        atexit.register(self.close)
        for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(s, self._sig)
        if install:
            self.install()

    # ---------------------------------------------------------------- plumbing
    def log(self, *a):
        if self.verbose: print(*a, flush=True)

    def _sig(self, signum, frame):
        self.close(); sys.exit(128 + signum)

    def cmd(self, line):
        self.proc.stdin.write(line + "\n"); self.proc.stdin.flush()
        while True:
            r = self.proc.stdout.readline()
            if not r: raise RuntimeError("agent gone (EOF)")
            r = r.strip()
            if r.startswith("WATCHDOG"): print(r, flush=True); continue
            if r.startswith("ERR"): raise RuntimeError("agent: %s (for %s)" % (r, line[:60]))
            return r[3:]

    def read(self, va, n): return bytes.fromhex(self.cmd("R %x %d" % (va, n)))
    def u32(self, va): return int.from_bytes(self.read(va, 4), "little")
    def _w(self, off, data): self.cmd("W %x %s" % (self.D + off, bytes(data).hex()))

    def install(self):
        r = self.cmd("INSTALL"); self.log("install:", r)
        t0 = time.time()
        while not self.counters()["uithread"]:          # the cave records UIThread* on the first record
            if time.time() - t0 > 2: raise RuntimeError("no panel record through the cave within 2 s")
            time.sleep(0.005)
        return r

    def revert(self):
        r = self.cmd("REVERT"); self.log("revert:", r); return r

    def state(self): return self.cmd("STATE")
    def status(self): return self.cmd("STATUS")

    def close(self):
        if getattr(self, "closed", True): return
        self.closed = True
        try:
            self.proc.stdin.write("QUIT\n"); self.proc.stdin.flush()
            r = self.proc.stdout.readline().strip(); print("injector:", r, flush=True)
            self.proc.wait(5)
        except Exception as e:
            print("injector close error:", e, flush=True)

    def __enter__(self): return self
    def __exit__(self, *a): self.close()

    def counters(self):
        d = self.read(self.D, 0x20)
        return {"armed": int.from_bytes(d[0:4], "little"), "cnt_all": int.from_bytes(d[4:8], "little"),
                "cnt_inj": int.from_bytes(d[8:12], "little"), "uithread": int.from_bytes(d[0x1c:0x20], "little")}

    def wait_records(self, n=2, timeout=1.0):
        """wait until the cave has passed n more records (each one has seen the current mask/values)"""
        c0 = self.u32(self.D + 4); t0 = time.time()
        while time.time() - t0 < timeout:
            if self.u32(self.D + 4) - c0 >= n: return True
            time.sleep(0.003)
        return False

    def _arm(self):
        self._w(0, (1).to_bytes(4, "little"))

    def _push(self, offs):
        """write val then mask for the touched bytes (one contiguous span), then arm"""
        lo, hi = min(offs), max(offs) + 1
        self._w(self.lay["val"] + lo, self.val[lo:hi])
        self._w(self.lay["mask"] + lo, self.mask[lo:hi])
        self._arm()

    # ---------------------------------------------------------------- controls
    def _button(self, name):
        key = str(name).upper()
        if key not in BUTTONS: raise KeyError("unknown button %r" % name)
        return BUTTONS[key]

    def hold(self, *names):
        offs = []
        for n in names:
            off, bit = self._button(n)
            self.mask[off] |= 1 << bit; self.val[off] |= 1 << bit; offs.append(off)
        self._push(offs)

    def release(self, *names, settle=3):
        offs = []
        for n in names:
            off, bit = self._button(n)
            self.val[off] &= ~(1 << bit) & 0xff; offs.append(off)
        self._push(offs)                       # released value goes out under the mask first
        self.wait_records(settle)
        for n in names:
            off, bit = self._button(n)
            self.mask[off] &= ~(1 << bit) & 0xff
        self._push(offs)                       # then the real panel has the bit again

    def press(self, *names, ms=100):
        self.hold(*names); self.wait_records(3); time.sleep(ms / 1000.0); self.release(*names)

    def pad(self, n, velocity=600, ms=120, hold=False):
        """pad n = 1..16; velocity = raw A/D max (the app calibrates it); min gate set to the same value"""
        if not 1 <= n <= 16: raise ValueError(n)
        i = n - 1; mx, mn = 0x06 + 2 * i, 0x3f + 2 * i; v = max(60, min(int(velocity), 1023))
        for o in (mx, mn):
            self.val[o:o + 2] = v.to_bytes(2, "little"); self.mask[o:o + 2] = b"\xff\xff"
        self._push([mx, mx + 1]); self._push([mn, mn + 1])
        if hold: return
        self.wait_records(3); time.sleep(ms / 1000.0); self.pad_release(n)

    def pad_release(self, n):
        i = n - 1; mx, mn = 0x06 + 2 * i, 0x3f + 2 * i
        for o in (mx, mn):
            self.val[o:o + 2] = b"\0\0"; self.mask[o:o + 2] = b"\0\0"
        self._push([mx, mx + 1]); self._push([mn, mn + 1])

    def encoder(self, enc, detents, timeout=2.0):
        """enc 1..6 or 'push'; detents signed (clockwise +). Each call is delivered exactly once."""
        j = 6 if str(enc).lower() in ("push", "0") else int(enc) - 1
        if not 0 <= j <= 6: raise ValueError(enc)
        self._arm()
        left = int(detents)
        while left:
            step = max(-100, min(100, left)); left -= step
            self.enc_req[j] = (self.enc_req[j] + step) & 0xff
            self._w(self.lay["enc_req"] + j, [self.enc_req[j]])
            t0 = time.time()
            while self.read(self.D + self.lay["enc_done"] + j, 1)[0] != self.enc_req[j]:
                if time.time() - t0 > timeout: raise RuntimeError("encoder pulse not consumed")
                time.sleep(0.003)

    def knob(self, name, value):
        vid = VOLUMES[str(name).upper()]; o = VOL_FIELDS[vid]; v = max(0, min(int(value), 1023))
        self.val[o:o + 2] = v.to_bytes(2, "little"); self.mask[o:o + 2] = b"\xff\xff"; self._push([o, o + 1])

    def knob_release(self, name):
        o = VOL_FIELDS[VOLUMES[str(name).upper()]]
        self.val[o:o + 2] = b"\0\0"; self.mask[o:o + 2] = b"\0\0"; self._push([o, o + 1])

    def release_all(self):
        self.mask = bytearray(128); self.val = bytearray(128)
        self._w(self.lay["val"], self.val); self._w(self.lay["mask"], self.mask)

    # ---------------------------------------------------------------- touchscreen (UITouchPanel = record 0x2C/0x2E)
    def touch_params(self):
        """read the live UITouchPanel object (W+0xc2c, W = [[UIThread+0x324]+8]) and return its calibration
        (docs/input-injection.md#the-touchscreen)"""
        ut = self.counters()["uithread"]
        mgr = self.u32(ut + 0x324); W = self.u32(mgr + 8); T = W + 0xc2c
        b = self.read(T, 0xa4)
        i = lambda o: int.from_bytes(b[o:o + 4], "little", signed=True)
        import struct as _s
        f = lambda o: _s.unpack_from("<f", b, o)[0]
        return {"T": T, "x0": i(0x14), "y0": i(0x18), "w": i(0x1c), "h": i(0x20), "tol": i(0x24), "cx": i(0x38),
                "cy": i(0x3c), "xmax": i(0x48), "ymin": i(0x4c), "xmin": i(0x50), "ymax": i(0x54), "sx": f(0x58),
                "sy": f(0x5c), "raw": (i(0x74), i(0x78)), "last_px": (i(0x84), i(0x88)), "down": b[0x70]}

    def px_to_raw(self, px, py, p=None):
        return px_to_raw(p or self.touch_params(), px, py)

    def touch(self, px, py, ms=120, p=None):
        """tap the screen at pixel (px, py): hold a valid x/y for ms, then hand the fields back to the real panel"""
        x, y = self.px_to_raw(px, py, p)
        self.val[0x2c:0x2e] = x.to_bytes(2, "little"); self.val[0x2e:0x30] = y.to_bytes(2, "little")
        self.mask[0x2c:0x30] = b"\xff" * 4
        self._push([0x2c, 0x2f]); self.wait_records(6); time.sleep(ms / 1000.0)
        self.val[0x2c:0x30] = bytes(4); self.mask[0x2c:0x30] = bytes(4); self._push([0x2c, 0x2f])
        return x, y

    # ---------------------------------------------------------------- observation
    def rx_raw(self):
        ut = self.counters()["uithread"]
        return self.read(self.u32(ut + 0xd8), 128) if ut else None

    def tx_frame(self):
        ut = self.counters()["uithread"]
        return self.read(self.u32(ut + 0xe0), 128) if ut else None

    def leds(self):
        import panel_frames
        f = self.tx_frame()
        return panel_frames.parse_output(f) if f else None

    def grab(self, path=None):
        """save the screen as PNG (one read of /dev/fb0; see ../screen/README.md). Returns the path."""
        import fbgrab
        g = fbgrab.grab(0, SSH)
        if path is None:
            path = os.path.join(self.shots, "sp16-%s.png" % time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        fbgrab.write_png(path, g["w"], g["h"], fbgrab.to_rgb(g))
        return path


def _cli(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); return 0
    c, a = argv[0], argv[1:]
    with Injector(verbose=True, install=c not in ("status", "state", "revert", "grab", "leds")) as sp:
        if c == "press": sp.press(*a[:1], ms=int(a[1]) if len(a) > 1 else 100)
        elif c == "hold": sp.hold(a[0]); time.sleep(int(a[1]) / 1000.0 if len(a) > 1 else 0.5); sp.release(a[0])
        elif c == "pad": sp.pad(int(a[0]), int(a[1]) if len(a) > 1 else 600)
        elif c == "encoder": sp.encoder(a[0], int(a[1]))
        elif c == "touch": print("raw", sp.touch(int(a[0]), int(a[1])))
        elif c == "grab": print(sp.grab(a[0] if a else None))
        elif c == "leds": print(json.dumps(sp.leds()))
        elif c in ("status", "state"): print(sp.status(), "|", sp.state())
        elif c == "revert": print(sp.revert())
        else: print("unknown command", c); return 2
        print(sp.status())
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
