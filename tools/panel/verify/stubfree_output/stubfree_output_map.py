"""H17 (cycle 19) copy of experiments/H15-emulated-output-map-r2-160-20261213/h15r2_output_map.py. Changes (diff in
scratch/c0b_carryover.txt): stimulus set "S" (STEP 1, PLAY x2, S-PAD arm window, pad 0); --stubs play,step,pad with
--stub-box-off (0x18 = real tid field, 0x1c = C4a neighbour) and --stub-pad-off (0 real, 1 neighbour); stub hooks
S-PLAY (0x197fd0 entry, restore at handler return 0x1d191c/0x1d1a90), S-STEP (0x19bb74 entry, restore 0x1e2d60),
S-PAD (one poke at the first record of window S03_spad_arm); DIAG hooks on the dispatch/getColor paths. Every stub
write/restore is logged as kind "stub". Predictions: scratch/h17_predictions.tsv (sha-pinned before run 1).
--- previous docstring follows ---
H15 retry (cycle 17) copy of experiments/H15-emulated-output-map-160-20261213/h15_output_map.py (sha 0e4ef1bf...).
Changes in this copy (all additive; diff in scratch/diff_h15_vs_h15r2.txt): stimulus set "T" (PadController TRACK
button 2 = record 0x01 b4, twins, F42 replication) and DIAG hooks on the PadController button handler 0x1d47d8 /
getState 0x1d439c (TRACK path preconditions). Predictions: scratch/h15r2_predictions.tsv (hashed before run1).
--- original docstring follows ---
H15 (cycle 16): emulated output map. Copy of experiments/H11-emulated-input-map-160-20261213/h11_input_map.py
(sha 09426101...; scope guards, network deny, write guard, adapter, cdc stub, input hooks unchanged). Added for H15:
  * H15 stimulus table (per-stimulus hold/gap) and --control (same timeline, every stimulus record replaced by neutral);
  * producer hooks in UIOutputManager vtbl[2] 0x55f888: 0x55f8f4 (after single provider vtbl[3]: r4=k, r0=on,
    [sp+0xf]=flag), 0x55fa24 (after RGB provider vtbl[2]: r4=k, r7/r8/r10=c0/c1/c2), 0x55fc50 (return: per-frame
    element snapshot diff + interceptor vector [mgr+0x3e4..0x3e8]);
  * Tx frame content at the ioctl boundary: per-frame diff vs the previous frame, tagged with the last walked seq and
    the producer call count; full frame hex on change and every 200 frames.

Derived from upstream/probe.py (PioneerSP16 emulation-20261008, baseline flags --library-aliases --high-loader
--null-audio --local-ipc --epoll-fixture --fast --correct-arm-tls) and upstream/queued_panel.py (unchanged, imported).
Emulated-runtime only. This interpreter runs OUTSIDE the OS sandbox, so scope is enforced here:
  * guest network: socket/connect/bind/listen/accept/... denied (-EPERM) and logged; socketpair AF_UNIX only;
    send/recv-family calls allowed only on those local socketpair fds;
  * guest file writes: open/openat/creat with write flags, rename, mkdir, rmdir, unlink(at), truncate, chmod are
    allowed only if the host path resolves inside scratch/rootfs (or is an explicit fixture mapping); else -EACCES;
  * host writes by this script: scratch/ only.
"""
from pathlib import Path
import argparse, collections, hashlib, json, os, select, signal, struct, sys, time, traceback, runpy, types

BASE = Path(__file__).resolve().parent
SCRATCH = BASE / "scratch"
ROOT = SCRATCH / "rootfs"
APP = ROOT / "root/pdj/EP085_Main_R"
PINNED = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"
sys.path.insert(0, str(BASE / "upstream"))

try:
    import keystone  # noqa: F401
except ImportError:  # same fallback as upstream probe.py (no instruction assembly needed)
    kdir = Path(sys.prefix) / "lib/python3.10/site-packages/keystone"
    mod = types.ModuleType("keystone")
    for k, v in runpy.run_path(str(kdir / "keystone_const.py")).items():
        if k.startswith("KS_"): setattr(mod, k, v)
    class _NoKs:
        def __init__(self, *a, **k): raise RuntimeError("no assembler")
    mod.Ks = _NoKs; mod.KsError = RuntimeError; sys.modules["keystone"] = mod

import gevent
from qiling import Qiling
from qiling.const import QL_VERBOSE, QL_INTERCEPT
from qiling.os.mapper import QlFsMappedObject
from qiling.os.posix.syscall.sched import ql_syscall_clone
from qiling.os.posix.syscall.socket import ql_syscall_socketpair
import importlib
qsock = importlib.import_module("qiling.os.posix.syscall.socket")
from qiling.os.posix.syscall.unistd import ql_syscall_read, ql_syscall_unlink, ql_syscall_unlinkat, ql_syscall_truncate
from qiling.os.posix.syscall.fcntl import ql_syscall_open, ql_syscall_openat, ql_syscall_creat, ql_syscall_rename
from qiling.os.posix.syscall.stat import ql_syscall_mkdir, ql_syscall_rmdir, ql_syscall_chmod
from qiling.os.posix.syscall.ioctl import ql_syscall_ioctl
import queued_panel
from queued_panel import QueuedPanel, PanelFactory, panel_read

ap = argparse.ArgumentParser()
ap.add_argument("--label", default="run1")
ap.add_argument("--seconds", type=int, default=90)
ap.add_argument("--inject-start", type=float, default=8.0, help="s after panel fd epoll registration")
ap.add_argument("--spacing", type=float, default=0.2, help="min wall s between injected records")
ap.add_argument("--baseline", type=int, default=30, help="neutral records before the first stimulus")
ap.add_argument("--hold", type=int, default=4, help="records per stimulus press")
ap.add_argument("--gap-frames", type=int, default=6, help="neutral records after each stimulus")
ap.add_argument("--stimuli", default="", help="comma list of stimulus name prefixes (default all)")
ap.add_argument("--go-after-regs", type=int, default=0,
                help="leave the neutral baseline only after this many addButtonObserver calls (0 = off)")
ap.add_argument("--post-reg-neutral", type=int, default=3, help="neutral records after registrations reach the count")
ap.add_argument("--fast-spacing", type=float, default=0.05, help="spacing used after the go-after-regs switch")
ap.add_argument("--no-panel", action="store_true", help="alternative (a): do not map the adapter")
ap.add_argument("--no-cdc-stub", action="store_true")
ap.add_argument("--control", action="store_true", help="C3: same schedule, every stimulus record replaced by neutral")
ap.add_argument("--go-after-hook", default="", help="P94: NAME:N, also wait until hook NAME has fired N times")
ap.add_argument("--early-audio-start", action="store_true", help="P94: call the model's slot 50 (start audio) right after the model factory returns, instead of after the UI build")
ap.add_argument("--stubs", default="", help="H17: comma list of play,step,pad (default none)")
ap.add_argument("--stub-box-off", type=lambda x: int(x, 0), default=0x18, help="H17: AsyncTaskBox tid field (0x1c = C4a)")
ap.add_argument("--stub-pad-off", type=lambda x: int(x, 0), default=0, help="H17: calibration byte offset (1 = C4a)")
args = ap.parse_args()

started = time.monotonic()
LOG = open(SCRATCH / f"{args.label}-events.jsonl", "w")
events, kind_counts = [], collections.Counter()
CAP = 400


def el(): return round(time.monotonic() - started, 6)


def event(kind, cap=CAP, echo=False, **values):
    key = kind + ":" + str(values.get("at", ""))  # cap per kind and per hook name
    kind_counts[key] += 1
    if kind_counts[key] > cap: return
    row = {"t": el(), "kind": kind, **values}
    events.append(row)
    LOG.write(json.dumps(row) + "\n"); LOG.flush()
    if echo: print("H17 " + json.dumps(row)[:300], flush=True)


# ---------------------------------------------------------------- records (X-25, LE @0x7C) and schedule (wire format)
def crc_x25(data):
    v = 0xffff
    for b in data:
        v ^= b
        for _ in range(8): v = (v >> 1) ^ (0x8408 if v & 1 else 0)
    return v ^ 0xffff


def seal(rec):
    rec = bytearray(rec); struct.pack_into("<H", rec, 0x7c, crc_x25(rec[:0x7c])); return bytes(rec)


def neutral():  # type 1; buttons/pads/encoders 0; volumes 0x0200 BE; touch 0x03FF/0x03FF BE (no touch)
    r = bytearray(128); r[0] = 1
    for off in (0x26, 0x28, 0x2a): struct.pack_into(">H", r, off, 0x0200)
    for off in (0x2c, 0x2e): struct.pack_into(">H", r, off, 0x03ff)
    return r


def stim(**kw):  # kw: bits=[(off,bit)], be16=[(off,val)], badcrc=bool
    r = neutral()
    for off, bit in kw.get("bits", []): r[off] |= 1 << bit
    for off, val in kw.get("be16", []): struct.pack_into(">h" if val < 0 else ">H", r, off, val)
    r = bytearray(seal(r))
    if kw.get("badcrc"): r[0x7c] ^= 0x01  # payload kept, stored CRC wrong
    return bytes(r)


STIMULI = [  # name, record, hold, gap; predictions live in h15_predictions.tsv (static, written before run1)
    ("P01_pad0", stim(be16=[(0x06, 0x0200), (0x3f, 0x0200)]), 4, 10),
    ("P02_shift_pad1", stim(be16=[(0x08, 0x0200), (0x41, 0x0200)]), 4, 10),
    ("P03_step1_a", stim(bits=[(0x03, 0)]), 3, 8),
    ("P04_step1_b", stim(bits=[(0x03, 0)]), 3, 8),
    ("P05_shift_step2", stim(bits=[(0x03, 1)]), 3, 8),
    ("P06_play_badcrc", stim(bits=[(0x02, 3)], badcrc=True), 3, 6),
    ("P07_shift_stop", stim(bits=[(0x02, 2)]), 3, 6),
    ("P08_play_a", stim(bits=[(0x02, 3)]), 3, 20),
    ("P09_play_b", stim(bits=[(0x02, 3)]), 3, 20),
    ("P10_mode13", stim(bits=[(0x02, 7)]), 3, 8),
    # run3 set (predictions in h15_predictions_r3.tsv, written after run1, before run3)
    ("R02_shift_rib11", stim(bits=[(0x02, 5)]), 3, 8),
    ("R01_rib10_a", stim(bits=[(0x02, 4)]), 3, 8),
    ("R03_rib10_badcrc", stim(bits=[(0x02, 4)], badcrc=True), 3, 6),
    ("R04_rib10_b", stim(bits=[(0x02, 4)]), 3, 8),
    ("R05_dsf15_a", stim(bits=[(0x05, 5)]), 3, 8),
    ("R06_dsf15_b", stim(bits=[(0x05, 5)]), 3, 8),
    ("R07_mode13", stim(bits=[(0x02, 7)]), 3, 8),
    ("R08_play", stim(bits=[(0x02, 3)]), 3, 10),
    ("R09_step1", stim(bits=[(0x03, 0)]), 3, 8),
    # run5 set (predictions in h15_predictions_r5.tsv, written after run3/run4ctl, before run5)
    ("Q06_shift_btn12", stim(bits=[(0x02, 6)]), 3, 8),
    ("Q01_rib11_p1", stim(bits=[(0x02, 5)]), 3, 8),
    ("Q02_rib11_p2", stim(bits=[(0x02, 5)]), 3, 8),
    ("Q03_rib11_p3", stim(bits=[(0x02, 5)]), 3, 8),
    ("Q04_rib11_p4", stim(bits=[(0x02, 5)]), 3, 8),
    ("Q07_rib11_badcrc", stim(bits=[(0x02, 5)], badcrc=True), 3, 6),
    ("Q05_rib10_rep", stim(bits=[(0x02, 4)]), 3, 8),
    # cycle-17 set T (predictions in scratch/h15r2_predictions.tsv, hashed before run1 of cycle 17)
    ("T01_track_a", stim(bits=[(0x01, 4)]), 3, 8),
    ("T00_shift_fav", stim(bits=[(0x01, 3)]), 3, 8),
    ("T02_track_badcrc", stim(bits=[(0x01, 4)], badcrc=True), 3, 6),
    ("T03_track_b", stim(bits=[(0x01, 4)]), 3, 8),
    ("T04_rib10_rep", stim(bits=[(0x02, 4)]), 3, 8),
    ("T05_track_c", stim(bits=[(0x01, 4)]), 3, 8),
    ("T06_shift_mute", stim(bits=[(0x01, 5)]), 3, 8),
    # cycle-19 H17 set S (predictions in scratch/h17_predictions.tsv, sha-pinned before run 1). Order matters (C0(c)).
    # gaps shortened after run1 (run1: 10/12/12/12/12; registration at ~138.7 s cut the pad window at the 150 s deadline)
    ("S01_step1", stim(bits=[(0x03, 0)]), 3, 6),
    ("S02_play_a", stim(bits=[(0x02, 3)]), 3, 6),
    ("S03_play_b", stim(bits=[(0x02, 3)]), 3, 6),
    ("S04_spad_arm", None, 1, 8),  # neutral window; S-PAD poke at its first record
    ("S05_pad0", stim(be16=[(0x06, 0x0200), (0x3f, 0x0200)]), 4, 8),
]
STIMULI = [(n, r if r is not None else seal(neutral()), h, g) for n, r, h, g in STIMULI]
if args.stimuli:
    STIMULI = [t for t in STIMULI if any(t[0].startswith(x) for x in args.stimuli.split(","))]
NEUTRAL = seal(neutral())
PLAN = [("BASE", "base", NEUTRAL)] * args.baseline
for sname, rec, hold, gap in STIMULI:
    PLAN += [(sname, "press", NEUTRAL if args.control else rec)] * hold + [(sname, "release", NEUTRAL)] * gap
STUBS = set(x for x in args.stubs.split(",") if x)
assert STUBS <= {"play", "step", "pad"}, STUBS
PLAN = [(i, n, ph, r) for i, (n, ph, r) in enumerate(PLAN)]
(SCRATCH / f"{args.label}-plan.json").write_text(json.dumps(
    [{"seq": i, "stimulus": n, "phase": ph, "sha256": hashlib.sha256(r).hexdigest(), "hex": r.hex(),
      "x25_ok": crc_x25(r[:0x7c]) == struct.unpack_from("<H", r, 0x7c)[0]} for i, n, ph, r in PLAN], indent=0) + "\n")
event("plan", echo=True, records=len(PLAN), stimuli=[t[0] for t in STIMULI], control=args.control,
      stubs=sorted(STUBS), stub_box_off=hex(args.stub_box_off), stub_pad_off=args.stub_pad_off)

# ---------------------------------------------------------------- state
ql = None
deadline_reached = False
ipc_fds = set()
panel_fds, cdc_fds = set(), set()
panel_reg_time = None
inj = {"idx": 0, "last_enqueue": None, "pending_seq": None, "delivered_seq": None}
conv = {"current": None, "seq": None}
walk = {"seq": None, "impl": None, "n": 0, "last": None}
prod = {"n": 0, "single": {}, "rgb": {}, "prev_single": {}, "prev_rgb": {}, "mgr": None, "icount": None}
txs = {"prev": None, "changes": 0}
hook_counts = collections.Counter()
rtti_cache = {}
uithread = {"this": None, "frame_buf": None, "frame_len": None}
rx_log = []
thread_names = {}
faults = []
ROOT_REAL = os.path.realpath(ROOT)


def tid():
    try: return ql.os.thread_management.cur_thread.id
    except Exception: return None


def deadline(*_):
    global deadline_reached
    if not deadline_reached:
        deadline_reached = True
        event("deadline_stop", echo=True, requested_seconds=args.seconds)
    raise TimeoutError("bounded run deadline")


# ---------------------------------------------------------------- scope guards
def nparams(fn):
    from inspect import signature, Parameter
    return len([p for p in list(signature(fn).parameters.values())[1:] if p.kind == Parameter.POSITIONAL_OR_KEYWORD])


def deny(name):
    def h(q, a0, a1, a2):  # explicit params: Qiling passes args by the handler signature
        a = (a0, a1, a2)
        event("denied_syscall", syscall=name, thread=tid(), args=[hex(x) for x in a[:3]])
        return -1  # -EPERM
    return h


def host_inside_root(q, vpath):
    absv = q.os.path.virtual_abspath(vpath)
    if q.os.fs_mapper.has_mapping(absv): return True, absv, "mapped"
    host = q.os.path.virtual_to_host_path(absv)
    real = os.path.realpath(host)
    return (real == ROOT_REAL or real.startswith(ROOT_REAL + os.sep)), absv, real


WRITE_FLAGS = 0x1 | 0x2 | 0x40 | 0x200 | 0x400


def guarded_path(name, orig, path_idx, flags_idx=None):
    n = nparams(orig)
    def h(q, a0, a1, a2, a3, a4, a5):
        a = (a0, a1, a2, a3, a4, a5)[:n]
        try:
            if flags_idx is not None and not (a[flags_idx] & WRITE_FLAGS):
                vp = q.os.utils.read_cstring(a[path_idx])
                if "subucom" in vp or "cdc_spi" in vp:
                    event("path_open", echo=True, syscall=name, path=vp, thread=tid())
                r = orig(q, *a)
                if not vp.startswith(("/opt/", "/lib/", "/usr/lib/")): event("ro_open", cap=5000, syscall=name, path=vp, thread=tid(), fd=r)  # P94
                return r
            vp = q.os.utils.read_cstring(a[path_idx])
            if name == "openat" and not vp.startswith("/") and a[0] not in (0xffffff9c, -100):
                event("write_denied", syscall=name, path=vp, reason="relative-to-dirfd"); return -13
            ok, absv, real = host_inside_root(q, vp)
            if "subucom" in vp or "cdc_spi" in vp:
                event("path_open", echo=True, syscall=name, path=vp, thread=tid())
            if not ok:
                event("write_denied", echo=True, syscall=name, path=vp, host=real); return -13
            event("guest_write_path", cap=200, syscall=name, path=absv)
            return orig(q, *a)
        except Exception as exc:
            event("guard_error", syscall=name, error=str(exc)); return -13
    return h


def clone_guard(q, flags, child_stack, parent_tidptr, newtls, child_tidptr):
    event("clone", flags=hex(flags))
    if not flags & 0x100: return -1
    return ql_syscall_clone(q, flags, child_stack, parent_tidptr, newtls, child_tidptr)


def local_socketpair(q, domain, socktype, protocol, sv):
    if domain != 1 or socktype & 15 not in (1, 2) or protocol != 0:
        event("denied_syscall", syscall="socketpair", domain=domain); return -97
    r = ql_syscall_socketpair(q, domain, socktype, protocol, sv)
    if r == 0:
        fds = [q.mem.read_ptr(sv + 4 * i) for i in range(2)]
        for fd in fds:
            ipc_fds.add(fd); os.set_blocking(q.os.fd[fd].fileno(), False)
        event("local_ipc_pair", fds=fds, thread=tid(), lr=hex(q.arch.regs.lr))
    return r


def ipc_only(name, orig):
    n = nparams(orig)
    def h(q, a0, a1, a2, a3, a4, a5):
        a = (a0, a1, a2, a3, a4, a5)[:n]
        if a[0] in ipc_fds: return orig(q, *a)
        event("denied_syscall", echo=True, syscall=name, fd=a[0]); return -1
    return h


# ---------------------------------------------------------------- devices
class CdcStub(QlFsMappedObject):
    """/dev/cdc_spi2.0 placeholder: never readable, accepts 'p' ioctls (logged). Not the panel."""
    def __init__(self): self._r, self._w = os.pipe()
    def fileno(self): return self._r
    def read(self, n): raise BlockingIOError(11, "empty")
    def write(self, d): raise OSError(95, "no")
    def close(self):
        for f in (self._r, self._w):
            try: os.close(f)
            except OSError: pass


factory = PanelFactory(max_records=len(PLAN))
tx_count = [0]


def is_panel(q, fd): return 0 <= fd < len(q.os.fd) and isinstance(q.os.fd[fd], QueuedPanel)


def is_cdc(q, fd): return 0 <= fd < len(q.os.fd) and isinstance(q.os.fd[fd], CdcStub)


def h_ioctl(q, fd, cmd, arg):
    cmd &= 0xffffffff
    if not (is_panel(q, fd) or is_cdc(q, fd)):
        return ql_syscall_ioctl(q, fd, cmd, arg)
    dev = "panel" if is_panel(q, fd) else "cdc"
    d, size, typ, nr = cmd >> 30, (cmd >> 16) & 0x3fff, (cmd >> 8) & 0xff, cmd & 0xff
    if typ != 0x70:
        event("ioctl", echo=True, dev=dev, fd=fd, cmd=hex(cmd), result=-25); return -25
    if dev == "panel" and nr == 0 and d == 1:  # SUBUCOM_IOC_MESSAGE(N)
        if size == 0 or size % 16:
            event("tx_reject", echo=True, cmd=hex(cmd)); return -22
        parts = []
        for i in range(size // 16):
            mid, _res, pid, pnum, nbytes, txb = struct.unpack("<BBBBIQ", bytes(q.mem.read(arg + 16 * i, 16)))
            data = bytes(q.mem.read(txb, nbytes)) if 0 < nbytes <= 4096 else b""
            parts.append({"multi_id": mid, "part_id": pid, "part_num": pnum, "bytes": nbytes, "tx_buf": hex(txb),
                          "data": data.hex()})
        tx_count[0] += 1
        if tx_count[0] <= 3: event("tx_frame", n=tx_count[0], bytes=parts[0]["bytes"] if parts else None)
        try: tx_record(bytes.fromhex(parts[0]["data"]) if parts else b"")
        except Exception as exc: event("tx_record_error", error=repr(exc))
        return 0
    if d == 2:  # _IOR: report 0 so the app issues the matching write (logged)
        q.mem.write(arg, bytes(size))
        event("ioctl", cap=200, echo=True, dev=dev, fd=fd, cmd=hex(cmd), dir="R", nr=nr, size=size, value=0, result=0)
        return 0
    if d == 1:
        val = int.from_bytes(bytes(q.mem.read(arg, size)), "little") if 0 < size <= 8 else None
        event("ioctl", cap=200, echo=True, dev=dev, fd=fd, cmd=hex(cmd), dir="W", nr=nr, size=size, value=val, result=0)
        return 0
    event("ioctl", echo=True, dev=dev, fd=fd, cmd=hex(cmd), result=-22); return -22


def tx_record(fr):
    """Per-frame Tx diff over 0x00-0x7F (CRC 0x7C/0x7D included but reported separately), tagged with the last walked
    record seq and the producer call count (producer return precedes the send in 0x56d040)."""
    prev = txs["prev"]; txs["prev"] = fr
    n = tx_count[0]
    if prev is None or len(prev) != len(fr):
        event("tx_full", cap=100000, n=n, prod_n=prod["n"], seq=walk["last"], hex=fr.hex(), why="first"); return
    diff = [[hex(i), prev[i], fr[i]] for i in range(len(fr)) if prev[i] != fr[i] and i not in (0x7c, 0x7d)]
    if diff:
        txs["changes"] += 1
        event("tx_diff", cap=100000, n=n, prod_n=prod["n"], seq=walk["last"], regs=hook_counts["addButtonObserver"],
              diff=diff, hex=fr.hex())
    elif n % 200 == 0:
        event("tx_full", cap=100000, n=n, prod_n=prod["n"], seq=walk["last"], hex=fr.hex(), why="periodic",
              regs=hook_counts["addButtonObserver"])


def guarded_read(q, fd, buf, length):
    if fd in ipc_fds:
        try: content = q.os.fd[fd].read(length)
        except BlockingIOError: return -11
        q.mem.write(buf, content); return len(content)
    if is_cdc(q, fd): return -11
    return ql_syscall_read(q, fd, buf, length)


def h_read(q, fd, buf, length):
    if is_panel(q, fd):
        dev = q.os.fd[fd]
        if dev._binding is None: dev.bind(q, fd)
        r = panel_read(q, fd, buf, length, guarded_read)
        if r == 128: inj["delivered_seq"] = inj["pending_seq"]
        event("panel_read", cap=1000, fd=fd, length=length, result=r, thread=tid(), seq=inj["pending_seq"])
        return r
    return guarded_read(q, fd, buf, length)


def h_write_enter(q, fd, buf, count, *_):
    if fd in ipc_fds:
        event("ipc_write", cap=300, fd=fd, count=count, thread=tid(), thread_name=thread_names.get(tid()),
              lr=hex(q.arch.regs.lr), data=bytes(q.mem.read(buf, min(count, 16))).hex())


# ---------------------------------------------------------------- epoll fixture (from upstream probe.py) + injection
class EpollFixture(QlFsMappedObject):
    def __init__(self): self.registrations = {}
    def close(self): pass


def epoll_create(q, size):
    if size <= 0: return -22
    fd = next((i for i, f in enumerate(q.os.fd) if f is None), -1)
    if fd >= 0:
        q.os.fd[fd] = EpollFixture(); event("epoll_created", descriptor=fd, thread=tid())
    return fd


def epoll_ctl(q, epfd, op, fd, event_ptr):
    global panel_reg_time
    ep = q.os.fd[epfd] if epfd < len(q.os.fd) else None
    if not isinstance(ep, EpollFixture) or fd >= len(q.os.fd) or q.os.fd[fd] is None:
        event("epoll_ctl_fail", echo=True, epfd=epfd, fd=fd); return -9
    if op == 2: ep.registrations.pop(fd, None)
    elif op in (1, 3):
        raw = bytes(q.mem.read(event_ptr, 16)); ep.registrations[fd] = raw
        what = "panel" if is_panel(q, fd) else "cdc" if is_cdc(q, fd) else "ipc" if fd in ipc_fds else "other"
        if what == "panel" and panel_reg_time is None: panel_reg_time = el()
        event("epoll_registered", echo=True, epfd=epfd, target_fd=fd, what=what, thread=tid())
    else: return -22
    return 0


def maybe_inject(q):
    dev = factory.device
    if args.no_panel or dev is None or dev.closed or panel_reg_time is None: return
    i = inj["idx"]
    if i >= len(PLAN) or dev._record is not None: return
    if el() < panel_reg_time + args.inject_start: return
    regs_done = args.go_after_regs and hook_counts["addButtonObserver"] >= args.go_after_regs
    spacing = args.fast_spacing if (inj.get("switched") or regs_done) else args.spacing
    if inj["last_enqueue"] is not None and el() - inj["last_enqueue"] < spacing: return
    if args.go_after_regs and i < args.baseline and not inj.get("switched"):
        gh = args.go_after_hook.split(":") if args.go_after_hook else None
        if hook_counts["addButtonObserver"] >= args.go_after_regs and (not gh or hook_counts[gh[0]] >= int(gh[1])):
            inj["post_reg"] = inj.get("post_reg", 0) + 1
            if inj["post_reg"] > args.post_reg_neutral:
                inj["switched"] = True; inj["idx"] = i = args.baseline
                stub["armed"] = True
                event("switch_to_stimuli", echo=True, regs=hook_counts["addButtonObserver"], skipped_to=i,
                      stubs_armed=sorted(STUBS))
    seq, name, phase, rec = PLAN[i]
    if name == "S04_spad_arm" and "pad" in STUBS and not stub["pad_poked"]:
        spad_poke(q)
    dev.enqueue(rec); inj["idx"] += 1; inj["last_enqueue"] = el(); inj["pending_seq"] = seq
    event("rx_enqueue", cap=1000, echo=(phase != "base" and (i == 0 or PLAN[i - 1][1] != name)), seq=seq,
          stimulus=name, phase=phase)


def epoll_wait(q, epfd, events_ptr, maxevents, timeout):
    try: maybe_inject(q)
    except Exception as exc: event("inject_error", echo=True, error=repr(exc))
    ep = q.os.fd[epfd] if epfd < len(q.os.fd) else None
    if not isinstance(ep, EpollFixture) or maxevents <= 0: return -22
    items = []
    for fd, raw in ep.registrations.items():
        obj = q.os.fd[fd]
        if obj is None: continue
        flags = struct.unpack_from("<I", raw)[0]
        hostfd = obj.fileno()
        r, w, e = select.select([hostfd] if flags & 1 else [], [hostfd] if flags & 4 else [], [hostfd], 0)
        ready = (1 if r else 0) | (4 if w else 0) | (8 if e else 0)
        if ready: items.append(struct.pack("<I", ready) + raw[4:])
    items = items[:maxevents]
    if items:
        q.mem.write(events_ptr, b"".join(items)); return len(items)
    if timeout != 0:
        q.emu_stop(); q.os.thread_management.cur_thread.sched_cb = lambda cur: gevent.sleep(0.001)
    return 0


# ---------------------------------------------------------------- code hooks (static addresses from C0)
def R(q, n): return q.arch.regs.read(n)


def hk(name, fn=None, cap=3000, echo=False):
    def cb(q):
        hook_counts[name] += 1
        vals = fn(q) if fn else {}
        if vals is None: return  # counted, not logged (unchanged per-frame call)
        event("hook", cap=cap, echo=echo, at=name, thread=tid(), seq=walk["seq"], **vals)
    return cb


def u32(q, a): return q.mem.read_ptr(a)
def u16(q, a): return int.from_bytes(bytes(q.mem.read(a, 2)), "little")
def u8(q, a): return bytes(q.mem.read(a, 1))[0]
def s32(v): return v - (1 << 32) if v >> 31 else v


def rtti(q, obj):  # Itanium ABI: [obj]=vptr, [vptr-4]=typeinfo, [typeinfo+4]=mangled name
    try:
        vt = u32(q, obj)
        if vt in rtti_cache: return rtti_cache[vt]
        ti = u32(q, vt - 4); nm = q.mem.string(u32(q, ti + 4))[:80]
        rtti_cache[vt] = {"vtable": hex(vt), "rtti": nm}
        return rtti_cache[vt]
    except Exception as exc:
        return {"rtti_error": str(exc)[:60]}


def ctl(q, obj):  # control identity: runtime id [obj+8] (set by init 0x55b1a4/0x55b69c/0x55c1cc/0x55eea8) + impl offset
    out = {"obj": hex(obj), "id": u32(q, obj + 8)}
    if walk["impl"] is not None: out["impl_off"] = hex(obj - walk["impl"])
    return out


def conv_entry(q):
    src = bytes(q.mem.read(R(q, "r1"), 128))
    seq = inj["delivered_seq"]
    conv["seq"] = seq
    match = seq is not None and PLAN[seq][3] == src
    return {"rec_seq": seq, "bytes_match_plan": match, "byte0": src[0]}


def conv_ret(q):
    rx_log.append({"t": el(), "seq": conv["seq"], "ret": R(q, "r0")})
    return {"rec_seq": conv["seq"], "r0": R(q, "r0")}


def walker_entry(q):
    impl = R(q, "r0")
    walk.update(seq=conv["seq"], impl=impl, n=walk["n"] + 1, rec=bytes(q.mem.read(R(q, "r1"), 128)), last=conv["seq"])
    return {"impl": hex(impl), "prod_n_at_walk": prod["n"], "tx_n_at_walk": tx_count[0],
            "first_frame_flag_a8": u8(q, impl + 0xa8), "interceptors_1038": u32(q, impl + 0x1038),
            "rec_hex": walk["rec"].hex()}


def walker_after_interceptors(q):  # 0x5576e4: working copy at sp+0x18 vs walker input
    work = bytes(q.mem.read(R(q, "sp") + 0x18, 128))
    diff = [hex(i) for i in range(128) if work[i] != walk["rec"][i]]
    return {"masked_offsets": diff} if diff else None


def walker_exit(q):
    walk["seq"] = None  # hooks outside a walk are tagged seq=None
    return None


def interceptor(q):
    o = R(q, "r0")
    return {"interceptor": hex(o), "enabled_4": u8(q, o + 4), **rtti(q, o)}


def button_update(q):
    o = R(q, "r0"); new = R(q, "r1") & 0xff; old = u8(q, o + 0xe)
    if new == old: return None
    return {"cls": "UIButton", **ctl(q, o), "pressed": new, "prev_raw": old, "lr": hex(q.arch.regs.lr)}


def button_obs(slot):
    def f(q):
        o = R(q, "r0")
        return {"cls": "UIButton", "slot": slot, **ctl(q, R(q, "r1")), "value": R(q, "r2") & 0xff, "observer": hex(o),
                **rtti(q, o)}
    return f


def pad_update(q):
    o = R(q, "r0"); v = R(q, "r1") & 0xffff; s2 = R(q, "r2") & 0xffff; old = u16(q, o + 0x3c)
    key = ("pad", o); prev = rtti_cache.get(key, (0, 0))  # log only when (value, sensor2) differs from last call
    rtti_cache[key] = (v, s2)
    if prev == (v, s2): return None
    return {"cls": "UIPad", **ctl(q, o), "value": v, "sensor2": s2, "prev_value": old}


def observers(q, lst):
    n = u32(q, lst + 8); data = u32(q, lst)
    return [{"observer": hex(u32(q, data + 4 * i)), **rtti(q, u32(q, data + 4 * i))} for i in range(min(n, 8))]


def helper(cls, argfmt):
    def f(q):
        sp = R(q, "sp"); p, adj = R(q, "r1"), R(q, "r2")
        a0 = u32(q, sp); a1 = u32(q, sp + 4)
        out = {"cls": cls, **ctl(q, R(q, "r3")), "memfn": hex(p), "adj": adj,
               "slot": (p // 4) if adj & 1 else None, "observers": observers(q, R(q, "r0"))}
        if argfmt == "u16": out["value"] = a0 & 0xffff
        elif argfmt == "s32": out["value"] = s32(a0)
        elif argfmt == "press": out.update(pressed=a0 & 0xff, velocity=a1 & 0xffff)
        return out
    return f


def volume_update(q):
    o = R(q, "r0"); v = R(q, "r1") & 0xffff; old = u16(q, o + 0x14)
    if v == old: return None
    return {"cls": "UIVolume", **ctl(q, o), "value": v, "prev_raw": old, "lr": hex(q.arch.regs.lr)}


def enc_rotate(q):
    o = R(q, "r0"); d = s32(R(q, "r1"))
    if d == 0: return None
    return {"cls": "UIRotaryEncoder", **ctl(q, o), "delta": d, "lr": hex(q.arch.regs.lr)}


def enc_press(q):
    o = R(q, "r0"); new = R(q, "r1") & 0xff
    if new == u8(q, o + 0xe): return None
    return {"cls": "UIRotaryEncoder", **ctl(q, o), "pressed": new}


def prov_single(q):  # 0x55f8f4: after provider vtbl[3](prov, k, &flag); r5 = mgr, r4 = k, r0 = on
    mgr = R(q, "r5"); k = R(q, "r4"); prod["mgr"] = mgr
    prod["single"][k] = (R(q, "r0") & 0xff, u8(q, R(q, "sp") + 0xf))
    return None


def prov_rgb(q):  # 0x55fa24: after provider vtbl[2](sret=sp, prov, k); r4 = k, r7/r8/r10 = c0/c1/c2
    k = R(q, "r4")
    prod["rgb"][k] = (R(q, "r7") & 0xff, R(q, "r8") & 0xff, R(q, "r10") & 0xff)
    return None


def provider_of(q, kind, k):
    try:
        mgr = prod["mgr"]
        if kind == "single": slot = u32(q, u32(q, mgr + 4) + 4 * k); p = u32(q, slot + 8)
        else: slot = u32(q, u32(q, mgr + 0x10) + 4 * k); p = u32(q, slot + 0xc)
        return {"provider": hex(p), **rtti(q, p)}
    except Exception as exc:
        return {"provider_error": str(exc)[:60]}


def prod_exit(q):  # 0x55fc50: producer return; diff element snapshot vs previous producer call
    prod["n"] += 1
    ch = []
    for kind in ("single", "rgb"):
        cur, prev = prod[kind], prod["prev_" + kind]
        for k in sorted(set(cur) | set(prev)):
            if cur.get(k) != prev.get(k):
                ch.append({"kind": kind, "k": k, "old": prev.get(k), "new": cur.get(k),
                           **(provider_of(q, kind, k) if prod["n"] > 1 else {})})
        prod["prev_" + kind] = cur; prod[kind] = {}
    mgr = prod["mgr"]; ic = None
    if mgr:
        b, e = u32(q, mgr + 0x3e4), u32(q, mgr + 0x3e8)
        ic = [rtti(q, u32(q, b + 4 * i)) for i in range(max(0, min((e - b) // 4, 8)))] if b else []
    if ic != prod["icount"]:
        prod["icount"] = ic
        event("interceptors_3e4", cap=100, prod_n=prod["n"], seq=walk["last"], list=ic)
    if prod["n"] == 1:
        event("elements_first", cap=10, single={k: v for k, v in prod["prev_single"].items()},
              rgb={k: v for k, v in prod["prev_rgb"].items()},
              providers={f"{kd}{k}": provider_of(q, kd, k).get("rtti") for kd in ("single", "rgb")
                         for k in sorted(prod["prev_" + kd])})
    if not ch: return None
    return {"prod_n": prod["n"], "last_seq": walk["last"], "regs": hook_counts["addButtonObserver"], "changes": ch}


last_val = {}


def on_change(key, val):
    if last_val.get(key) == val: return None
    last_val[key] = val; return {"value": val}


def reg(n): return lambda q: {"r": n, "value": s32(R(q, n))}


def pad_track_pre(q):  # at 0x1d4c0c: r4 = PadController; dm = [[this+0x3c]+0x81c]
    this = R(q, "r4"); dm = u32(q, u32(q, this + 0x3c) + 0x81c)
    return {"dm_5c": u8(q, dm + 0x5c), "dm_4094": u8(q, dm + 0x4094), "f380": u8(q, this + 0x380),
            "cur_is_2c": u32(q, this + 0x24) == u32(q, this + 0x2c), "cur": rtti(q, u32(q, this + 0x24)).get("rtti")}


DIAG = [  # diagnostics on the trigger -> handler paths (static addresses in h15_predictions*.tsv)
    (0x1d1884, "TC_play_flag4315_r5", reg("r5")), (0x1d1898, "TC_play_isPlaying_r0", reg("r0")),
    (0x1d18b4, "TC_play_5267d4_r0", reg("r0")), (0x1d18c8, "TC_play_14b4ec_r0", reg("r0")),
    (0x1d18e8, "TC_play_call_vtbl58", None), (0x1d1a78, "TC_play_stop_path", None),
    (0x1e3954, "SC_to_strategy", lambda q: rtti(q, u32(q, R(q, "r4") + 0xc))),
    (0x1e3588, "SeqMode_step_path_r0", reg("r0")),
    (0x1e2c64, "SeqMode_step_call", lambda q: {"step": s32(R(q, "r1")), "track": s32(R(q, "r2")), "pressed": R(q, "r3")}),
    (0x1dd3c8, "Rib_btn10", lambda q: {"pressed": R(q, "r5"), "flag16_before": u8(q, R(q, "r4") + 0x16)}),
    (0x1cf514, "DSF_dev_r0", reg("r0")),
    (0x1d4660, "Pad_getColour_state_r0", lambda q: on_change("padstate", s32(R(q, "r0")))),
    (0x1e3860, "Step_getState_state_r0", lambda q: on_change("stepstate", s32(R(q, "r0")))),
    # cycle 17: PadController button handler 0x1d47d8 (this = r4 after 0x1d47e0) and getState k0 (0x1d4580..)
    (0x1d47f4, "Pad_btn_id", lambda q: {"id": R(q, "r0"), "pressed": R(q, "r5"), "held_28": u32(q, R(q, "r4") + 0x28)}),
    (0x1d48f8, "Pad_btn_switch", lambda q: {"id": R(q, "r0")}),
    (0x1d4e50, "Pad_btn_alt97", lambda q: {"id": R(q, "r0")}),
    (0x1d4c0c, "Pad_track_pressed", pad_track_pre),
    (0x1d4d94, "Pad_track_toggle_path", lambda q: {"f380": u8(q, R(q, "r4") + 0x380)}),
    (0x1d4da8, "Pad_track_set380", lambda q: {"new": R(q, "r2")}),
    (0x1d4e40, "Pad_track_clr380", lambda q: {"old": u8(q, R(q, "r4") + 0x380), "r5": R(q, "r5")}),
    (0x1d4b04, "Pad_mute_case", lambda q: {"pressed": R(q, "r5")}),
    (0x1d45a8, "Pad_k0_Apath", lambda q: on_change("k0A", 1)),
    (0x1d45e0, "Pad_k0_noA_f380", lambda q: on_change("k0f380", u8(q, R(q, "r4") + 0x380))),
]


# ---------------------------------------------------------------- H17 stubs (dispatch/calibration path only; all logged)
PS_DELTA = 0x4c0  # rootfs lib/libpthread-2.13.so pthread_self: mrc p15,0,r0,c13,c0,3 ; sub r0,r0,#1216 (checked at runtime)
stub = {"armed": False, "pending": {}, "fires": collections.Counter(), "ui_mgr": None, "pad_poked": False}


def w32(q, a, v): q.mem.write(a, int(v & 0xffffffff).to_bytes(4, "little"))


def pself(q): return (q.arch.regs.c13_c0_3 - PS_DELTA) & 0xffffffff


def stub_box_write(q, name, box, ret_sites):
    off = args.stub_box_off; addr = box + off
    old = u32(q, addr); tid_field = u32(q, box + 0x18); ps = pself(q)
    w32(q, addr, ps); stub["fires"][name] += 1
    stub["pending"][name] = (addr, old, tid(), ret_sites)
    event("stub", echo=True, stub=name, action="write", seq=walk["seq"], thread=tid(), box=hex(box), off=hex(off),
          addr=hex(addr), old=hex(old), tid18_before=hex(tid_field), value=hex(ps), lr=hex(q.arch.regs.lr),
          fire=stub["fires"][name])


def stub_restore(name, site):
    def f(q):
        pend = stub["pending"].get(name)
        if not pend or pend[2] != tid() or site not in pend[3]: return None
        addr, old, _, _ = pend; w32(q, addr, old); stub["pending"].pop(name)
        event("stub", echo=True, stub=name, action="restore", seq=walk["seq"], thread=tid(), addr=hex(addr), value=hex(old),
              at=hex(site))
        return None
    return f


def splay_entry(q):  # 0x197fd0 Sequencer::playPauseSequence(bool) body; r0 = Sequencer, lr = caller
    seq_obj = R(q, "r0"); box = u32(q, seq_obj + 0x1888); lr = q.arch.regs.lr
    info = {"seqobj": hex(seq_obj), "box": hex(box), "box_tid18": hex(u32(q, box + 0x18)), "state_23c": u32(q, seq_obj + 0x23c),
            "pos_280": s32(u32(q, seq_obj + 0x280)), "b219": u8(q, seq_obj + 0x219), "arg": R(q, "r1"), "lr": hex(lr),
            "pself": hex(pself(q))}
    if "play" in STUBS and stub["armed"] and lr in (0x1d191c, 0x1d1a90):
        stub_box_write(q, "S-PLAY", box, (lr,))
    return info


def sstep_entry(q):  # 0x19bb74 Sequencer::setStepSequenceData thunk; r0 = Sequencer+0x84; box inline at Sequencer+0x1850
    seq_obj = R(q, "r0") - 0x84; box = seq_obj + 0x1850; lr = q.arch.regs.lr
    info = {"seqobj": hex(seq_obj), "box_vptr": hex(u32(q, box)), "box_tid18": hex(u32(q, box + 0x18)), "lr": hex(lr),
            "pself": hex(pself(q))}
    if "step" in STUBS and stub["armed"] and lr == 0x1e2d60:
        stub_box_write(q, "S-STEP", box, (0x1e2d60,))
    return info


def pad_gate(q):  # 0x5565a4 entry: r0 = UIInputManager; byte [[r0+8]+0] (2 = no calibration -> blink)
    mgr = R(q, "r0"); impl = u32(q, mgr + 8); stub["ui_mgr"] = mgr
    return on_change("padgate", [hex(impl), u8(q, impl), u8(q, impl + 1)])


def spad_poke(q):
    mgr = stub["ui_mgr"]
    if mgr is None:
        event("stub", echo=True, stub="S-PAD", action="skip", reason="UIInputManager not seen yet"); return
    impl = u32(q, mgr + 8); addr = impl + args.stub_pad_off; old = u8(q, addr)
    q.mem.write(addr, bytes([1])); stub["fires"]["S-PAD"] += 1; stub["pad_poked"] = True
    event("stub", echo=True, stub="S-PAD", action="write", seq=inj["idx"], thread=tid(), mgr=hex(mgr), impl=hex(impl),
          addr=hex(addr), off=args.stub_pad_off, old=old, value=1, fire=stub["fires"]["S-PAD"])


def on_change_k(key, k, want_k, val):
    if k != want_k: return None
    return on_change(key, val)


H17_DIAG = [
    (0x197fd0, "PLAY_playPause_entry", splay_entry),
    (0x197ff4, "PLAY_pthread_self_r0", lambda q: {"r0": hex(R(q, "r0")), "pself_calc": hex(pself(q))}),
    (0x198154, "PLAY_inline_path", lambda q: {"state_23c": u32(q, R(q, "r6") + 0x23c)}),
    (0x198010, "PLAY_post_task_path", None),
    (0x1981d4, "PLAY_state_0to1", lambda q: {"pos_280": s32(u32(q, R(q, "r5") + 0x280))}),
    (0x1982d0, "PLAY_state_1to2", None),
    (0x1d191c, "TC_play_ret_a", None), (0x1d1a90, "TC_play_ret_b", None),
    (0x19bb74, "STEP_setStepSeqData_entry", sstep_entry),
    (0x19bb8c, "STEP_pthread_self_r0", lambda q: {"r0": hex(R(q, "r0")), "pself_calc": hex(pself(q))}),
    (0x19bc8c, "STEP_inline_path", None),
    (0x19bba4, "STEP_post_task_path", None),
    (0x1e2cb4, "STEP_empty_step", lambda q: {"pressed": R(q, "r7"), "mode4318": s32(u32(q, u32(q, u32(q, R(q, "r4") + 0x9ac) + 0x81c) + 0x4318))}),
    (0x1e2d5c, "STEP_call_setStepSeqData", None),
    (0x1e2d60, "STEP_after_setStepSeqData", None),
    (0x1e2530, "SEQ_getColor_isPlaying", lambda q: on_change_k("gc_play_k0", R(q, "r7"), 0, s32(R(q, "r10")))),
    (0x1e2598, "SEQ_getColor_count", lambda q: on_change_k("gc_count_k0", R(q, "r7"), 0, s32(R(q, "r9")))),
    (0x1e27b4, "SEQ_getColor_playhead", lambda q: on_change_k("gc_ph_k0", R(q, "r7"), 0, list(bytes(q.mem.read(R(q, "sp") + 0x28, 3))))),
    (0x5565a4, "PAD_gate_state", pad_gate),
]


# ---------------------------------------------------------------- P94 (2026-12-17): audio-side diagnostics, no state changes
def htas_pb(q):
    this = R(q, "r0"); return on_change("htas_pb", [hex(this), u32(q, this + 0x564), tid(), hex(u32(q, this + 0x49c))])


def seq_pb(q):
    this = R(q, "r0"); return on_change("seq_pb", [hex(this), u8(q, this + 0x21a), tid(), hex(u32(q, this + 0x1868)),
                                                   hex(u32(q, this + 0x1888))])


def box_bind(q):
    box = R(q, "r0"); return on_change("bind:" + hex(box), [tid(), hex(pself(q)), hex(u32(q, box + 0x18))])


def box_drain(q):
    box = R(q, "r0"); return on_change("drain:" + hex(box), [tid(), R(q, "r1")])


early = {"state": 0, "saved": None, "fires": 0}


def early_start(q):  # P94: at 0x57204c (main thread, model factory just returned; r11 = app)
    if not args.early_audio_start:
        return {"early": "off"}
    if early["state"] == 0:
        app = R(q, "r11"); model = u32(q, app + 0x2c); target = u32(q, u32(q, model) + 0xc8)
        early["saved"] = q.arch.regs.save(); early["state"] = 1; early["fires"] += 1
        q.arch.regs.write("r0", model); q.arch.regs.write("lr", 0x57204c); q.arch.regs.write("pc", target)
        event("p94_early_start", echo=True, action="call", thread=tid(), model=hex(model), target=hex(target), **rtti(q, model))
        return {"early": "call", "target": hex(target)}
    if early["state"] == 1:
        q.arch.regs.restore(early["saved"]); early["state"] = 2
        event("p94_early_start", echo=True, action="return", thread=tid())
        return {"early": "returned"}
    return {"early": "again"}


P94_DIAG = [
    (0x57204c, "APP_init_at_57204c", early_start),
    (0x1c12a0, "AUD_HTAS_processBlock", htas_pb),
    (0x191218, "AUD_SEQ_processBlock", seq_pb),
    (0x504b58, "BOX_bind", box_bind),
    (0x504eec, "BOX_drain", box_drain),
    (0x59971c, "JUCE_CallbackHandler_io", lambda q: on_change("cbh", [tid(), hex(R(q, "r0"))])),
    (0x60b560, "JUCE_AudioProcessorPlayer_io", lambda q: on_change("app", [tid(), hex(R(q, "r0")), hex(u32(q, R(q, "r0") + 0x8))])),
    (0x1b5b84, "AUDSYS_start_slot", lambda q: {"this": hex(R(q, "r0")), "lr": hex(q.arch.regs.lr), **rtti(q, R(q, "r0"))}),
    (0x1b5c60, "AUDSYS_stop_fn", lambda q: {"this": hex(R(q, "r0")), "lr": hex(q.arch.regs.lr)}),
    (0x591cb4, "JUCE_ADM_addAudioCallback", lambda q: {"adm": hex(R(q, "r0")), "cb": hex(R(q, "r1")), "lr": hex(q.arch.regs.lr)}),
    (0x591de8, "JUCE_ADM_removeAudioCallback", lambda q: {"adm": hex(R(q, "r0")), "cb": hex(R(q, "r1")), "lr": hex(q.arch.regs.lr)}),
    (0x591f48, "JUCE_ADM_ioInt", lambda q: on_change("admio", [tid(), hex(R(q, "r0")), u32(q, R(q, "r0") + 0x84)]) or ({"n": hook_counts["JUCE_ADM_ioInt"], "thread_": tid()} if hook_counts["JUCE_ADM_ioInt"] % 500 == 0 else None)),
    (0x571d28, "APP_initialise_entry", lambda q: {"app": hex(R(q, "r0")), "lr": hex(q.arch.regs.lr)}),
    (0x572198, "APP_init_before_slot50", lambda q: {"model_2c": hex(u32(q, R(q, "r11") + 0x2c))}),
    (0x5721b0, "APP_init_after_slot50", None),
    (0x5712d0, "APP_model_factory_entry", lambda q: {"r0": hex(R(q, "r0")), "lr": hex(q.arch.regs.lr)}),
    (0x5714b8, "APP_model_is_HTAS", None),
    (0x571398, "APP_model_is_TestMode", None),
    (0x572058, "APP_init_at_572058", None),
    (0x572070, "APP_init_at_572070", None),
    (0x5720a4, "APP_init_at_5720a4", None),
    (0x5720ac, "APP_init_at_5720ac", None),
    (0x572108, "APP_init_at_572108", None),
    (0x572124, "APP_init_at_572124", None),
    (0x572134, "APP_init_at_572134", None),
    (0x572140, "APP_init_at_572140", None),
    (0x572150, "APP_init_at_572150", None),
    (0x572160, "APP_init_at_572160", None),
    (0x57216c, "APP_init_at_57216c", None),
    (0x592040, "JUCE_ADM_io_cbpath", lambda q: on_change("adm_cbpath", [u32(q, R(q, "r8") + 0x84)])),
    (0x5920a8, "JUCE_ADM_io_call0", lambda q: on_change("adm_call0", [hex(R(q, "r12"))])),
    (0x5920ac, "JUCE_ADM_io_after0", None),
    (0x59223c, "JUCE_ADM_io_silent", None),
    (0x592270, "JUCE_ADM_io_skipmeter", None),
    (0x60b588, "JUCE_APP_io_lock", None),
    (0x60b59c, "JUCE_APP_io_locked", None),
    (0x197308, "PLAY_task_run", lambda q: {"r0": hex(R(q, "r0")), "pself": hex(pself(q))}),
]


def add_button_observer(q):
    return {"button_id": R(q, "r1"), "observer": hex(R(q, "r2")), **rtti(q, R(q, "r2"))}


HOOKS = [
    (0x384c2c, "PanelMicon_open_ret", lambda q: {"fd": s32(R(q, "r0"))}, True),
    (0x56d1b8, "conv_entry", conv_entry, False),
    (0x56d5ec, "conv_crc_FAIL_path", lambda q: {"rec_seq": conv["seq"]}, True),
    (0x56d630, "conv_return", conv_ret, False),
    (0x56dd00, "listener_call", lambda q: {"rec_seq": conv["seq"], "target": hex(R(q, "r3"))}, False),
    (0x55767c, "walker_entry", walker_entry, False),
    (0x5576e4, "walker_after_interceptors", walker_after_interceptors, False),
    (0x557d7c, "walker_exit", walker_exit, False),
    (0x55ae0c, "interceptor_dispatch", interceptor, False),
    (0x55b26c, "UIButton_update", button_update, False),
    (0x55b340, "UIButton_obs_slot3_raw", button_obs(3), False),
    (0x55b380, "UIButton_obs_slot2_filtered", button_obs(2), False),
    (0x55b730, "UIPad_update", pad_update, False),
    (0x55bb70, "UIPad_notify_u16", helper("UIPad", "u16"), False),
    (0x55bc3c, "UIPad_notify_press", helper("UIPad", "press"), False),
    (0x55ef10, "UIVolume_update", volume_update, False),
    (0x55f034, "UIVolume_notify", helper("UIVolume", "u16"), False),
    (0x55c354, "UIRotaryEncoder_rotate", enc_rotate, False),
    (0x55c240, "UIRotaryEncoder_press", enc_press, False),
    (0x55cb10, "UIRotaryEncoder_notify", helper("UIRotaryEncoder", "s32"), False),
    (0x556154, "addButtonObserver", add_button_observer, False),
    (0x55f8f4, "prod_single", prov_single, False),
    (0x55fa24, "prod_rgb", prov_rgb, False),
    (0x55fc50, "prod_exit", prod_exit, False),
]


def arm_tls_helper(q):
    q.arch.regs.r0 = q.arch.regs.c13_c0_3
    q.arch.regs.arch_pc = q.arch.regs.lr


def prctl_trace(q, option, arg2, *_):
    if option == 15:
        thread_names[tid()] = q.mem.string(arg2)
        event("thread_name", echo=True, name=thread_names[tid()], thread=tid())


def invalid_memory(q, access, address, size, value):
    row = {"access": access, "address": hex(address), "pc": hex(q.arch.regs.arch_pc), "thread": tid()}
    faults.append(row); event("invalid_memory", echo=True, **row)
    return False


def main():
    global ql
    outcome = {}
    app_sha = hashlib.sha256(APP.read_bytes()).hexdigest()
    if app_sha != PINNED:
        raise SystemExit(f"app hash mismatch {app_sha}")
    from qiling.os.filestruct import PersistentQlFile
    gout = PersistentQlFile("stdout", os.open(SCRATCH / f"{args.label}-guest-stdout.txt", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644))
    gerr = PersistentQlFile("stderr", os.open(SCRATCH / f"{args.label}-guest-stderr.txt", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644))
    try:
        signal.signal(signal.SIGALRM, deadline)
        signal.setitimer(signal.ITIMER_REAL, args.seconds + 1)
        profile = {"KERNEL": {"uid": "0", "gid": "0"}, "MISC": {"current_path": "/root/pdj"},
                   "OS32": {"interp_address": "0x70000000"}}
        ql = Qiling([str(APP)], str(ROOT), env={"LD_LIBRARY_PATH": "/lib:/usr/lib", "HOME": "/root", "DISPLAY": ":0"},
                    profile=profile, verbose=QL_VERBOSE.DEFAULT, log_plain=True,
                    log_file=str(SCRATCH / "logs" / f"{args.label}-qiling.log"), console=False, multithread=True)
        ql.os.stdout = gout; ql.os.stderr = gerr
        event("loaded", echo=True, app_sha256=app_sha, entry=hex(ql.loader.elf_entry))
        for path in sorted((ROOT / "usr/lib").glob("*.so*")):
            if path.is_file() and not (ROOT / "lib" / path.name).exists():
                res = path.resolve(); res.relative_to(ROOT.resolve())
                ql.add_fs_mapper("/lib/" + path.name, str(res))
        ql.add_fs_mapper("/usr/share/alsa/alsa.conf", str(BASE / "upstream/alsa-null.conf"))
        ql.add_fs_mapper("/dev/null", str(SCRATCH / "fixtures/null-device"))
        ql.add_fs_mapper("/etc/fonts/fonts.conf", str(SCRATCH / "latin-fonts.conf"))  # P94: Latin-only font scan (one ISO8859 BDF)
        ql.add_fs_mapper("/dev/full", str(SCRATCH / "fixtures/full-device"))
        if not args.no_panel:
            ql.add_fs_mapper("/dev/subucom_spi0.1", factory)
        if not args.no_cdc_stub:
            ql.add_fs_mapper("/dev/cdc_spi2.0", CdcStub)
        ql.hook_address(arm_tls_helper, 0xffff0fe0)
        for addr, name, fn in DIAG:
            ql.hook_address(hk(name, fn, cap=200), addr)
        for addr, name, fn in H17_DIAG:
            ql.hook_address(hk(name, fn, cap=400), addr)
        for addr, name, fn in P94_DIAG:
            ql.hook_address(hk(name, fn, cap=400), addr)
        ql.hook_address(stub_restore("S-PLAY", 0x1d191c), 0x1d191c)
        ql.hook_address(stub_restore("S-PLAY", 0x1d1a90), 0x1d1a90)
        ql.hook_address(stub_restore("S-STEP", 0x1e2d60), 0x1e2d60)
        for addr, name, fn, echo in HOOKS:
            ql.hook_address(hk(name, fn, echo=echo, cap=20000 if name == "prod_exit" else 3000), addr)
        ql.hook_mem_invalid(invalid_memory)

        def post_deadline(q, intno):  # run3 showed the main thread running on after the deadline: stop at next svc
            if deadline_reached:
                event("post_deadline_svc_stop", cap=5, thread=tid())
                raise TimeoutError("bounded run deadline (post)")
        ql.hook_intr(post_deadline)
        for name in ("fork", "vfork", "execve", "execveat", "socket", "connect", "bind", "listen", "accept",
                     "accept4", "sendmmsg", "recvmmsg", "ptrace", "mount", "umount", "umount2", "reboot", "symlink",
                     "symlinkat", "link", "linkat", "renameat", "renameat2", "mkdirat", "fchmodat", "chown",
                     "lchown", "fchownat", "utimensat"):
            ql.os.set_syscall(name, deny(name))
        ql.os.set_syscall("socketpair", local_socketpair)
        ql.os.set_syscall("sendto", ipc_only("sendto", qsock.ql_syscall_sendto))
        ql.os.set_syscall("recvfrom", ipc_only("recvfrom", qsock.ql_syscall_recvfrom))
        ql.os.set_syscall("sendmsg", ipc_only("sendmsg", getattr(qsock, "ql_syscall_sendmsg", deny("sendmsg"))))
        ql.os.set_syscall("recvmsg", ipc_only("recvmsg", qsock.ql_syscall_recvmsg))
        ql.os.set_syscall("clone", clone_guard)
        ql.os.set_syscall("open", guarded_path("open", ql_syscall_open, 0, 1))
        ql.os.set_syscall("openat", guarded_path("openat", ql_syscall_openat, 1, 2))
        ql.os.set_syscall("creat", guarded_path("creat", ql_syscall_creat, 0))
        ql.os.set_syscall("rename", guarded_path("rename", ql_syscall_rename, 1))
        ql.os.set_syscall("mkdir", guarded_path("mkdir", ql_syscall_mkdir, 0))
        ql.os.set_syscall("rmdir", guarded_path("rmdir", ql_syscall_rmdir, 0))
        ql.os.set_syscall("unlink", guarded_path("unlink", ql_syscall_unlink, 0))
        ql.os.set_syscall("unlinkat", guarded_path("unlinkat", ql_syscall_unlinkat, 1))
        ql.os.set_syscall("truncate", guarded_path("truncate", ql_syscall_truncate, 0))
        ql.os.set_syscall("chmod", guarded_path("chmod", ql_syscall_chmod, 0))
        ql.os.set_syscall("read", h_read)
        ql.os.set_syscall("ioctl", h_ioctl)
        ql.os.set_syscall("write", h_write_enter, QL_INTERCEPT.ENTER)
        ql.os.set_syscall("epoll_create", epoll_create)
        ql.os.set_syscall("epoll_ctl", epoll_ctl)
        ql.os.set_syscall("epoll_wait", epoll_wait)
        ql.os.set_syscall("prctl", prctl_trace, QL_INTERCEPT.ENTER)
        def ns_enter(q, req, rem, *_):  # P94: who sleeps on the audio thread
            lr = q.arch.regs.lr; sp = q.arch.regs.sp
            st = [u32(q, sp + 4 * i) for i in range(32)]; key = "ns_%s_%x" % (tid(), st[5])
            if hook_counts[key] < 2:
                event("p94_nanosleep", cap=400, thread=tid(), lr=hex(lr), stack=[hex(x) for x in st])
            hook_counts[key] += 1
        ql.os.set_syscall("nanosleep", ns_enter, QL_INTERCEPT.ENTER)
        from qiling.os.posix.syscall.futex import ql_syscall_futex
        def futex_fix(q, uaddr, op, val, timeout, uaddr2, val3):
            # P94: Qiling 1.4.6 returns 0 for FUTEX_(CMP_)REQUEUE without waking or moving anyone, so a
            # pthread_cond_broadcast never wakes its waiters. Answer -EINVAL instead: glibc's own fallback
            # (pthread_cond_broadcast: requeue failed -> FUTEX_WAKE all) then runs in the guest.
            if op & 0x7f in (3, 4):
                hook_counts["futex_requeue_einval"] += 1
                if hook_counts["futex_requeue_einval"] <= 5:
                    event("p94_futex_requeue", thread=tid(), uaddr=hex(uaddr), op=hex(op))
                return -22
            return ql_syscall_futex(q, uaddr, op, val, timeout, uaddr2, val3)
        ql.os.set_syscall("futex", futex_fix)
        ql.os.set_syscall("sched_setaffinity", lambda q, pid, size, mask: -38)
        ql.run(timeout=args.seconds * 1_000_000, count=30_000_000)
        outcome = {"status": "returned", "exit_code": ql.os.exit_code}
    except Exception as exc:
        traceback.print_exc()
        outcome = {"status": "exception", "type": type(exc).__name__, "message": str(exc)}
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        if deadline_reached:
            outcome = {"status": "bounded_stop", "reason": "requested wall-clock deadline",
                       "guest_exit_code": ql.os.exit_code if ql else None}
        dev = factory.device
        report = {"label": args.label, "elapsed_seconds": el(), "options": vars(args), "app_sha256": PINNED,
                  "outcome": outcome, "kind_counts": dict(kind_counts), "thread_names": thread_names,
                  "faults": faults, "panel_reg_time": panel_reg_time, "uithread": uithread,
                  "adapter": {"enqueued": dev.enqueued, "delivered": dev.delivered} if dev else None,
                  "rx_log": rx_log, "tx_count": tx_count[0], "hook_counts": dict(hook_counts),
                  "walker_calls": walk["n"], "injected": inj["idx"], "planned": len(PLAN),
                  "producer_calls": prod["n"], "tx_changes": txs["changes"],
                  "stubs": {"enabled": sorted(STUBS), "box_off": hex(args.stub_box_off), "pad_off": args.stub_pad_off,
                            "armed": stub["armed"], "fires": dict(stub["fires"]), "pending_unrestored": {k: [hex(v[0]), hex(v[1])] for k, v in stub["pending"].items()}},
                  "scope": "emulated-runtime (Qiling app emulation); no physical device"}
        (SCRATCH / f"{args.label}-result.json").write_text(json.dumps(report, indent=1) + "\n")
        print("RESULT " + json.dumps({k: report[k] for k in ("outcome", "elapsed_seconds", "kind_counts", "adapter",
                                                             "panel_reg_time")})[:3000], flush=True)
        print("TX", tx_count[0], "INJECTED", inj["idx"], "/", len(PLAN), "WALKER", walk["n"], "FAULTS", len(faults),
              "HOOKS", json.dumps(dict(hook_counts))[:1500], flush=True)
        LOG.close()


if __name__ == "__main__":
    main()
