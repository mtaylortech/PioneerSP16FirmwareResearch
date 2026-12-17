# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Track LFO of one 1.60 sample track (A-H012 part 1): the LfoProcessor (RTTI 12LfoProcessor, vt 0x8451ec, ctor
0x135da0, prepareToPlay 0x1351ec, processBlock 0x1358b8) and its player destinations.

The oscillator part is the shared 0x98-byte oscillator of the effects study, F051–F053 (model tools/fx/osc.py,
docs/effects/oscillator.md): init 0x100710 / setFrequency 0x101090 / resetPhase 0x101440 / resync 0x101b30 are re-stated here
from it with attribution; processMono 0x1025d4 (called only by LfoProcessor::processBlock) is new here. setWaveform
0x100b5c with a new value is modelled in Osc.set_waveform (A-H012 part 2).
Part 2 adds: the lifecycle receivers (transport 0x1315cc / step 0x13160c -> +0x169 re-init at the next block start;
scene switch 0x131598 and scene-edit bodies -> +0x168 re-read of LfoData into the default block at the next block start,
+0x158 setter gate), the type setter's random offset (rand), and the non-player listener laws (TrackUnit 0x1c7a90,
IFPM 0x126434, MIDI 0x14ba30) with their consumers.

Per block (TrackUnit::processBlock 0x1ca58c calls the LFO at 0x1ca6f0, before the PlayerUnit at 0x1ca824):
  1. +0x168 -> re-read LfoData (0x135370 -> default block +0xd0, +0x11c); +0x169 -> re-init 0x134fc4 with the active
     block (transport stop -> play without count-in 0x1315cc, or PHM 16th index negative -> 0 0x13160c).
  2. update 0x134e14 with the active block (+0xb0 speed, +0xb4 depth, +0xb8 offset, +0xc0 type): speed/sync/BPM change
     -> setPeriodMs(remap); type change -> setWaveform; offset change -> resetPhase(offset/100 [+0.75 sine]); random
     offset change -> setRandomOffset; depth change -> setAmplitude(round(depth)/100).
  3. no event flag: processMono(N); value = mean of the block (type 0 sine, 1 triangle) or buf[0] (types 2..6).
     event flag (+0x110 step / +0x111 lock): processMono up to the event offset (+0x114), switch the active block
     (defaults, or defaults + locks), retrigger -> re-init 0x134fc4 (else update 0x134e14), processMono the rest;
     value = buf[offset] (retrigger, or type >= 2) or the block mean. An offset >= N waits (offset -= N).
  4. value clamped to [-1, 1]; mode SampleHold keeps +0x124 unless a FULL arrived; every value listener gets
     vt+8(dest, offset, value) (bypass: dest 0); FULL-trigger listeners get (dest, track, value) after a step event.
Laws: speed index i = rne(f32(speed_norm * 127)) (sync off: period = 62.5 + 15937.5 (i/127)^2 ms) or
      i = rne(f32(speed_norm * 11)) (sync on: period = 15000/BPM * num/den ms, Fraction table entries 0..11);
      depth d -> amplitude rne(f32(f32(d)/63*100)) / 100 (d >= 0) or rne(f32(f32(d)/64*100)) / 100 (d < 0);
      offset o -> phase f32(o)/100 (+0.75 for sine, then minus 1 while > 1).
Destinations at the PlayerParameterManager listener 0x156ca4 (PPM+0x20 vt+8): 10 pitch 0x164b34 (PU+0xd0 =
      trunc(f32(x*2400)) cents), 11 start 0x165574 (+0xe4), 12 loop start 0x1658fc (+0xe8), 13 length 0x1656a8 (+0xec),
      20 volume 0x1642ac (+0xd4, A-F060), 21 attack 0x163ad8 (+0xd8), 22 hold 0x163d38 (+0xdc), 23 release 0x163f98
      (+0xe0); the chosen field is set and the other seven are set to 0; any other destination zeroes all eight.
Pitch: PlayerUnit per-block update 0x167350 -> 0x164b9c: cents = clamp(PU+0xc0 + PU+0xd0, +-2400) (mode 0), ratio =
      SEMI x CENT (A-F003), pushed to the Scratch engine every block (0x167454).
Constants are read at run time from your own 1.60 EP085_Main_R (load(path)); nothing from the firmware is stored here.
"""
import math, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "fx")]
import crmath as CR                                  # tools/fx/crmath.py                                  # noqa: E402

SHA = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"
F32 = struct.Struct("<f"); U32 = struct.Struct("<I")


def F(x): return F32.unpack(F32.pack(x))[0]
def bits(x): return U32.unpack(F32.pack(x))[0]
def fbits(u): return F32.unpack(U32.pack(u & 0xffffffff))[0]
def s32(u): u &= 0xffffffff; return u - (1 << 32) if u & 0x80000000 else u


def rne_low(xf):
    """f64(x) + 1.5*2^52 and take the low word (the 0x133488 / 0x34d308 rounding idiom): round half to even, s32."""
    d = float(xf) + 6755399441055744.0
    return s32(struct.unpack("<Q", struct.pack("<d", d))[0] & 0xffffffff)


# ------------------------------------------------------------------------------------------------------ constants
class Consts:
    pass


def load(path=None):
    path = path or os.environ.get("SP16_APP")
    data = open(path, "rb").read()
    import hashlib
    assert hashlib.sha256(data).hexdigest() == SHA, "not the 1.60 EP085_Main_R"
    import lief
    elf = lief.parse(path)
    segs = [(s.virtual_address, s.file_offset, s.physical_size) for s in elf.segments
            if s.type == lief.ELF.Segment.TYPE.LOAD]
    def off(va):
        for v, o, n in segs:
            if v <= va < v + n: return o + va - v
        raise KeyError(hex(va))
    f32 = lambda va: F32.unpack_from(data, off(va))[0]
    f64 = lambda va: struct.unpack_from("<d", data, off(va))[0]
    i32 = lambda va: struct.unpack_from("<i", data, off(va))[0]
    c = Consts()
    c.range_free = (i32(0x34ccc0), i32(0x34ccc4))            # 0x34ccb0: (0, 128)
    c.range_sync = (i32(0x34cd80), i32(0x34cd84))            # 0x34cd70: (0, 12)
    c.k127, c.k_span, c.k_min = f32(0x34ccf0), f32(0x34ccf4), f32(0x34ccf8)   # 0x34ccc8: 127, 15937.5, 62.5
    c.sixteenth = f64(0x133590)                              # 15000.0 (= 60000/4), also 0x1351d8
    c.d_pos, c.d_pct, c.d_neg = f32(0x34d368), f32(0x34d36c), f32(0x34d370)   # 0x34d308: 63, 100, 1/64
    c.pct = f32(0x1351e0)                                     # /100.0 in 0x134fc4 (same literal 0x134fc0 in 0x134e14)
    c.k1000 = f32(0x10161c)                                   # 0x1015c8: 1000/ms
    c.pitch_k, c.vol_k = f32(0x164b8c), f32(0x16434c)         # 2400.0, 127.0
    c.semi = list(struct.unpack_from("<49f", data, off(0x84a2d8)))
    c.cent = list(struct.unpack_from("<100f", data, off(0x84a3a0)))
    c.table = list(struct.unpack_from("<8193f", data, off(0xb70e50)))   # oscillator random table (+ following word)
    c.ifpm_eff = list(struct.unpack_from("<156b", data, off(0x843ea0)))   # IFPM dest-100 -> effect index (0x126320)
    c.ifpm_par = list(struct.unpack_from("<156b", data, off(0x843f40)))   # IFPM dest-100 -> parameter (0x12633c)
    c.rand_k = f32(0x134484)                                  # 2^-31: type setter rand() scale (0x134338)
    c.two_pi_f = (f32(0x100f50), f32(0x101084))               # setWaveform float 2 pi literals
    c.fractions = fraction_table(data, off)
    return c


def fraction_table(data, off):
    """The 12 (num, den) halfword pairs BasicParamSpec::indexToFraction 0x34cd90 reads at .bss 0xf61ffc (= 0xf61f18 +
    0xe4). .bss is filled at start-up by the .init_array entry 0x6cb20; this tracks its `mov rX, #imm` / `strh rX,
    [r4, #imm]` / `strh rX, [r4, r2]` straight-line stores (r4 = 0xf61f18) up to 0x6ce90. check_lfo.py compares the
    result with the table the real initialiser builds in emulation."""
    import capstone as CS
    md = CS.Cs(CS.CS_ARCH_ARM, CS.CS_MODE_ARM)
    lo, hi = 0x6cb20, 0x6ce90
    regs = {}; mem = {}
    def val(o):
        return int(o[1:], 0) if o.startswith("#") else regs.get(o)
    for ins in md.disasm(data[off(lo):off(hi)], lo):
        m, ops = ins.mnemonic, ins.op_str.replace(" ", "").split(",")
        if m in ("mov", "movw") and len(ops) == 2 and ops[1].startswith("#"):
            regs[ops[0]] = int(ops[1][1:], 0) & 0xffff if m == "movw" else int(ops[1][1:], 0)
        elif m in ("add", "sub") and len(ops) == 3 and val(ops[1]) is not None and val(ops[2]) is not None:
            regs[ops[0]] = (val(ops[1]) + val(ops[2]) if m == "add" else val(ops[1]) - val(ops[2])) & 0xffffffff
        elif m == "bl":
            for r in ("r0", "r1", "r2", "r3", "ip", "r12", "lr"): regs.pop(r, None)
        elif m == "strh" and ops[1] == "[r4" and ops[0] in regs:
            o = val(ops[2].rstrip("]"))
            if o is not None: mem[o] = regs[ops[0]] & 0xffff
        elif ops and m not in ("cmp", "tst", "str", "strh", "strb", "push", "vstr", "b", "bl") and not m.startswith("b"):
            regs.pop(ops[0], None)
    return [(mem[0xe4 + 4 * k], mem[0xe6 + 4 * k]) for k in range(12)]


# ------------------------------------------------------------------------------------------------------ oscillator
TWO_PI = 6.283185307179586
F_MIN = F(0.0044100005)
P_FLOOR = F(9999998.0)
SMOOTH_INIT_K = F(-314.15927)


class Osc:
    """The 1.60 shared oscillator (0x98 B), re-stated from tools/fx/osc.py (F051–F053)
    for the calls LfoProcessor makes, plus processMono 0x1025d4. Field names as in that model."""

    def __init__(self, table, osc_id=1):
        self.table = table
        self.amp = F(1.0); self.off = F(0.0); self.id = osc_id; self.wave = -1; self.freq = F(0.0)
        self.inv_fs = self.slope = self.d28 = self.d30 = self.d38 = self.d40 = self.d48 = 0.0
        self.ph = self.ph2 = F(0.0); self.c58 = self.c5c = F(0.0); self.sm = [F(0.0), F(0.0)]
        self.rs_cnt = 0; self.rs_per = 0; self.hold = 0.0; self.smooth_off = 0.0; self.c = F(0.0); self.P = F(0.0)
        self.r_off = 0; self.r_idx = 0

    def init(self, wave, freq, fs):                                    # 0x100710
        freq = F(freq); fs = int(fs)
        x = (self.id * 448) & 0xffffffff
        if self.r_off > 0x2000: self.r_off = 0
        self.rs_cnt = x
        self.wave = -1; self.off = F(0.0); self.freq = F(0.0)
        self.inv_fs = self.slope = self.d28 = self.d30 = self.d38 = self.d40 = self.d48 = 0.0
        self.amp = F(1.0); self.ph = self.ph2 = F(0.0); self.rs_per = fs & 0xffffffff; self.r_idx = 0
        if self.rs_per < x:
            while self.rs_per < x: x = (x - self.rs_per) & 0xffffffff
            self.rs_cnt = x
        self.hold = 0.0
        if fs <= 0: return 0
        self.inv_fs = 1.0 / float(fs)
        e = CR.expf(F(F(self.inv_fs) * SMOOTH_INIT_K))
        self.smooth_off = 0.0; self.sm = [F(0.0), F(0.0)]; self.c5c = e; self.c58 = F(1.0 - e)
        if freq == 0.0: return 0
        if freq <= F_MIN: freq = F_MIN
        P = F(F(F(float(fs)) / freq) - 1.0)
        self.P = F(1.0) if P < 1.0 else P
        if not 0 <= wave <= 6: return 0
        if wave == 0:
            w = (float(abs(freq)) * TWO_PI) * self.inv_fs
            s, co = CR.sincos(w)
            self.slope = w; self.d28 = co; self.ph, self.ph2 = F(1.0), F(0.0)
            self.d38 = s; self.d48 = 0.0; self.d40 = 1.0; self.d30 = co + co
        elif wave == 1:
            self.ph = F(0.0); self.d40 = 1.0; self.slope = (self.inv_fs * 4.0) * float(freq); self.c = F(self.P * 0.25)
        elif wave == 2:
            self.c = F(0.0); self.ph = F(0.0); self.d40 = 2.0; self.slope = (self.inv_fs * -2.0) * float(freq)
        elif wave in (3, 4, 5):
            self.d28 = {3: 0.5, 4: 0.25, 5: 0.125}[wave]
            self.slope = self.inv_fs * float(freq); self.c = F(0.0); self.d40 = 0.0; self.ph = F(0.0)
        else:
            self.d40 = 0.0; self.c = F(0.0)
            idx = self.r_idx + self.r_off
            if idx >= 0x2000: idx -= 0x2000
            self.r_idx = self.r_idx + 1 if self.r_idx < 0x2000 else 0
            v = F(self.table[idx]); self.ph2 = v; self.ph = F(0.0)
            self.slope = self.inv_fs * float(abs(freq)); self.d48 = float(v)
        self.freq = freq; self.wave = wave
        return 1

    def set_frequency(self, f):                                        # 0x101090
        f = F(f)
        if f == 0.0: self.hold = 1.0; return 1
        Pold = self.P
        if f <= F_MIN: Pn = P_FLOOR; f = F_MIN; self.P = Pn
        else:
            Pn = F(F(F(44100.0) / f) - 1.0); self.P = Pn
            if Pn < 1.0: Pn = F(1.0); self.P = Pn
        self.c = _fdiv(F(Pn * self.c), Pold)
        w_ = self.wave
        if w_ == 0:
            w = (float(abs(f)) * TWO_PI) * self.inv_fs
            y1, s_old, cw_old, y2 = self.d40, self.d38, self.d28, self.d48
            d10 = y1 * s_old; d11 = y2 - y1 * cw_old
            s, co = CR.sincos(w)
            self.slope = w; self.d28 = co; self.d38 = s
            self.d40 = d10 / s; self.d30 = co + co; self.d48 = (d10 * co) / s + d11
        elif w_ == 1: self.slope = (self.inv_fs * 4.0) * float(f)
        elif w_ == 2: self.slope = (self.inv_fs * -2.0) * float(f)
        elif w_ == 3: self.d28 = 0.5; self.slope = self.inv_fs * float(f)
        elif w_ in (4, 5): self.d28 = 0.25 if w_ == 4 else 0.125; self.slope = self.inv_fs * float(f)
        elif w_ == 6: self.slope = self.inv_fs * float(abs(f))
        else: return 0
        self.freq = f
        return 1

    def set_period_ms(self, ms, k1000):                                # 0x101320
        ms = F(ms)
        if ms == 0.0: return 0
        return self.set_frequency(F(k1000 / ms))

    def reset_phase(self, ph):                                         # 0x101440
        if self.freq == 0.0: return 0
        ph = F(ph)
        while ph < 0.0: ph = F(ph + 1.0)
        while ph >= 1.0: ph = F(ph - 1.0)
        w_ = self.wave
        if w_ == 0:
            s = self.d38
            self.d40 = CR.cos(float(ph) * TWO_PI) / s; self.d48 = CR.cos(float(ph) * TWO_PI - self.slope) / s
            self.c = F(self.P * ph)
        elif w_ == 1:
            d16 = 1.0 + float(ph) * 4.0; self.d40 = d16
            c = F(F(ph + 0.25) * self.P); self.c = c
            if d16 >= 4.0: self.d40 = d16 - 4.0
            if self.P < c: self.c = F(c - self.P)
        elif w_ == 2: self.c = F(self.P * ph); self.d40 = float(ph) + float(ph)
        elif 3 <= w_ <= 6: self.c = F(self.P * ph); self.d40 = float(ph)
        else: return 0
        return 1

    def resync(self):                                                  # 0x101b30
        if self.wave == 0:
            y1, s, y2 = self.d40, self.d38, self.d48
            v = y1 * s
            dr = 1.0 if y1 <= y2 or y1 != y1 or y2 != y2 else -1.0
            v = 1.0 if v > 1.0 else (-1.0 if v < -1.0 else v)
            self.d40 = v / s
            self.d48 = CR.cos(CR.acos(v) * dr - self.slope) / s
        self.rs_cnt = 0

    def set_waveform(self, w, plant=None):                             # 0x100b5c (A-H012 part 2)
        """setWaveform(w): same value -> 1; freq +0x10 == 0 -> 0 (nothing changed). Otherwise the old waveform gives
        (dir r6, value d9, R phase s16) [0x100b90 table 0x100b9c], the new one rebuilds its state from them and from the
        counter c [table 0x100c20]; c itself is kept except triangle (old: c -= P/4, +P if < 0; new: c += P/4, -P if >= P).
        New sine re-derives the recursion from c (sin(2 pi c/P), acos). Ends wave = w, resync counter +0x68 = 0."""
        old = self.wave
        if w == old: return 1
        if self.freq == 0.0: return 0
        if plant == "wf_keep":                                         # planted error: counter / state kept as-is
            self.wave = w; return 1
        if plant == "wf_swap" and w in (4, 5): w = 9 - w
        if plant == "wf_reset":                                        # alternative: full re-init at the new type
            amp = self.amp; self.init(w, self.freq, self.rs_per); self.amp = amp; return 1
        if not 0 <= old <= 6:                                          # 0x100d3c
            r6, d9, s16 = 1, 0.0, F(0.0)
        elif old == 0:                                                 # 0x100cec
            r6 = -1 if self.d40 < self.d48 else 1
            d9 = self.d40 * self.d38
            s16 = _fdiv(acosf(self.ph), TWO_PI_F)
            if self.ph2 < 0.0: s16 = F(F(1.0) - s16)
        elif old == 1:                                                 # 0x100c94
            c = F(self.c - F(self.P * F(0.25))); self.c = c
            if self.d40 > 2.0: r6, d9 = -1, 3.0 - self.d40
            else: r6, d9 = 1, self.d40 - 1.0
            if c < 0.0: self.c = F(self.P + c)
            s16 = F(self.ph * F(0.25))
        elif old == 2:                                                 # 0x100c64
            r6 = -1 if self.slope < 0.0 else 1
            d9 = self.d40 - 1.0; s16 = F(self.ph * F(0.5))
        elif old in (3, 4, 5):                                         # 0x100c3c
            r6 = 1; d9 = 1.0 if self.d40 <= self.d28 else -1.0; s16 = self.ph
        else:                                                          # 0x100c08 random
            r6, d9, s16 = 1, 0.0, self.ph
        if not 0 <= w <= 6: return 0                                   # 0x100c1c (state above already changed)
        f = self.freq
        if w == 0:                                                     # 0x100f58
            wv = (float(abs(f)) * TWO_PI) * self.inv_fs
            s, co = CR.sincos(wv)
            dc = float(self.c); dP = float(self.P)
            self.slope = wv; self.d28 = co; self.d38 = s; self.d30 = co + co
            sv = CR.sin((dc * TWO_PI) / dP)
            sg = -1.0 if dc <= dP * 0.25 else (1.0 if dc <= dP * 0.75 else -1.0)
            self.d40 = sv / s
            self.d48 = CR.cos(sg * CR.acos(sv) - wv) / s
            t = F(s16 * TWO_PI_F); self.ph = cosf(t); self.ph2 = sinf(t)
        elif w == 1:                                                   # 0x100ed8
            self.slope = (self.inv_fs * 4.0) * float(abs(f))
            c = F(self.c + F(self.P * F(0.25)))
            d9 = d9 + 1.0
            self.d40 = (4.0 - d9) if r6 == -1 else d9
            if self.P <= c: c = F(c - self.P)
            self.c = c; self.ph = F(s16 * F(4.0))
        elif w == 2:                                                   # 0x100bb8
            self.slope = (self.inv_fs * -2.0) * float(f)
            self.d40 = d9 + 1.0; self.ph = F(s16 + s16)
        elif w in (3, 4, 5):                                           # 0x100ea4 / 0x100e48 / 0x100df0
            self.d28 = {3: 0.5, 4: 0.25, 5: 0.125}[w]
            self.slope = self.inv_fs * float(f)
            if f < 0.0 and w == 4: self.d28 = 0.75
            if f < 0.0 and w == 5: self.d28 = 0.875
            keep = {3: 0x70, 4: 0x68, 5: 0x58}[w]                       # old in {4,5,6} / {3,5,6} / {3,4,6}
            if not (0 <= old <= 6 and (1 << old) & keep): self.d40 = 0.0; self.d48 = 0.0
            self.ph = s16
        else:                                                          # 0x100d4c random
            self.ph = s16
            if not 3 <= old <= 5: self.d40 = 0.0
            self.r_idx = 1
            ro = self.r_off & 0xffffffff
            v = F(self.table[ro - 0x2000 if ro >= 0x2000 else ro])
            self.slope = self.inv_fs * float(abs(f))
            self.ph2 = v; self.d48 = float(v)
            if s16 > 0.0:
                i1 = ro + 1
                if i1 >= 0x2000: i1 = (ro - 0x1fff) & 0xffffffff
                self.r_idx = 2; self.ph2 = F(self.table[i1])
        self.wave = w; self.rs_cnt = 0
        return 1

    def state(self):
        """Model fields by oscillator offset (for comparison with the emulated 0x98-byte object; +0x90 table pointer
        and +0x58/+0x5c/+0x60/+0x64 smoothing are left out)."""
        d = lambda x: struct.unpack("<Q", struct.pack("<d", x))[0]
        return {0x0: bits(self.amp), 0x4: bits(self.off), 0xc: self.wave & 0xffffffff, 0x10: bits(self.freq),
                0x18: d(self.inv_fs), 0x20: d(self.slope), 0x28: d(self.d28), 0x30: d(self.d30), 0x38: d(self.d38),
                0x40: d(self.d40), 0x48: d(self.d48), 0x50: bits(self.ph), 0x54: bits(self.ph2),
                0x68: self.rs_cnt & 0xffffffff, 0x6c: self.rs_per & 0xffffffff, 0x70: d(self.hold),
                0x78: d(self.smooth_off), 0x80: bits(self.c), 0x84: bits(self.P), 0x88: self.r_off & 0xffffffff,
                0x8c: self.r_idx & 0xffffffff}

    def _fetch(self):
        idx = (self.r_idx + self.r_off) & 0xffffffff
        if idx > 0x1fff: idx = (idx - 0x2000) & 0xffffffff
        self.r_idx = 0 if self.r_idx > 0x1fff else self.r_idx + 1
        return F(self.table[idx])

    def _tail(self, n):                                                # 0x102858 / 0x102ab0: resync counter
        self.rs_cnt = (self.rs_cnt + n) & 0xffffffff
        if self.rs_cnt > self.rs_per: self.resync()

    def process_mono(self, n):
        """0x1025d4(osc, buf, n): one channel; returns the list of n float32 values (None: invalid waveform)."""
        if not 0 <= self.wave <= 6: return None
        w_ = self.wave; P = self.P; out = [0.0] * max(n, 0)
        if self.hold != 0.0:                                           # 0x102604 table (not reached by the LFO)
            if w_ == 0: x = F(self.d40 * self.d38)
            elif w_ == 1: x = F(3.0 - F(self.d40)) if self.d40 > 2.0 else F(F(self.d40) - 1.0)
            elif w_ == 2: x = F(F(self.d40) - 1.0)
            elif w_ in (3, 4, 5): x = F(-1.0) if self.d40 > self.d28 else F(1.0)
            else: x = F(self.d48)
            out = [x] * max(n, 0)
        elif w_ == 0:                                                  # 0x1027d0
            if n > 0:
                k2, s = self.d30, self.d38; y1, y2 = self.d40, self.d48
                for i in range(n):
                    y = k2 * y1 - y2
                    out[i] = F(y * s); y2, y1 = y1, y
                self.d40, self.d48 = y1, y2
            c = F(self.c + F(float(n)))
            if not P > c:
                c = F(c - P)
                while not P > c: c = F(c - P)
            self.c = c; self._tail(n)
        elif w_ == 1:                                                  # 0x10288c
            k = F(self.slope); half = F(P * 0.5); c = self.c
            for i in range(max(n, 0)):
                c = F(c + 1.0)
                if c >= P: c = F(c - P)
                ck = F(c * k)
                out[i] = (F(3.0 - ck) if c > half else F(ck - 1.0)) if k >= 0.0 else \
                         (F(3.0 + ck) if c > half else F(1.0 + ck))
            self.c = c; self.d40 = float(c) * float(k) if k >= 0.0 else -(float(c) * float(k)); self._tail(n)
        elif w_ == 2:                                                  # 0x102914
            k = F(self.slope); c = self.c
            for i in range(max(n, 0)):
                c = F(c + 1.0)
                if c >= P: c = F(c - P)
                out[i] = F(F(c * k) - 1.0) if k >= 0.0 else F(1.0 + F(c * k))
            self.c = c; self.d40 = float(c) * float(k) if k >= 0.0 else -(float(c) * float(k)); self._tail(n)
        elif w_ in (3, 4, 5):                                          # 0x10296c
            k = F(self.slope); thr = F(F(self.d28) * P); c = self.c
            for i in range(max(n, 0)):
                c = F(c + 1.0)
                if c >= P: c = F(c - P)
                if k >= 0.0: out[i] = F(1.0) if not c > thr else F(-1.0)
                else: out[i] = F(-1.0) if c < thr else F(1.0)
            self.c = c; self.d40 = float(c) * float(k) if k >= 0.0 else -(float(c) * float(k)); self._tail(n)
        else:                                                          # 0x1029f4 random
            k = F(self.slope); held = F(self.d48); prev = self.ph2; c = self.c
            for i in range(max(n, 0)):
                c = F(c + 1.0)
                if not P > c:
                    while True:
                        prev = held
                        c = F(c - P); held = self._fetch()
                        if P > c: break
                out[i] = held
            self.ph2 = prev; self.c = c; self.d40 = float(c) * float(k); self.d48 = float(held); self._tail(n)
        amp, off = (F(1.0) if getattr(self, "defer_amp", False) else self.amp), self.off
        out = [F(off + F(x * amp)) for x in out]
        if self.smooth_off != 0.0: self.sm = [F(0.0), F(0.0)]
        else:
            a, b = self.c58, self.c5c; y = self.sm[0]
            for i in range(len(out)): y = F(F(a * out[i]) + F(b * y)); out[i] = y
            self.sm = [y, F(0.0)]
        return out


TWO_PI_F = F(6.2831855)                    # float literal 0x40c90fdb at 0x100f50 / 0x101084 (check_lfo asserts it)


def acosf(x): return F(CR.acos(float(x)))  # libm acosf/cosf/sinf as the correctly rounded double result rounded to
def cosf(x): return F(CR.cos(float(x)))    # f32 (in the LFO the arguments are 1.0 / 0.0: +0x50 is never moved, so
def sinf(x): return F(CR.sin(float(x)))    # these are exact there; elsewhere double rounding is possible, unverified)


def _fdiv(a, b):
    if b == 0.0:
        if a == 0.0 or a != a: return float("nan")
        return math.copysign(float("inf"), a) * math.copysign(1.0, b)
    return F(a / b)


# ------------------------------------------------------------------------------------------------------ laws
def speed_index(c, speed, sync):
    lo, hi = c.range_sync if sync else c.range_free
    return rne_low(F(F(lo) + F(F(speed) * F(float(hi - 1 - lo)))))


def period_ms(c, speed, sync, bpm, alt=None):
    """0x13347c: speed norm -> period in ms (f32)."""
    i = speed_index(c, speed, sync)
    if (alt or {}).get("speed_off_by_one"): i += 1
    if (alt or {}).get("speed_linear") and not sync:
        return F(c.k_min + F(F(float(i)) / c.k127) * c.k_span)
    if not sync:
        x = F(F(float(i)) / c.k127)
        return F(c.k_min + F(F(x * x) * c.k_span))
    if not 0 <= i <= 11: i = 2                                          # 0x34cd90 assert path
    num, den = c.fractions[i]
    return F(((c.sixteenth / float(bpm)) * float(num)) / float(den))


def depth_amp(c, d, alt=None):
    """0x34d308 then /100 (0x134e14 / 0x134fc4)."""
    d = s32(d)
    if d >= 0: k = rne_low(F(F(F(float(d)) / c.d_pos) * c.d_pct))
    else: k = rne_low(F(F(F(float(d)) * c.d_neg) * c.d_pct))
    a = F(F(float(k)) / c.pct)
    if (alt or {}).get("depth_sign"): a = F(-a)
    return a


def offset_phase(c, o, wave):
    x = F(F(float(s32(o))) / c.pct)
    if wave == 0:
        x = F(x + 0.75)
        while x > 1.0: x = F(x - 1.0)
    return x


def pitch_cents(c, x):
    """PlayerUnit::setPitchNorm_lfo 0x164b34: PU+0xd0 = trunc(f32(x * 2400)) (no clamp; |x| > 1 only asserts)."""
    return int(F(F(x) * c.pitch_k))                       # vcvt.s32.f32 truncates; |x| <= 1 here


def volume_term(c, x):
    """PlayerUnit::setVelocityNorm_lfo 0x1642ac (A-F060)."""
    t = int(F(F(x) * c.vol_k))
    return min(t, 127) if x >= 0.0 else max(t, -127)


PLAYER_DESTS = {10: "pitch", 11: "start", 12: "loop", 13: "length", 20: "volume", 21: "attack", 22: "hold", 23: "release"}


def ppm_receive(c, dest, x):
    """PPM LFO listener 0x156ca4: the eight PlayerUnit LFO terms after one call (dest selects one, others 0)."""
    t = {k: 0 for k in ("pitch", "volume")}; t.update({k: F(0.0) for k in ("start", "loop", "length", "attack", "hold", "release")})
    nm = PLAYER_DESTS.get(dest)
    if nm == "pitch": t["pitch"] = pitch_cents(c, x)
    elif nm == "volume": t["volume"] = volume_term(c, x)
    elif nm is not None: t[nm] = F(x)
    return t


def pitch_ratio_lfo(c, base_cents, lfo_cents):
    """0x164b9c, mode 0: total = clamp(PU+0xc0 + PU+0xd0, -2400, 2400); ratio = SEMI[t//100+24] * CENT[t%100]."""
    t = max(-2400, min(2400, base_cents + lfo_cents))
    return t, F(c.semi[t // 100 + 24] * c.cent[t % 100])


# ------------------------------------------------------------------------------------------------------ non-player
# A-H012 part 2. TrackUnit LFO listener 0x1c7a90 (thunk 0x1c7a88 from TrackUnit+0xa4): three 0x24-byte modulation
# structs (ctor 0x1c3b70 from the target's range getter vt+0x14): +0 lock flag, +1 LFO flag, +4 default, +8 lock value,
# +0xc LFO term, +0x10 offset, +0x14/+0x18 range [start, end), +0x1c lo = start, +0x20 hi = max(end - 1, start).
#   dest 30 -> TrackUnit+0x120 (target +0x134 VolumeFader, range 0xe9b1c (0, 128) -> lo 0, hi 127)
#   dest 31 -> TrackUnit+0x11c (target +0x128 Pan, range 0x34877c (-64, 65) -> lo -64, hi 64)
#   dest 32 -> TrackUnit+0x124 (target +0x138 VolumeKnob, range 0xe9b1c -> lo 0, hi 127)
TU_DESTS = {30: "fader", 31: "pan", 32: "knob"}


def tu_struct(start, end):                                             # 0x1c3b70
    return dict(lock=0, lfo=0, default=0, lockv=0, term=0, off=0, lo=start, hi=max(end - 1, start))


def _sat32(v):
    if v != v: return 0
    return int(max(-2147483648, min(2147483647, math.trunc(v))))


def tu_term(x, lo, hi, plant=None):
    """0x1c7ae8 (one struct): k = hi if lo, hi >= 0, else |hi| for x >= 0 / |lo| for x < 0; term = vcvt.s32(f64(f32(x * k))
    +- 0.5) (round half away from zero, sign of x by vcmpe: -0.0 counts as >= 0)."""
    x = F(x)
    if plant == "tu_pu":                                               # planted: the PlayerUnit volume law (A-F060)
        t = int(F(x * F(127.0))); return min(t, 127) if x >= 0.0 else max(t, -127)
    neg = x < 0.0
    k = hi if (lo >= 0 and hi >= 0) else (abs(lo) if neg else abs(hi))
    v = F(x * F(float(k)))
    return _sat32(float(v) - 0.5 if neg else float(v) + 0.5)


def tu_receive(structs, dest, offset, x, plant=None):
    """0x1c7a90: every call clears all three (+0xc = 0, +1 = 0); dest 30/31/32 then sets its struct's term, offset, +1."""
    for st in structs.values(): st["term"] = 0; st["lfo"] = 0
    nm = TU_DESTS.get(dest)
    if nm:
        st = structs[nm]; st["term"] = tu_term(x, st["lo"], st["hi"], plant); st["off"] = offset & 0xffffffff; st["lfo"] = 1


def tu_apply(st):
    """TrackUnit::processBlock 0x1ca6f4..0x1ca800 (after the LFO, before the PlayerUnit): value = lock ? +8 : +4; with
    the LFO flag, clamp(value + term, lo, hi); handed to the target's vt+0xc(value, +0x10); then +0x10 = 0."""
    v = st["lockv"] if st["lock"] else st["default"]
    if st["lfo"]:
        t = s32(v + st["term"])
        v = st["lo"] if t < st["lo"] else min(t, st["hi"])
    off = st["off"]; st["off"] = 0
    return v, off


def ifpm_receive(state, dest, offset, x):                              # 0x126434 (thunk 0x12642c, IFPM+8)
    state["dest"] = dest; state["x"] = F(x)                            # +0x5c = dest, +0x60 = x; nothing else


def ifpm_apply(c, state, slot, cur_effect, base):
    """IFPM slot 10 0x129b34 at 0x129f08..0x12a140 (E-F135 for the slot rule): fx slot = 0 for dest 100..155, 1 for
    200..255, else -1; must equal +0x3c; effect = int8 table 0x843ea0[dest-100] must equal the processor's vt+0xc0;
    param p = int8 table 0x843f40[dest-100]; v = base[p] (+0x44 + 4p) + x, < 0 -> 0, > 1 -> 1; processor vt+0x74(p, v).
    Returns (p, v) or None."""
    d = state["dest"]
    fs = 0 if 0 <= d - 100 <= 0x37 else (1 if 0 <= d - 200 <= 0x37 else -1)
    if fs != slot: return None
    eff = c.ifpm_eff[d - 100] if 0 <= d - 100 <= 0x9b else -1
    if eff == -1 or eff != cur_effect: return None
    p = c.ifpm_par[d - 100]
    v = F(F(base[p]) + state["x"])
    v = F(0.0) if v < 0.0 else (F(1.0) if v > 1.0 else v)
    return p, v


MIDI_DESTS = (1000, 1020, 1021, 1022, 1023, 1024, 1025, 1040, 1041, 1042, 1043, 1044, 1045)


def midi_receive(state, dest, offset, x):
    """MidiTrackOutputFormatter LFO listener 0x14ba30 (thunk 0x14ba28): +0x438 = (+0x438 + 1) & 7; only when it
    wraps to 0 (every 8th call): +0x430 = dest, +0x434 = x for the 13 jump-table dests, else both 0."""
    state["cnt"] = (state["cnt"] + 1) & 7
    if state["cnt"]: return
    if dest in MIDI_DESTS: state["dest"] = dest; state["x"] = F(x)
    else: state["dest"] = 0; state["x"] = F(0.0)


# ------------------------------------------------------------------------------------------------------ processor
MODE_TRIGGER, MODE_FREE, MODE_SH = 0, 1, 2          # 0x1339a4 ("Trigger", "Free", "SampleHold"); rig-confirmed
FIELDS = ("speed", "depth", "offset", "dest", "wave", "mode", "trigon", "sync", "bypass")


class Lfo:
    """LfoProcessor after ctor + prepareToPlay(fs, n). params: dict with FIELDS (speed norm float, depth int -64..63,
    offset int, dest int, wave 0..6, mode 0 Trigger / 1 Free / 2 SampleHold, trigon 0 Full / 1 FullAndHalf, sync,
    bypass) plus randoff. bpm: callable or float. alt: dict of deliberate model changes (alternatives / plants)."""

    def __init__(self, c, params, n=64, fs=44100, bpm=120.0, osc_id=1, alt=None):
        self.c = c; self.n = n; self.fs = fs; self.alt = alt or {}
        self.bpm = bpm if callable(bpm) else (lambda: bpm)
        p = {k: params[k] for k in FIELDS}
        self.default = dict(p); self.active = dict(p); self.locks = dict(p)
        self.randoff = params.get("randoff", 0)
        self.osc = Osc(c.table, osc_id)
        # 0x134e14 cache (ctor copies of the active block)
        self.k_speed, self.k_depth, self.k_off, self.k_wave = p["speed"], p["depth"], p["offset"], p["wave"]
        self.k_sync = p["sync"]; self.k_rand = self.randoff
        self.f110 = self.f111 = self.f118 = self.f120 = self.f14c = False
        self.f169 = False; self.off114 = 0; self.out124 = F(0.0); self.k_bpm = None
        # part 2: lifecycle fields (ctor 0x135da0: +0x144 = +0x148 = 0, +0x158 = 1, +0x168 = +0x169 = 0)
        self.f144 = 0; self.f148 = 0; self.f158 = True; self.f168 = False
        self.data = dict(p); self.data["randoff"] = self.randoff          # the scene's prj::LfoData (re-read source)
        self.rand_value = 0                                             # stand-in rand() (type setter -> Random)
        self.reinit()                                                  # prepareToPlay -> 0x134fc4

    # 0x134fc4
    def reinit(self):
        a = self.active; c = self.c; o = self.osc
        w = a["wave"] if 0 <= a["wave"] <= 6 else 0
        if a["wave"] == 6: o.r_off = self.randoff & 0xffffffff
        self.k_bpm = float(self.bpm())
        ms = period_ms(c, a["speed"], a["sync"], self.k_bpm, self.alt)
        ph = offset_phase(c, a["offset"], a["wave"])
        amp = depth_amp(c, a["depth"], self.alt)
        if ms != 0.0 and o.init(w, F(c.k1000 / ms), self.fs) and o.reset_phase(ph):
            o.amp = amp
        o.smooth_off = 1.0

    # 0x134e14
    def update(self):
        a = self.active; c = self.c; o = self.osc
        bpm = float(self.bpm()) if not self.alt.get("bpm_latched") else self.k_bpm
        if not (a["speed"] == self.k_speed and a["sync"] == self.k_sync and bpm == self.k_bpm):
            o.set_period_ms(period_ms(c, a["speed"], a["sync"], bpm, self.alt), c.k1000)
            self.k_speed = a["speed"]; self.k_sync = a["sync"]; self.k_bpm = bpm
        if a["wave"] != self.k_wave:
            o.set_waveform(a["wave"] if 0 <= a["wave"] <= 6 else 0, self.alt.get("plant")); self.k_wave = a["wave"]
        if a["offset"] != self.k_off:
            o.reset_phase(offset_phase(c, a["offset"], a["wave"])); self.k_off = a["offset"]
        if self.randoff != self.k_rand:
            o.r_off = self.randoff & 0xffffffff; self.k_rand = self.randoff
        if a["depth"] != self.k_depth:
            o.amp = depth_amp(c, a["depth"], self.alt); self.k_depth = a["depth"]

    # sequencer receivers
    def trigger(self, offset, t):                                      # 0x13163c
        if self.alt.get("reread_trigger") and self.f168: self.reread(); self.f168 = False
        self.off114 = offset
        m, to = self.active["mode"], self.active["trigon"]
        if t & 2:
            fire = (t == 15) or (to == 1 and t == 11)
            if self.alt.get("no_retrigger"): fire = False
            if m == MODE_TRIGGER and to in (0, 1) and fire:
                self.f118 = True; self.off114 = offset + 44
            elif m == MODE_SH and to in (0, 1) and fire:
                self.f120 = True
        self.f14c = (t == 15)
        if not self.f111: self.f110 = True

    def lock(self, offset, idx, v):                                    # 0x131738 (idx 9 depth) / 0x131760 (idx 8 speed)
        self.off114 = offset
        if idx == 9: self.locks["depth"] = s32(v)
        elif idx == 8: self.locks["speed"] = F(v)
        else: return
        self.f111 = True; self.f110 = False

    def set_param(self, name, v):                                      # setter direct path: default and active block
        if not self.f158: return                                       # +0x158 == 0: the setter applies nothing
        if name == "wave" and v == 6 and self.active["wave"] != 6:     # 0x134318: new random offset, applied at once
            r = self.rand_value & 0x7fffffff
            k = F(F(float(r)) * self.c.rand_k)
            self.randoff = int(F(k * F(float(0x1fff)))) & 0xffffffff     # vcvt.u32.f32 (truncation)
            self.osc.r_off = self.randoff; self.data["randoff"] = self.randoff   # setRandomOffset 0x102c50
        self.default[name] = v; self.active[name] = v; self.data[name] = v

    def fields(self):
        """Model LfoProcessor fields named as lfo_rig2.LfoRig2.fields() (A-H012 part 2 comparisons)."""
        d = {"f110": int(self.f110), "f111": int(self.f111), "off114": s32(self.off114), "f118": int(self.f118),
             "randoff": self.randoff & 0xffffffff, "f120": int(self.f120), "out124": bits(self.out124), "f14c": int(self.f14c),
             "f144": s32(self.f144), "f148": s32(self.f148), "f158": int(bool(self.f158)), "f168": int(bool(self.f168)),
             "f169": int(self.f169)}
        for b, blk in (("active", self.active), ("default", self.default), ("locks", self.locks)):
            for k in FIELDS:
                v = blk[k]
                d["%s.%s" % (b, k)] = bits(v) if k == "speed" else (s32(int(v)) if k not in ("sync", "bypass") else int(v))
        return d

    # ------------------------------------------------------------------ part 2: lifecycle receivers
    def set_data(self, **kw):                                         # the scene's LfoData edited (re-read source)
        self.data.update(kw)

    def reread(self):                                                  # 0x135370(this, +0xd0, +0x11c)
        """Copy the current scene's LfoData into the DEFAULT block +0xd0..+0xef and the random offset +0x11c. The active
        block +0xb0 is not touched: it switches at the next +0x110 event (or stays)."""
        for k in FIELDS: self.default[k] = F(self.data[k]) if k == "speed" else self.data[k]
        self.randoff = self.data["randoff"]

    def transport(self, new, flag=0):                                  # 0x1315cc ISequencerTransport::Listener s3
        if new == self.f144: return
        if new == 1 and self.f144 == 0 and flag == 0: self.f169 = True
        self.f144 = new

    def step16(self, idx):                                             # 0x13160c PHM step listener (s2)
        old = self.f148; self.f148 = idx
        if old < 0 and idx == 0: self.f169 = True

    def scene_switch(self, old, new, offset):                          # 0x131598 IScenePatternSwitchListener s3
        self.f168 = True
        if old != new: self.f110 = True; self.f111 = False; self.off114 = offset
        self.f158 = True

    def edit_begin(self):                                              # 0x131358 / 0x131394 / 0x1313fc / ... : +0x158 = 0
        self.f158 = False

    def edit_end(self, revert):                                        # 0x13136c (revert) / 0x1313a8 ... (revert iff the
        self.f168 = True; self.f158 = True                             # edited scene is the current one)
        if revert: self.off114 = 0; self.f110 = True; self.f111 = False

    def _mean(self, buf):
        s = F(0.0)
        for x in buf: s = F(s + x)
        return F(s / F(float(self.n)))

    def _value(self, buf, k):
        if self.alt.get("value_first"): return buf[k]
        if self.alt.get("value_mean") or (0 <= self.active["wave"] <= 1): return self._mean(buf)
        return buf[k]

    def process(self):
        """One processBlock; returns [(dest, offset, value f32)] for each value listener (one listener) and the FULL
        trigger listener call or None."""
        n = self.n; o = self.osc; trig = None
        if self.alt.get("reread_trigger"): pass                        # alternative: re-read only at the next trigger
        elif self.f168 and not self.alt.get("reread_late"): self.reread(); self.f168 = False
        elif self.f168: self.f168 = "late" if self.f168 is True else (self.reread() or False)
        if self.f169 and self.alt.get("reinit44"):                     # planted: +0x169 handled as a retrigger
            self.f169 = False; self.f118 = True; self.off114 += 44
            if not self.f111: self.f110 = True
        if self.f169 and self.alt.get("reinit_full"): self.out124 = F(0.0); self.f120 = False   # alternative
        if self.f169: self.reinit(); self.f169 = False
        self.update()
        per_sample = self.alt.get("per_sample_value")
        o.defer_amp = bool(self.alt.get("depth_after_value"))
        if not (self.f110 or self.f111):
            buf = o.process_mono(n)
            v = buf[self.off114] if not (0 <= self.active["wave"] <= 1) else self._mean(buf)
            if self.alt.get("value_first") or self.alt.get("value_mean"): v = self._value(buf, self.off114)
            self.off114 = 0; self.locks = dict(self.default); sl = False; r7 = 0
        elif self.off114 < n:
            k = self.off114
            buf = o.process_mono(k)
            if self.f110: self.f110 = False; self.active = dict(self.default)
            if self.f111: self.f111 = False; self.active = dict(self.locks)
            if self.f118: self.reinit()
            else: self.update()
            buf = buf + o.process_mono(n - k)
            if self.f118 or not (0 <= self.active["wave"] <= 1): v = buf[k]
            else: v = self._mean(buf)
            if self.alt.get("value_first") or self.alt.get("value_mean"): v = self._value(buf, k)
            r7 = k; sl = True; self.f118 = False; self.off114 = 0; self.locks = dict(self.default)
        else:
            buf = o.process_mono(n)
            v = buf[0] if not (0 <= self.active["wave"] <= 1) else self._mean(buf)
            if self.alt.get("value_first") or self.alt.get("value_mean"): v = self._value(buf, 0)
            self.off114 -= n; sl = False; r7 = 0
        if per_sample: v = buf[-1]
        if o.defer_amp: v = F(v * o.amp)                               # alternative: depth scales the block value
        if v > 1.0: v = F(1.0)
        elif v < -1.0: v = F(-1.0)
        if self.active["mode"] == MODE_SH:
            if self.f120: self.out124 = v; self.f120 = False
            else: v = self.out124
        else: self.out124 = v
        self.last_buf = buf
        dest = 0 if self.active["bypass"] and not self.alt.get("bypass_dest") else self.active["dest"]
        calls = [(dest, r7, v)]
        if sl and self.f14c:                                           # 0x135a14: bypass -> 0x1366a4, dest 0
            trig = (dest, self.out124)
        return calls, trig
