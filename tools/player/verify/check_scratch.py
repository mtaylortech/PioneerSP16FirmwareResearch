"""Check tools/player/scratch_engine.py against the real 1.60 sample-player routines run in emulation.

Three checks, all on the real 1.60 PlayerUnit (ctor 0x162f10, prepareToPlay 0x166338, render 0x167c00) and its real
time-stretch manager, using the published rig in tools/seq/verify (H011_voice_trigger.PlayerRig):
  ratio   the stretch setter 0x165210 for modes 0, 1 and 2: cents after the range law (+0xc4), pitch ratio (+0xc8)
          and speed clamp (+0xcc) against scratch_engine.pitch_ratio and the speed law (A-F002, A-F003).
  render  the Scratch engine output, captured at the end of its render 0xe0d10, for a fresh voice of white noise at
          17 fixed and N random pitches, both channels, against scratch_engine.render (A-F007, A-F008).
  carry   a voice at one pitch followed by a voice at another: the new voice's first read fraction is the carried
          one, not 0.0 (A-F015). Reports the fraction and how many frames the fresh-state model still matches. The
          new pitch is applied: the setter call during the sounding voice is parked (PlayerUnit+0x1e0) and the
          new-voice path applies it at the trigger, past the same-mode early-out (A-F015, reviewed 2026-12-16). The
          frames that differ are explained by state this model does not keep: the ratio-1 snap of a carried fraction
          and the carried gain G (A-F016, A-F018). A report, not a pass/fail test.

Inputs you supply: your own 1.60 EP085_Main_R (SP16_APP) and the target libraries the rig needs (SP16_LIBDIR), as for
tools/seq/verify. Output: a short report on stdout and, with --out, a JSON file. No firmware bytes are written.

Run from the repository root:
  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_scratch.py [--quick]
"""
import argparse, json, os, random, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER]
sys.dont_write_bytecode = True

import numpy as np                                             # noqa: E402
import H011_voice_trigger as H                                 # noqa: E402
from emu import f2u                                            # noqa: E402
import scratch_engine as SE                                    # noqa: E402

F = np.float32
SETTER = 0x165210            # PlayerUnit stretch setter (this, mode, cents, float speed)
SCRATCH_RENDER = 0xe0d10     # TimeStretchScratch render (this, dst, nframes, ...)
SCRATCH_RENDER_END = 0xe0fd4 # its epilogue: dst holds nframes interleaved float pairs
FRAC_PTR, INT_PTR = 0x54, 0x58   # engine fields: per-frame fraction / integer position tables (A-F008)


def u2f(u): return F(struct.unpack("<f", struct.pack("<I", u & 0xffffffff))[0])


class Rig:
    def __init__(self):
        self.p = H.PlayerRig(); e = self.e = self.p.e
        fake = e.malloc(0x40); e.wr(fake, b"\0" * 0x40)
        e.w32(self.p.pu + 0xf8, fake)       # task dispatcher the direct setter path touches; a zeroed object is enough
        self.p.set_env(dict(H.ENVS["E0"])); self.p.snapshot("s")
        self.cap = []; self.first = []; self.cur = {}
        def ent(em):
            self.cur.update(dst=em.r(1), n=em.r(2))
            s = em.r(0)
            self.first.append((em.r(2), em.f32(em.u32(s + FRAC_PTR))))
        def ext(em):
            n = self.cur["n"]; self.cap.append(struct.unpack("<%df" % (2 * n), em.rd(self.cur["dst"], 8 * n)))
        e.add_watch(SCRATCH_RENDER, ent); e.add_watch(SCRATCH_RENDER_END, ext)

    def set(self, mode, cents, speed=1.0):
        self.e.call(SETTER, self.p.pu, mode, cents & 0xffffffff, f2u(speed))

    def read(self):
        pu = self.p.pu
        return (struct.unpack("<i", self.e.rd(pu + 0xc4, 4))[0], u2f(self.e.u32(pu + 0xc8)), u2f(self.e.u32(pu + 0xcc)))

    def voice(self, cents, blocks):
        """Trigger a FULL step at offset 0 at this pitch (mode 0) and render; returns per-channel captured frames."""
        self.cap.clear(); self.first.clear()
        self.set(0, cents); self.p.dispatch(0, 15)
        for _ in range(blocks): self.p.render()
        got = {0: [], 1: []}
        for c in self.cap: got[0] += [F(v) for v in c[0::2]]; got[1] += [F(v) for v in c[1::2]]
        return got


def speed_law(mode, s):
    if mode == 0: return F(1.0)
    lo, hi = (0.25, 4.0) if mode == 1 else (0.5, 2.0)
    return F(min(max(s, lo), hi))


def check_ratio(rig, C, quick):
    n = bad = oob = 0
    for mode in (0, 1, 2):
        cl = range(-2600, 2601, 13 if quick else 1) if mode == 0 else range(-3700, 3701, 37 if quick else 7)
        for c in cl:
            rig.p.restore("s"); rig.set(mode, c)
            gc, gr, _ = rig.read(); mc, mr = SE.pitch_ratio(C, mode, c); n += 1
            if mr is None: oob += 1; continue          # index outside the tables: reads neighbouring memory (A-F003)
            if gc != mc or gr.tobytes() != mr.tobytes(): bad += 1
        for s in (0.1, 0.25, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 4.0, 5.0):
            rig.p.restore("s"); rig.set(mode, 0, s); n += 1
            if rig.read()[2].tobytes() != speed_law(mode, s).tobytes(): bad += 1
    return dict(cases=n, mismatches=bad, outside_table=oob)


def noise_source(seed=5, n=4000):
    rng = random.Random(seed)
    noise = {ch: [F(rng.uniform(-1, 1)) for _ in range(n)] for ch in (0, 1)}
    H.VT.src_sample = lambda j, ch: float(noise[ch][j]) if 0 <= j < n else 0.0
    return lambda j, ch: noise[ch][j] if 0 <= j < n else F(0)


def check_render(rig, C, quick, x):
    rr = random.Random(23)
    # -2182/-2183 straddle the gain-law knee (r 0.28348485 = -2182.39 cents, A-F007)
    fixed = [0, -1, 1, -1200, 1200, -2400, 2400, -1701, -1700, -2182, -2183, 700, -700, 100, -100, 1900, -1900,
             2399, -2399]
    cl = fixed + [rr.randint(-2400, 2400) for _ in range(8 if quick else 60)]
    tot = ex = 0; worst = []
    for cents in cl:
        rig.p.restore("s"); got = rig.voice(cents, 12 if quick else 30)
        _, r = SE.pitch_ratio(C, 0, cents)
        for ch in (0, 1):
            m = SE.render(C, lambda j, ch=ch: x(j, ch), r, len(got[ch]))
            k = sum(1 for a, b in zip(got[ch], m) if a.tobytes() == b.tobytes())
            tot += len(m); ex += k
            if k != len(m): worst.append((cents, ch, len(m) - k))
    return dict(pitches=len(cl), frames=tot, bit_exact=ex, failing=worst[:10])


def check_carry(rig, C, quick, x):
    rows = []; tot = ex = 0
    pairs = [(p, q) for p in (700, 333, -700, 1234) for q in (1200, 700, 0, -1200)]
    for prev, nxt in (pairs[:6] if quick else pairs):
        rig.p.restore("s"); rig.voice(prev, 37)
        got = rig.voice(nxt, 20)            # the setter call is parked and applied at this trigger (A-F015)
        # the first engine call after the new trigger closes the old voice; the new voice starts at call 1
        n0 = len(rig.cap[0]) // 2
        g = got[0][n0:]
        frac1 = rig.first[1][1]
        _, r = SE.pitch_ratio(C, 0, nxt)
        f0 = F((float(frac1) - (float(r) % 1.0)) % 1.0)
        m = SE.render(C, lambda j: x(j, 0), r, len(g), f0=f0)
        k = sum(1 for a, b in zip(g, m) if a.tobytes() == b.tobytes()); tot += len(m); ex += k
        rows.append(dict(prev=prev, next=nxt, carried_fraction=float(f0), exact=k, frames=len(m)))
    return dict(pairs=rows, frames=tot, bit_exact_with_fresh_filter_state=ex)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quick", action="store_true", help="fewer cases (about a minute)")
    ap.add_argument("--only", choices=("ratio", "render", "carry"))
    ap.add_argument("--out", help="write the results as JSON here")
    a = ap.parse_args()
    C = SE.load(os.environ["SP16_APP"])
    rig = Rig(); x = noise_source(); res = {}
    if a.only in (None, "ratio"):
        res["ratio"] = r = check_ratio(rig, C, a.quick)
        print("ratio : %(cases)d cases, %(mismatches)d mismatches (%(outside_table)d outside the tables, not modelled)" % r)
    if a.only in (None, "render"):
        res["render"] = r = check_render(rig, C, a.quick, x)
        print("render: %(pitches)d pitches, %(frames)d frames, %(bit_exact)d bit-exact" % r, r["failing"] or "")
    if a.only in (None, "carry"):
        res["carry"] = r = check_carry(rig, C, a.quick, x)
        for p in r["pairs"]:
            print("carry : %(prev)5d -> %(next)5d cents  carried fraction %(carried_fraction).6f  exact %(exact)d/%(frames)d" % p)
        print("carry : %d previous/next pairs, %d of %d frames bit-exact with this fresh-state model (A-F016)"
              % (len(r["pairs"]), r["bit_exact_with_fresh_filter_state"], r["frames"]))
        print("carry : the rest is state this model does not keep: ratio-1 snap and carried gain (A-F018, A-H016)")
    ok = all(v.get("mismatches", 0) == 0 for v in res.values()) and \
        res.get("render", {}).get("frames", 0) == res.get("render", {}).get("bit_exact", 0)
    print("PASS" if ok else "FAIL")
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        json.dump(res, open(a.out, "w"), indent=1)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
