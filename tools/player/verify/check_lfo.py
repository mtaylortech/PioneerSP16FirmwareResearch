"""Check tools/player/lfo.py (A-H012 part 1: track LFO, player destinations) against the real 1.60 routines in emulation.

S  static: instruction / literal assertions (TrackUnit::processBlock order, LFO receivers, PPM destination table,
   PlayerUnit LFO setters, per-block pitch recompute, the speed / depth laws' literals, the Fraction table).
E1 the real LfoProcessor (ctor 0x135da0 with LfoData, prepareToPlay 0x1351ec, processBlock 0x1358b8, receivers
   0x13163c / 0x131738 / 0x131760): the value every listener receives (dest, offset, f32 bits) and the FULL-trigger
   listener calls, block by block, for every type x speed x depth x sync (2 BPMs), plus event schedules (trigger types
   15 / 11 / 8 at random offsets, depth / speed locks, BPM changes) in each trigger mode, >= 200 blocks each.
E2 player side: the real PlayerParameterManager listener (PPM+0x20 -> 0x156ca4) and PlayerUnit (H011 rig): the eight
   PlayerUnit LFO terms after every block (dest 10..13, 20..23, and a non-player destination), and for the pitch
   destination in mode 0 the per-block PU+0xc4 / +0xc8 and every Scratch engine output frame vs scratch_engine.Track
   driven with the per-block LFO ratio (several voices).
L  (part 2) the type set through the real setter mid-run for all 42 from -> to pairs (x speeds x sync), +0x169 re-init
   through 0x1315cc / 0x13160c, +0x168 re-read through 0x131598 and the scene-edit bodies with the LfoData rewritten,
   and setters queued through a task box (message thread) and run later: listener values, LFO fields +0x110..+0x169 and
   the three parameter blocks, and the oscillator state, compared every block (--dump F: states around each event).
N  (part 2) non-player listeners: TrackUnit 0x1c7a90 (+ processBlock snippet 0x1ca6f4..0x1ca80c), IFPM 0x126434
   (+ slot-10 snippet 0x129f08..0x129f38), MIDI 0x14ba30.   P (part 2) processMono 0x1025d4 called directly.
ALT alternative laws, each must fail on >= 1 case. --plant X: deliberate model error, must make the check exit != 0.
H  --frozen FILE: held-out settings whose emulated hashes were frozen before the model ran (--freeze FILE writes it).

Stand-ins (disclosed): see verify/rig/lfo_rig2.py (part 2: rand(), task box with a message
thread id, fake TrackUnit / IFPM / MIDI formatter objects) and verify/rig/lfo_rig.py (LfoData + pooled strings, tempo provider,
zeroed task box -> direct setter path, fake listeners, rand(), libm hwcap) and the H011 PlayerRig (reader, voice data,
tempo); the oscillator id is read from the emulated object. Inputs: your own 1.60 EP085_Main_R (SP16_APP), SP16_LIBDIR.

Run from the repository root:
  SP16_APP=... SP16_LIBDIR=... .venv/bin/python tools/player/verify/check_lfo.py [--quick] [--plant X]
      [--freeze F | --frozen F] [--out report.json]
"""
import argparse, hashlib, json, os, random, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(PLAYER))
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
RIGDIR = RIGDIR2 = os.path.join(HERE, "rig")                    # lfo_rig.py (part 1) and lfo_rig2.py (part 2), code only
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER, HERE, RIGDIR, RIGDIR2]
sys.dont_write_bytecode = True

import lfo as M                                                # noqa: E402
import lfo_rig2 as R2                                          # noqa: E402  (imports lfo_rig first: rand() stub)
import lfo_rig as R                                            # noqa: E402
import sp16img                                                 # noqa: E402

FAILS = []
PLANTS = {"waveidx": "type index map rotated by one", "speed1": "speed index off by one",
          "noretrig": "retrigger (type 15/11) ignored", "depthsign": "depth sign inverted",
          "bypass": "bypass passes the real destination (part-1 critic plant)",
          "wf_keep": "setWaveform keeps the counter / state (only the type changes)",
          "wf_swap": "setWaveform: Pulse25 and Pulse12 conversions swapped",
          "reinit44": "+0x169 re-init handled as a retrigger (+44 samples, event path)",
          "reread_late": "+0x168 LfoData re-read applied one block late",
          "tu_pu": "TrackUnit dest 30-32 law = PlayerUnit volume law trunc(x*127)"}


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ static
S_INS = {
    0x1ca6ec: "ldr r3, [r3, #0x14]", 0x1ca6f0: "blx r3", 0x1ca6cc: "ldr r0, [r5, #0xd4]",          # LFO processBlock
    0x1ca800: "ldr r0, [r5, #0xcc]", 0x1ca824: "blx r3",                                           # then PlayerUnit
    0x131640: "str r1, [r0, #0x114]", 0x131660: "cmp r2, #0xf", 0x13166c: "addeq r1, r1, #0x2c",   # trigger receiver
    0x131740: "streq r3, [r0, #0xf4]", 0x131768: "streq r3, [r0, #0xf0]",                          # depth / speed locks
    0x135938: "cmp r3, #1", 0x13593c: "bls #0x135cd4", 0x135d08: "vdiv.f32 s16, s15, s14",           # mean for types 0/1
    0x135964: "vcmpe.f32 s16, s15", 0x135988: "cmp r3, #2",                                         # clamp, SampleHold
    0x1359e8: "ldr ip, [ip, #8]", 0x135a14: "bne #0x135c98",
    0x156ca4: "sub r2, r1, #0xa", 0x156cb0: "cmp r2, #0xd",                                         # PPM dest table
    0x164b78: "vmul.f32 s15, s16, s15", 0x164b7c: "vcvt.s32.f32 s15, s15", 0x164b80: "vstr s15, [r4, #0xd0]",
    0x164bac: "ldr r1, [r0, #0xd0]", 0x164bb8: "add r3, r3, r1", 0x164bc0: "cmp r3, #0x960",       # 0x164b9c
    0x1673f4: "bl #0x164b9c", 0x167454: "bl #0x167ff8", 0x166ee0: "bl #0x164b9c",                   # per block / voice
    0x1334e0: "vmla.f32 s15, s16, s14", 0x1334e8: "vadd.f64 d7, d17, d16",                          # speed remap
    # part 2 (A-H012 part 2): lifecycle, setWaveform, non-player listeners
    0x1358b8: "ldrb r3, [r0, #0x168]", 0x135c5c: "add r1, r0, #0xd0", 0x135c60: "add r2, r0, #0x11c",
    0x135c64: "bl #0x135370", 0x1358d4: "ldrb r3, [r4, #0x169]", 0x135c4c: "bl #0x134fc4",
    0x1315d8: "cmp r2, #1", 0x1315dc: "cmpeq r1, #0", 0x1315e4: "cmp r3, #0", 0x1315ec: "strbeq r3, [r0, #0x169]",
    0x131614: "lsr r3, r3, #0x1f", 0x131618: "cmp r1, #0", 0x13162c: "strbne r3, [r0, #0x169]",
    0x131598: "cmp r1, r3", 0x1315a0: "strb r3, [r0, #0x168]", 0x1315b8: "strne r2, [r0, #0x114]",
    0x131bec: "ldrb r3, [r4, #0x158]", 0x134ec8: "bl #0x100b5c", 0x100b68: "cmp r3, r1",
    0x100b94: "ldrls pc, [pc, r3, lsl #2]", 0x100c18: "ldrls pc, [pc, r5, lsl #2]", 0x100bec: "str r5, [r4, #0xc]",
    0x1c7a98: "cmp r1, #0x1f", 0x1c7acc: "cmp r1, #0x20", 0x1c7ad4: "cmp r1, #0x1e", 0x1c7b24: "vsub.f64 d16, d16, d17",
    0x1c7c94: "vadd.f64 d16, d16, d17", 0x1ca72c: "bge #0x1cac38",
    0x126434: "str r1, [r0, #0x5c]", 0x126438: "str r3, [r0, #0x60]", 0x129f10: "cmp r3, #0x37",
    0x12a108: "vadd.f32 s15, s14, s15", 0x14ba38: "and r2, r2, #7", 0x14ba4c: "cmp r1, #0x2d",
}
PPM_TABLE = {10: 0x156d98, 11: 0x156da4, 12: 0x156df0, 13: 0x156e54, 20: 0x156eb8, 21: 0x156ee0, 22: 0x156f08,
             23: 0x156cf4}


def static(im, C):
    print("S static")
    for a, t in sorted(S_INS.items()):
        ins = im.disasm(a, a + 4)
        got = ("%s %s" % (ins[0].mnemonic, ins[0].op_str)) if ins else "?"
        check(got == t, "0x%x: %s" % (a, t) + ("" if got == t else " (got %s)" % got))
    for k in range(14):
        tgt = im.u32(0x156cbc + 4 * k); d = 10 + k
        check(tgt == PPM_TABLE.get(d, 0x156d58), "PPM 0x156ca4 dest %d -> 0x%x" % (d, tgt))
    check((C.k127, C.k_span, C.k_min, C.sixteenth) == (127.0, 15937.5, 62.5, 15000.0), "speed literals 127 / 15937.5 / 62.5 / 15000")
    check((C.d_pos, C.d_pct, C.d_neg, C.pct, C.k1000) == (63.0, 100.0, 1 / 64.0, 100.0, 1000.0), "depth literals 63 / 100 / 1/64")
    check((C.range_free, C.range_sync) == ((0, 128), (0, 12)), "speed ranges (0,128) / (0,12)")
    check((C.pitch_k, C.vol_k) == (2400.0, 127.0), "PU LFO scales 2400 (pitch) / 127 (volume)")
    check(C.two_pi_f == (M.TWO_PI_F, M.TWO_PI_F) and C.rand_k == 2.0 ** -31, "setWaveform 2pi f32 literals / rand scale 2^-31")
    import collections
    by = collections.defaultdict(list)
    for s_, t_, k_ in im.direct_calls():
        if t_ in (0x1025d4, 0x101bdc): by[t_].append(s_)
    check(sorted(by[0x1025d4]) == [0x135930, 0x135aa0, 0x135af0, 0x135b88],
          "processMono 0x1025d4 direct callers = LfoProcessor::processBlock only: %s" % [hex(x) for x in sorted(by[0x1025d4])])
    check(sorted(by[0x101bdc]) == [0xfe760, 0xff9fc, 0x10ce00, 0x10d2dc], "stereo process 0x101bdc callers (FX): %s" % [hex(x) for x in sorted(by[0x101bdc])])


# ------------------------------------------------------------------------------------------------ E1 processor
def model_params(d):
    p = dict(d); p["wave"] = p.pop("type"); return p


def run_case(case, plant=None, alt=None, model=True):
    """Emulate one case; returns (emulated per-block rows, model rows or None). Row: (dest, off, bits) list + trig."""
    d = dict(case["data"]); bpm = case.get("bpm", 120.0)
    r = R2.LfoRig2(data=d, bpm=bpm, rand_value=case.get("rand", 0))
    oid = r.e.u32(r.osc() + 8)
    alt = dict(alt or {})
    if plant in ("wf_keep", "wf_swap", "reinit44", "reread_late"): alt["plant"] = plant; alt[plant] = True
    if plant == "bypass": alt["bypass_dest"] = True
    if plant == "speed1": alt["speed_off_by_one"] = True
    if plant == "noretrig": alt["no_retrigger"] = True
    if plant == "depthsign": alt["depth_sign"] = True
    mp = model_params(dict(r.data0))
    if plant == "waveidx": mp["wave"] = (mp["wave"] + 1) % 7
    m = M.Lfo(C, mp, n=r.n, bpm=bpm, osc_id=oid, alt=alt) if model else None
    if m: m.rand_value = case.get("rand", 0)
    real, mod = [], []
    dumps = case.get("_dumps")
    for b in range(case["nblk"]):
        evs = case.get("ev", {}).get(b, [])
        if evs and dumps is not None: dumps.append(dict(block=b, phase="before", events=evs, **_states(r, m)))
        for ev in evs:
            k = ev[0]
            if k == "trig": r.trigger(ev[1], ev[2]); m and m.trigger(ev[1], ev[2])
            elif k == "depth": r.lock_depth(ev[1], ev[2]); m and m.lock(ev[1], 9, ev[2])
            elif k == "speed": r.lock_speed(ev[1], ev[2]); m and m.lock(ev[1], 8, M.F(ev[2]))
            elif k == "set":                                      # real setter, direct path (UI edit) or message box
                r.set(ev[1], ev[2])
                if m and not case.get("msgbox"): m.set_param("wave" if ev[1] == "type" else ev[1], M.F(ev[2]) if ev[1] == "speed" else ev[2])
            elif k == "bpm":
                r.bpm[0] = ev[1]
                if m: m.bpm = (lambda v=ev[1]: v)
            elif k == "transport": r.transport(ev[1], ev[2]); m and m.transport(ev[1], ev[2])
            elif k == "step": r.step16(ev[1]); m and m.step16(ev[1])
            elif k == "scene": r.scene_switch(ev[1], ev[2], ev[3]); m and m.scene_switch(ev[1], ev[2], ev[3])
            elif k == "ebegin": r.edit_begin(); m and m.edit_begin()
            elif k == "eend":                                     # (body, r1 scene, r2 scene)
                body, a1, a2 = ev[1], ev[2], ev[3]; cur = r.current_scene()
                r.edit_end(body, a1, a2)
                rev = {R2.EDIT_END_ALL: True, R2.EDIT_END_R2: a2 == cur, R2.EDIT_END_R1: a1 == cur,
                       R2.EDIT_END_R12: a1 == cur or a2 == cur}[body]
                m and m.edit_end(rev)
            elif k == "data":
                r.set_data(**ev[1])
                m and m.set_data(**{("wave" if kk == "type" else kk): (M.F(vv) if kk == "speed" else vv) for kk, vv in ev[1].items()})
            elif k == "msgbox": r.use_message_box()
            elif k == "runtask":                                  # the queued setter task runs (box thread)
                nm, v = ev[1], ev[2]; r.run_task(r.tasks.pop(0))
                m and m.set_param("wave" if nm == "type" else nm, M.F(v) if nm == "speed" else v)
        if evs and dumps is not None: dumps.append(dict(block=b, phase="after", **_states(r, m)))
        n0, t0 = len(r.calls), len(r.tcalls)
        r.process()
        real.append(([(dd, o, v) for (_, dd, o, v) in r.calls[n0:]], [(dd, o, v) for (_, dd, o, v) in r.tcalls[t0:]]))
        if m:
            calls, trig = m.process()
            mod.append(([(dd, o, M.bits(v)) for dd, o, v in calls],
                        [(trig[0], r.e.u32(r.lfo + 0x9c), M.bits(trig[1]))] if trig else []))
        if case.get("cmp_state") and m:                        # part 2: LFO fields + oscillator state every block
            fr, fm = r.fields(), m.fields(); so, sm = r.osc_state(), m.osc.state()
            real[-1] = real[-1] + ({k: fr[k] for k in sorted(fr)}, {"0x%x" % k: so[k] for k in sorted(sm)})
            mod[-1] = mod[-1] + ({k: fm[k] for k in sorted(fr)}, {"0x%x" % k: sm[k] for k in sorted(sm)})
        if evs and dumps is not None: dumps.append(dict(block=b, phase="after_process", **_states(r, m)))
    return real, (mod if m else None)


def _states(r, m):
    d = {"emu_fields": r.fields(), "emu_osc": {"0x%x" % k: v for k, v in r.osc_state().items()}}
    if m:
        d["model_fields"] = m.fields(); d["model_osc"] = {"0x%x" % k: v for k, v in m.osc.state().items()}
    return d


def h(rows): return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


SPEEDS = [0.0, 21 / 127.0, 64 / 127.0, 1.0]          # min, default (knee of the square law, i = 21), mid, max
DEPTHS = [0, 31, 63, -64]


def matrix(quick):
    cases = []
    for w in range(7):
        for sp in SPEEDS:
            for dp in (DEPTHS if not quick else (63, -64)):
                for sync, bpm in ((0, 120.0), (1, 90.0), (1, 140.0)):
                    cases.append(dict(name="w%d s%.3f d%d sync%d bpm%g" % (w, sp, dp, sync, bpm), bpm=bpm,
                                      data=dict(type=w, speed=sp, depth=dp, sync=sync, randoff=1234 if w == 6 else 0),
                                      nblk=200 if not quick else 120))
    return cases


def event_cases(seed, n, nblk=200):
    rnd = random.Random(seed); cases = []
    for i in range(n):
        w = rnd.randrange(7); mode = rnd.randrange(3); to = rnd.randrange(2); sync = rnd.randrange(2)
        ev = {}
        for b in range(nblk):
            if rnd.random() < 0.12:
                ev.setdefault(b, []).append(("trig", rnd.randrange(64), rnd.choice([15, 15, 11, 8, 12, 9, 0])))
            if rnd.random() < 0.04:
                ev.setdefault(b, []).insert(0, ("depth", rnd.randrange(64), rnd.randrange(-64, 64)))
            if rnd.random() < 0.04:
                ev.setdefault(b, []).insert(0, ("speed", rnd.randrange(64), rnd.choice([0.0, 0.3, 0.77, 1.0, rnd.random()])))
            if rnd.random() < 0.02:
                nm = rnd.choice(["speed", "depth", "offset", "sync", "mode", "trigon", "dest", "bypass"])
                v = {"speed": rnd.random(), "depth": rnd.randrange(-64, 64), "offset": rnd.randrange(100),
                     "sync": rnd.randrange(2), "mode": rnd.randrange(3), "trigon": rnd.randrange(2),
                     "dest": rnd.choice([10, 20, 30, 14]), "bypass": rnd.randrange(2)}[nm]
                ev.setdefault(b, []).insert(0, ("set", nm, v))
            if rnd.random() < 0.02: ev.setdefault(b, []).append(("bpm", rnd.choice([90.0, 120.0, 133.3, 174.0])))
            if rnd.random() < 0.01: ev.setdefault(b, []).append(("trig", 64 + rnd.randrange(80), 15))   # offset >= N
        cases.append(dict(name="ev%d w%d mode%d trigon%d sync%d" % (i, w, mode, to, sync), bpm=120.0, ev=ev, nblk=nblk,
                          data=dict(type=w, speed=rnd.random(), depth=rnd.randrange(-64, 64), offset=rnd.randrange(0, 100),
                                    mode=mode, trigon=to, sync=sync, randoff=rnd.randrange(0x2001))))
    return cases


def e1(cases, plant=None):
    bad = 0; blocks = 0
    for c in cases:
        real, mod = run_case(c, plant)
        nb = sum(1 for a, b in zip(real, mod) if a != b); blocks += len(real)
        if nb:
            bad += 1
            if bad <= 3:
                k = next(i for i, (a, b) in enumerate(zip(real, mod)) if a != b)
                print("    mismatch %s blk %d: real %s model %s" % (c["name"], k, real[k], mod[k]))
    return bad, blocks


BYPASS_CASE = dict(name="bypass toggles w2 Trigger", bpm=120.0, nblk=120, data=dict(type=2, speed=0.5, depth=40, dest=20),
                   ev={10: [("set", "bypass", 1)], 20: [("trig", 5, 15)], 33: [("trig", 60, 15)], 50: [("set", "bypass", 0)],
                       60: [("trig", 9, 15)], 70: [("set", "bypass", 1)], 90: [("trig", 0, 15)]})


# ------------------------------------------------------------------------------------------------ part 2: lifecycle
def waveform_cases(quick):
    """C1c: every from -> to type pair (42) x speeds x sync, type set through the real setter (slot 8) mid-run, >= 110
    blocks after; LFO fields and oscillator state compared every block."""
    cases = []; k = 0
    for fr in range(7):
        for to in range(7):
            if fr == to: continue
            for sp in ((0.3,) if quick else (0.3, 0.85)):
                for sync in ((0,) if quick else (0, 1)):
                    k += 1; pre = 3 + (7 * k) % 15
                    ev = {pre: [("set", "type", to)]}
                    if k % 3 == 0: ev[pre + 50] = [("trig", (5 * k) % 64, 15)]
                    cases.append(dict(name="wf %d->%d s%.2f sync%d" % (fr, to, sp, sync), bpm=120.0, nblk=pre + 110,
                                      rand=0x5bd1e995 + k, cmp_state=True, ev=ev,
                                      data=dict(type=fr, speed=sp, depth=(17 * k) % 127 - 63, offset=(11 * k) % 100,
                                                sync=sync, mode=k % 3 if k % 3 != 2 else 0, randoff=(97 * k) % 0x2001)))
    return cases


def lifecycle_cases():
    """C1c: +0x169 re-init (0x1315cc transport / 0x13160c step) and +0x168 re-read (0x131598 scene switch, scene-edit
    bodies) sequences with LfoData rewritten in between; >= 100 blocks after each event."""
    T, S = "transport", "step"
    D = lambda **kw: ("data", kw)
    c = []
    def add(name, data, ev, nblk=140, bpm=120.0):
        c.append(dict(name=name, data=data, ev=ev, nblk=nblk, bpm=bpm, cmp_state=True, rand=0x2545F491))
    # +0x169 (re-init) sequences
    add("169a start 0->1 Trigger saw", dict(type=2, speed=0.6, depth=50, offset=30), {20: [(T, 1, 0)]})
    add("169b start 0->1 Free sine", dict(type=0, speed=0.45, depth=-40, offset=70, mode=1), {20: [(T, 1, 0)]})
    add("169c start 0->1 S&H random", dict(type=6, speed=0.7, depth=63, mode=2, randoff=4000), {20: [(T, 1, 0)], 25: [("trig", 3, 15)]})
    add("169d pause/resume/stop/start", dict(type=1, speed=0.5, depth=63, offset=10),
        {10: [(T, 1, 0)], 30: [(T, 2, 0)], 40: [(T, 1, 0)], 60: [(T, 0, 0)], 80: [(T, 1, 0)]}, nblk=200)
    add("169e count-in start then step -1 -> 0", dict(type=3, speed=0.55, depth=45, sync=1),
        {10: [(T, 1, 1)], 20: [(S, -2)], 25: [(S, -1)], 30: [(S, 0)], 40: [(S, 1)]}, nblk=150)
    add("169f step 5 -> 0 (no), -1 -> 0 (yes)", dict(type=4, speed=0.8, depth=-64, offset=55),
        {10: [(S, 5)], 15: [(S, 0)], 30: [(S, -1)], 35: [(S, 0)]}, nblk=150)
    add("169g re-init with depth lock pending", dict(type=0, speed=0.35, depth=20),
        {19: [("depth", 30, -50), (T, 1, 0)], 40: [("trig", 12, 15)]})
    add("169h re-init + retrigger same block", dict(type=5, speed=0.65, depth=33, offset=5),
        {20: [(T, 1, 0), ("trig", 10, 15)]})
    add("169i re-init after BPM change sync", dict(type=1, speed=0.5, depth=63, sync=1), {15: [("bpm", 87.0)], 20: [(T, 1, 0)]}, bpm=133.0)
    add("169j re-init after a type change", dict(type=2, speed=0.4, depth=63), {10: [("set", "type", 0)], 20: [(T, 1, 0)]})
    add("169k S&H value held across re-init", dict(type=2, speed=0.55, depth=63, mode=2),
        {5: [("trig", 17, 15)], 20: [(T, 1, 0)], 60: [("trig", 40, 15)], 80: [(S, -1)], 81: [(S, 0)]}, nblk=190)
    # +0x168 (re-read) sequences, LfoData changed first
    add("168a scene switch, data changed", dict(type=2, speed=0.3, depth=50),
        {20: [D(speed=0.75, depth=-20, type=0, offset=40), ("scene", 0, 1, 23)]})
    add("168b same scene: re-read, no revert; trig later", dict(type=1, speed=0.5, depth=60),
        {20: [D(speed=0.2, depth=10, type=3), ("scene", 0, 0, 23)], 45: [("trig", 7, 15)]})
    add("168c edit begin/end (r2 = current) setter ignored in between", dict(type=0, speed=0.5, depth=63),
        {10: [("ebegin",)], 12: [("set", "speed", 0.9)], 15: [D(speed=0.1, mode=1, offset=20)], 20: [("eend", R2.EDIT_END_R2, None, 0)]})
    add("168d edit end r2 != current: re-read only; trig switches", dict(type=3, speed=0.5, depth=63),
        {10: [("ebegin",)], 15: [D(speed=0.95, type=5, trigon=1)], 20: [("eend", R2.EDIT_END_R2, None, 4)], 50: [("trig", 20, 11)]})
    add("168e edit end (unconditional) S&H + sync", dict(type=6, speed=0.5, depth=63, randoff=10),
        {15: [D(mode=2, sync=1, speed=0.6, randoff=7000)], 20: [("eend", R2.EDIT_END_ALL, None, None)], 30: [("trig", 0, 15)]})
    add("168f edit end r1|r2 (r1 matches), random offset change", dict(type=6, speed=0.8, depth=-30, randoff=100),
        {15: [D(randoff=6000, depth=50)], 20: [("eend", R2.EDIT_END_R12, 0, 3)]})
    add("168g edit end r1 no match, later scene switch; dest/bypass", dict(type=2, speed=0.5, depth=63, dest=20),
        {15: [D(dest=10, bypass=1)], 20: [("eend", R2.EDIT_END_R1, 2, None)], 40: [D(bypass=0, dest=30)], 45: [("scene", 1, 0, 50)]})
    add("168h scene switch with a speed lock pending", dict(type=1, speed=0.5, depth=63),
        {19: [("speed", 30, 0.95), D(speed=0.2), ("scene", 0, 2, 10)], 40: [("trig", 5, 15)]})
    # message-thread setter path (task box)
    c.append(dict(name="msg speed/type queued, run later", data=dict(type=2, speed=0.4, depth=63), nblk=160, msgbox=True,
                  cmp_state=True, rand=0x1F3D5B79,
                  ev={0: [("msgbox",)], 10: [("set", "speed", 0.9)], 30: [("runtask", "speed", 0.9)],
                      40: [("set", "type", 6)], 41: [("runtask", "type", 6)], 50: [("set", "depth", -10)], 52: [("runtask", "depth", -10)]}))
    return c


def lifecycle(cases, plant=None, dump=None):
    bad = 0; blocks = 0; ev_states = 0
    for c in cases:
        if dump is not None: c["_dumps"] = []
        try:
            real, mod = run_case(c, plant)
        except (ZeroDivisionError, ValueError, OverflowError) as ex:   # a (planted) model that cannot run the case
            bad += 1; print("    model raised on %s: %r" % (c["name"], ex)); continue
        blocks += len(real)
        nb = sum(1 for a, b in zip(real, mod) if a != b)
        if dump is not None:
            ev_states += len(c["_dumps"]); dump[c["name"]] = c.pop("_dumps")
        if nb:
            bad += 1
            if bad <= 3:
                k = next(i for i, (a, b) in enumerate(zip(real, mod)) if a != b)
                diff = [(i, x, y) for i, (x, y) in enumerate(zip(real[k], mod[k])) if x != y]
                det = []
                for i, x, y in diff:
                    if isinstance(x, dict): det.append({kk: (x[kk], y.get(kk)) for kk in x if x[kk] != y.get(kk)})
                    else: det.append((x, y))
                print("    mismatch %s blk %d: %s" % (c["name"], k, str(det)[:400]))
    return bad, blocks, ev_states


# ------------------------------------------------------------------------------------------------ part 2: non-player
XS = [1.0, -1.0, 0.0, -0.0, 0.5, -0.5, 1 / 128.0, -1 / 128.0, 65 / 128.0, -65 / 128.0, 0.25, -0.25, 0.75, -0.75,
      0.999, -0.999, 2 / 127.0, -2 / 127.0, 1e-9, -1e-9, 0.1, -0.7, 0.3333333, 63.5 / 127.0, -63.5 / 127.0, 0.996063]


def nonplayer(plant=None):
    """C2: the real TrackUnit (0x1c7a90 + processBlock snippet), IFPM (0x126434 + slot-10 snippet) and MIDI (0x14ba30)
    listeners with the LFO block value x; stored fields and applied values vs the model, bit-exact."""
    from emu import f2u
    print("N non-player destinations")
    out = {}
    e = R2.LfoRig2().e
    # --- TrackUnit
    tr = R2.TuRig(e)
    ms = {nm: M.tu_struct(*tr.range[nm]) for nm in tr.NAMES}
    ok = tot = 0; okc = totc = 0; edges = set()
    bases = {"fader": [(0, 0, 0), (100, 0, 0), (127, 0, 0), (30, 1, 120)], "knob": [(0, 0, 0), (64, 0, 0), (127, 1, 5)],
             "pan": [(0, 0, 0), (60, 0, 0), (-64, 0, 0), (10, 1, -60)]}
    k = 0
    for dest in (30, 31, 32, 10, 0, 29, 33):
        for x in XS:
            k += 1
            xb = f2u(x)
            tr.receive(dest, k % 64, xb); M.tu_receive(ms, dest, k % 64, M.fbits(xb), plant)
            for nm in tr.NAMES:
                got = tr.struct(nm); exp = ms[nm]
                tot += 1; good = all(got[q] == exp[q] for q in ("lfo", "term", "lo", "hi")) and (not exp["lfo"] or got["off"] == exp["off"])
                ok += good
                if not good and tot - ok <= 2: print("    TU %s dest %d x %r: %s vs %s" % (nm, dest, x, got, exp))
            if dest in M.TU_DESTS:
                v = M.F(x) * {"pan": 64, "fader": 127, "knob": 127}[M.TU_DESTS[dest]]
                if abs(v - round(v)) == 0.5: edges.add("half")
            # consumer: one base setting per call, cycling
            for nm in tr.NAMES:
                d0, lk, lv = bases[nm][k % len(bases[nm])]
                tr.set_base(nm, d0, lk, lv); ms[nm].update(default=d0, lock=lk, lockv=lv)
            calls = tr.apply()
            exp = []
            for nm in ("pan", "fader", "knob"):                      # processBlock order: +0x11c, +0x120, +0x124
                v, off = M.tu_apply(ms[nm]); exp.append((nm, v & 0xffffffff, off))
                st = tr.struct(nm)
                if st["off"] != 0: exp.append(("off-not-cleared", nm))
            totc += 1; okc += calls == exp
            if calls != exp and totc - okc <= 2: print("    TU apply dest %d x %r: %s vs %s" % (dest, x, calls, exp))
            for it in exp:
                if len(it) == 3 and it[1] in (ms[it[0]]["lo"] & 0xffffffff, ms[it[0]]["hi"] & 0xffffffff) and ms[it[0]]["lfo"]:
                    edges.add("clamp-" + it[0])
    check(ok == tot, "TU listener 0x1c7a90: three structs after each of %d calls (7 dests x %d x), %d/%d match" % (k, len(XS), ok, tot))
    check(okc == totc, "TU processBlock 0x1ca6f4: clamp(base + term) to the targets' vt+0xc, %d/%d calls match (edges %s)" % (okc, totc, sorted(edges)))
    check(tr.range == {"pan": (-64, 65), "fader": (0, 128), "knob": (0, 128)}, "TU ranges from the real getters: %s" % tr.range)
    out["tu"] = dict(listener=[ok, tot], apply=[okc, totc], ranges=tr.range)
    # --- IFPM
    ok = tot = 0; oka = tota = 0; hits = 0
    for slot in (0, 1):
        ir = R2.IfpmRig(e, slot, 0); st = {"dest": 0, "x": M.F(0.0)}
        base = [0.9, 0.05, 0.5, 0.0, 1.0, 0.33]; ir.set_base(base)
        dests = [100, 101, 104, 109, 111, 116, 131, 137, 143, 149, 153, 154, 155, 156, 99, 199, 200, 205, 216, 255, 256, 0, 20]
        for i, dest in enumerate(dests):
            for x in XS[:: (3 if i % 2 else 2)]:
                xb = f2u(x)
                ir.receive(dest, 7, xb); M.ifpm_receive(st, dest, 7, M.fbits(xb))
                tot += 1; ok += ir.stored() == (dest, M.bits(st["x"]))
                eff = C.ifpm_eff[dest - 100] if 0 <= dest - 100 <= 0x9b else 0
                for cur in (eff, (eff + 1) % 10):
                    ir.effect[0] = cur
                    got = ir.apply(); r_ = M.ifpm_apply(C, st, slot, cur, base)
                    exp = [] if r_ is None else [(r_[0], M.bits(r_[1]))]
                    tota += 1; oka += got == exp; hits += bool(exp)
                    if got != exp and tota - oka <= 2: print("    IFPM slot %d dest %d x %r cur %d: %s vs %s" % (slot, dest, x, cur, got, exp))
    check(ok == tot, "IFPM listener 0x126434: +0x5c / +0x60 after %d calls, %d match" % (tot, ok))
    check(oka == tota and hits > 0, "IFPM slot-10 snippet: param write (or none) %d/%d match (%d writes)" % (oka, tota, hits))
    out["ifpm"] = dict(listener=[ok, tot], apply=[oka, tota, hits])
    # --- MIDI
    mr = R2.MidiRig(e); st = {"cnt": 0, "dest": 0, "x": M.F(0.0)}; ok = tot = 0
    import random as _r
    rnd = _r.Random(5)
    for i in range(160):
        dest = rnd.choice(list(M.MIDI_DESTS) + [1001, 1019, 1026, 1039, 1046, 999, 0, 30])
        x = rnd.choice(XS); xb = f2u(x)
        mr.receive(dest, 3, xb); M.midi_receive(st, dest, 3, M.fbits(xb))
        got = mr.stored(); exp = dict(cnt=st["cnt"], dest=st["dest"], x=M.bits(st["x"]))
        tot += 1; ok += got == exp
        if got != exp and tot - ok <= 2: print("    MIDI call %d dest %d: %s vs %s" % (i, dest, got, exp))
    check(ok == tot, "MIDI listener 0x14ba30: +0x430/+0x434/+0x438 after each of %d calls, %d match" % (tot, ok))
    out["midi"] = [ok, tot]
    return out


# ------------------------------------------------------------------------------------------------ part 2: processMono
OSC_INIT, OSC_SETF, OSC_RESET, OSC_MONO, OSC_SMOOTH_OFF = 0x100710, 0x101090, 0x101440, 0x1025d4, 0x102cb0


def processmono(quick):
    """C3: processMono 0x1025d4 called directly on the LFO's real oscillator for every waveform, block sizes 1 / 17 /
    64 / 256 / 100, smoothing on and off, hold mode; output and state vs lfo.Osc, bit-exact."""
    from emu import f2u
    print("P processMono 0x1025d4 direct")
    ok = tot = 0; okst = 0
    for w in range(7):
        for freq in ((3.7, 0.4) if not quick else (3.7,)):
            for smooth in (1, 0):
                for hold in (False, True):
                    r = R2.LfoRig2(); e = r.e; o = r.osc()
                    m = M.Osc(C.table, e.u32(o + 8))
                    e.w32(o + 0x88, 777); m.r_off = 777
                    e.call(OSC_INIT, o, w, f2u(freq), 44100); m.init(w, freq, 44100)
                    e.call(OSC_RESET, o, f2u(0.37)); m.reset_phase(0.37)
                    e.call(OSC_SMOOTH_OFF, o, smooth); m.smooth_off = float(smooth)
                    if hold: e.call(OSC_SETF, o, 0); m.set_frequency(0.0)
                    buf = e.malloc(4 * 256)
                    for n in (1, 17, 64, 256, 100, 64):
                        e.call(OSC_MONO, o, buf, n); got = [M.fbits(u) for u in struct.unpack("<%dI" % n, e.rd(buf, 4 * n))]
                        exp = m.process_mono(n)
                        tot += 1; good = [M.bits(a) for a in got] == [M.bits(b) for b in exp]; ok += good
                        so = r.osc_state(); sm = m.state(); okst += all(so[k] == sm[k] for k in sm)
                        if not good and tot - ok <= 2:
                            i = next(j for j in range(n) if M.bits(got[j]) != M.bits(exp[j]))
                            print("    w%d f%g smooth%d hold%d n%d: [%d] %r vs %r" % (w, freq, smooth, hold, n, i, got[i], exp[i]))
    check(ok == tot, "processMono direct: %d/%d calls bit-exact (7 types x sizes 1/17/64/256/100 x smoothing x hold)" % (ok, tot))
    check(okst == tot, "processMono direct: oscillator state after each call %d/%d" % (okst, tot))
    return [ok, tot, okst]


# ------------------------------------------------------------------------------------------------ alternatives
ALTS = {"per_sample_value": "LFO value = last sample of the block (per-sample update), not the block mean / buf[off]",
        "value_first": "value = first sample for every type (no block mean)",
        "value_mean": "value = block mean for every type",
        "speed_linear": "speed remap linear in the index (62.5 + 15937.5 i/127), not square",
        "depth_after_value": "depth applied to the block value (after mean / pick), not per sample in processMono",
        "bpm_latched": "sync period ignores BPM changes until the next re-init (retrigger)"}


ALTS2 = {"wf_keep": "setWaveform keeps counter and state (only the type field changes)",
         "wf_reset": "setWaveform = full oscillator re-init at the new type (phase 0)",
         "reinit_full": "+0x169 re-init also clears the S&H output / request",
         "reinit44": "+0x169 re-init = retrigger (+44, event path)",
         "reread_late": "+0x168 re-read one block late",
         "reread_trigger": "+0x168 re-read applied only at the next trigger"}


def alternatives(cases):
    print("ALT alternative laws (each must fail)")
    for k, txt in ALTS.items():
        fails = 0
        for c in cases:
            real, mod = run_case(c, alt={k: True})
            if real != mod: fails += 1
        check(fails > 0, "ALT %s fails on %d/%d cases (%s)" % (k, fails, len(cases), txt))


# ------------------------------------------------------------------------------------------------ E2 player side
def e2(quick):
    import H011_voice_trigger as H
    import check_scratch as CSC
    import scratch_engine as SE
    from emu import f2u
    print("E2 player side (real PPM listener 0x156ca4 + PlayerUnit)")
    res = {}
    SC = SE.load(os.environ["SP16_APP"])
    for dest in ((10, 20, 11, 12, 13, 21, 22, 23, 30) if not quick else (10, 20, 30)):
        p = H.PlayerRig(); e = p.e
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(p.pu + 0xf8, box)
        p.set_env(dict(H.ENVS["E0"]))
        e.call(CSC.SETTER, p.pu, 0, 0, f2u(1.0))                     # mode 3 -> 0, cents 0
        r = R.LfoRig(e=e, data=dict(type=dest % 3, speed=0.62, depth=63 if dest != 13 else -40, dest=dest))
        r.add_listener(p.ppm + 0x20)
        oid = e.u32(r.osc() + 8)
        m = M.Lfo(C, model_params(dict(r.data0)), n=r.n, osc_id=oid)
        ok = tot = 0
        for b in range(60):
            if b in (3, 25, 40): p.dispatch(0, 15)
            r.process(); calls, _ = m.process(); p.render()
            got = {"pitch": M.s32(e.u32(p.pu + 0xd0)), "volume": M.s32(e.u32(p.pu + 0xd4))}
            for nm, off in (("attack", 0xd8), ("hold", 0xdc), ("release", 0xe0), ("start", 0xe4), ("loop", 0xe8), ("length", 0xec)):
                got[nm] = e.u32(p.pu + off)
            exp = M.ppm_receive(C, calls[0][0], calls[0][2])
            exp = {k: (v if k in ("pitch", "volume") else M.bits(v)) for k, v in exp.items()}
            tot += 1; ok += got == exp
            if got != exp and ok + 1 == tot: print("    dest %d blk %d: %s vs %s" % (dest, b, got, exp))
        check(ok == tot, "dest %d: 8 PlayerUnit LFO terms after each block, %d/%d blocks" % (dest, ok, tot))
        res["dest%d" % dest] = [ok, tot]
    # pitch destination, mode 0: per-block ratio and Scratch output frames
    for w in ((0, 2, 6, 1) if not quick else (0, 2)):
        xs = CSC.gap_noise(11 + w)
        p = H.PlayerRig(); e = p.e
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(p.pu + 0xf8, box)
        p.set_env(dict(H.ENVS["E0"]))
        e.call(CSC.SETTER, p.pu, 0, 0, f2u(1.0))
        r = R.LfoRig(e=e, data=dict(type=w, speed=0.35 if w != 6 else 0.0, depth=63, dest=10, randoff=77))
        r.add_listener(p.ppm + 0x20)
        m = M.Lfo(C, model_params(dict(r.data0)), n=r.n, osc_id=e.u32(r.osc() + 8))
        scr = e.u32(e.u32(p.pu + 0xfc) + 8); calls = []; st = {"pos": None, "cur": None}
        def upt(em, st=st, scr=scr):
            if em.r(0) == scr: st["pos"] = M.s32(em.r(1))
        def ent(em, st=st, scr=scr, calls=calls, p=p):
            if em.r(0) == scr: st["cur"] = dict(blk=p.blk, n=em.r(2), dst=em.r(1), pos=st["pos"]); calls.append(st["cur"])
            else: st["cur"] = None
        def ext(em, st=st):
            d = st["cur"]
            if d is None: return
            v = struct.unpack("<%df" % (2 * d["n"]), em.rd(d["dst"], 8 * d["n"])); d["L"] = v[0::2]; d["R"] = v[1::2]
        e.add_watch(CSC.UPT, upt); e.add_watch(CSC.SCRATCH_RENDER, ent); e.add_watch(CSC.SCRATCH_RENDER_END, ext)
        voices = {2: 0, 30: 0, 55: 0, 80: 0}; ratio_rows = []; mratio = {}
        altrows = {"latched_at_voice_start": [], "semitones": [], "ratio_pow": []}; latched = None
        for b in range(100):
            if b in voices: p.dispatch(0, 15)
            r.process(); cl, _ = m.process(); p.render()
            cents = M.pitch_cents(C, cl[0][2]); t, ra = M.pitch_ratio_lfo(C, 0, cents); mratio[b] = (t, ra)
            if b in voices: latched = ra
            if e.rd(p.pu + 0x94, 1)[0]:
                got = e.u32(p.pu + 0xc8)
                ratio_rows.append((M.s32(e.u32(p.pu + 0xc4)) == t) and (got == M.bits(ra)))
                xv = cl[0][2]
                altrows["latched_at_voice_start"].append(got == M.bits(latched))
                altrows["semitones"].append(got == M.bits(M.pitch_ratio_lfo(C, 0, int(M.F(xv * 24.0)) * 100)[1]))
                altrows["ratio_pow"].append(got == M.bits(M.F(2.0 ** (2.0 * xv))))
        nvar = len(set(mratio[b][0] for b in mratio))
        check(nvar > (2 if w == 6 else 10), "type %d pitch: the LFO moves the cents (%d distinct values in 100 blocks)" % (w, nvar))
        for k, rows in altrows.items():
            check(not all(rows), "ALT pitch %s fails (%d/%d blocks disagree)" % (k, rows.count(False), len(rows)))
        check(all(ratio_rows) and ratio_rows, "type %d pitch: PU+0xc4 / +0xc8 = clamp(0 + trunc(x*2400)) / SEMIxCENT every sounding block (%d)" % (w, len(ratio_rows)))
        # Scratch engine frames vs scratch_engine.Track with the per-block LFO ratio
        T = SE.Track(SC); T.setter(0, 0)
        exact = tot = 0; pend = None; last = None
        vb = sorted(voices)
        for i, d in enumerate(calls):
            if d["blk"] != last:
                last = d["blk"]
                T.cents, T.ratio = mratio[d["blk"]]                 # PU+0xd0 set by the LFO before this render
                if d["blk"] in voices: pend = d["blk"]
                if pend is None: T.block()
            if pend is not None:
                tail = i + 1 < len(calls) and calls[i + 1]["blk"] == d["blk"] and calls[i + 1]["pos"] == 0
                if d["pos"] == 0 and not tail: T.new_voice(0); pend = None
            L, Rr = T.render(xs, d["n"])
            k = sum(1 for a, b in zip(L, d["L"]) if struct.pack("<f", a) == struct.pack("<f", b)) + \
                sum(1 for a, b in zip(Rr, d["R"]) if struct.pack("<f", a) == struct.pack("<f", b))
            exact += k; tot += 2 * d["n"]
        check(tot > 0 and exact == tot, "type %d pitch: Scratch engine output %d/%d samples bit-exact over 4 voices" % (w, exact, tot))
        res["pitch_w%d" % w] = [exact, tot, len(ratio_rows)]
    return res


# ------------------------------------------------------------------------------------------------ main
def main():
    global C
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true"); ap.add_argument("--plant", choices=sorted(PLANTS))
    ap.add_argument("--freeze"); ap.add_argument("--frozen"); ap.add_argument("--out"); ap.add_argument("--skip-e2", action="store_true")
    ap.add_argument("--dump", help="write the LFO-field / oscillator state dumps around each lifecycle event (JSON)")
    a = ap.parse_args()
    C = M.load(os.environ["SP16_APP"])
    im = sp16img.Image(os.environ["SP16_APP"])
    held = event_cases(20261218, 8, 220) + [dict(name="held w%d" % w, bpm=101.0, nblk=220,
                                                 data=dict(type=w, speed=0.73, depth=40, sync=1, offset=71, randoff=8100))
                                            for w in (1, 4, 5, 6)]     # round 2 set (round 1 = seed 20261217, see HANDOFF)
    if a.freeze:
        rows = {c["name"]: h(run_case(c, model=False)[0]) for c in held}
        json.dump(rows, open(a.freeze, "w"), indent=1); print("frozen %d emulated held-out hashes -> %s" % (len(rows), a.freeze))
        return 0
    rep = {}
    if not a.plant:
        static(im, C)
        # the Fraction table the model derives statically = the table the real initialiser 0x6cb20 builds
        r0 = R.LfoRig()
        emu_fr = [struct.unpack_from("<HH", r0.e.rd(0xf61ffc + 4 * k, 4)) for k in range(12)]
        check([tuple(x) for x in emu_fr] == C.fractions, "Fraction table (model, static parse) = emulated .bss 0xf61ffc after 0x6cb20: %s" % C.fractions)
    print("E1 LfoProcessor value per block")
    cases = matrix(a.quick) + event_cases(7, 12 if a.quick else 60) + [BYPASS_CASE]
    bad, blocks = e1(cases, a.plant)
    check(bad == 0, "E1 %d cases (%d blocks): %d with a mismatch" % (len(cases), blocks, bad))
    rep["e1"] = dict(cases=len(cases), blocks=blocks, bad=bad, plant=a.plant)
    print("L lifecycle: setWaveform mid-run, +0x169 re-init, +0x168 re-read, message-box setters (fields + osc state every block)")
    wf = waveform_cases(a.quick); dump = {} if a.dump else None
    bad, blocks, _ = lifecycle(wf, a.plant, dump)
    check(bad == 0, "L1 type change through the real setter: %d cases (%d blocks): %d with a mismatch" % (len(wf), blocks, bad))
    lc = lifecycle_cases()
    badl, blocksl, nst = lifecycle(lc, a.plant, dump)
    check(badl == 0, "L2/L3/M re-init / re-read / message-box sequences: %d cases (%d blocks): %d with a mismatch" % (len(lc), blocksl, badl))
    rep["lifecycle"] = dict(waveform=[len(wf), blocks, bad], sequences=[len(lc), blocksl, badl])
    if dump is not None:
        json.dump(dump, open(a.dump, "w")); print("  state dumps around %d events -> %s" % (nst, a.dump))
    if not a.plant or a.plant == "tu_pu": rep["nonplayer"] = nonplayer(a.plant)
    if a.plant:
        print("plant %s (%s): %s" % (a.plant, PLANTS[a.plant], "caught" if FAILS else "NOT caught"))
        return 1 if FAILS else 0
    alternatives(event_cases(99, 8) + [c for c in matrix(True) if c["data"]["type"] in (0, 1, 2)][:12])
    print("ALT part 2 alternatives (each must fail)")
    sub = lifecycle_cases() + [c for c in waveform_cases(True)][::3]
    for k, txt in ALTS2.items():
        alt = {"plant": k} if k.startswith("wf_") else {k: True}
        fails = 0
        for c in sub:
            try:
                rr, mm = run_case(c, alt=alt); fails += rr != mm
            except (ZeroDivisionError, ValueError, OverflowError):  # the alternative cannot even run this case
                fails += 1
        check(fails > 0, "ALT %s fails on %d/%d cases (%s)" % (k, fails, len(sub), txt))
    rep["processmono"] = processmono(a.quick)
    if a.frozen:
        fz = json.load(open(a.frozen))
        for c in held:
            real, mod = run_case(c)
            check(h(real) == fz[c["name"]] and h(mod) == fz[c["name"]], "held-out %s: emulated and model hash = frozen %s" % (c["name"], fz[c["name"]][:12]))
    if not a.skip_e2: rep["e2"] = e2(a.quick)
    rep["fails"] = FAILS
    if a.out: json.dump(rep, open(a.out, "w"), indent=1)
    print("RESULT: %d failed checks" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
