"""Bounded startup probe of the unchanged SP-16 ARM executable with Qiling.

No real devices, network sockets, host forks, child executables, or vendor boot
scripts are used. This is application emulation, not SP-16 hardware emulation.
"""
from pathlib import Path
import argparse
import collections
import hashlib
import json
import time
import traceback
import runpy
import sys
import types
import signal
import os
import select
import struct
import gevent

# Keystone is imported eagerly by Qiling but only needed when assembling new
# instructions (e.g. driver relocation trampolines). This executable probe runs
# existing instructions. Fail explicitly if assembly is unexpectedly requested.
ASSEMBLER_FALLBACK = False
try:
    import keystone
except ImportError:
    ASSEMBLER_FALLBACK = True
    keystone_dir = Path(sys.prefix) / "lib/python3.10/site-packages/keystone"
    module = types.ModuleType("keystone")
    for key, value in runpy.run_path(str(keystone_dir / "keystone_const.py")).items():
        if key.startswith("KS_"): setattr(module, key, value)
    class UnsupportedAssembler:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("Native Keystone unavailable; this probe does not support instruction assembly")
    module.Ks = UnsupportedAssembler
    module.KsError = RuntimeError
    sys.modules["keystone"] = module

from qiling import Qiling
from qiling.const import QL_VERBOSE, QL_INTERCEPT
from qiling.os.posix.syscall.sched import ql_syscall_clone
from qiling.os.posix.const_mapping import ql_open_flag_mapping
from qiling.os.posix.syscall.unistd import ql_syscall_brk
from qiling.os.posix.syscall.socket import ql_syscall_socketpair
from qiling.exception import QlMemoryMappedError
from qiling.os.mapper import QlFsMappedObject
from qiling.os.posix.syscall.unistd import ql_syscall_read

BASE = Path(__file__).resolve().parent
ROOT = BASE / "rootfs"
APP = ROOT / "root/pdj/EP085_Main_R"
parser = argparse.ArgumentParser()
parser.add_argument("--label", default="baseline")
parser.add_argument("--seconds", type=int, default=15)
parser.add_argument("--stop-at-entry", action="store_true")
parser.add_argument("--library-aliases", action="store_true",
                    help="Expose copied /usr/lib objects under /lib in the emulator only")
parser.add_argument("--linux-brk-failure", action="store_true",
                    help="Return the existing Linux break on rejected heap extension")
parser.add_argument("--high-loader", action="store_true",
                    help="Place the loader above the application's initial heap reservation")
parser.add_argument("--null-audio", action="store_true",
                    help="Map the supplied ALSA configuration to a fixture using its null PCM plugin")
parser.add_argument("--trace-startup", action="store_true")
parser.add_argument("--trace-affinity", action="store_true")
parser.add_argument("--local-ipc", action="store_true",
                    help="Allow anonymous local Unix socket pairs for guest thread wakeups")
parser.add_argument("--epoll-fixture", action="store_true",
                    help="Provide a limited ARM epoll fixture for local guest IPC")
parser.add_argument("--fast", action="store_true",
                    help="Omit expensive per-basic-block activity tracing; retain wall-clock signal limit")
parser.add_argument("--correct-arm-tls", action="store_true",
                    help="Make the emulated kernel TLS helper read the current thread's ARM TLS register")
args = parser.parse_args()
events = []
blocks = collections.deque(maxlen=30)
started = time.monotonic()
ql = None
deadline_reached = False
api_counts = collections.Counter()
thread_activity = {}
ipc_descriptors = set()
tls_counts = collections.Counter()


def event(kind, **values):
    row = {"elapsed": round(time.monotonic()-started, 6), "kind": kind, **values}
    events.append(row)
    print("PROBE " + json.dumps(row), flush=True)


def marker(name):
    def callback(q):
        event(name, pc=hex(q.arch.regs.arch_pc))
        if name == "application_entry" and args.stop_at_entry: q.emu_stop()
    return callback


def deny(q):
    event("denied_host_operation", syscall=q.os.syscall_mapper(q.os.get_syscall()))
    return -1


def clone_guard(q, flags, child_stack, parent_tidptr, newtls, child_tidptr):
    event("clone", flags=hex(flags), child_stack=hex(child_stack))
    if not flags & 0x100:
        return -1
    return ql_syscall_clone(q, flags, child_stack, parent_tidptr, newtls, child_tidptr)


def path_call(q, *values):
    try:
        name = q.os.syscall_mapper(q.os.get_syscall())
        address = values[1] if "openat" in name else values[0]
        event("path_syscall", syscall=name, path=q.mem.string(address))
    except Exception as exc:
        event("path_trace_error", error=str(exc))


def prctl_trace(q, option, arg2, arg3, arg4, arg5):
    if option == 15:
        event("thread_name", name=q.mem.string(arg2),
              thread=q.os.thread_management.cur_thread.id)


def linux_brk(q, address):
    previous = q.loader.brk_address
    try:
        return ql_syscall_brk(q, address)
    except QlMemoryMappedError:
        event("brk_rejected", requested=hex(address), previous=hex(previous),
              maps=[(hex(a), hex(b), label) for a, b, _, label, _ in q.mem.map_info])
        return previous


def record_block(q, address, size):
    blocks.append((hex(address), size))
    if time.monotonic() - started > args.seconds:
        deadline()
    current = getattr(q.os, "thread_management", None)
    if current and current.cur_thread:
        tid = current.cur_thread.id
        item = thread_activity.setdefault(tid, {"blocks": 0, "application_blocks": 0})
        item["blocks"] += 1
        if 0x8000 <= address < 0xb68000:
            item["application_blocks"] += 1
        item["last_pc"] = hex(address)
        item["last_elapsed"] = round(time.monotonic()-started,6)


def deadline(*unused):
    global deadline_reached
    if not deadline_reached:
        deadline_reached = True
        event("deadline_stop", requested_seconds=args.seconds)
    raise TimeoutError("Bounded startup-probe wall-clock deadline reached")


def api_trace(name):
    def callback(q):
        tid = q.os.thread_management.cur_thread.id
        key = name + ":" + str(tid)
        api_counts[key] += 1
        if api_counts[key] <= (12 if name=="snd_pcm_open" else 3):
            values = [q.arch.regs.read("r"+str(i)) for i in range(4)]
            event("api_call", name=name, thread=tid, arguments=[hex(x) for x in values],
                  text=q.mem.string(values[1]) if name == "snd_pcm_open" else q.mem.string(values[0]) if name=="XOpenDisplay" else None)
            address=q.arch.regs.lr
            holder={}
            def returned(q2):
                if q2.os.thread_management.cur_thread.id != tid: return
                raw=q2.arch.regs.r0
                event("api_return",name=name,thread=tid,result=raw if raw<0x80000000 else raw-0x100000000)
                q2.hook_del(holder["hook"])
            holder["hook"]=q.hook_address(returned,address)
    return callback


def invalid_memory(q, access, address, size, value):
    event("invalid_memory", access=access, address=hex(address), size=size,
          pc=hex(q.arch.regs.arch_pc),
          registers={name: hex(q.arch.regs.read(name)) for name in
                     ("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "sp", "lr")})
    return False


def function_trace(name):
    def callback(q):
        event("function_trace", name=name, pc=hex(q.arch.regs.arch_pc),
              lr=hex(q.arch.regs.lr),
              arguments=[hex(q.arch.regs.read("r"+str(i))) for i in range(4)])
    return callback


def affinity_trace(q, pid, cpusetsize, mask):
    if cpusetsize > 4096:
        return -22
    raw = bytes(q.mem.read(mask, cpusetsize))
    event("cpu_affinity_request", pid=pid, current_thread=q.os.thread_management.cur_thread.id,
          mask=raw.hex(), cpus=[i for i in range(len(raw)*8) if raw[i//8] & (1 << (i%8))],
          emulated=False)
    return -38


def arm_tls_helper(q):
    tid=q.os.thread_management.cur_thread.id
    current=q.arch.regs.c13_c0_3
    stored=q.mem.read_ptr(0xffff0ff0)
    tls_counts["calls"]+=1
    if stored != current:
        tls_counts["mismatches"]+=1
        if tls_counts["mismatches"] <= 8:
            event("tls_helper_mismatch",thread=tid,current_thread_tls=hex(current),shared_helper_value=hex(stored))
    q.arch.regs.r0=current
    q.arch.regs.arch_pc=q.arch.regs.lr


def local_socketpair(q, domain, socktype, protocol, sv):
    if domain != 1 or socktype & 15 not in (1, 2) or protocol != 0:
        return -97
    result = ql_syscall_socketpair(q, domain, socktype, protocol, sv)
    if result == 0:
        for i in range(2):
            fd=q.mem.read_ptr(sv+4*i)
            ipc_descriptors.add(fd)
            os.set_blocking(q.os.fd[fd].fileno(),False)
    event("local_ipc_pair", domain=domain, socktype=socktype, result=result)
    return result


def guarded_read(q, fd, buf, length):
    if fd not in ipc_descriptors:
        return ql_syscall_read(q,fd,buf,length)
    try:
        content=q.os.fd[fd].read(length)
    except BlockingIOError:
        return -11
    q.mem.write(buf,content)
    return len(content)


class EpollFixture(QlFsMappedObject):
    def __init__(self): self.registrations={}
    def close(self): pass


def epoll_create(q,size):
    if size <= 0: return -22
    fd=next((i for i,f in enumerate(q.os.fd) if f is None),-1)
    if fd >= 0:
        q.os.fd[fd]=EpollFixture()
        event("epoll_created",descriptor=fd)
    return fd


def epoll_ctl(q,epfd,op,fd,event_ptr):
    ep=q.os.fd[epfd] if epfd < len(q.os.fd) else None
    if not isinstance(ep,EpollFixture) or fd >= len(q.os.fd) or q.os.fd[fd] is None: return -9
    if op==2:
        ep.registrations.pop(fd,None)
    elif op in (1,3):
        raw=bytes(q.mem.read(event_ptr,16))
        ep.registrations[fd]=raw
        event("epoll_registered",descriptor=epfd,target_fd=fd,flags=hex(struct.unpack_from('<I',raw)[0]),data=raw.hex())
    else: return -22
    return 0


def epoll_wait(q,epfd,events_ptr,maxevents,timeout):
    ep=q.os.fd[epfd] if epfd < len(q.os.fd) else None
    if not isinstance(ep,EpollFixture) or maxevents<=0: return -22
    items=[]
    for fd,raw in ep.registrations.items():
        obj=q.os.fd[fd]
        if obj is None: continue
        flags=struct.unpack_from('<I',raw)[0]
        hostfd=obj.fileno()
        readable,writable,errors=select.select([hostfd] if flags&1 else [],[hostfd] if flags&4 else [],[hostfd],0)
        ready=(1 if readable else 0)|(4 if writable else 0)|(8 if errors else 0)
        if ready: items.append(struct.pack('<I',ready)+raw[4:])
    items=items[:maxevents]
    if items:
        q.mem.write(events_ptr,b''.join(items))
        return len(items)
    if timeout != 0:
        q.emu_stop()
        q.os.thread_management.cur_thread.sched_cb=lambda current: gevent.sleep(0.001)
    return 0


def main():
    global ql
    outcome = {}
    try:
        signal.signal(signal.SIGALRM, deadline)
        signal.setitimer(signal.ITIMER_REAL, args.seconds+1)
        profile = {"KERNEL": {"uid": "0", "gid": "0"},
                   "MISC": {"current_path": "/root/pdj"}}
        if args.high_loader:
            profile["OS32"] = {"interp_address": "0x70000000"}
        ql = Qiling([str(APP)], str(ROOT),
                    env={"LD_LIBRARY_PATH": "/lib:/usr/lib", "HOME": "/root", "DISPLAY": ":0"},
                    profile=profile,
                    verbose=QL_VERBOSE.DEFAULT, log_plain=True,
                    log_file=str(BASE / "logs" / f"{args.label}-qiling.log"), multithread=True)
        event("loaded", loader_entry=hex(ql.loader.entry_point), application_entry=hex(ql.loader.elf_entry),
              unused_assembler_import_fallback=ASSEMBLER_FALLBACK)
        for path in ("/lib/libX11.so.6", "/usr/lib/libX11.so.6", "/etc/ld.so.cache"):
            host_path = ql.os.path.virtual_to_host_path(path)
            try:
                handle = ql.os.fs_mapper.open_ql_file(path, ql_open_flag_mapping(ql, 0), 0)
                handle.close()
                event("host_open_preflight", path=path, host_path=host_path, result="ok")
            except Exception as exc:
                event("host_open_preflight", path=path, host_path=host_path, result=str(exc),
                      errno=getattr(exc, "errno", None))
        event("environment", env=ql.env, uid=ql.os.uid, euid=ql.os.euid,
              readonly_host_flags=hex(ql_open_flag_mapping(ql, 0)))
        if args.library_aliases:
            for path in sorted((ROOT / "usr/lib").glob("*.so*")):
                if path.is_file() and not (ROOT / "lib" / path.name).exists():
                    resolved = path.resolve()
                    resolved.relative_to(ROOT)
                    ql.add_fs_mapper("/lib/" + path.name, str(resolved))
                    event("library_alias", guest="/lib/" + path.name,
                          source=str(resolved.relative_to(ROOT)))
        if args.null_audio:
            ql.add_fs_mapper("/usr/share/alsa/alsa.conf", str(BASE / "alsa-null.conf"))
            ql.add_fs_mapper("/dev/null", str(BASE / "null-device"))
            ql.add_fs_mapper("/dev/full", str(BASE / "full-device"))
            event("audio_fixture", kind_name="ALSA null PCM", config="alsa-null.conf",
                  original_library_bytes_unchanged=True)
        if args.trace_startup:
            for address, name in ((0x58eea0, "faulting_callee"),
                                  (0x590970, "caller_argument_setup")):
                ql.hook_address(function_trace(name), address)
            symbols=json.loads((BASE / "plt-symbols.json").read_text())
            for name in ("snd_pcm_open", "snd_pcm_readi", "snd_pcm_readn", "snd_pcm_writei", "snd_pcm_writen",
                         "XOpenDisplay", "XCreateWindow", "XPutImage", "XPending", "XNextEvent"):
                if name in symbols:
                    ql.hook_address(api_trace(name), int(symbols[name],16))
        ql.hook_address(marker("application_entry"), 0xb5cc8)
        if args.correct_arm_tls:
            ql.hook_address(arm_tls_helper,0xffff0fe0)
        ql.hook_address(marker("main_entry"), 0xb3ac4)
        if not args.fast:
            ql.hook_block(record_block)
        ql.hook_mem_invalid(invalid_memory)
        for name in ("fork", "vfork", "execve", "execveat", "socket", "socketpair", "connect", "bind", "ptrace", "mount", "umount", "umount2", "reboot"):
            ql.os.set_syscall(name, deny)
        ql.os.set_syscall("clone", clone_guard)
        if args.local_ipc:
            ql.os.set_syscall("socketpair", local_socketpair)
            ql.os.set_syscall("read", guarded_read)
        if args.epoll_fixture:
            ql.os.set_syscall("epoll_create", epoll_create)
            ql.os.set_syscall("epoll_ctl", epoll_ctl)
            ql.os.set_syscall("epoll_wait", epoll_wait)
        if args.trace_affinity:
            ql.os.set_syscall("sched_setaffinity", affinity_trace)
        if args.linux_brk_failure:
            ql.os.set_syscall("brk", linux_brk)
        for name in ("open", "openat", "access"):
            ql.os.set_syscall(name, path_call, QL_INTERCEPT.ENTER)
        ql.os.set_syscall("prctl", prctl_trace, QL_INTERCEPT.ENTER)
        ql.run(timeout=args.seconds * 1_000_000, count=30_000_000)
        outcome = {"status": "returned", "exit_code": ql.os.exit_code}
    except Exception as exc:
        traceback.print_exc()
        outcome = {"status": "exception", "type": type(exc).__name__, "message": str(exc)}
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        if deadline_reached:
            outcome={"status":"bounded_stop", "reason":"requested wall-clock deadline", "guest_exit_code":ql.os.exit_code if ql else None}
        report = {"label": args.label, "elapsed_seconds": time.monotonic()-started,
                  "options": vars(args),
                  "application_sha256": hashlib.sha256(APP.read_bytes()).hexdigest(),
                  "outcome": outcome, "events": events, "recent_blocks": list(blocks),
                  "api_counts": dict(api_counts), "thread_activity": thread_activity,
                  "tls_helper_counts": dict(tls_counts),
                  "final_pc": hex(ql.arch.regs.arch_pc) if ql else None,
                  "scope": "Qiling application emulation with original binary/libraries; documented fixtures; no physical peripherals"}
        (BASE / f"{args.label}-result.json").write_text(json.dumps(report, indent=2)+"\n")
        print("RESULT " + json.dumps({k:v for k,v in report.items() if k not in ("events", "recent_blocks")}), flush=True)


if __name__ == "__main__": main()
