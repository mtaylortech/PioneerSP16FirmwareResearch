"""check_fgpr.py (A-H004 part 2, own code, emulated-runtime): the composed FGPR model tools/player/fgpr_engine.py
against the real 1.60 mode-2 (M.TMP) FGPR, block by block from voice start, at the 0xdd380/0xdd384 output hook.

Rig: tools/player/verify/rig (A-H004 part 1 rig: real PlayerUnit / PPM / time-stretch manager / FGPR, .init_array
0x1229c run, H011 reader stand-in, N = 64, 44.1 kHz, single thread: the stretch worker threads do not run (A-F004)).
Model start state: memory images (FGPR object, inner object + its tables, *(+0x50bd8), *(+0x50c0c)) taken at the FIRST
0xdd224 entry of the voice (stand-in for modelling the ctor / voice-start reset). After that the model sees only the
sample data, the speed value pushed each block (+0x50a38 read at 0xdd224 entry) and the ratio/cents pair handed to
0xdba20 (+0x50a48 read at 0xdd380; cents from the schedule).
STAND-IN for a live pitch change (no rig control for it): the arguments of the manager pitch setter 0xdf098 (r1 f32
ratio, r2 cents; called every block) are overridden per block.

Run from the repository root:  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_fgpr.py
(about 2 minutes; NB=<blocks> sets the voice length, default 300). The start-state images are read from the emulator
at run time; nothing is loaded from disk except your own application and libraries.
Prints one line per run and a final PASS/FAIL. Failing alternatives (fixed +-seg jump, fixed segment index) and the
filter plants (table index +1, ramp step 1/(n+1), ce554 only if ratio < 1) must NOT be exact."""
import math, os, random, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(HERE, "rig"), PLAYER]
sys.dont_write_bytecode = True
import numpy as np                                   # noqa: E402
import h4_rig as R4                                  # noqa: E402  (imports H011 -> darwin_ctr_fix before any Uc)
from unicorn import arm_const as UA                  # noqa: E402
import fgpr_inner as FI                              # noqa: E402
import fgpr_output as M4                             # noqa: E402
import fgpr_engine as FE                             # noqa: E402

F = np.float32
A = 0x50000
NB = int(os.environ.get("NB", "300"))
_RIG = []
CUR = {}


def rig():
    if not _RIG:
        r = R4.Rig(); _RIG.append(r); _install(r)
    return _RIG[0]


def make_signal(name, n=44100, seed=7):
    if name == "impulse": return [1.0 if k % 2205 == 100 else 0.0 for k in range(n)]
    if name == "sine": return [0.5 * math.sin(2 * math.pi * 220.5 * k / 44100.0) for k in range(n)]
    if name == "noise":
        r = random.Random(seed); return [F(r.uniform(-0.5, 0.5)) for _ in range(n)]
    if name == "drums":                       # transient-rich: decaying noise bursts + clicks every 0.25 s
        r = random.Random(seed + 1); out = []
        for k in range(n):
            ph = k % 11025; amp = 0.9 * math.exp(-ph / 600.0) * (0.4 + 0.6 * ((k // 11025) % 3) / 2)
            out.append(F(amp * r.uniform(-1, 1) + (0.3 if ph < 3 else 0.0)))
        return out
    raise KeyError(name)


def alloc_of(e, addr):
    for a, n, k in e.allocs:
        if a <= addr < a + n: return a, n
    raise KeyError(hex(addr))


def _install(r):
    e = r.e; g = r.fgpr
    def h224(em):
        if em.r(0) != g: return
        CUR["speeds"].append(struct.unpack("<d", em.rd(g + A + 0xa38, 8))[0])
        img = CUR["img"]
        if img or r.p.blk != 0: return
        _, fn = alloc_of(e, g)
        bd8 = e.u32(g + A + 0xbd8); c0c = e.u32(g + A + 0xc0c)
        _, bn = alloc_of(e, bd8); _, cn = alloc_of(e, c0c)
        img.update(fg=e.rd(g, fn), inner=e.rd(r.inner, FI.SIZE), bd8=e.rd(bd8, bn), c0c=e.rd(c0c, cn), pos=em.r(1))
    old380 = e.watch.get(0xdd380)
    def h380(em):
        CUR["ratios"].append(struct.unpack("<d", em.rd(g + A + 0xa48, 8))[0])
        if old380: old380(em)
    def h098(em):
        if CUR.get("override"): CUR["override"](em)
    for a, h in ((0xdd224, h224), (0xdd380, h380), (0xdf098, h098)):
        if a in e.watch: e.watch[a] = h       # lib/emu add_watch adds a unicorn hook per call: replace the callback only
        else: e.add_watch(a, h)


def capture(speed, cents, sig, nb, per_block=None, override=None):
    r = rig(); src = make_signal(sig)
    CUR.clear(); CUR.update(img={}, ratios=[], speeds=[], override=override)
    R4.H.VT.src_sample = lambda j, ch: float(src[j]) if 0 <= j < len(src) else 0.0
    r.fresh(); r.tempo(120.0 * speed, 120.0); r.reverse(0)
    r.voice_mode(2, cents, nb, per_block=per_block)
    CUR["override"] = None
    fg = list(r.fg)
    assert len(CUR["ratios"]) == len(fg) == len(CUR["speeds"])
    return CUR["img"], fg, CUR["ratios"], src, CUR["speeds"]


def model_run(img, fg, ratios, src, speeds, cents):
    r = rig()
    eng = FE.Engine(r.fgpr, img["fg"], r.inner, img["inner"], img["bd8"], img["c0c"], lambda j: (F(src[j]), F(src[j])), R4.H.LEN)
    res = dict(blocks=0, frames=0, frames_eq=0, maxerr=0.0, first=None)
    pos = img["pos"]
    for k, c in enumerate(fg):
        if k > 0:
            eng.set_ratio(F(ratios[k]), cents[k]); eng.push_speed(speeds[k]); eng.sf(0x44, speeds[k])
        try:
            out, _ = eng.render(pos, c["n"])
        except Exception as ex:                                   # an unmodelled branch counts as divergence
            res["first"] = res["first"] or dict(blk=k, cause=repr(ex)); break
        for q, (l, rr) in enumerate(zip(c["L"], c["R"])):
            if struct.pack("<2f", float(out[q][0]), float(out[q][1])) == struct.pack("<2f", l, rr): res["frames_eq"] += 1
            else:
                res["maxerr"] = max(res["maxerr"], abs(float(out[q][0]) - l), abs(float(out[q][1]) - rr))
                if res["first"] is None: res["first"] = dict(blk=k, frame=q)
        res["blocks"] += 1; res["frames"] += len(c["L"])
        if k + 1 < len(fg): pos = fg[k + 1]["pos"]
    res["exact"] = res["first"] is None and res["blocks"] == len(fg)
    return res


def pitch_override(cents_of_block):
    r = rig()
    def ov(em):
        c = cents_of_block(max(r.p.blk, 0))
        if c is None: return
        em.uc.reg_write(UA.UC_ARM_REG_R1, struct.unpack("<I", struct.pack("<f", 2 ** (c / 1200.0)))[0])
        em.uc.reg_write(UA.UC_ARM_REG_R2, c)
    return ov


def main():
    ok = True
    def report(tag, res, want_exact=True):
        nonlocal ok
        good = res["exact"] == want_exact; ok &= good
        print("%-4s %-58s exact %d/%d max|err| %.3g first %s" % ("ok" if good else "BAD", tag, res["frames_eq"], res["frames"],
              res["maxerr"], res["first"] or "-"), flush=True)
    SET = [("speed2.0 c0 (t2)", 2.0, 0), ("speed0.5 c0 (t0.5, A-F024)", 0.5, 0), ("speed1.0 c+700 (t0.67 r1.5)", 1.0, 700),
           ("speed1.5 c-500 (t2.0 r0.75)", 1.5, -500), ("HELDOUT speed1.25 c-200 (t1.40 r0.89)", 1.25, -200)]
    for name, sp, ct in SET:
        for sig in ("impulse", "sine", "noise", "drums"):
            img, fg, ratios, src, speeds = capture(sp, ct, sig, NB)
            report("%s / %s" % (name, sig), model_run(img, fg, ratios, src, speeds, [ct] * NB))
            if sig == "noise" and sp in (2.0, 0.5):
                for kname, kn in (("FAILING fixed +-seg jump", dict(fixed_jump=True)), ("FAILING fixed segment idx", dict(fixed_idx=1))):
                    FI.KN.update(kn)
                    try: report("   " + kname, model_run(img, fg, ratios, src, speeds, [ct] * NB), want_exact=False)
                    finally: FI.KN.update(fixed_jump=False, fixed_idx=None)
    # event sequence: tempo 1.5 -> 0.7 at block 120 (speed change from t != 1), cents -300 -> +300 at 200 (ratio crosses 1.0)
    for sig in ("drums", "noise"):
        def pb(k):
            if k == 120: rig().tempo(120.0 * 0.7, 120.0)
        img, fg, ratios, src, speeds = capture(1.5, -300, sig, NB, per_block=pb,
                                               override=pitch_override(lambda k: 300 if k >= 200 else None))
        report("EVENT speed 1.5->0.7 @120, cents -300->+300 @200 / %s" % sig,
               model_run(img, fg, ratios, src, speeds, [-300 if k < 200 else 300 for k in range(NB)]))
    # C3: ratio schedule across 1.0 in both directions (incl. exactly 1.0 and held-out +450 / -50), with filter plants
    SCHED = [-300, 700, 200, -500, 0, 1000, -1100, 450, -50, 1200]
    cat = lambda k: SCHED[min(k // 30, len(SCHED) - 1)]
    for sig in ("noise", "drums"):
        img, fg, ratios, src, speeds = capture(1.0, SCHED[0], sig, NB, override=pitch_override(cat))
        cents = [cat(k) for k in range(NB)]
        report("RATIO SCHEDULE %s / %s" % (SCHED, sig), model_run(img, fg, ratios, src, speeds, cents))
        for pname, setp, unset in (("PLANT AA table index +1", lambda: FE.KNE.update(table_off=1), lambda: FE.KNE.update(table_off=0)),
                                   ("PLANT AA ramp step 1/(n+1)", lambda: setattr(M4, "RAMP_N_OFF", 1), lambda: setattr(M4, "RAMP_N_OFF", 0)),
                                   ("PLANT ce554 only if ratio < 1", lambda: FE.KNE.update(ce554_strict=True), lambda: FE.KNE.update(ce554_strict=False))):
            setp()
            try: report("   " + pname, model_run(img, fg, ratios, src, speeds, cents), want_exact=False)
            finally: unset()
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
