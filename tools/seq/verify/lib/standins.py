"""Stand-in helpers for unicorn rigs (our own code). Extracted from harness/H001_sequencer_object.py (make_emu, pyfn, fake_obj)
so later harnesses can share them. No firmware bytes."""
import struct
import darwin_ctr_fix
darwin_ctr_fix.install()
import emu
from emu import d2u, u2d

THREAD = 0x7777


def make_emu(**kw):
    """Emu with the pthread stubs JUCE's CriticalSection (juce::AudioProcessor ctor 0x5f9e00) needs."""
    emu.STUBS["pthread_self"] = (lambda e: e.setr(0, THREAD), "fixed thread id 0x7777")
    for nm in ("pthread_mutexattr_init", "pthread_mutexattr_settype", "pthread_mutexattr_setprotocol", "pthread_mutex_init",
               "pthread_mutexattr_destroy", "pthread_mutex_lock", "pthread_mutex_unlock", "pthread_mutex_trylock"):
        emu.STUBS[nm] = (lambda e: e.setr(0, 0), "returns 0 (JUCE CriticalSection; no threads emulated)")
    # C++ function-local statics (Itanium ABI): acquire -> 1 iff the guard's first byte is 0; release sets it; abort no-op
    emu.STUBS["__cxa_guard_acquire"] = (lambda e: e.setr(0, 0 if e.rd(e.r(0), 1)[0] & 1 else 1), "guard byte test")
    emu.STUBS["__cxa_guard_release"] = (lambda e: e.wr(e.r(0), b"\x01"), "guard byte := 1")
    emu.STUBS["__cxa_guard_abort"] = (lambda e: None, "no-op")
    return emu.Emu(**kw)


def pyfn(e, name, f):
    """Executable trap slot running Python f(e) before `bx lr` (stand-in method)."""
    emu.STUBS[name] = (f, "harness stand-in")
    a = e._trap(name); e.served[name] = "harness stand-in"
    return a


def fake_obj(e, name, slots, size=0x400, nslots=160):
    """Object whose vptr points at a table of Python stand-ins {slot_index: f}; other slots trap when called."""
    o = e.malloc(size); e.wr(o, b"\0" * size)
    vt = e.malloc(4 * nslots)
    for k in range(nslots):
        f = slots.get(k)
        e.w32(vt + 4 * k, pyfn(e, "%s.vt+0x%x" % (name, 4 * k), f) if f else e._trap("UNMODELLED %s.vt+0x%x" % (name, 4 * k)))
    e.w32(o, vt)
    return o


def ret_d(e, v):
    u = d2u(v); e.setr(0, u & 0xffffffff); e.setr(1, u >> 32)


def rd_d(e, a):
    return u2d(struct.unpack("<Q", e.rd(a, 8))[0])


def wr_d(e, a, v):
    e.wr(a, struct.pack("<d", v))


def dargs(v):
    """(lo, hi) words of a double for r2:r3 / stack passing (soft-float AAPCS, E-F003)."""
    u = d2u(v); return u & 0xffffffff, u >> 32
