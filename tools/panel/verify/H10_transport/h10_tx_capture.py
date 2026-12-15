"""H10 (cycle 14): bounded Qiling run of the unchanged SP-16 1.60 app (EP085_Main_R) with the queued-panel adapter
on /dev/subucom_spi0.1, Rx record injection, and Tx capture of SUBUCOM_IOC_MESSAGE at the syscall boundary.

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
ap.add_argument("--inject-start", type=float, default=5.0, help="s after panel fd epoll registration")
ap.add_argument("--gap", type=float, default=3.0)
ap.add_argument("--no-panel", action="store_true", help="alternative (a): do not map the adapter")
ap.add_argument("--no-cdc-stub", action="store_true")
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
    if echo: print("H10 " + json.dumps(row)[:300], flush=True)


# ---------------------------------------------------------------- records (X-25, LE @0x7C)
def crc_x25(data):
    v = 0xffff
    for b in data:
        v ^= b
        for _ in range(8): v = (v >> 1) ^ (0x8408 if v & 1 else 0)
    return v ^ 0xffff


def seal(rec):
    rec = bytearray(rec); struct.pack_into("<H", rec, 0x7c, crc_x25(rec[:0x7c])); return bytes(rec)


def twin_bad(rec):
    r = bytearray(rec); r[0x20] ^= 0x01; return bytes(r)  # payload bit flipped, stored CRC kept


R0 = seal(bytes(128))
R1 = seal(bytes([1]) + bytes(127))
PLAN = [("t0_good", R0), ("t0_badcrc", twin_bad(R0)), ("t1_good", R1), ("t1_badcrc", twin_bad(R1))]
for n, r in PLAN:
    event("plan_record", name=n, type=r[0], stored_crc=hex(struct.unpack_from("<H", r, 0x7c)[0]),
          x25_ok=crc_x25(r[:0x7c]) == struct.unpack_from("<H", r, 0x7c)[0], sha256=hashlib.sha256(r).hexdigest())

# ---------------------------------------------------------------- state
ql = None
deadline_reached = False
ipc_fds = set()
panel_fds, cdc_fds = set(), set()
panel_reg_time = None
inj = {"idx": 0, "last_enqueue": None, "pending_name": None}
conv = {"current": None}
uithread = {"this": None, "frame_buf": None, "frame_len": None}
tx_frames, stack_frames, rx_log = [], [], []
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
                return orig(q, *a)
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
        row = {"t": el(), "thread": tid(), "thread_name": thread_names.get(tid()), "fd": fd, "cmd": hex(cmd),
               "xfer_addr": hex(arg), "lr": hex(q.arch.regs.lr), "uithread_frame_buf": uithread["frame_buf"],
               "parts": parts,
               "same_as_last_builder_stack_frame": bool(stack_frames) and bool(parts) and parts[0]["data"] == stack_frames[-1]["data"],
               "tx_buf_is_uithread_frame_buf": bool(parts) and parts[0]["tx_buf"] == uithread["frame_buf"]}
        tx_frames.append(row)
        event("tx_frame", cap=60, echo=len(tx_frames) <= 3, n=len(tx_frames), t_frame=row["t"],
              tx_buf=parts[0]["tx_buf"] if parts else None, bytes=parts[0]["bytes"] if parts else None)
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
        event("panel_read", echo=True, fd=fd, length=length, result=r, thread=tid(), record=inj["pending_name"])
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
    if i > 0 and conv["current"] is not None and inj["last_enqueue"] and el() - inj["last_enqueue"] < 10: return
    if el() < panel_reg_time + args.inject_start + i * args.gap: return
    name, rec = PLAN[i]
    dev.enqueue(rec); inj["idx"] += 1; inj["last_enqueue"] = el(); inj["pending_name"] = name
    event("rx_enqueue", echo=True, name=name, type=rec[0])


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


def hk(name, fn=None, cap=CAP, echo=False):
    def cb(q):
        vals = fn(q) if fn else {}
        event("hook", cap=cap, echo=echo, at=name, pc=hex(q.arch.regs.arch_pc), thread=tid(), **vals)
    return cb


def conv_entry(q):
    src = bytes(q.mem.read(R(q, "r1"), 128))
    name = next((n for n, r in PLAN if r == src), "unknown")
    conv["current"] = name
    return {"record": name, "byte0": src[0], "this": hex(R(q, "r0")), "src": hex(R(q, "r1"))}


def conv_cmp(q):
    return {"record": conv["current"], "stored_le_7c": hex(R(q, "r3")), "computed": hex(R(q, "r0") & 0xffff)}


def conv_ret(q):
    rx_log.append({"t": el(), "record": conv["current"], "ret": R(q, "r0")})
    out = {"record": conv["current"], "r0": R(q, "r0")}
    return out


def builder_entry(q):
    this = R(q, "r0")
    uithread["this"] = hex(this)
    uithread["frame_buf"] = hex(q.mem.read_ptr(this + 0xe0))
    uithread["frame_len"] = q.mem.read_ptr(this + 0xe4)
    return {"this": hex(this), "frame_buf": uithread["frame_buf"], "frame_len": uithread["frame_len"],
            "mgr_0x328": hex(q.mem.read_ptr(this + 0x328))}


def builder_frame(q):
    sp = R(q, "sp")
    fr = bytes(q.mem.read(sp + 8, 128))
    stack_frames.append({"t": el(), "stack_addr": hex(sp + 8), "data": fr.hex()})
    return {"stack_frame_addr": hex(sp + 8), "byte0": fr[0], "b77": hex(fr[0x77]), "crc_r0": hex(R(q, "r0") & 0xffff)}


HOOKS = [
    (0x384c00, "PanelMicon_ctor", None, False),
    (0x384c2c, "PanelMicon_open_ret", lambda q: {"fd": R(q, "r0") - (1 << 32) if R(q, "r0") >> 31 else R(q, "r0")}, True),
    (0x384c54, "PanelMicon_first_ioctl_ret", lambda q: {"r0": R(q, "r0")}, True),
    (0x384d70, "PanelMicon_ctor_fail_fd_minus1", None, True),
    (0x56d8e0, "uithread_read_ret", lambda q: {"r0": R(q, "r0")}, False),
    (0x56d1b8, "conv_entry", conv_entry, True),
    (0x56d5e0, "conv_crc_compare", conv_cmp, True),
    (0x56d5ec, "conv_crc_FAIL_path", lambda q: {"record": conv["current"]}, True),
    (0x56d63c, "conv_crc_PASS_path", lambda q: {"record": conv["current"]}, True),
    (0x56d630, "conv_return", conv_ret, True),
    (0x56dd00, "listener_call", lambda q: {"record": conv["current"], "target": hex(R(q, "r3"))}, True),
    (0x56d9fc, "tx_trigger_event", None, False),
    (0x56d040, "builder_entry", builder_entry, False),
    (0x56d10c, "builder_exit", lambda q: {"lr": hex(q.arch.regs.lr)}, False),
    (0x55f888, "producer_entry", None, False),
    (0x56d0e4, "builder_frame_ready", builder_frame, False),
    (0x56d100, "builder_call_send", lambda q: {"r1": hex(R(q, "r1")), "r2": R(q, "r2")}, False),
    (0x3851e0, "send_ioctl_site", lambda q: {"fd": R(q, "r0"), "cmd": hex(R(q, "r1")), "xfer": hex(R(q, "r2"))}, False),
    (0x3851e4, "send_ioctl_ret", lambda q: {"r0": R(q, "r0")}, False),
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
        ql.add_fs_mapper("/dev/full", str(SCRATCH / "fixtures/full-device"))
        if not args.no_panel:
            ql.add_fs_mapper("/dev/subucom_spi0.1", factory)
        if not args.no_cdc_stub:
            ql.add_fs_mapper("/dev/cdc_spi2.0", CdcStub)
        ql.hook_address(arm_tls_helper, 0xffff0fe0)
        for addr, name, fn, echo in HOOKS:
            ql.hook_address(hk(name, fn, echo=echo, cap=CAP if echo else 60), addr)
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
                  "rx_log": rx_log, "tx_frames": tx_frames, "builder_stack_frames": stack_frames,
                  "scope": "emulated-runtime (Qiling app emulation); no physical device"}
        (SCRATCH / f"{args.label}-result.json").write_text(json.dumps(report, indent=1) + "\n")
        print("RESULT " + json.dumps({k: report[k] for k in ("outcome", "elapsed_seconds", "kind_counts", "adapter",
                                                             "panel_reg_time")})[:3000], flush=True)
        print("TX_FRAMES", len(tx_frames), "RX", json.dumps(rx_log)[:600], "FAULTS", len(faults), flush=True)
        LOG.close()


if __name__ == "__main__":
    main()
