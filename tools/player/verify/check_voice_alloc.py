# SP-16 firmware research, tools/player/verify. Own code (MIT, see LICENSE at the repository root); no firmware bytes.
"""Check tools/player/voice_alloc.py (A-H022: one PlayerUnit per sample track, no shared voice pool, and a FULL trigger
landing while the track's 44-sample close is running) against the real 1.60 routines.

S  static, recomputed from your app: the track build loop (buildMultiTrackUnit 0x1bc7c8, bound sys+0x210 = 16 from
   `mov r6, #0x10` @0x571404 copied to sys+0x204.. by 0x1b8198), constructTrack 0x1bacec builds one PlayerUnit (ctor
   0x162f10 @0x1bb56c) and its PPM (0x15bea0 @0x1bb5a0) on every return path (CFG walk; control: a skippable store),
   the only direct callers of the PlayerUnit / TimeStretchManager / Amplifier ctors, the PlayerUnit vtable stores (ctor
   + dtor only), the PPM's 16 readers (0xbde18 in a k < 16 loop), and a callee walk from the trigger/render roots that
   must reach the choke resolver 0x1c3d38 (positive control) and none of those constructors.
E1 emulation, 4 real PlayerUnits on one emulator (tools/player/verify/multitrack_rig.py): fixed + random schedules,
   both render orders; every track's raw float32 output == the same track alone == voice_alloc.run_tracks; no heap
   allocation during trigger + render.
E2 emulation, one track: FULL at (b, o1) then (b+1, o2) for o1 in 10..63 and o2 around the pending start, three
   triggers within a close; raw float32 vs voice_alloc.run and voice starts at 0x166dc4 vs voice_alloc.voice_starts;
   held-out set HELDOUT frozen before its first run.
ALT alternatives that must fail: restart at gain 1, voice at own offset + 44, step recomputed, count not restarted.
--plant close43 | close45 | start43 | offset44 | boundary   (model or rule with that error) must exit 1.

Stand-ins (disclosed): reader per track (Python arrays), PlaybackData / AmpEnvelopeData switchables, tempo provider,
sys+0x5c4, PU+0xf8 task box zeroed; no TrackUnit / MultiTrackUnit / Sequencer (triggers latched through the real PPM slot
3 0x1565f8, renders through the real PlayerUnit render 0x167c00, tracks in a loop as MultiTrackUnit::processBlock
0x1c4ff8 does).  Inputs: your own 1.60 EP085_Main_R (SP16_APP) and SP16_LIBDIR.  Nothing written unless --out FILE.
Run from the repository root:
  SP16_APP=... SP16_LIBDIR=... .venv/bin/python tools/player/verify/check_voice_alloc.py [--plant P] [--out F]
"""
import argparse, hashlib, json, os, random, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
sys.dont_write_bytecode = True
import multitrack_rig as R                                     # noqa: E402  (installs darwin_ctr_fix via H011)
import check_double_step0 as CD                                # noqa: E402  (shapes, env_of)
import voice_alloc as VA                                       # noqa: E402
import sp16img                                                 # noqa: E402

B, NBLK = 3, 8
FAILS = []
PLANTS = {"close43": ({"close_len": 43}, None), "close45": ({"close_len": 45}, None), "start43": ({"copy_shift": -1}, None),
          "offset44": ({"start_o_plus44": True}, "offset_honoured"), "boundary": (None, "boundary_closing")}
ALTS = {"restart_gain1": {"restart_gain1": True}, "start_o_plus44": {"start_o_plus44": True},
        "step_recomputed": {"step_recompute": True}, "count_not_restarted": {"no_restart": True}}


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ static
S_INS = {
    0x571404: "mov r6, #0x10", 0x571480: "str r6, [sp, #0x64]", 0x5714b4: "bl #0x1c2cac", 0x1c2ce4: "bl #0x1b8198",
    0x1b81c4: "mov r2, #0x60", 0x1b81c8: "add r0, r4, #0x204", 0x1b81e0: "bl #0x1078c",
    0x1bc7ec: "ldr r3, [r4, #0x210]", 0x1bc808: "bl #0x1bacec", 0x1bc87c: "add r6, r6, #1", 0x1bc880: "bl #0x1c4390",
    0x1bc884: "ldr r3, [r4, #0x210]", 0x1bc888: "cmp r3, r6", 0x1bc88c: "bgt #0x1bc800",
    0x1b6db8: "ldr r3, [r3, #0xdc]", 0x1bb55c: "mov r0, #0x1f0", 0x1bb56c: "bl #0x162f10", 0x1bb5a0: "bl #0x15bea0",
    0x1630ac: "bl #0xdeb68", 0x1630b0: "str r5, [r4, #0xfc]", 0x1630c0: "bl #0xc84e8", 0x162f38: "str r3, [r4]",
    0x15c29c: "cmp r6, #0x10", 0x15c2b0: "add r5, r5, #0x20", 0x15c2bc: "bl #0xbde18", 0x15c2c8: "str r0, [r5, #0xc8]",
    0xbde30: "bl #0x102e8", 0xbde3c: "bl #0xc1354", 0x1604f8: "bl #0x1633c8", 0x163494: "str r6, [r4, #0xf4]",
    0x1c5040: "ldr r8, [r4, #0xa4]", 0x1c52e4: "cmp r5, r8", 0x1c5a98: "cmp r5, r8",
}
CTORS = {0x162f10: {0x1bb56c}, 0xdeb68: {0x1630ac}, 0xc84e8: {0x1630c0}, 0x1bacec: {0x1bc808}, 0x15bea0: {0x1bb5a0}}
ROOTS = [0x191218, 0x19412c, 0x199ae0, 0x1565f8, 0x167c00, 0x1c4ff8, 0x1ca58c, 0x16a4b4, 0x16b768]
VIRT = {0x199ae0: [0x1565f8], 0x1c4ff8: [0x1ca58c], 0x1ca58c: [0x167c00], 0x16a4b4: [0x16b768]}


def static(im):
    print("== S static (%d instruction assertions)" % len(S_INS))
    bad = []
    for a, want in sorted(S_INS.items()):
        i = im.disasm(a, a + 4); got = ("%s %s" % (i[0].mnemonic, i[0].op_str)) if i else None
        if got != want: bad.append((hex(a), got, want))
    for b in bad: print("    mismatch", b)
    check(not bad, "S: build loop / constructTrack / ctor / reader / MultiTrackUnit loop assertions, %d mismatches" % len(bad))
    check(im.u32(0x863e7c) == 0x1bc8d4, "S: HexaTrackAudioSystem vtable word 0x863e7c (slot 55) = graph build 0x1bc8d4")
    calls = im.direct_calls(); plt = im.plt()
    for f, want in CTORS.items():
        got = {a for a, t, k in calls if t == f and k in ("bl", "blx", "b")}
        check(got == want, "S: direct callers of %s = %s (expected %s)" % (hex(f), sorted(map(hex, got)), sorted(map(hex, want))))
    lits = sp16img.const_sites(im, [0x84a788, 0x162f10, 0xdeb68, 0xbde18])
    check(sorted(a for _, a in lits[0x84a788]) == [0x161118, 0x16320c] and not lits[0x162f10] and not lits[0xdeb68],
          "S: PlayerUnit vtable 0x84a788 literals only at 0x16320c (ctor, control) and 0x161118 (dtor 0x161054); "
          "ctor addresses never taken as data")
    # constructTrack CFG: every return passes 0x1bb56c, once
    F0, F1 = im.func_of(0x1bacec); ins = {i.address: i for i in im.disasm(F0, F1)}
    NORET = {a for a, n in plt.items() if n in ("__cxa_throw", "__cxa_end_cleanup", "abort", "__cxa_rethrow")}

    def succ(a):
        i = ins[a]; m = i.mnemonic; t = re.match(r"#(0x[0-9a-f]+)$", i.op_str)
        if (m.startswith("pop") and "pc" in i.op_str) or (m == "bx" and i.op_str == "lr"): return [], True
        if m.startswith("bl"): return ([] if t and int(t.group(1), 16) in NORET else [a + 4]), False
        if m.startswith("b") and t and not m.startswith("bic"):
            return [int(t.group(1), 16)] + ([a + 4] if m != "b" else []), False
        return [a + 4], False

    def reach(start, avoid):
        seen = set(); st = [start]; rets = 0; hit = False
        while st:
            a = st.pop()
            if a not in ins: continue
            if a == avoid: hit = True; continue
            if a in seen: continue
            seen.add(a); s, r = succ(a); rets += r; st += s
        return rets, hit
    r_all, _ = reach(F0, None); r_av, _ = reach(F0, 0x1bb56c); r_ctl, _ = reach(F0, 0x1bae14); _, again = reach(0x1bb570, 0x1bb56c)
    check(r_all > 0 and r_av == 0 and r_ctl > 0 and not again,
          "S: constructTrack 0x1bacec: %d return(s); none reachable avoiding the PlayerUnit ctor call 0x1bb56c (control "
          "0x1bae14 avoidable: %d); the call is not in a loop: %s" % (r_all, r_ctl, not again))
    # callee walk from trigger/render roots
    callees = {}
    for a, t, k in calls:
        f0, f1 = im.func_of(a)
        if f0 is None or (k == "b" and f0 <= t < f1) or t in plt: continue
        callees.setdefault(f0, set()).add(t)
    seen = set(); fr = [(r, 0) for r in ROOTS]
    while fr:
        f, d = fr.pop(0)
        if f in seen: continue
        seen.add(f)
        if d < 5:
            for t in sorted(callees.get(f, ())) + VIRT.get(f, []):
                ff = im.func_of(t)[0]
                if ff is not None: fr.append((ff, d + 1))
    bad = [hex(c) for c in (0x162f10, 0x15bea0, 0xdeb68, 0xc84e8, 0xbde18, 0xc1354, 0x1bacec, 0x1bc7c8) if c in seen]
    check(0x1c3d38 in seen and not bad, "S: callee walk (depth 5, %d functions) from trigger/render roots reaches the choke "
          "resolver 0x1c3d38 (control) and no PlayerUnit/PPM/manager/Amplifier/reader constructor (%s)" % (len(seen), bad))
    return {"mismatches": bad}


# ------------------------------------------------------------------------------------------------ emulation
FIXED = [{0: [(0, 15)], 3: [(17, 15)], 5: [(40, 15)], 6: [(10, 15)]},
         {0: [(0, 15)], 3: [(17, 15)], 4: [(63, 15)]},
         {1: [(5, 15)], 3: [(17, 15), (50, 15)], 7: [(0, 15)]},
         {0: [(0, 15)], 2: [(30, 15)], 3: [(17, 15)], 6: [(10, 15)]}]


def rand_scheds(seed, K=4, nblk=10):
    rnd = random.Random(seed); out = []
    for k in range(K):
        s = {}
        for b in range(nblk):
            if b == 0 or rnd.random() < 0.45:
                s[b] = sorted([(rnd.choice([0, 0, 17, rnd.randrange(64)]), 15) for _ in range(rnd.choice([1, 1, 1, 2]))])
        out.append(s)
    return out


def e1(C, alt):
    print("== E1 four real PlayerUnits on one emulator")
    sh = (CD.shapes(5), CD.shapes(20), CD.shapes(777))
    tr = [dict(x=sh[1]["kick"], cents=0, env=CD.env_of(100)), dict(x=sh[0]["noise"], cents=-700, env=CD.env_of(60)),
          dict(x=sh[1]["soft"], cents=1200, env=CD.env_of(127)), dict(x=sh[2]["kick"], cents=-2400, env=CD.env_of(30, 0.0, 300))]
    mr = R.MultiRig(4)
    for k, t in enumerate(tr): mr.tracks[k].set_env(t["env"], t["cents"], *t["x"])
    mr.snapshot("case")
    n = ok_solo = ok_model = 0; allocs = set()
    for sc in [FIXED, rand_scheds(20261217), rand_scheds(4242)]:
        model = VA.run_tracks(C, tr, sc, 10, alt)
        for order in ([0, 1, 2, 3], [3, 2, 1, 0]):
            mr.restore("case"); multi, na = mr.run(sc, 10, order=order); allocs.add(na)
            for k in range(4):
                mr.restore("case"); solo, _ = mr.run(sc, 10, active=[k])
                n += 1; ok_solo += multi[k] == solo[k]; ok_model += multi[k] == model[k]
    check(ok_solo == n, "E1: each track with all four sounding == the same track alone, raw float32: %d/%d" % (ok_solo, n))
    check(ok_model == n, "E1: == voice_alloc.run_tracks: %d/%d" % (ok_model, n))
    check(allocs == {0}, "E1: heap allocations during trigger + render: %s" % sorted(allocs))
    return dict(runs=n, solo=ok_solo, model=ok_model)


def e2_scheds():
    S = []
    for o1 in (10, 19, 20, 21, 30, 40, 63):
        for o2 in sorted(set(x for x in (0, 5, o1 - 21, o1 - 20, o1 - 19, 43, 44, 50, 63) if 0 <= x < 64)):
            S.append({0: [(0, 15)], B: [(o1, 15)], B + 1: [(o2, 15)]})
    for o1, o2, o3 in ((40, 5, 30), (30, 15, 2), (21, 0, 63)):
        S.append({0: [(0, 15)], B: [(o1, 15)], B + 1: [(o2, 15), (o3, 15)]})
    for o1, o2, o3 in ((40, 10, 5), (63, 63, 0), (25, 30, 44), (21, 2, 1)):
        S.append({0: [(0, 15)], B: [(o1, 15)], B + 1: [(o2, 15)], B + 2: [(o3, 15)]})
    S.append({B: [(50, 15)], B + 1: [(10, 15)]})
    return S


HELDOUT = [({0: [(0, 15)], B: [(46, 15)], B + 1: [(9, 15)]}, dict(shape="soft", seed=99, cents=-350, vol=80, attack=0.0, start=0)),
           ({0: [(0, 15)], B: [(20, 15)], B + 1: [(31, 15)]}, dict(shape="noise", seed=99, cents=250, vol=110, attack=0.0, start=120)),
           ({0: [(0, 15)], B: [(59, 15)], B + 1: [(58, 15)], B + 2: [(14, 15)]}, dict(shape="kick", seed=99, cents=-1900, vol=64, attack=0.0, start=0)),
           ({0: [(0, 15)], B: [(28, 15), (35, 15)], B + 1: [(1, 15)]}, dict(shape="noise", seed=99, cents=0, vol=100, attack=0.3, start=0)),
           ({0: [(0, 15)], B: [(18, 15)], B + 1: [(2, 15)]}, dict(shape="soft", seed=99, cents=700, vol=40, attack=0.0, start=0)),
           ({B: [(24, 15)], B + 1: [(60, 15)], B + 2: [(60, 15)]}, dict(shape="kick", seed=99, cents=-120, vol=127, attack=0.0, start=0))]


def e2(C, alt, rule_alt, with_alts):
    S = e2_scheds(); cfgs = [dict(shape=s, seed=20, cents=c, vol=100, attack=0.0, start=0) for s in ("kick", "noise") for c in (0, -2400, 1200)]
    print("== E2 FULL during a close: %d schedules x %d configs + %d held-out (list %s)" % (
        len(S), len(cfgs), len(HELDOUT), hashlib.sha256(json.dumps(HELDOUT, sort_keys=True, default=str).encode()).hexdigest()[:16]))
    mr = R.MultiRig(1); mr.snapshot("pristine")
    close_len = mr.e.u32(mr.tracks[0].amp + 0x130)
    check(close_len == VA.CLOSE, "E2: rig Amplifier +0x130 = %d (model CLOSE %d)" % (close_len, VA.CLOSE))
    cases = [(sd, cf, False) for cf in cfgs for sd in S] + [(sd, cf, True) for sd, cf in HELDOUT]
    shp = {}; res = {"dev": [0, 0, 0], "ho": [0, 0, 0]}; aok = {k: 0 for k in ALTS}; cur = None
    for sd, cf, ho in cases:
        if cf["seed"] not in shp: shp[cf["seed"]] = CD.shapes(cf["seed"])
        xL, xR = shp[cf["seed"]][cf["shape"]]; env = CD.env_of(cf["vol"], cf["attack"], cf["start"])
        if cur != json.dumps(cf, sort_keys=True):
            mr.restore("pristine"); mr.tracks[0].set_env(env, cf["cents"], xL, xR); mr.snapshot("case"); cur = json.dumps(cf, sort_keys=True)
        mr.restore("case"); out, _ = mr.run([sd], NBLK); raw = out[0]
        vs = [tuple(v) for v in mr.tracks[0].vstarts]
        r = res["ho" if ho else "dev"]; r[0] += 1
        r[1] += raw == VA.run(C, env, xL, xR, cf["cents"], sd, NBLK, alt)
        r[2] += vs == VA.voice_starts(sd, alt=rule_alt)
        if with_alts and not ho:
            for an, al in ALTS.items(): aok[an] += raw == VA.run(C, env, xL, xR, cf["cents"], sd, NBLK, al)
    for key, lab in (("dev", "development"), ("ho", "held-out")):
        n, ok, vok = res[key]
        check(ok == n, "E2 %s: raw float32 vs voice_alloc.run %d/%d" % (lab, ok, n))
        check(vok == n, "E2 %s: voice starts at 0x166dc4 == voice_alloc.voice_starts %d/%d" % (lab, vok, n))
    if with_alts:
        n = res["dev"][0]
        for an in ALTS: check(aok[an] < n, "ALT %s fails: %d/%d runs differ" % (an, n - aok[an], n))
    return dict(res=res, alts=aok)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--plant", choices=sorted(PLANTS)); ap.add_argument("--out")
    a = ap.parse_args(); t0 = time.time()
    app = os.environ.get("SP16_APP")
    im = sp16img.Image(app) if app else sp16img.Image()
    print("app sha256 %s" % hashlib.sha256(im.data).hexdigest())
    rep = {"static": static(im)}
    C = VA.load(app)
    alt, rule_alt = PLANTS[a.plant] if a.plant else (None, None)
    if a.plant: print("PLANT %s: model alt %s, rule alt %s" % (a.plant, alt, rule_alt))
    rep["e1"] = e1(C, alt)
    rep["e2"] = e2(C, alt, rule_alt, with_alts=a.plant is None)
    rep["fails"] = FAILS; rep["seconds"] = round(time.time() - t0, 1)
    if a.out: json.dump(rep, open(a.out, "w"), indent=1, default=str)
    print("%s (%d failures, %.0f s)" % ("PASS" if not FAILS else "FAIL", len(FAILS), time.time() - t0))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
