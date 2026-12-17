"""A-H012 part 2 rig (own code): extends the part-1 LfoRig (lfo_rig.py in this folder, imported,
not edited) with the lifecycle receivers, LfoData rewrites, a message-thread task box, and the non-player listeners.

Real 1.60 code driven here (primary-vtable bodies, r0 = LfoProcessor):
  0x1315cc ISequencerTransport::Listener s3 (transport state) / 0x13160c s2 (PHM 16th step) -> +0x169
  0x131598 IScenePatternSwitchListener s3 (scene switch)                                     -> +0x168 (+0x110)
  ISceneEditListener bodies: 0x131394 (+0x158 = 0), 0x13136c (+0x168, revert at 0), 0x1313a8 (revert iff r2+8 == scene),
  0x131478 (revert iff r1+8 == scene), 0x131548 (revert iff r1+8 or r2+8 == scene)
  TrackUnit LFO listener 0x1c7a90, struct ctor 0x1c3b70, range getters 0x34877c (Pan) / 0xe9b1c (Volume), consumer
  snippet 0x1ca6f4..0x1ca80c of TrackUnit::processBlock; IFPM listener 0x126434 and consumer snippet 0x129f08..0x129f38
  of IFPM slot 10 0x129b34 (real IFPM vtable 0x84407c for vt+0xe4 / vt+0xe8); MIDI listener 0x14ba30.
Stand-ins (disclosed): as lfo_rig.py, plus
  * rand(): module-level value RAND[0] (installed before any emulator exists, so the import is a stub from the start);
  * task box with message thread: fake object, +0x18 = 1, vt+8 returns BOX_THREAD[0] (the box's thread id), vt+0x10
    (postTask) records the task and returns 0 (so the setter returns without the box+8 notification);
    pthread_self() is the standins fixed id 0x7777 (single thread);
  * fake TrackUnit (only +0x11c/+0x120/+0x124 structs and +0x128/+0x134/+0x138 targets whose vt+0xc records args);
  * fake IFPM (+0 = real vtable 0x84407c, +0x1c = fake processor: vt+0xc0 returns the effect index, vt+0x74 records
    (param, value bits)); fake MidiTrackOutputFormatter (zeroed 0x440 bytes).
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]                                          # lfo_rig.py sits next to this file
import lfo_rig as R                                            # noqa: E402  (part-1 rig, read-only import)
from lfo_rig import EMU, fake_obj, f2u                         # noqa: E402

RAND = [0]
EMU.STUBS["rand"] = (lambda em: em.setr(0, RAND[0] & 0x7fffffff), "rig stand-in: rand() = RAND[0]")
BOX_THREAD = [0x7777]

T_STATE, T_STEP, SCENE_SW = 0x1315cc, 0x13160c, 0x131598
EDIT_BEGIN, EDIT_END_ALL, EDIT_END_R2, EDIT_END_R1, EDIT_END_R12 = 0x131394, 0x13136c, 0x1313a8, 0x131478, 0x131548
TU_LISTENER, TU_STRUCT, PAN_RANGE, VOL_RANGE = 0x1c7a90, 0x1c3b70, 0x34877c, 0xe9b1c
IFPM_LISTENER, IFPM_VT, MIDI_LISTENER = 0x126434, 0x84407c, 0x14ba30
LFO_FIELDS = {"f110": (0x110, "B"), "f111": (0x111, "B"), "off114": (0x114, "i"), "f118": (0x118, "B"),
              "randoff": (0x11c, "I"), "f120": (0x120, "B"), "out124": (0x124, "I"), "f14c": (0x14c, "B"),
              "f144": (0x144, "i"), "f148": (0x148, "i"), "f158": (0x158, "B"), "f168": (0x168, "B"), "f169": (0x169, "B")}
BLOCKS = {"active": 0xb0, "default": 0xd0, "locks": 0xf0}
BLOCK_KEYS = (("speed", 0, "f"), ("depth", 4, "i"), ("offset", 8, "i"), ("dest", 0xc, "i"), ("wave", 0x10, "i"),
              ("mode", 0x14, "i"), ("trigon", 0x18, "i"), ("sync", 0x1c, "B"), ("bypass", 0x1d, "B"))


class LfoRig2(R.LfoRig):
    def __init__(self, *a, rand_value=0, **kw):
        RAND[0] = rand_value
        super().__init__(*a, **kw)
        EMU.STUBS["rand"] = (lambda em: em.setr(0, RAND[0] & 0x7fffffff), "rig stand-in: rand() = RAND[0]")
        self.objs = {}

    # ---------------------------------------------------------------- lifecycle receivers (real bodies)
    def transport(self, new, flag=0): self.e.call(T_STATE, self.lfo, 0, new & 0xffffffff, flag)
    def step16(self, idx, off=0): self.e.call(T_STEP, self.lfo, idx & 0xffffffff, off)
    def scene_switch(self, old, new, off): self.e.call(SCENE_SW, self.lfo, old, 0, new, stack_args=(0, off & 0xffffffff))
    def edit_begin(self): self.e.call(EDIT_BEGIN, self.lfo)
    def scene_obj(self, idx):
        o = self.objs.get(idx)
        if o is None:
            o = self.e.malloc(0x10); self.e.wr(o, b"\0" * 0x10); self.e.w32(o + 8, idx); self.objs[idx] = o
        return o
    def edit_end(self, body, r1=None, r2=None):
        self.e.call(body, self.lfo, self.scene_obj(r1) if r1 is not None else 0, self.scene_obj(r2) if r2 is not None else 0)
    def current_scene(self): return self.e.u32(self.e.u32(self.switchable + 8))

    def set_data(self, **kw):
        """Rewrite the scene's LfoData (what 0x135370 re-reads)."""
        e = self.e; ld = self.lfodata
        for k, v in kw.items():
            if k == "speed": e.wr(ld + 0x28, struct.pack("<d", v))
            elif k in ("depth", "offset", "dest"): e.w32(ld + {"depth": 0x30, "offset": 0x34, "dest": 0x38}[k], v)
            elif k == "type": e.w32(ld + 0x3c, self.jstr(R.WAVES[v]))
            elif k == "mode": e.w32(ld + 0x40, self.jstr(R.MODES[v]))
            elif k == "trigon": e.w32(ld + 0x44, self.jstr(R.TRIGON[v]))
            elif k == "sync": e.wr(ld + 0x48, bytes([v]))
            elif k == "randoff": e.w32(ld + 0x4c, v)
            elif k == "bypass": e.wr(ld + 0x50, bytes([v]))
            else: raise KeyError(k)

    # ---------------------------------------------------------------- message-thread task box
    def use_message_box(self):
        self.tasks = []
        def post(em): self.tasks.append(em.r(1)); em.setr(0, 0)
        box = fake_obj(self.e, "LfoBox%x" % id(self), {2: lambda em: em.setr(0, BOX_THREAD[0]), 4: post})
        self.e.w32(box + 0x18, 1); self.e.w32(box + 8, 0)
        BOX_THREAD[0] = 0x1234                                         # the caller (0x7777) is not the box's thread
        self.e.w32(self.lfo + 0xac, box)
    def run_task(self, task):
        BOX_THREAD[0] = 0x7777                                         # the task runs on the box's own thread
        self.e.call(self.e.u32(self.e.u32(task) + 8), task)
        BOX_THREAD[0] = 0x1234

    # ---------------------------------------------------------------- state
    def fields(self):
        e = self.e; l = self.lfo; d = {}
        for k, (o, t) in LFO_FIELDS.items():
            n = struct.calcsize(t); d[k] = struct.unpack("<" + t, e.rd(l + o, n))[0]
        for b, base in BLOCKS.items():
            for k, o, t in BLOCK_KEYS:
                n = struct.calcsize(t); v = struct.unpack("<" + t, e.rd(l + base + o, n))[0]
                d["%s.%s" % (b, k)] = (struct.unpack("<I", struct.pack("<f", v))[0] if t == "f" else v)
        return d
    def osc_state(self):
        raw = self.e.rd(self.osc(), 0x98); d = {}
        for o in (0x0, 0x4, 0xc, 0x10, 0x50, 0x54, 0x68, 0x6c, 0x80, 0x84, 0x88, 0x8c):
            d[o] = struct.unpack_from("<I", raw, o)[0]
        for o in (0x18, 0x20, 0x28, 0x30, 0x38, 0x40, 0x48, 0x70, 0x78):
            d[o] = struct.unpack_from("<Q", raw, o)[0]
        return d


# -------------------------------------------------------------------- non-player listeners (standalone objects)
class TuRig:
    """Fake TrackUnit around the real listener 0x1c7a90 and the real struct ctor / range getters."""
    NAMES = {"pan": (0x11c, 0x128, PAN_RANGE), "fader": (0x120, 0x134, VOL_RANGE), "knob": (0x124, 0x138, VOL_RANGE)}

    def __init__(self, e):
        self.e = e; self.calls = []
        self.tu = e.malloc(0x200); e.wr(self.tu, b"\0" * 0x200)
        self.st = {}
        for nm, (so, to, rng) in self.NAMES.items():
            pair = e.malloc(8); e.call(rng, pair)
            s = e.malloc(0x24); e.call(TU_STRUCT, s, pair)
            e.w32(self.tu + so, s); self.st[nm] = s
            tgt = fake_obj(e, "TuTarget%s%x" % (nm, id(self)), {3: (lambda em, nm=nm: self.calls.append((nm, em.r(1), em.r(2))))})
            e.w32(self.tu + to, tgt)
        self.range = {nm: struct.unpack("<ii", e.rd(self.st[nm] + 0x14, 8)) for nm in self.NAMES}

    def receive(self, dest, off, x_bits): self.e.call(TU_LISTENER, self.tu, dest, off, x_bits)

    def struct(self, nm):
        b = self.e.rd(self.st[nm], 0x24)
        lock, lfo = b[0], b[1]
        default, lockv, term, off, start, end, lo, hi = struct.unpack_from("<iiiiiiii", b, 4)
        return dict(lock=lock, lfo=lfo, default=default, lockv=lockv, term=term, off=off, lo=lo, hi=hi, start=start, end=end)

    def set_base(self, nm, default, lock=0, lockv=0):
        s = self.st[nm]; self.e.wr(s, bytes([lock])); self.e.w32(s + 4, default); self.e.w32(s + 8, lockv)

    def apply(self):
        """Run TrackUnit::processBlock's snippet 0x1ca6f4..0x1ca80c with r5 = the fake TrackUnit."""
        e = self.e; uc = e.uc; del self.calls[:]
        from unicorn import arm_const as A
        e.setr(5, self.tu)
        sp = EMU.STACK_BASE + EMU.STACK_SIZE - 0x400
        uc.reg_write(A.UC_ARM_REG_SP, sp)
        uc.emu_start(0x1ca6f4, 0x1ca80c, count=10000)          # through the +0x124 offset clear 0x1ca808
        return list(self.calls)


class IfpmRig:
    def __init__(self, e, slot, effect):
        self.e = e; self.calls = []
        self.o = e.malloc(0x100); e.wr(self.o, b"\0" * 0x100); e.w32(self.o, IFPM_VT); e.w32(self.o + 0x3c, slot)
        self.effect = [effect]
        proc = fake_obj(e, "IfpmProc%x" % id(self), {0x30: lambda em: em.setr(0, self.effect[0] & 0xffffffff),
                                                    0x1d: lambda em: self.calls.append((em.r(1), em.r(2)))})
        e.w32(self.o + 0x1c, proc)

    def set_base(self, vals):
        for p, v in enumerate(vals): self.e.w32(self.o + 0x44 + 4 * p, f2u(v))

    def receive(self, dest, off, x_bits): self.e.call(IFPM_LISTENER, self.o, dest, off, x_bits)
    def stored(self): return M_s32(self.e.u32(self.o + 0x5c)), self.e.u32(self.o + 0x60)

    def apply(self):
        """IFPM slot 10 snippet 0x129f08..0x129f38 with r4 = the fake IFPM."""
        e = self.e; uc = e.uc; del self.calls[:]
        from unicorn import arm_const as A
        e.setr(4, self.o)
        uc.reg_write(A.UC_ARM_REG_SP, EMU.STACK_BASE + EMU.STACK_SIZE - 0x400)
        uc.emu_start(0x129f08, 0x129f38, count=10000)
        return list(self.calls)


class MidiRig:
    def __init__(self, e):
        self.e = e; self.o = e.malloc(0x440); e.wr(self.o, b"\0" * 0x440)
    def receive(self, dest, off, x_bits): self.e.call(MIDI_LISTENER, self.o, dest, off, x_bits)
    def stored(self):
        return dict(cnt=self.e.u32(self.o + 0x438), dest=self.e.u32(self.o + 0x430), x=self.e.u32(self.o + 0x434))


def M_s32(u): u &= 0xffffffff; return u - (1 << 32) if u & 0x80000000 else u
