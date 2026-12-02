"""Real TrackUnit::processBlock rig (Fakes, AudioBuf, TrackRig).
Copied from the effects harness tools/fx/verify/H009_track_mix.py (lines 31-217 of the research copy), unchanged
except for this header and the imports. Own code; no firmware bytes."""
import hashlib, struct
import darwin_ctr_fix
darwin_ctr_fix.install()
import emu
from emu import f2u, u2f, PC, LR
N = 64
# --- addresses (1.60) ---------------------------------------------------------------------------------------------------
TRACK_PB, TRACK_UPD = 0x1ca58c, 0x1ca3c8
AB_CTOR, AB_REFER = 0x576998, 0x576afc
SMOOTH_CTOR, MUTE_SM_CTOR = 0xe8900, 0xe7fd8
PARAM_CTOR, PAN_RANGE, VOL_RANGE = 0x1c3b70, 0x34877c, 0xe9b1c
VT_PAN, VT_PAN2 = 0x83d540, 0x83d570
VT_FADER, VT_FADER2, VT_KNOB, VT_KNOB2 = 0x83e380, 0x83e3c0, 0x83e4a0, 0x83e4e0
VT_MUTE, VT_STMU = 0x83d1d8, 0x849010
STMU_PB = 0x1535f8
MTU_ROUTE = {"main": 0x1c4448, "send": 0x1c4668, "assign": 0x1c4888, "dsf": 0x1c4dd8}
FAKE_BASE = 0x3d000000


def sha(b): return hashlib.sha256(b).hexdigest()


# --- libc++abi guard stubs (static locals inside the routines; same semantics as the real ones on a single thread) ------
def _guard_acq(e):
    g = e.r(0); e.setr(0, 0 if (e.u32(g) & 1) else 1)
def _guard_rel(e):
    e.w32(e.r(0), 1)
emu.STUBS.setdefault("__cxa_guard_acquire", (_guard_acq, "returns 1 when guard byte bit0 is clear"))
emu.STUBS.setdefault("__cxa_guard_release", (_guard_rel, "sets guard word to 1"))


class Fakes:
    """Executable page of `bx lr` slots; each slot runs a Python callback first. fake vtables live in the heap."""
    def __init__(self, e):
        self.e = e; self.n = 0; self.log = []
        e.uc.mem_map(FAKE_BASE, 0x10000, emu.UC_PROT_READ | emu.UC_PROT_EXEC)
        e.uc.mem_write(FAKE_BASE, emu.BX_LR * (0x10000 // 4))

    def fn(self, cb):
        a = FAKE_BASE + 4 * self.n; self.n += 1
        self.e.add_watch(a, cb)
        return a

    def obj(self, name, slots, size=0x40):
        """object with vptr -> fake vtable; slots {byte_off: callback(e, name)}"""
        e = self.e
        vt = e.malloc(0x200, "fake vt " + name); o = e.malloc(size, "fake " + name)
        e.wr(vt, b"\0" * 0x200); e.wr(o, b"\0" * size)
        for off, cb in slots.items():
            e.w32(vt + off, self.fn(lambda em, cb=cb, nm=name: cb(em, nm)))
        e.w32(o, vt)
        return o


class AudioBuf:
    """juce::AudioBuffer<float> (0x98 bytes: numCh, size, allocatedBytes, channels**, allocatedData, prealloc[32], isClear @+0x94)
    built by the real default ctor 0x576998 and made to refer to harness memory with the real setDataToReferTo 0x576afc."""
    def __init__(self, e, nch, ptrs=None):
        self.e = e; self.nch = nch
        self.obj = e.malloc(0x98, "AudioBuffer"); e.call(AB_CTOR, self.obj)
        self.ptrs = ptrs or [e.malloc(4 * N, "chan") for _ in range(nch)]
        arr = e.malloc(4 * nch, "chanptrs")
        for i, p in enumerate(self.ptrs): e.w32(arr + 4 * i, p)
        e.call(AB_REFER, self.obj, arr, nch, N)

    def read(self, i): return self.e.floats(self.ptrs[i], N)
    def write(self, i, x): self.e.set_floats(self.ptrs[i], x)


class TrackRig:
    """Stand-in TrackUnit (0x628 bytes) processed by the REAL TrackUnit::processBlock 0x1ca58c.
    Real code: processBlock, AudioBuffer ops, Pan (0xe9594), Volume (0xe9b70) with VolumeFader/VolumeKnob slot 13, Mute (0xe7d80),
    smoothers 0xe8900/0xe895c/0xe89f0/0xe8f10, MuteSmoother 0xe7fd8/0xe8050/0xe808c, parameter structs 0x1c3b70.
    Stand-ins: member object fields as written by their ctors (Pan 0xe97e0, Volume 0xe9d28, VolumeFader 0xe9e5c, VolumeKnob 0xe9f10,
    Mute 0xe7ec8) without the juce::AudioProcessor base ctor; per-block mute update 0x1ca3c8 (reads prj::TrackData) is skipped and
    its two outputs (Mute+0x84 flags) are set by the harness; player / LFO / inserts / selectors / meter / renderer are logging fakes.
    """
    def __init__(self, e, fk, name="T", n_inserts=1, insert_fx=None, src=None, graph=None):
        self.e = e; self.fk = fk; self.name = name; self.events = []
        T = self.T = e.malloc(0x628, "TrackUnit stand-in"); e.wr(T, b"\0" * 0x628)
        e.w32(T, 0x864cac)
        for off in (0x144, 0x1dc, 0x274, 0x30c, 0x3a4, 0x43c, 0x4d4, 0x56c): e.call(AB_CTOR, T + off)
        self.ext = [AudioBuf(e, 2), AudioBuf(e, 2)]
        e.w32(T + 0x604, self.ext[0].obj); e.w32(T + 0x608, self.ext[1].obj)
        self.graph = graph or AudioBuf(e, 6)
        self.midi = e.malloc(0x10, "MidiBuffer"); e.wr(self.midi, b"\0" * 0x10)
        self.src = src; self.insert_fx = insert_fx or []
        tmp = e.malloc(8, "range")

        def smoother(length):
            s = e.malloc(0x24, "smoother"); e.call(SMOOTH_CTOR, s, length, f2u(1.0)); return s

        def pstruct(range_fn):
            p = e.malloc(0x24, "param struct"); e.call(range_fn, tmp); e.call(PARAM_CTOR, p, tmp); return p
        # Pan (ctor 0xe97e0 with ramp 100): +0x88/+0x8c smoothers, +0x90 pan, +0x94 offset
        self.pan = P = e.malloc(0x98, "Pan"); e.wr(P, b"\0" * 0x98)
        e.w32(P, VT_PAN); e.w32(P + 8, VT_PAN2); e.w32(P + 0x88, smoother(100)); e.w32(P + 0x8c, smoother(100))
        # VolumeFader (0xe9e5c -> 0xe9d28(this, 100, 100)), VolumeKnob (0xe9f10 -> 0xe9d28(this, 0, 100))
        self.fader = V = e.malloc(0x98, "VolumeFader"); e.wr(V, b"\0" * 0x98)
        e.w32(V, VT_FADER); e.w32(V + 8, VT_FADER2); e.w32(V + 0x88, smoother(100)); e.w32(V + 0x8c, 100)
        self.knob = K = e.malloc(0x98, "VolumeKnob"); e.wr(K, b"\0" * 0x98)
        e.w32(K, VT_KNOB); e.w32(K + 8, VT_KNOB2); e.w32(K + 0x88, smoother(100)); e.w32(K + 0x8c, 0)
        # Mute x2 (0xe7ec8(this, 0, 0x80) -> MuteSmoother(128, 1))
        self.mutes = []
        for _ in range(2):
            m = e.malloc(0x88, "Mute"); e.wr(m, b"\0" * 0x88); e.w32(m, VT_MUTE)
            s = e.malloc(0x20, "MuteSmoother"); e.call(MUTE_SM_CTOR, s, 0x80, 1); e.w32(m + 0x80, s); e.w32(m + 0x84, 0)
            self.mutes.append(m)
        e.w32(T + 0x128, P); e.w32(T + 0x134, V); e.w32(T + 0x138, K)
        e.w32(T + 0x12c, self.mutes[0]); e.w32(T + 0x130, self.mutes[1])
        self.ps_pan, self.ps_fader, self.ps_knob = pstruct(PAN_RANGE), pstruct(VOL_RANGE), pstruct(VOL_RANGE)
        e.w32(T + 0x11c, self.ps_pan); e.w32(T + 0x120, self.ps_fader); e.w32(T + 0x124, self.ps_knob)
        e.w32(self.ps_fader + 4, 100)                      # TrackData volume default -> ctor vt+8 sets index (see C2)

        # ---- logging fakes ----------------------------------------------------------------------------------------------
        def chans_of(buf):
            n = e.u32(buf); arr = e.u32(buf + 0xc)
            return [e.u32(arr + 4 * i) for i in range(n)]

        def ev(tag, buf=None, extra=None):
            self.events.append((tag, None if buf is None else buf, extra))

        def on_src(em, nm):
            buf = em.r(1); ev("player(+0xcc).process", buf, chans_of(buf))
            if self.src is not None:
                l, r = self.src
                ch = chans_of(buf); em.set_floats(ch[0], l); em.set_floats(ch[1], r)
        e.w32(T + 0xcc, fk.obj(name + ".player", {0x14: on_src}))
        e.w32(T + 0xd4, fk.obj(name + ".lfo", {0x14: lambda em, nm: ev("lfo(+0xd4).process", em.r(1))}))
        for off in (0x10c, 0x110, 0x114, 0x118):
            e.w32(T + off, fk.obj(name + ".sel%x" % off,
                                  {0x14: lambda em, nm, off=off: ev("OutputSelector(+0x%x).process" % off, em.r(1), chans_of(em.r(1)))}))
        meter = fk.obj(name + ".meter", {0x14: lambda em, nm: ev("LevelMeter(+0x13c).process", em.r(1), chans_of(em.r(1)))})
        wrap = e.malloc(0x10, "meter wrapper"); e.wr(wrap, b"\0" * 0x10); e.w32(wrap + 8, meter); e.w32(T + 0x13c, wrap)
        for off, tag in ((0x108, "AudioRenderer(+0x108)"), (0xe4, "MidiTrackOutputFormatter(+0xe4)")):
            holder = e.malloc(0x40, "holder"); e.wr(holder, b"\0" * 0x40)
            inner = fk.obj(name + tag, {0x14: lambda em, nm, tag=tag: ev(tag + ".process", em.r(1))})
            e.w32(holder + 8, e.u32(inner)); e.w32(T + off, holder)
        n = n_inserts
        mg = e.malloc(4 * max(n, 1), "mgr array"); pr = e.malloc(4 * max(n, 1), "proc array")
        for i in range(n):
            e.w32(mg + 4 * i, fk.obj(name + ".mgr%d" % i, {0x28: lambda em, nm, i=i: ev("InsertFxParameterManager[%d] vt+0x28" % i)}))

            def on_fx(em, nm, i=i):
                buf = em.r(1); ch = chans_of(buf); ev("InsertFxProcessor[%d].process" % i, buf, ch)
                if i < len(self.insert_fx):
                    l, r = self.insert_fx[i](em.floats(ch[0], N), em.floats(ch[1], N))
                    em.set_floats(ch[0], l); em.set_floats(ch[1], r)
            e.w32(pr + 4 * i, fk.obj(name + ".fx%d" % i, {0x14: on_fx}))
        e.w32(T + 0xb8, n); e.w32(T + 0xe8, mg); e.w32(T + 0xf0, n); e.w32(T + 0xf4, pr); e.w32(T + 0xfc, n)
        # skip 0x1ca3c8 (per-block mute update from prj::TrackData), record that it was reached
        self.main_on = 1; self.pre_on = 0

        def upd(em):
            if em.r(0) != self.T: return
            ev("0x1ca3c8 mute update (skipped; harness sets Mute+0x84)")
            em.w32(self.mutes[0] + 0x84, self.main_on); em.w32(self.mutes[1] + 0x84, self.pre_on)
            em.uc.reg_write(PC, em.uc.reg_read(LR))
        if not getattr(e, "_h009_upd", False):
            e._h009_upd = {}
            e.add_watch(TRACK_UPD, lambda em: em._h009_upd[em.r(0)](em) if em.r(0) in em._h009_upd else None)
        e._h009_upd[T] = upd
        # log entries of the real member processBlocks (shared code; object identified by r0)
        if not getattr(e, "_h009_objs", None):
            e._h009_objs = {}
            for addr, tag in ((0xe9594, "Pan.process (0xe9594)"), (0xe9b70, "Volume.process (0xe9b70)"),
                              (0xe7d80, "Mute.process (0xe7d80)")):
                e.add_watch(addr, lambda em, tag=tag: em._h009_objs[em.r(0)][0].events.append(
                    ("%s %s" % (tag, em._h009_objs[em.r(0)][1]), em.r(1), chans_of(em.r(1)))) if em.r(0) in em._h009_objs else None)
        for o, nm in ((P, "Pan"), (V, "VolumeFader"), (K, "VolumeKnob"), (self.mutes[0], "Mute#1(+0x12c)"),
                      (self.mutes[1], "Mute#2(+0x130)")):
            e._h009_objs[o] = (self, nm)

    # parameters through the parameter structs (value +4, sample offset +0x10), exactly what processBlock reads
    def set(self, fader=None, pan=None, send=None, offset=0):
        e = self.e
        for v, ps in ((fader, self.ps_fader), (pan, self.ps_pan), (send, self.ps_knob)):
            if v is not None:
                e.w32(ps + 4, v & 0xffffffff); e.w32(ps + 0x10, offset)

    def block(self):
        self.events = []
        self.e.call(TRACK_PB, self.T, self.graph.obj, self.midi)
        return [self.graph.read(i) for i in range(6)]
