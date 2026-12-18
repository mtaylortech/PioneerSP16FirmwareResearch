# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Incoming MIDI note -> sample-track trigger and voice pitch (1.60, A-H021).

Path (1.60 EP085_Main_R, static source; docs/sample-player/README.md):
  * MidiMessageTranslator processBlock 0x147ec4 -> vt+0xd0 = 0x14689c; note-on branch 0x146a34 (status & 0xf0 == 0x90,
    NOTE input enabled: settings 0x11000002).  Channel list = settings 0x11000004 (one receive channel per track).
  * note <= 15 (0x146a68): track = note, if its channel entry is not -1 and the track type (vt+0x40) is 0 and velocity
    > 0: RealtimeTriggerHandler::triggerSound(track, vel & 0x7f, 0xffff (no pitch), -1, -1, -1, type 2).
    The message channel is not compared on this path.
  * note > 15 (0x146f2c, translator +0x170 == 1): ignored unless 0x17 < note <= 0x48 (24..72); for every track whose
    channel == status & 0xf, type 0, velocity > 0: semis = note - 0x30 (stretch mode 0), 0 (mode 1),
    mode 2: -12 if note <= 0x23, +12 if note > 0x3c, else note - 0x30; triggerSound(track, vel & 0x7f, 0x64 * semis,
    -1, -1, -1, type 1).  Velocity 0 = note-off (0x1467d8 only, no trigger).
  * triggerSoundInternal 0x16b768: StepData(type 15 = FULL); lock 4 = velocity; lock 0 = P + a3 when a3 != 0xffff
    (P = track pitch, X.vt+0x40, `likely` PlaybackData pitch); -> Sequencer setRealTimeSequenceData 0x1901b8 -> (stopped)
    processStep 0x19412c(offset 0) -> dispatcher 0x199ae0 -> PPM slot 4 0x156f48 (lock 0 -> PPM+0x48) and slot 3 latch.
  * voice start: PU+0x170 = lock 0 (absolute cents) -> setter 0x1648d4: modes 0/1 clamp +-2400 (0x960); mode 2 one
    fold by 1200 (0x4b0), no clamp; ratio = SEMI[floor(c/100) + 24] x CENT[c mod 100] (A-F003 tables).
The track PITCH setting itself is not written (the note pitch is a one-trigger lock).
Constants are decoded from your own 1.60 app at run time (load()).
alt (planted / alternative laws, None = 1.60): ref (reference note), clamp (setter clamp), sf059 (rule
clamp(P + 100(n-48)) in every mode), ratio_after (note offset as a separate ratio multiplied after the clamp).
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import numpy as np                                  # noqa: E402
import scratch_engine as SE                         # noqa: E402

F = np.float32
EMPTY = 0xffff
# instruction words whose immediates are the law's constants (address -> (mnemonic check, field))
SITES = {"lo": 0x146f38, "hi": 0x146f40, "ref": 0x147188, "scale": 0x146f88, "m2_lo": 0x1470a4, "m2_hi": 0x1470b0,
         "m2_neg": 0x1470a8, "m2_pos": 0x1470b4, "ch1_max": 0x146a68, "clamp": 0x1648ec, "fold": 0x1649cc}


def _imm(w):
    rot = ((w >> 8) & 0xf) * 2; v = w & 0xff
    return ((v >> rot) | (v << (32 - rot))) & 0xffffffff if rot else v


def load(app_path=None):
    app_path = app_path or os.environ.get("SP16_APP")
    c = SE.load(app_path)
    data = open(app_path, "rb").read()
    phoff, = struct.unpack_from("<I", data, 0x1c); phent, phnum = struct.unpack_from("<HH", data, 0x2a)
    segs = []
    for i in range(phnum):
        t, o, va, _, fsz = struct.unpack_from("<IIIII", data, phoff + i * phent)
        if t == 1: segs.append((va, fsz, o))

    def u32(va):
        for v, sz, o in segs:
            if v <= va < v + sz: return struct.unpack_from("<I", data, o + va - v)[0]
        raise KeyError(hex(va))
    k = {}
    for name, a in SITES.items():
        w = u32(a); k[name] = _imm(w)
        k[name + "_w"] = w
    # sanity: the decoded words are the expected instruction kinds (cmp / sub / mov / mvn with immediate)
    assert (k["lo_w"] & 0x0ff00000) == 0x03500000 and (k["hi_w"] & 0x0ff00000) == 0x03500000, "gate cmp"
    assert (k["ref_w"] & 0x0fe00000) == 0x02400000, "ref sub"
    assert (k["m2_neg_w"] & 0x0fe00000) == 0x03e00000, "mvn"
    c.np = dict(lo=k["lo"] + 1, hi=k["hi"], ref=k["ref"], scale=k["scale"], m2_lo=k["m2_lo"], m2_hi=k["m2_hi"],
                m2_neg=~k["m2_neg"], m2_pos=k["m2_pos"], ch1_max=k["ch1_max"], clamp=k["clamp"], fold=k["fold"])
    return c


def semis(c, mode, note, alt=None):
    p = c.np; ref = (alt or {}).get("ref", p["ref"])
    if mode == 2:
        if note <= p["m2_lo"]: return p["m2_neg"]
        if note > p["m2_hi"]: return p["m2_pos"]
        return note - ref
    if mode == 0: return note - ref
    return 0


def note_on(c, status, note, vel, chans, types, modes, alt=None):
    """triggerSound argument tuples (track, a2, a3, a4, a5, a6, type) for one note-on, in call order."""
    p = c.np; out = []
    if vel == 0: return out
    if note <= p["ch1_max"]:
        if note < len(chans) and chans[note] != -1 and types[note] == 0:
            out.append((note, vel & 0x7f, EMPTY, -1, -1, -1, 2))
        return out
    if not (p["lo"] <= note <= p["hi"]): return out
    for i, ch in enumerate(chans):
        if ch == (status & 0xf) and types[i] == 0:
            out.append((i, vel & 0x7f, p["scale"] * semis(c, modes[i], note, alt), -1, -1, -1, 1))
    return out


def lock0(P, a3):
    """StepData lock 0 written by 0x16b768: P + a3, or None (empty, -32768) when a3 == 0xffff."""
    return None if a3 == EMPTY else P + a3


def setter(c, mode, cents, alt=None):
    """0x1648d4 -> (PU+0xc0 cents, PU+0xc8 ratio float32 or None when the table index leaves 0..48)."""
    p = c.np; L = (alt or {}).get("clamp", p["clamp"]); fold = p["fold"]
    if mode in (0, 1):
        cents = max(-L, min(L, cents))
    else:
        if cents > fold: cents -= fold
        elif cents < -fold: cents += fold
    i = cents // 100 + 24; j = cents % 100
    return cents, (F(c.semi[i] * c.cent[j]) if 0 <= i < 49 else None)


def voice_pitch(c, P, mode, note, alt=None):
    """Voice (cents, ratio) for note on a channel-matched sample track with track pitch P, or None if no trigger."""
    a = alt or {}
    args = note_on(c, 0, note, 100, [0] + [-1] * 15, [0] * 16, [mode] * 16, alt)
    if not args: return None
    a3 = args[0][2]
    if a.get("sf059"):                                   # alternative A4: one rule in every mode
        return setter(c, 0, P + 100 * (note - 48))
    if a.get("ratio_after") and a3 != EMPTY:            # alternative A5: ratio(clamp(P)) x ratio(offset), no clamp on the sum
        cP, rP = setter(c, mode, P); _, rN = SE.pitch_ratio(c, 0, a3)
        return cP + a3, (F(rP * rN) if rP is not None and rN is not None else None)
    L0 = lock0(P, a3)
    return setter(c, mode, P if L0 is None else L0, alt)
