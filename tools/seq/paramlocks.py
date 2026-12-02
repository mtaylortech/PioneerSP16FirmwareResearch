# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""SP-16 1.60 per-step parameter locks (ParamIndex) — independent model of their consumers (own code, cycle 008 / H008).

Pure Python (struct only + our own stepdata.py). Contains no firmware bytes and reads no emulator state: the
receiver objects are modelled as plain bytearrays that the caller initialises with the same fixture it gives the
emulator, and the model applies the writes the 1.60 consumers make.

Layer 1  dispatch():   SeqReceiverTable_dispatchStep 0x199ae0 and the receiver methods it calls
                       (PlayerParameterManager s3/s4/s5, LfoProcessor+0x90 s2/s4/s5, TrackUnit+0xa0 s2/s4,
                       MidiTrackOutputFormatter s2/s4).
Layer 2  ppm_apply():  PlayerParameterManager trigger-apply 0x15f5cc (+ FULL voice start 0x15edec): latched lock
                       values -> PlayerUnit setters (pitch, start, length/end, loop, attack, hold, release, volume).

Meaning of each ParamIndex (slot k = idx & 0x7f; MIDI-track ordinals are 0x80 + k and share slot k):
"""
import struct
import stepdata as SD

EMPTY = SD.EMPTY
INT_MAX = 0x7fffffff

# idx -> (track kind, name, receiver, lock family, fallback field) ; documentation only (the harness prints it)
MEANING = {
    0: ("sample", "pitch (cents)", "PPM s4 case 0 -> +0x48", "OnlyIndex", "PlaybackData pitchCent +0x34"),
    1: ("sample", "sample start (samples)", "PPM s4 case 1 -> +0x30, min(v, +0x74)", "OnlyIndex split, companion 16",
        "PlaybackData startSample +0x24"),
    2: ("sample", "loop start (samples)", "PPM s4 case 2 -> +0x40, min(v, +0x74)", "OnlyIndex split, companion 17",
        "PlaybackData loopStartSample +0x28"),
    3: ("sample", "length (samples)", "PPM s4 case 3 -> +0x38, min(v, +0x74)", "OnlyIndex split, companion 18",
        "PlaybackData lengthSample +0x2c"),
    4: ("sample", "amp volume index", "PPM s4 case 4 -> +0x68 (sent even when empty)", "OnlyIndex",
        "AmpEnvelopeData volumeIndex +0x40"),
    5: ("sample", "amp attack (norm 0..1)", "PPM s5 -> +0x50", "AsFloat", "AmpEnvelopeData attackNorm +0x28"),
    6: ("sample", "amp hold (norm 0..1)", "PPM s5 -> +0x58", "AsFloat", "AmpEnvelopeData holdNorm +0x30"),
    7: ("sample", "amp release (norm 0..1)", "PPM s5 -> +0x60", "AsFloat", "AmpEnvelopeData releaseNorm +0x38"),
    8: ("all", "LFO speed (norm 0..1)", "LFO s5 -> +0xf0", "AsFloat", "LfoData speed +0x28"),
    9: ("all", "LFO depth", "LFO s4 -> +0xf4", "OnlyIndex", "LfoData depth +0x30"),
    10: ("all", "nudge (1/192 QN)", "Sequencer stepTime 0x19401c", "OnlyIndex", "SequencerData offset +0x2c"),
    11: ("all", "retrigger count", "Sequencer processStep 0x19412c", "OnlyIndex", "SequencerData retriggerCount +0x24"),
    12: ("all", "retrigger speed", "Sequencer processStep 0x19412c", "OnlyIndex", "SequencerData retriggerSpeed +0x28"),
    13: ("sample/thru", "track volume", "TrackUnit s4 -> struct +0x120 alt", "OnlyIndex", "TrackData volume"),
    14: ("sample/thru", "track pan", "TrackUnit s4 -> struct +0x11c alt", "OnlyIndex", "TrackData pan"),
    15: ("sample/thru", "send level", "TrackUnit s4 -> struct +0x124 alt", "OnlyIndex", "send knob"),
    16: ("sample", "companion of 1 (start high part)", "getOnlyIndex(1)", "-", "-"),
    17: ("sample", "companion of 2 (loop high part)", "getOnlyIndex(2)", "-", "-"),
    18: ("sample", "companion of 3 (length high part)", "getOnlyIndex(3)", "-", "-"),
    19: ("sample", "no consumer", "-", "-", "-"),
    20: ("sample", "no consumer", "-", "-", "-"),
    21: ("sample", "no consumer", "-", "-", "-"),
    22: ("sample", "no consumer (FX idx 56 lands here, F034)", "-", "-", "-"),
    0x80: ("midi", "note 1 (+ SequencerData transpose)", "MTOF s4 -> +0xa4", "OnlyIndex", "MidiNoteData note1"),
    0x81: ("midi", "note 2", "MTOF s4 -> +0xa8", "OnlyIndex", "MidiNoteData note2..4 (mode loop)"),
    0x82: ("midi", "note 3", "MTOF s4 -> +0xac", "OnlyIndex", "MidiNoteData note2..4 (mode loop)"),
    0x83: ("midi", "note 4", "MTOF s4 -> +0xb0", "OnlyIndex", "MidiNoteData note2..4 (mode loop)"),
    0x84: ("midi", "velocity (byte)", "MTOF s4 -> +0xb4", "OnlyIndex", "MidiNoteData velocity"),
    0x85: ("midi", "pitch bend", "MTOF s4 -> +0xe8 (gate +0x1bc)", "OnlyIndex", "MidiCc1Data pitchBendValue"),
    0x86: ("midi", "note length", "Sequencer processBlock note-off 0x191bd4", "OnlyIndex", "MidiNoteData length"),
    0x87: ("midi", "aftertouch", "MTOF s4 -> +0xec (gate +0x1c0)", "OnlyIndex", "MidiCc1Data afterTouchValue"),
}
for _k in range(4):
    MEANING[0x8d + _k] = ("midi", "CC1 param%d value" % (3 + _k), "MTOF s4 -> +0x%x (gate +0x%x)" % (0xf0 + 4 * _k, 0x1c4 + 4 * _k),
                          "OnlyIndex", "MidiCc1Data param%dValue/CcNo" % (3 + _k))
for _k in range(6):
    MEANING[0x91 + _k] = ("midi", "CC2 param%d value" % (1 + _k), "MTOF s4 -> +0x%x (gate +0x%x)" % (0x100 + 4 * _k, 0x1d4 + 4 * _k),
                          "OnlyIndex", "MidiCc2Data param%dValue/CcNo" % (1 + _k))

COMP = [16, 17, 18]


def r32(b, o): return struct.unpack_from("<I", b, o)[0]
def w32(b, o, v): struct.pack_into("<I", b, o, v & 0xffffffff)
def s32(v): return SD.s32(v)


# ===================================================================================================================
# Layer 1: dispatcher + receiver methods
def _ppm_int(ppm, idx, v):                       # PlayerParameterManager slot 4 0x156f48
    if idx == 0: w32(ppm, 0x48, v); ppm[0x4c] = 1
    elif idx in (1, 2, 3):
        off = {1: 0x30, 2: 0x40, 3: 0x38}[idx]
        mx = s32(r32(ppm, 0x74))
        w32(ppm, off, v if s32(v) <= mx else mx); ppm[off + 4] = 1
    elif idx == 4: w32(ppm, 0x68, v); ppm[0x6c] = 1


def _ppm_float(ppm, idx, fbits):                 # slot 5 0x156624
    off = {5: 0x50, 6: 0x58, 7: 0x60}.get(idx)
    if off is not None: w32(ppm, off, fbits); ppm[off + 4] = 1


def _ppm_trigger(ppm, pu, offset, ttype, stk):   # slot 3 0x1565f8
    w32(ppm, 0x2c8, stk[0]); w32(ppm, 0x2cc, stk[1]); w32(ppm, 0x2c4, ttype); w32(ppm, 0x2c0, offset)
    pu[0x149] = 1


def _lfo_param(lfo, idx, v, offset, is_float):   # LfoProcessor slots 4 (int, idx 9) / 5 (float, idx 8), base = sub - 0x90
    w32(lfo, 0x114, offset)
    if (not is_float and idx == 9) or (is_float and idx == 8):
        w32(lfo, 0xf4 if idx == 9 else 0xf0, v); lfo[0x111] = 1; lfo[0x110] = 0


def _lfo_trigger(lfo, offset, t):                # 0x13163c (via thunk 0x131634)
    w32(lfo, 0x114, offset)
    m4 = s32(r32(lfo, 0xc4)); m8 = s32(r32(lfo, 0xc8))
    r3 = 1 if t == 15 else 0
    if t & 2:
        if m4 == 0:
            if m8 == 0:
                if t == 15:
                    r3 = 1; lfo[0x118] = 1; w32(lfo, 0x114, offset + 0x2c)
                else:
                    r3 = 0
            else:
                r3 = 1 if t == 15 else 0
                if m8 == 1:
                    r2 = (r3 | 1) if t == 11 else r3
                    if r2:
                        lfo[0x118] = m8 & 0xff; w32(lfo, 0x114, offset + 0x2c)
                    else:
                        r3 = 0
        elif m4 == 2:
            if m8 == 0:
                if t == 15: r3 = 1; lfo[0x120] = 1
                else: r3 = 0
            else:
                r3 = 1 if t == 15 else 0
                if m8 == 1:
                    r2 = (r3 | 1) if t == 11 else r3
                    if r2: lfo[0x120] = m8 & 0xff
                    else: r3 = 0
    lfo[0x14c] = r3 & 0xff
    if lfo[0x111] == 0: lfo[0x110] = 1


def _clamp_struct(st, v, offset):                # TrackUnit slot 4 0x1c8328 body
    lo = s32(r32(st, 0x1c)); hi = s32(r32(st, 0x20)); v = s32(v)
    x = lo if v < lo else (v if v < hi else hi)
    w32(st, 8, x); w32(st, 0x10, offset); st[0] = 1


def _mtof_reset(m, data):                        # slot-4 prologue when +0x90 == +0x91 == 0, then 0x14d9a4(this, this+0xa4)
    w32(m, 0xa8, INT_MAX); m[0xb4] = 0xff
    for o in (0xe8, 0xf0, 0xf8, 0x100, 0x108, 0x110): w32(m, o, INT_MAX); w32(m, o + 4, INT_MAX)
    w32(m, 0xa4, 0xffffffff); w32(m, 0xac, INT_MAX); w32(m, 0xb0, INT_MAX)
    c1, c2 = data["cc1"], data["cc2"]
    p = 0xa4
    for k in range(6): w32(m, p + 0x44 + 4 * k, c1[0x24 + 4 * k])        # pitchBend, afterTouch, param3..6 values
    for k in range(4): w32(m, p + 0x1c + 4 * k, c1[0x3c + 4 * k])        # param3..6 CcNo
    for k in range(6): w32(m, p + 0x74 + 4 * k, c1[0x4c + 4 * k])        # active flags
    for k in range(6): w32(m, p + 0x5c + 4 * k, c2[0x24 + 4 * k])        # param1..6 values
    for k in range(6): w32(m, p + 0x2c + 4 * k, c2[0x3c + 4 * k])        # param1..6 CcNo
    for k in range(6): w32(m, p + 0x8c + 4 * k, c2[0x54 + 4 * k])        # active flags
    for k in range(12):
        if r32(m, p + 0x74 + 4 * k) == 0: w32(m, p + 0x44 + 4 * k, INT_MAX)


def _mtof_param(m, idx, v, data):                # MidiTrackOutputFormatter slot 4 0x14be70
    if s32(v) == EMPTY: return
    if m[0x90] == 0 and m[0x91] == 0: _mtof_reset(m, data)
    k = (idx + 0x80) & 0xffffffff
    if k > 0x16: return
    if k == 0: m[0x91] = 1; w32(m, 0xa4, data["transpose"] + v)
    elif k in (1, 2, 3): w32(m, 0xa4 + 4 * k, v); m[0x91] = 1
    elif k == 4: m[0xb4] = v & 0xff; m[0x91] = 1
    elif k in (5, 7):
        gate = 0x1bc if k == 5 else 0x1c0
        m[0x90] = 1; w32(m, 0xe8 if k == 5 else 0xec, v if r32(m, gate) else INT_MAX)
    elif 13 <= k <= 22:
        j = k - 13
        m[0x90] = 1
        w32(m, 0xf0 + 4 * j, v if r32(m, 0x1c4 + 4 * j) else INT_MAX)
        cc = data["cc1"][0x3c + 4 * j] if j < 4 else data["cc2"][0x3c + 4 * (j - 4)]
        w32(m, 0xc0 + 4 * j, cc)


def _mtof_trigger(m, t, calls):                  # slot 2 0x14bdf4; 0x14d788 (default note loader) is recorded, not modelled
    if t == 0: m[0x94] = 0; m[0x92] = 1; return
    if t != 15: m[0x94] = 1; return
    if m[0x91]:
        m[0x91] = 0; m[0x94] = 0
    else:
        m[0x94] = 0; calls.append(("note_defaults", None))
    if m[0x90]: m[0x90] = 0
    else: m[0x1ec:0x1ec + 0xa4] = m[0x290:0x290 + 0xa4]


def dispatch(sd, ttrack, offset, stk, R, data):
    """Model of 0x199ae0 for one step. sd: StepData bytes; ttrack: ITrack vt+0x40 result; R: dict of model buffers
    {ppm, pu, lfo, tu_pan, tu_vol, tu_send, mtof}; data: MIDI fixture {transpose, cc1{off:val}, cc2{off:val}}.
    Returns the list of recorded side calls."""
    calls = []
    t = struct.unpack_from("<i", sd, 8)[0]
    gi = lambda k: SD.get_index(sd, k, COMP) & 0xffffffff
    gf = lambda k: SD.get_float(sd, k)
    NEG = SD.f32_bits(-32768.0)
    if ttrack == 0:
        for k in (5, 6, 7):
            f = gf(k)
            if f != NEG: _ppm_float(R["ppm"], k, f)
    f = gf(8)
    if f != NEG: _lfo_param(R["lfo"], 8, f, offset, True)
    v = gi(9)
    if s32(v) != EMPTY: _lfo_param(R["lfo"], 9, v, offset, False)
    _lfo_trigger(R["lfo"], offset, t)
    if ttrack == 2:
        for k in (0x85, 0x87, 0x8d, 0x8e, 0x8f, 0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0x96, 0x80, 0x81, 0x82, 0x83, 0x84):
            v = gi(k)
            if s32(v) != EMPTY: _mtof_param(R["mtof"], (k - 0x100) & 0xffffffff, v, data)
        _mtof_trigger(R["mtof"], t, calls)
    else:
        if ttrack == 0:
            for k in (0, 1, 2, 3):
                v = gi(k)
                if s32(v) != EMPTY: _ppm_int(R["ppm"], k, v)
            _ppm_int(R["ppm"], 4, gi(4))
            _ppm_trigger(R["ppm"], R["pu"], offset, t, stk)
        for st in (R["tu_vol"], R["tu_pan"], R["tu_send"]): st[0] = 0          # TrackUnit slot 2: clear useAlt
        for k, st in ((13, R["tu_vol"]), (14, R["tu_pan"]), (15, R["tu_send"])):
            v = gi(k)
            if s32(v) != EMPTY: _clamp_struct(st, v, offset)
    return calls


# ===================================================================================================================
# Layer 2: PPM trigger-apply -> PlayerUnit setters (domain: PPM+0x7c mode 0, PlaybackData+0x48 > 0)
SETTERS = {0x16392c: "release", 0x16482c: "tempo", 0x1648c4: "pitchStart", 0x1648d4: "pitchChange", 0x163a84: "attack",
           0x163ce4: "hold", 0x163f44: "release_norm", 0x1642a4: "volume", 0x1641a4: "ampTrigger", 0x16556c: "start",
           0x1656a0: "end", 0x165b20: "xfade", 0x1658e0: "loop", 0x1657d8: "bLoop", 0x165a2c: "bReverse",
           0x1637c8: "voiceStart", 0x165118: "stretch"}


def _f(d): return SD.f32_bits(d)                  # double -> float bits (vcvt.f32.f64, round to nearest)


def _vcvt_s32_f64(x):                             # vcvt.s32.f64 (round toward zero, saturating; NaN -> 0)
    if x != x: return 0
    if x >= 2147483647.0: return 0x7fffffff
    if x <= -2147483648.0: return -0x80000000
    return int(x)


def ppm_apply(ppm, pb, amp, tempo):
    """Model of 0x15f5cc for PPM+0x7c == 0. ppm: model PPM bytes (latched fields); pb/amp: PlaybackData/AmpEnvelope
    field dicts; tempo: double from the provider (+0x8c vt+0x2c). Returns the list of (setter, args) and mutates ppm."""
    C = []
    t = r32(ppm, 0x2c4); off = r32(ppm, 0x2c0)
    stk = struct.unpack("<d", bytes(ppm[0x2c8:0x2d0]))[0]
    if t == 0:
        C.append(("release", off))
        ppm[0x4c] = 0
        for o in (0x54, 0x5c, 0x64, 0x34, 0x3c, 0x44, 0x6c): ppm[o] = 0
        return C
    C.append(("tempo", tempo))
    full = bool(t & 4); b8 = bool(t & 8)
    clr_pitch = False; clr_env = False; clr_pos = False
    if b8:
        if ppm[0x4c]:
            clr_pitch = True
            C.append(("pitchStart" if full else "pitchChange", s32(r32(ppm, 0x48))))   # 0x15f74c / 0x15f7f0
        e5 = ppm[0x54] != 0
        if e5: C.append(("attack", r32(ppm, 0x50)))
        e6 = ppm[0x5c] != 0
        if e6: C.append(("hold", r32(ppm, 0x58)))
        clr_env = e5 or e6
        if ppm[0x64]: clr_env = True; C.append(("release_norm", r32(ppm, 0x60)))
    if full:
        clr_pos = True
        _voice_start(ppm, pb, amp, tempo, off, stk, C)
    if amp["bRetriggerMode"] and (t & 1) and not full:
        if not ppm[0x54]: C.append(("attack", _f(amp["attack"])))
        if not ppm[0x5c]: C.append(("hold", _f(amp["hold"])))
        if not ppm[0x64]: C.append(("release_norm", _f(amp["release"])))
        vol = s32(r32(ppm, 0x68)) if (ppm[0x6c] and s32(r32(ppm, 0x68)) != EMPTY) else amp["volumeIndex"]
        C.append(("volume", vol)); C.append(("ampTrigger", (off, 0)))
    if clr_pitch or (t == 0): ppm[0x4c] = 0
    if clr_env:
        for o in (0x54, 0x5c, 0x64): ppm[o] = 0
    if clr_pos:
        for o in (0x34, 0x3c, 0x44): ppm[o] = 0
    ppm[0x6c] = 0
    return C


def _voice_start(ppm, pb, amp, tempo, off, stk, C):    # 0x15edec, mode +0x7c == 0
    if not ppm[0x4c]: C.append(("pitchStart", pb["pitchCent"]))        # locked pitch was already sent by 0x15f5cc
    if not ppm[0x54]: C.append(("attack", _f(amp["attack"])))          # locked envelope values likewise
    if not ppm[0x5c]: C.append(("hold", _f(amp["hold"])))
    if not ppm[0x64]: C.append(("release_norm", _f(amp["release"])))
    v4 = s32(r32(ppm, 0x68))
    C.append(("volume", v4 if (ppm[0x6c] and v4 != EMPTY) else amp["volumeIndex"]))
    start = s32(r32(ppm, 0x30)) if ppm[0x34] else pb["startSample"]
    st0 = start if start > 0 else 0
    C.append(("start", st0))
    ln = s32(r32(ppm, 0x38)) if ppm[0x3c] else pb["lengthSample"]
    mx = s32(r32(ppm, 0x74))
    end = s32(start + ln)
    if mx <= end: end = mx
    C.append(("end", end))
    if ppm[0x44]:
        if end < 0x80: loop = start
        else:
            loop = s32(r32(ppm, 0x40))
            if s32(end - 0x80) < loop: loop = s32(end - 0x80)
    else:
        loop = pb["loopStartSample"]
    xf = _vcvt_s32_f64(240000.0 / pb["bpm"])
    if (not pb["bLoop"]) or start != loop or s32(end - st0) < xf:
        C.append(("xfade", 0))
    else:
        C.append(("xfade", _vcvt_s32_f64((((60000.0 / tempo) * stk) * 44100.0) * 0.001) if tempo > 0.0 else 0))
    le = s32(start + s32(end - loop))
    if mx <= le: le = mx
    if le < 0x80: le = 0x80
    C.append(("loop", (loop, le)))
    C.append(("bLoop", pb["bLoop"])); C.append(("bReverse", pb["bReverse"]))
    if ppm[0x2ba] == 0 and ppm[0x2bb] == 0:
        C.append(("voiceStart", off)); C.append(("ampTrigger", (off, 1)))
