# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""SP-16 1.60 step trigger types (StepData +8) — independent model of what each type does at each consumer (own code,
cycle 009 / H009).

Pure Python: struct + math + our own models (stepdata.py for lock fields, paramlocks.py for the lock-value writes that the
type does not change). It contains no firmware bytes and reads no emulator state; receiver objects are byte buffers that the
caller initialises with the same fixture it gives the emulator.

Valid types (checkValidity 0x3546d8, mask 0x9f01): 0, 8, 9, 10, 11, 12, 15. Every consumer tests the type in one of these ways
(1.60 addresses):
  processStep 0x19412c         t == 0 (clear the track's retrigger record); bit 4 (`lsl #0x1d` -> start/own a retrigger record)
  dispatcher 0x199ae0          no test; passes t verbatim, except 8 to the FX managers when the track is muted
  PPM latch s3 0x1565f8        stores t (+0x2c4)
  PPM apply 0x15f5cc           t == 0 (release); bit 8 (apply locked pitch/attack/hold/release); bit 4 (voice start 0x15edec);
                               bit 1 and not bit 4 and AmpEnvelopeData bRetriggerMode (+0x46): envelope-only retrigger
  LfoProcessor s2 0x13163c     bit 2 gate, then t == 15 (Full Trigger) / t == 11 (Full & Half); +0x14c = (t == 15)
  MIDI formatter s2 0x14bdf4   t == 0 (note-off request +0x92); t != 15 (no note +0x94 = 1); t == 15 (note)
  InsertFxParameterManager s2 0x1263f4   t == 11 or 15 -> processor slot 54 (Ducker trigger etc.); always +0x86 = 1, +0x88
  TrackUnit s2 0x1c7a68        no test (clears the three useAlt bytes for every type)
"""
import math
import struct
import stepdata as SD
import paramlocks as PL

VALID = (0, 8, 9, 10, 11, 12, 15)
EMPTY = SD.EMPTY
B_PARAM, B_VOICE, B_LFOGATE, B_ENV = 8, 4, 2, 1

# type -> (label, label status, evidence)
NAMES = {
    15: ("FULL", "likely", "LFO 'Full Trigger' fires only on 15; default/ctor type; UI colour/LED/edit index 0"),
    11: ("HALF", "likely", "LFO 'Full & Half Trigger' adds 11; FX managers trigger on 11/15; UI index 1"),
    8: ("PARAM (lock-only)", "likely", "realtime holdParameters/resetParameters build 8; mute substitution; UI index 2"),
    0: ("RELEASE / note-off", "likely", "built by RealtimeTriggerHandler::stopSound and the MIDI note-off path; PPM -> release"),
    12: ("unnamed: voice start without LFO/FX trigger", "guess", "no producer, no UI name"),
    10: ("unnamed: = PARAM at every consumer", "guess", "no producer, no UI name"),
    9: ("unnamed: PARAM + envelope-only retrigger", "guess", "no producer, no UI name"),
}


def r32(b, o): return struct.unpack_from("<I", b, o)[0]
def w32(b, o, v): struct.pack_into("<I", b, o, v & 0xffffffff)
def s32(v): return SD.s32(v)
def rdd(b, o): return struct.unpack_from("<d", b, o)[0]
def wrd(b, o, v): struct.pack_into("<d", b, o, v)


# =========================================================================================================== receivers
def lfo_trigger(lfo, offset, t):
    """LfoProcessor slot 2 body 0x13163c on the LfoProcessor base (sub-object +0x90 minus 0x90).
    +0xc4 = trigger mode (0 / 2 select the retrigger cell +0x118 / +0x120; other values never retrigger),
    +0xc8 = trigger-on (0 'Full Trigger': only 15; 1 'Full & Half Trigger': 15 and 11; other: none)."""
    w32(lfo, 0x114, offset)
    full = (t == 15)
    if t & B_LFOGATE:
        mode, on = s32(r32(lfo, 0xc4)), s32(r32(lfo, 0xc8))
        fire = (on == 0 and full) or (on == 1 and (full or t == 11))
        if fire and mode == 0:
            lfo[0x118] = 1; w32(lfo, 0x114, offset + 0x2c)
        elif fire and mode == 2:
            lfo[0x120] = 1
    lfo[0x14c] = 1 if full else 0                 # full-trigger notification flag, every mode
    if lfo[0x111] == 0: lfo[0x110] = 1


def mtof_trigger(m, t, calls):
    """MidiTrackOutputFormatter slot 2 0x14bdf4."""
    if t == 0:
        m[0x94] = 0; m[0x92] = 1; return          # note-off request (read by 0x14c3f8 @0x14c474)
    if t != 15:
        m[0x94] = 1; return                       # no note for this step (0x14c584 consumes it)
    if m[0x91]:
        m[0x91] = 0; m[0x94] = 0
    else:
        m[0x94] = 0; calls.append(("note_defaults", None))
    if m[0x90]: m[0x90] = 0
    else: m[0x1ec:0x1ec + 0xa4] = m[0x290:0x290 + 0xa4]


def ifpm_trigger(mgr, unit, offset, t, calls):
    """InsertFxParameterManager slot 2 0x1263f4 (t is already 8 when the track is muted)."""
    if t in (11, 15):
        calls.append(("fx54", unit, offset, t))   # processor (+0x1c) slot 54: TriggerTable_set etc. (E-F197)
    w32(mgr, 0x88, offset); mgr[0x86] = 1


def tu_trigger(R):
    """TrackUnit slot 2 0x1c7a68: the type is not read."""
    for st in (R["tu_vol"], R["tu_pan"], R["tu_send"]): st[0] = 0


def ppm_latch(ppm, pu, offset, t, stk):
    """PlayerParameterManager slot 3 0x1565f8: latch only."""
    w32(ppm, 0x2c8, stk[0]); w32(ppm, 0x2cc, stk[1]); w32(ppm, 0x2c4, t); w32(ppm, 0x2c0, offset)
    pu[0x149] = 1


# =========================================================================================================== dispatcher
def dispatch(sd, ttrack, offset, stk, R, data, muted, T):
    """0x199ae0 for one step: lock forwarding (laws of F036-F038, via paramlocks helpers) in the dispatcher's order, plus the
    type-dependent trigger calls. R: model buffers {ppm, pu, lfo, tu_pan, tu_vol, tu_send, mtof, fx0, fx1}.
    Returns the ordered list of recorded side calls (note_defaults, FX lock calls, FX slot-54 calls)."""
    calls = []
    t = struct.unpack_from("<i", sd, 8)[0]
    gi = lambda k: SD.get_index(sd, k, PL.COMP) & 0xffffffff
    gf = lambda k: SD.get_float(sd, k)
    NEG = SD.f32_bits(-32768.0)
    if ttrack == 0:
        for k in (5, 6, 7):
            f = gf(k)
            if f != NEG: PL._ppm_float(R["ppm"], k, f)
    f = gf(8)
    if f != NEG: PL._lfo_param(R["lfo"], 8, f, offset, True)
    v = gi(9)
    if s32(v) != EMPTY: PL._lfo_param(R["lfo"], 9, v, offset, False)
    lfo_trigger(R["lfo"], offset, t)
    if ttrack == 2:
        for k in (0x85, 0x87, 0x8d, 0x8e, 0x8f, 0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0x96, 0x80, 0x81, 0x82, 0x83, 0x84):
            v = gi(k)
            if s32(v) != EMPTY: PL._mtof_param(R["mtof"], (k - 0x100) & 0xffffffff, v, data)
        mtof_trigger(R["mtof"], t, calls)
        return calls
    for unit in (0, 1):
        for j in range(6):
            idx = struct.unpack_from("<b", sd, 0x68 + 0x18 * unit + 4 * j)[0]
            if idx == -1: continue
            fb = SD.fx_get_float(sd, unit, idx, T)
            if SD.bits_f32(fb) != -32768.0: calls.append(("fxlock", unit, offset, idx & 0xffffffff, fb))
        ifpm_trigger(R["fx%d" % unit], unit, offset, 8 if muted else t, calls)
    if ttrack == 0:
        for k in (0, 1, 2, 3):
            v = gi(k)
            if s32(v) != EMPTY: PL._ppm_int(R["ppm"], k, v)
        PL._ppm_int(R["ppm"], 4, gi(4))
        ppm_latch(R["ppm"], R["pu"], offset, t, stk)
    tu_trigger(R)
    for k, st in ((13, R["tu_vol"]), (14, R["tu_pan"]), (15, R["tu_send"])):
        v = gi(k)
        if s32(v) != EMPTY: PL._clamp_struct(st, v, offset)
    return calls


# =========================================================================================================== PPM apply
def ppm_apply(ppm, pb, amp, tempo):
    """0x15f5cc (PPM+0x7c == 0): which PlayerUnit setters a latched type calls. Argument values of the FULL voice start come
    from paramlocks._voice_start (lock/sample laws, F037); everything that depends on the type is decided here."""
    C = []
    t = r32(ppm, 0x2c4); off = r32(ppm, 0x2c0)
    stk = struct.unpack("<d", bytes(ppm[0x2c8:0x2d0]))[0]
    if t == 0:                                    # release: PlayerUnit 0x16392c(off, 1); clear every lock flag
        C.append(("release", (off, 1)))
        for o in (0x4c, 0x54, 0x5c, 0x64, 0x34, 0x3c, 0x44, 0x6c): ppm[o] = 0
        return C
    C.append(("tempo", tempo))
    param, voice, env = bool(t & B_PARAM), bool(t & B_VOICE), bool(t & B_ENV)
    sent_pitch = sent_env = False
    if param:
        if ppm[0x4c]:
            sent_pitch = True
            C.append(("pitchStart" if voice else "pitchChange", s32(r32(ppm, 0x48))))
        for flag, val, nm in ((0x54, 0x50, "attack"), (0x5c, 0x58, "hold"), (0x64, 0x60, "release_norm")):
            if ppm[flag]: sent_env = True; C.append((nm, r32(ppm, val)))
    if voice:
        PL._voice_start(ppm, pb, amp, tempo, off, stk, C)
    elif env and amp["bRetriggerMode"]:          # envelope-only retrigger at the offset, sample position kept
        for flag, nm, k in ((0x54, "attack", "attack"), (0x5c, "hold", "hold"), (0x64, "release_norm", "release")):
            if not ppm[flag]: C.append((nm, PL._f(amp[k])))
        v4 = s32(r32(ppm, 0x68))
        C.append(("volume", v4 if (ppm[0x6c] and v4 != EMPTY) else amp["volumeIndex"]))
        C.append(("ampTrigger", (off, 0)))
    if sent_pitch: ppm[0x4c] = 0
    if sent_env:
        for o in (0x54, 0x5c, 0x64): ppm[o] = 0
    if voice:
        for o in (0x34, 0x3c, 0x44): ppm[o] = 0
    ppm[0x6c] = 0
    return C


# =========================================================================================================== processStep
REC = 0x290            # retrigger record of track t: +0x290+0x18t {double interval, double time, int count, int kind}
LAST = 0x410           # +0x410+0x98t: copy of the track's last step with (flags & 4) == 0 (source of retrigger repeats)
RT = 0xd90             # +0xd90+0xa0t: copy of the last bit-4 step (+0x98 int, +0x9c byte); +0xe28+0xa0t = its flags


def process_step(S, sd, offset, flags, cfg):
    """Sequencer::processStep 0x19412c on the stopped path (isPlaying = 0) with lock 12 empty and the realtime dedupe bypassed
    (byte +0xe2c+0xa0t set). S: dict of Sequencer byte ranges {'rec','last','rt','rtflags','vec','w17d0','w1810'} for the
    step's track (model input = the bytes before the call). cfg: tempo (+0x278), fs (+0x248), pos (+0x268), len (+0x230),
    count_default (SequencerData +0x24), speed (SequencerData +0x28, u32 lo | hi << 16), track.
    Returns True when the dispatcher is called (always, on this domain)."""
    t = struct.unpack_from("<i", sd, 8)[0]
    rec = S["rec"]
    if t == 0:
        wrd(rec, 0, 0.0); wrd(rec, 8, 0.0); w32(rec, 0x10, 0); w32(rec, 0x14, 0xffffffff)
        return True
    c = s32(SD.get_index(sd, 11, PL.COMP))
    if c == EMPTY: c = s32(cfg["count_default"])
    voice = bool(t & B_VOICE)
    if voice:
        if not (flags & 4):
            kind = 6 if not (flags & 1) else 7
            wrd(rec, 0, 0.0); wrd(rec, 8, 0.0); w32(rec, 0x10, 0); w32(rec, 0x14, kind)
            S["rt"][0:0x98] = sd
            w32(S["rtflags"], 0, flags)
        if cfg["track"] not in S["vec"]: S["vec"].append(cfg["track"])
        w32(S["w17d0"], 0, flags); w32(S["w1810"], 0, 0)
    elif s32(r32(rec, 0x10)) > 0:
        w32(rec, 0x10, c)                          # a non-voice step re-arms a running retrigger's count
    sp = cfg["speed"] & 0xffffffff
    interval = 1.0 if (sp >> 16) == 0 else float(sp & 0xffff) / float(sp >> 16)
    wrd(rec, 0, interval)                          # every non-zero type refreshes the interval
    if c > 1 and voice:
        x = (float(s32(offset)) / ((60.0 / cfg["tempo"]) * cfg["fs"])) + cfg["pos"]
        tm = math.fmod(x + interval, cfg["len"])
        if tm < 0: tm = cfg["len"] + tm
        wrd(rec, 8, tm); w32(rec, 0x10, c - 1)
    if not (flags & 4):
        S["last"][0:0x98] = sd
    return True


# =========================================================================================================== summary
def effects(t, track_type=0, muted=False, lfo_mode=0, lfo_on=1, retrig_mode=False):
    """Per-type summary used for the SC4 table (derived from the functions above, no emulator state)."""
    return {
        "retrigger_record": "clear" if t == 0 else ("start (repeats typed 15)" if t & B_VOICE else "re-arm count if running"),
        "last_step_copy": t != 0,
        "ppm": ("release" if t == 0 else
                ("voice start (sample position reset, amp env trigger)" if t & B_VOICE else
                 ("envelope retrigger (bRetriggerMode)" if (t & B_ENV) and retrig_mode else "locks only"))) if track_type == 0 else None,
        "ppm_locked_pitch_env": bool(t & B_PARAM) and track_type == 0,
        "lfo_retrigger": (t == 15 and lfo_on in (0, 1) and lfo_mode in (0, 2)) or (t == 11 and lfo_on == 1 and lfo_mode in (0, 2)),
        "lfo_full_flag": t == 15,
        "fx_trigger (duck)": track_type != 2 and not muted and t in (11, 15),
        "midi": ("note-off request" if t == 0 else ("note" if t == 15 else "no note")) if track_type == 2 else None,
        "trackunit_useAlt_clear": track_type != 2,
    }
