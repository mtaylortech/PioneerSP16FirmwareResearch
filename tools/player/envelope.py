# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Amplifier envelope of one 1.60 sample track (A-H009): attack / hold / release with both curve settings, finite and
infinite hold, infinite release, and the volume-index gain. Extends tools/seq/voice_trigger.py (the trigger, close and
retrigger laws are inherited unchanged from there).

Laws (1.60 addresses; static source, checked frame-by-frame in emulation by tools/player/verify/check_envelope.py):
  * norm -> index (c8b2c attack, c8d50 hold, c8eb8 release): idx = rint(f32(0 + f32(norm * 127))); ranges 0x348878 /
    0x348f64 return (0, 128).
  * attack steps  +0xd4 = rint(f32(T[0x240 + 4*idx] * 5512.5)) + 1                      (0x348898, scale @0x3488d0)
    hold count    +0xec = rint(f32(T[0x440 + 4*idx] * 5512.5)) + 1                      (0x348c08, scale @0x348c40)
    release steps +0xf4 = max(rint(f32(T[0x440 + 4*idx] * 5512.5)), +0x130 = 44)         (0x348f80, scale @0x348fb8)
    T = envelope time table 0x8a8a08; hold and release share the +0x440 slice.  hold idx 127 -> +0x90 = 1 (hold never
    ends); release idx 127 -> +0x91 = 1 (release never decays: the voice keeps the level reached, c9068 case 3).
  * eCurveSetting: PPM 0x158620 / 0x158454 map the UI bool to 0 "Linear" / 1 "Curve"; PlayerUnit 0x1643ac / 0x16450c
    store it in Amplifier +0x98 / +0x9c.  The render tests only == 0:
        attack c862c: d += 1/N per frame (f64); gain = f32(d) if linear, else f32(1 - (e*e)*e), e = 1 - d (vmls.f64)
        release c8894: d -= 1/R per frame (f64); gain = f32(d) if linear, else f32((d*d)*d)
    A curve set while an envelope runs forces that stage linear from the current gain (+0x11b / +0x11c, cleared by
    the next trigger c97dc).
  * hold c87b0: the counter +0xf0 starts at 0 at the trigger and is incremented by every attack frame AND every
    hold frame; hold ends when the counter reaches +0xec - 1, so attack + hold last max(N - 1, H - 1) frames.
  * output: attack (x*g)*vol, hold x*vol, release ((x*g)*c0)*vol, c0 = gain at the end of the attack; all products
    NEON f32 (flush-to-zero); vol = 0x3492f8(volume index) (piecewise linear, 0 -> 0.0, >= 127 -> 1.0).

Tables and constants are read from your own copy of the 1.60 application at run time (load_tables); none are stored here.
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(os.path.dirname(HERE), "seq"), os.path.join(os.path.dirname(HERE), "seq", "verify", "lib")]
import voice_trigger as VT                         # noqa: E402

f32, rint = VT.f32, VT.rint
CLOSE = VT.CLOSE
TABLES = VT.TABLES
TINY = 2.0 ** -126

# Addresses (1.60 EP085_Main_R) the loader reads; check_envelope.py asserts the instructions that use them.
ENV_TABLE = 0x8a8a08
ATK_SLICE, HOLDREL_SLICE = 0x240, 0x440
ATK_SCALE, HOLD_SCALE, REL_SCALE = 0x3488d0, 0x348c40, 0x348fb8
VOL_LITERALS = {"c20": 0x3493a8, "s20": 0x3493ac, "c1": 0x3493b0, "s1": 0x3493b4, "v0": 0x3493b8,
                "c15": 0x3493bc, "s15": 0x3493c0, "c9": 0x3493c4, "s9": 0x3493c8}


def load_tables(path=None):
    """Read the envelope table slices, the three scales and the volume literals from the 1.60 app (read-only)."""
    import sp16img
    im = sp16img.Image(path) if path else sp16img.Image()
    fl = lambda a: struct.unpack("<f", struct.pack("<I", im.u32(a)))[0]
    TABLES["atk"] = [fl(ENV_TABLE + ATK_SLICE + 4 * i) for i in range(128)]
    TABLES["rel"] = [fl(ENV_TABLE + HOLDREL_SLICE + 4 * i) for i in range(128)]
    TABLES["hold"] = TABLES["rel"]
    TABLES["atk_scale"], TABLES["hold_scale"], TABLES["rel_scale"] = fl(ATK_SCALE), fl(HOLD_SCALE), fl(REL_SCALE)
    L = {k: fl(a) for k, a in VOL_LITERALS.items()}
    TABLES["vol"] = [(1, 8, 1, L["c1"], L["s1"]), (9, 14, 8, L["c9"], L["s9"]),
                     (15, 19, 14, L["c15"], L["s15"]), (20, 126, 19, L["c20"], L["s20"])]
    TABLES["vol0"] = L["v0"]
    return im


norm_to_index = VT.norm_to_index
volume = VT.volume


def attack_steps(idx):            # Amplifier +0xd4
    return rint(f32(TABLES["atk"][idx] * TABLES["atk_scale"])) + 1


def hold_count(idx):              # Amplifier +0xec
    return rint(f32(TABLES["hold"][idx] * TABLES["hold_scale"])) + 1


def release_steps(idx):           # Amplifier +0xf4
    return max(rint(f32(TABLES["rel"][idx] * TABLES["rel_scale"])), CLOSE)


def ftz(x):
    return x if abs(x) >= TINY or x != x else (0.0 if struct.pack("<f", x)[3] < 0x80 else -0.0)


def vmul(a, b):                   # one NEON vmul.f32 lane (flush-to-zero on inputs and result)
    return ftz(f32(ftz(a) * ftz(b)))


class Amp(VT.Amp):
    """voice_trigger.Amp + curve settings, finite hold (+0xec/+0xf0), infinite hold/release flags.
    alt: name of a deliberately different law (alternative explanations / planted errors), None = the 1.60 law."""

    def __init__(self, alt=None):
        super().__init__()
        self.alt = alt or {}
        self.acurve = 0; self.rcurve = 0; self.f11b = False; self.f11c = False
        self.hc = 0; self.H = 1; self.hold_inf = False; self.rel_inf = False

    # PlayerUnit 0x1643ac -> 0x164460 / 0x16450c -> 0x1645c0 (direct path): store the curve, force the running stage linear
    def set_curve(self, which, val):
        if which == "attack":
            self.acurve = val; self.f11b = True
            self.ad = float(f32(self.g)); n = self.aN - self.ai
            self.astep = (1.0 - self.ad) / (float(n) if n > 0 else 1.0)
        else:
            self.rcurve = val; self.f11c = True
            self.rd = float(f32(self.g)); n = self.rN - self.ri
            self.rstep = self.rd / (float(n) if n > 0 else 1.0)

    def trigger(self, env, full):                               # c8b2c / c8d50 / c8eb8 / volume, then c97dc
        a = self.alt
        ai = norm_to_index(env["attack"]); hi = norm_to_index(env.get("hold", 1.0)); ri = norm_to_index(env["release"])
        self.atk_idx = ai
        self.cnt = 0; self.start = True
        self.vol = a["vol_fn"](env["volume"]) if "vol_fn" in a else volume(env["volume"])
        self.aN = attack_steps(ai); self.astep = 1.0 / float(self.aN); self.ai = 0; self.ad = 0.0
        self.H = hold_count(hi) + a.get("hold_delta", 0); self.hc = 0
        self.hold_inf = hi == 127
        self.rN = release_steps(ri); self.ri = 0; self.rd = 1.0; self.rstep = 1.0 / float(self.rN)
        self.rel_inf = ri == 127
        self.f11b = False; self.f11c = False
        if not full:
            if self.atk_idx == 0:
                self.start = False; self.st = self.HOLD
            else:
                self.closecnt = CLOSE; self.close = True

    def _acurve(self, d):
        a = self.alt
        if self.acurve == 0 or self.f11b: return f32(d)
        if a.get("curve") == "pow3_f32": e = f32(1.0 - d); return f32(1.0 - f32(f32(e * e) * e))
        if a.get("curve") == "db": return f32(10.0 ** ((d - 1.0) * 3.0))
        if a.get("curve") == "square": e = 1.0 - d; return f32(1.0 - e * e)
        e = 1.0 - d
        return f32(1.0 - (e * e) * e)

    def _rcurve(self, d):
        a = self.alt
        if self.rcurve == 0 or self.f11c: return f32(d)
        if a.get("curve") == "pow3_f32": return f32(f32(f32(d * d) * d))
        if a.get("curve") == "db": return f32(10.0 ** ((d - 1.0) * 3.0))
        if a.get("curve") == "square": return f32(d * d)
        return f32((d * d) * d)

    def frame(self, x):
        alt = self.alt
        while True:
            if self.st == self.CLOSING and self.close:
                self.close = False
            if self.cnt == 0:
                if self.close and self.st != self.CLOSING:
                    self._enter_close(); self.close = False; continue
                if self.relpend and self.st in (self.ATTACK, self.HOLD):
                    self.relpend = False; self.st = self.RELEASE; continue
                if self.start and self.st == self.IDLE:
                    self.start = False; self.st = self.ATTACK
                    self.ad = 0.0; self.ai = 0; self.g = 0.0; self.c0 = 0.0; self.rd = 1.0
                    continue
            if self.st == self.ATTACK and self.ai + 1 > self.aN - 1:          # c862c: attack complete, no frame
                self.ai = 0; self.st = self.HOLD; self.g = 1.0; self.c0 = 1.0; continue
            if self.st == self.HOLD and not self.hold_inf:                     # c87b0: hold complete, no frame
                if self.hc + 1 > self.H - 1:
                    self.hc = 0; self.st = self.RELEASE; continue
            if self.st == self.RELEASE and not self.rel_inf and self.ri + 1 > self.rN - 1:
                self.ri = 0; self.st = self.IDLE; self.g = 0.0; continue
            break
        if self.cnt > 0 and (self.close or self.relpend or self.start): self.cnt -= 1
        v = f32(self.vol); st = self.st
        if st == self.IDLE:
            return (0.0, 0.0)
        if st == self.ATTACK:
            self.ai += 1
            if not alt.get("hold_excl_attack"): self.hc += 1
            self.ad = f32(self.ad + self.astep) if alt.get("acc") == "f32" else self.ad + self.astep
            g = self._acurve(self.ad); self.g = g; self.c0 = g
            return tuple(vmul(vmul(c, g), v) for c in x)
        if st == self.HOLD:
            if self.hc != 0x7fffffff: self.hc += 1
            return tuple(vmul(c, v) for c in x)
        if st == self.RELEASE:
            c0 = f32(self.c0)
            if self.rel_inf:
                self.g = f32(self.rd)
                return tuple(vmul(vmul(c, c0), v) for c in x)
            self.ri += 1
            self.rd = f32(self.rd - self.rstep) if alt.get("acc") == "f32" else self.rd - self.rstep
            g = self._rcurve(self.rd); self.g = g
            return tuple(vmul(vmul(vmul(c, g), c0), v) for c in x)
        self.closecnt -= 1; self.g = f32(f32(self.g) - self.dstep); g = self.g
        out = tuple(vmul(vmul(c, g), v) for c in x)
        if self.closecnt <= 0:
            self.st = self.IDLE; self.rd = 1.0
        return out


class Player(VT.Player):
    """voice_trigger.Player with the A-H009 Amplifier. env adds 'hold' (norm), 'acurve', 'rcurve' (eCurveSetting ints,
    set through the PlayerUnit curve setters before the first block)."""

    def __init__(self, env, start=0, n=VT.N_BLOCK, alt=None):
        super().__init__(env, start, n)
        self.amp = Amp(alt)
        self.amp.set_curve("attack", env.get("acurve", 0))
        self.amp.set_curve("release", env.get("rcurve", 0))


def run(env, sched, nblk, alt=None):
    """sched {block: [(offset, type)]} as in tools/seq/verify/H011 run_real; returns interleaved float32 bytes."""
    p = Player(env, env.get("start", 0), alt=alt); out = bytearray()
    for b in range(nblk):
        for (o, t) in sched.get(b, []): p.dispatch(o, t)
        for fr in p.render(): out += struct.pack("<ff", *fr)
    return bytes(out)


def pu_factor(volume_index=100):
    """Gain of a fully attacked, holding voice (E0: attack 0, infinite hold) relative to the voice sample: vol(idx)."""
    return f32(volume(volume_index))
