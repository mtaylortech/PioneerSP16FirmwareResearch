# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""SP-16 1.60 parameter locks at trigger time: apply / persist / revert (own code, cycle 012 / H012).

Pure Python (struct + our own models stepdata.py, paramlocks.py, trigtypes.py). No firmware bytes, no emulator state: every
receiver object is a bytearray that the caller initialises with the same fixture it gives the emulator. The two lookup tables
the FX path needs (StepData FX sub-slot table T, F034, and the Insert manager's own FxParamIndex -> sub-slot table TS) are
passed in by the caller, which reads them from the image at run time.

Layer 1 (dispatch time) = trigtypes.dispatch (cycle 009) + the Insert manager lock store s6 0x1263c0.
Layer 2 (block time) = the consumers that turn latched/stored lock state into the value the parameter actually uses:
  ppm_render()   PlayerUnit render gate (PU+0x149, F049) -> PPM apply 0x15f5cc (trigtypes.ppm_apply)
  lfo_process()  LfoProcessor process 0x1358b8: pending switch at sample +0x114, active block +0xb0 <- data +0xd0 / lock +0xf0
  tu_block()     TrackUnit::processBlock 0x1ca58c: (useAlt ? alt : value) + offset -> Pan / Volume slot 3, then offset := 0
  ifpm_s10()     InsertFxParameterManager s10 0x129b34, trigger branch: per sub k, locked ? lock : EffectData -> processor s29

Persist / revert rules this encodes (each one an observation of the 1.60 code, see kb/cycles/012.md):
  PPM   lock fields are one-shot latches; FULL/12 re-sends every unlocked parameter from the track data (revert); 8/9/10/11 send
        only the locked ones (the PlayerUnit keeps the last value = persist); the start/loop/length flags are cleared only by a
        voice start, so such a lock on a non-voice step waits for the next FULL; release (0) clears every flag unused.
  LFO   a lock switches the active block to the lock block at sample +0x114 of the block; the next dispatch of any type without
        an LFO lock switches back to the data block at its own +0x114 (revert on the next dispatch).
  TU    every dispatch clears useAlt (revert, effective from the start of the next consumed block, offset 0); a lock sets
        alt + offset (effective at its offset).
  FX    a lock is stored; every dispatch arms +0x86; the next s10 sends all 6 values (lock where flagged, else EffectData) and
        clears the flags (revert on the next dispatch, applied for the whole block); if the processor has no pending effect
        (s48 = -1) nothing is sent and the flags survive.
  MIDI  note fields (+0x91) and CC fields (+0x90) persist until the next FULL (15), which consumes them.

Round 2 (cycle 012 critic): the rules above, restated per family as "within one block" and "across blocks". The code is unchanged;
these are consequences of it, checked on the real code by harness E4.
  TU    within a block: the LAST dispatch wins (each dispatch clears useAlt); a lock's offset survives a later unlocked dispatch
        in the same block (the ramp back to the base value starts at the lock's offset). Across blocks: alt is used in every block
        until the next dispatch of any type.
  PPM   within a block: lock flags accumulate (latest value per slot) and the single latch keeps the LAST dispatch's type; the
        block apply sends what that type sends. Across blocks: start/loop/length wait for a voice-start (15/12) apply or are
        dropped by a RELEASE (0) apply; pitch/env/volume are dropped by any non-zero-type apply.
  LFO   within a block (and while a switch is deferred past the block end): locks accumulate in the lock block; every dispatch
        moves the switch to its own +0x114; an unlocked dispatch requests a revert only if no lock is pending. Across blocks: the
        first unlocked dispatch after the lock has been switched in reverts at its own +0x114.
  FX    within a block: locks accumulate (latest value per manager sub = TS[f]); the first armed s10 with a pending effect sends
        them. Across blocks: the next armed s10 after a later dispatch sends EffectData for every sub without a new lock.
  MIDI  within and across blocks: flags accumulate until a FULL consumes them (locks are stored before the trigger).
"""
import struct
import stepdata as SD
import paramlocks as PL
import trigtypes as TT

N_BLOCK = 64
EMPTY = SD.EMPTY


def r32(b, o): return struct.unpack_from("<I", b, o)[0]
def w32(b, o, v): struct.pack_into("<I", b, o, v & 0xffffffff)
def s32(v): return SD.s32(v)
def s8(v): v &= 0xff; return v - 256 if v & 0x80 else v


# ====================================================================================================== Insert manager
def ifpm_s6(m, f, vbits, TS):
    """s6 0x1263c0(this, _, f, v): sub = s56(f) (f <= 71 -> TS[f], else -1); +0x80+sub = 1, +0x68+4*sub = v (no checks)."""
    sub = TS[f] if 0 <= f <= 71 else -1
    m[0x80 + sub] = 1
    w32(m, 0x68 + 4 * sub, vbits)


def ifpm_s10(m, ed_bits, ptype, out):
    """s10 0x129b34 with +0x24 = 1, +0x25 = 0 (no reload), edit flags +0x8c..+0x91 = 0, modulation id +0x5c outside 100..255.
    ed_bits: the 6 EffectData value words (ED+0x38+8k); ptype: processor s48 (vt+0xc0) result. Appends ("s29", k, bits)."""
    if m[0x24] == 0:
        return
    if m[0x86]:
        m[0x86] = 0
        if ptype == -1:
            return                                     # 0x129f58: no pending effect -> exit, lock flags kept
        for k in range(6):
            if m[0x80 + k]:
                v = r32(m, 0x68 + 4 * k); m[0x80 + k] = 0
            else:
                v = ed_bits[k]
            out.append(("s29", k, v)); w32(m, 0x44 + 4 * k, v)


# ====================================================================================================== LFO
def lfo_process(L, n=N_BLOCK):
    """0x1358b8 on the LfoProcessor base (bytes 0..0x188) with +0x168 = +0x169 = 0, no listeners (+0x174 = +0x180 = 0),
    +0xcd = 0, oscillator calls recorded (0x134e14 'params', 0x134fc4 'retrig': active +0xb0, +0xb4, +0xb8, +0xc0; 0x1025d4
    'render' (start, count)) and an all-zero output buffer. Returns the ordered call list; mutates L."""
    C = []
    act = lambda tag: (tag, r32(L, 0xb0), r32(L, 0xb4), r32(L, 0xb8), r32(L, 0xc0))
    C.append(act("params"))
    sl = 0
    if L[0x110] or L[0x111]:
        off = s32(r32(L, 0x114))
        if off < n:                                    # 0x135924 blt: switch inside this block
            C.append(("render", 0, off))
            if L[0x110]:
                L[0x110] = 0; L[0xb0:0xd0] = L[0xd0:0xf0]       # revert to the data block
            if L[0x111]:
                L[0x111] = 0; L[0xb0:0xd0] = L[0xf0:0x110]      # lock block wins
            C.append(act("retrig" if L[0x118] else "params"))
            C.append(("render", off, n - off))
            L[0x118] = 0; w32(L, 0x114, 0); L[0xf0:0x110] = L[0xd0:0xf0]
            sl = 1
        else:                                          # pending switch lies beyond this block: count down, keep pending
            C.append(("render", 0, n)); w32(L, 0x114, off - n)
    else:
        C.append(("render", 0, n)); w32(L, 0x114, 0); L[0xf0:0x110] = L[0xd0:0xf0]
    # sample value s16 = 0.0 (zero buffer, mean or buf[k]); +0xc4 == 2 keeps a held value in +0x124
    if s32(r32(L, 0xc4)) == 2:
        if L[0x120]:
            w32(L, 0x124, 0); L[0x120] = 0
    else:
        w32(L, 0x124, 0)
    return C, sl


# ====================================================================================================== TrackUnit
STRUCT_ORDER = (("pan", "tu_pan"), ("vol", "tu_vol"), ("send", "tu_send"))


def tu_block(R):
    """0x1ca6f4..0x1ca800 (modOn = 0): per struct (pan, fader, send) pass (useAlt ? alt : value, offset) to Pan/Volume slot 3
    and zero the offset. Returns [(name, value, offset)]."""
    out = []
    for nm, k in STRUCT_ORDER:
        st = R[k]
        v = r32(st, 8) if st[0] else r32(st, 4)
        out.append((nm, s32(v), s32(r32(st, 0x10))))
        w32(st, 0x10, 0)
    return out


# ====================================================================================================== PPM / PlayerUnit
def ppm_render(R, pb, amp, tempo):
    """PlayerUnit render 0x167c00 gate (F049): if PU+0x149, apply 0x15f5cc once and clear the flag."""
    if not R["pu"][0x149]:
        return []
    C = TT.ppm_apply(R["ppm"], pb, amp, tempo)
    R["pu"][0x149] = 0
    return C


# ====================================================================================================== one track
class Track:
    """Model of one track's receivers. R: dict of bytearrays {ppm, pu, lfo, tu_pan, tu_vol, tu_send, fx0, fx1, mtof};
    fixture: {ttrack, T, TS, data (MIDI fixture), ed: [6 words] x 2, ptype: [s48 result] x 2, pb, amp, tempo, muted}."""
    def __init__(self, R, fx):
        self.R = R; self.fx = fx

    def dispatch(self, sd, offset, stk):
        f = self.fx
        calls = TT.dispatch(sd, f["ttrack"], offset, stk, self.R, f["data"], f["muted"], f["T"])
        for c in calls:
            if c[0] == "fxlock":
                ifpm_s6(self.R["fx%d" % c[1]], s32(c[3]), c[4], f["TS"])
        return [c for c in calls if c[0] in ("fx54", "note_defaults")]

    def block(self):
        f = self.fx; R = self.R
        obs = {}
        obs["lfo"], _ = lfo_process(R["lfo"])
        if f["ttrack"] != 2:
            obs["mix"] = tu_block(R)
            obs["ppm"] = ppm_render(R, f["pb"], f["amp"], f["tempo"]) if f["ttrack"] == 0 else []
            fxo = []
            for u in (0, 1):
                o = []; ifpm_s10(R["fx%d" % u], f["ed"][u], f["ptype"][u], o)
                fxo.append(o)
            obs["fx"] = fxo
        return obs


# ====================================================================================================== effective values
def effective(history):
    """Summarise a sequence of block observations into the value each parameter uses after each block (documentation only):
    PlayerUnit setters keep their last argument; Pan/Volume get the passed value; FX sub k keeps its last s29 value;
    LFO active block = args of the last params/retrig call."""
    cur = {}; rows = []
    for obs in history:
        for nm, a in obs.get("ppm", []):
            cur["pu." + nm] = a
        for nm, v, _ in obs.get("mix", []):
            cur["tu." + nm] = v
        for u, lst in enumerate(obs.get("fx", [])):
            for _, k, v in lst:
                cur["fx%d.%d" % (u, k)] = v
        for c in obs.get("lfo", []):
            if c[0] in ("params", "retrig"):
                cur["lfo.speed"], cur["lfo.depth"] = c[1], c[2]
        rows.append(dict(cur))
    return rows
