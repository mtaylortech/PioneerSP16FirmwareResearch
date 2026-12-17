"""A-H012 rig (own code): the real 1.60 LfoProcessor (ctor 0x135da0, prepareToPlay 0x1351ec, processBlock 0x1358b8,
receivers 0x13163c / 0x131738 / 0x131760, setters = primary vtable slots) on the unicorn emulator of tools/seq/verify.

Stand-ins (disclosed):
  * prj::LfoData behind a SceneSwitchable (objectIndex 0): a zeroed 0x60-byte block whose fields are written by the rig
    before the ctor (+0x28 f64 speed norm, +0x30 depth, +0x34 offset, +0x38 destination, +0x3c/+0x40/+0x44 juce::String
    values from the real StringPool ctor 0x666e84 (pooled, so the parsers' pointer compares work), +0x48 sync byte, +0x4c random offset,
    +0x50 bypass byte);
  * tempo provider (+0x15c): fake object, vt+0x2c returns the rig's BPM (double);
  * task box (+0xac): zeroed block, so every setter takes its direct path (+0xac -> +0x18 == 0), as the
    PlayerUnit task box in the H011 rig; no worker / message thread runs;
  * listeners: fake ILfoProcessor::Listener objects whose vt+8 records (dest, offset, value bits), or the real
    PlayerParameterManager listener (PPM+0x20 -> 0x156ca4) when a PlayerRig is passed;
  * libm _rtld_global_ro._dl_hwcap = HWCAP_VFP (read by feholdexcept inside the real 1.60 expf);
  * libc rand() (not loaded): returns the rig's `rand_value` (only reached when a setter switches the type to Random);
  * the Fraction table for sync (BasicParamSpec, .bss 0xf61ffc) is built by running the real .init_array entry 0x6cb20.
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))   # tools/player/verify/rig -> repository root
SEQV = os.path.join(ROOT, "tools", "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), SEQV]
import emu as EMU                                              # noqa: E402
from standins import make_emu, fake_obj, pyfn, ret_d, dargs    # noqa: E402
from emu import f2u, u2f, u2d                                  # noqa: E402

LFO_CTOR, LFO_PREP, LFO_PROC = 0x135da0, 0x1351ec, 0x1358b8
RCV_TRIG, RCV_INT, RCV_FLT = 0x13163c, 0x131738, 0x131760
ADD_LISTENER, ADD_TRIG_LISTENER = 0x1364b4, 0x1365ac
STR_POOL = 0x666e84                       # juce::String from the StringPool (as the guarded statics)
FRACTION_INIT = 0x6cb20
OSC_ID_COUNTER = 0xb70e4c
SETTERS = {"speed": 0, "depth": 2, "offset": 4, "dest": 6, "type": 8, "mode": 10, "trigon": 12, "sync": 14, "bypass": 21}
WAVES = ["Sine", "Triangle", "Saw", "Square", "Pulse25", "Pulse12", "Random"]
MODES = ["Trigger", "Free", "SampleHold"]       # index = LfoTriggerMode enum (0x1339a4, rig-checked)
TRIGON = ["Full", "FullAndHalf"]


def hwcap_fix(e):
    """libm expf -> feholdexcept reads _rtld_global_ro._dl_hwcap (+0x40): provide HWCAP_VFP (0x40) as on the i.MX6
    (same stand-in as tools/fx/verify/H031_osc_model.py)."""
    if getattr(e, "_hwcap", False): return
    e.uc.mem_map(0x3d000000, 0x1000, 3); e.wr(0x3d000040, struct.pack("<Q", 0x40))
    lm, base, _ = e._libs["libm.so.6"]
    for r in lm.dynamic_relocations:
        if r.has_symbol and r.symbol.name == "_rtld_global_ro": e.w32(base + r.address, 0x3d000000)
    e._hwcap = True


class LfoRig:
    def __init__(self, e=None, n=64, sr=44100.0, bpm=120.0, data=None, prep=True, fraction_init=True):
        self.e = e = e or make_emu()
        hwcap_fix(e)
        self.n = n; self.sr = sr; self.bpm = [bpm]; self.rand_value = 0
        self.calls = []                          # (block, dest, offset, value_bits) from fake value listeners
        self.tcalls = []                         # trigger listener calls
        self.blk = -1
        EMU.STUBS["rand"] = (lambda em: em.setr(0, self.rand_value & 0x7fffffff), "rig stand-in: fixed rand()")
        if fraction_init and not getattr(e, "_lfo_frac", False):
            e.call(FRACTION_INIT); e._lfo_frac = True
        d = dict(speed=21 / 127.0, depth=63, offset=0, dest=20, type=0, mode=0, trigon=0, sync=0, randoff=0, bypass=0)
        d.update(data or {})
        self.data0 = d
        self.lfodata = ld = e.malloc(0x60); e.wr(ld, b"\0" * 0x60)
        e.wr(ld + 0x28, struct.pack("<d", d["speed"]))
        e.wr(ld + 0x30, struct.pack("<iii", d["depth"], d["offset"], d["dest"]))
        for off, s in ((0x3c, WAVES[d["type"]]), (0x40, MODES[d["mode"]]), (0x44, TRIGON[d["trigon"]])):
            e.w32(ld + off, self.jstr(s))
        e.wr(ld + 0x48, bytes([d["sync"]])); e.w32(ld + 0x4c, d["randoff"]); e.wr(ld + 0x50, bytes([d["bypass"]]))
        sw = e.malloc(0x100); e.wr(sw, b"\0" * 0x100); cell = e.malloc(4); e.w32(cell, 0); e.w32(sw + 8, cell)
        for j in range(17): e.w32(sw + 0xc + 4 * j, ld); e.w32(sw + 4 * (0x14 + j), j)
        self.switchable = sw
        self.tempo = fake_obj(e, "LfoTempo%x" % id(self), {11: lambda em: ret_d(em, self.bpm[0])})
        self.lfo = lfo = e.malloc(0x188); e.wr(lfo, b"\0" * 0x188)
        e.call(LFO_CTOR, lfo, sw, self.tempo, 3)
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(lfo + 0xac, box)
        self.listener = fake_obj(e, "LfoListener%x" % id(self), {2: self._on_value})
        self.tlistener = fake_obj(e, "LfoTListener%x" % id(self), {2: self._on_trig})
        e.call(ADD_LISTENER, lfo, self.listener)
        e.call(ADD_TRIG_LISTENER, lfo, self.tlistener)
        if prep: self.prepare()

    def jstr(self, s):
        """Pooled juce::String for s via the real StringPool constructor 0x666e84 (the type / mode / trigger parsers
        0x1335d4 / 0x1339a4 / 0x133b54 compare String text pointers with pooled statics)."""
        tmp = self.e.malloc(4); self.e.call(STR_POOL, tmp, self.cstr(s)); return self.e.u32(tmp)

    def cstr(self, s):
        a = self.e.malloc(len(s) + 1); self.e.wr(a, s.encode() + b"\0"); return a

    def _on_value(self, em):
        self.calls.append((self.blk, em.r(1), em.r(2), em.r(3)))

    def _on_trig(self, em):
        self.tcalls.append((self.blk, em.r(1), em.r(2), em.r(3)))

    def add_listener(self, obj):
        self.e.call(ADD_LISTENER, self.lfo, obj)

    def prepare(self):
        self.e.call(LFO_PREP, self.lfo, 0, *dargs(self.sr), stack_args=(self.n,))

    # ------------------------------------------------------------------ events (sequencer receivers)
    def trigger(self, offset, typ): self.e.call(RCV_TRIG, self.lfo, offset & 0xffffffff, typ)
    def lock_depth(self, offset, v): self.e.call(RCV_INT, self.lfo, offset & 0xffffffff, 9, v & 0xffffffff)
    def lock_speed(self, offset, v): self.e.call(RCV_FLT, self.lfo, offset & 0xffffffff, 8, f2u(v))

    def set(self, name, v):
        """Real setter (primary vtable slot); floats passed as bits in r1 (softfp)."""
        vt = self.e.u32(self.lfo)
        arg = f2u(v) if name == "speed" else (v & 0xffffffff)
        self.e.call(self.e.u32(vt + 4 * SETTERS[name]), self.lfo, arg)

    def process(self):
        self.blk += 1
        self.e.call(LFO_PROC, self.lfo)

    # ------------------------------------------------------------------ state dump
    def osc(self): return self.e.u32(self.lfo + 0x150)
    def out_bits(self): return self.e.u32(self.lfo + 0x124)
    def buf(self): return self.e.rd(self.e.u32(self.lfo + 0xa8), 4 * self.n)
    def state(self):
        e = self.e; l = self.lfo; o = self.osc()
        return {"lfo": e.rd(l + 0xa0, 0xe8), "osc": e.rd(o, 0x98)}
