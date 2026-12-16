"""Check tools/player/scratch_engine.py against the real 1.60 sample-player routines run in emulation.

Three checks, all on the real 1.60 PlayerUnit (ctor 0x162f10, prepareToPlay 0x166338, render 0x167c00) and its real
time-stretch manager, using the published rig in tools/seq/verify (H011_voice_trigger.PlayerRig):
  ratio   the stretch setter 0x165210 for modes 0, 1 and 2: cents after the range law (+0xc4), pitch ratio (+0xc8)
          and speed clamp (+0xcc) against scratch_engine.pitch_ratio and the speed law (A-F002, A-F003).
  render  the Scratch engine output, captured at the end of its render 0xe0d10, for a fresh voice of white noise at
          17 fixed and N random pitches, both channels, against scratch_engine.render (A-F007, A-F008).
  carry   a voice at one pitch followed by a voice at another: the new voice's first read fraction is the carried
          one, not 0.0 (A-F015). Reports the fraction and how many frames the fresh-state model still matches.
  sequence  the persistent per-track model (scratch_engine.Track) over random voice sequences generated with seed
          20261216 (forward and reverse, -2400..+2400 cents) plus RELEASE sequences: every output sample of the
          engine, L and R, must be bit-exact (A-H016). --plant applies a deliberate model error, which must FAIL.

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
    fixed = [0, -1, 1, -1200, 1200, -2400, 2400, -1701, -1700, 700, -700, 100, -100, 1900, -1900, 2399, -2399]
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
        got = rig.voice(nxt, 20)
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


# ------------------------------------------------------------------------------------------------ sequence (A-H016)
UPT = 0xde7bc                # TimeStretch::updateParameterTables (this, position, nframes): position = PlayerUnit's
LEN = H.LEN
STOP_SEQS = [                # RELEASE (type 0) during a voice, then a new voice (A-H016 C3)
    [("voice", 700, 6, False), ("stop", 10, 3), ("voice", -1200, 6, False)],
    [("voice", -700, 5, False), ("stop", 0, 2), ("voice", 0, 5, False)],
    [("voice", 333, 5, False), ("voice", -2183, 4, False), ("stop", 40, 4), ("voice", 1200, 4, False)],
    [("voice", -500, 6, True), ("stop", 5, 2), ("voice", -500, 5, True)],
    [("voice", 1500, 3, False), ("stop", 30, 0), ("voice", -1900, 5, False)],
    [("voice", -1200, 7, False), ("stop", 63, 1), ("render", 2), ("voice", 0, 6, False)],
]


def gen_sequences(seed, nseq):
    """Random voice sequences (the A-H016 C1 generator): 2-6 voices, -2400..+2400 cents with the knee (-2182/-2183),
    ratio 0.5, ratio 1 after another ratio, -1200 after -700, 1-60 blocks, reverse voices in every 4th sequence."""
    rng = random.Random(seed); seqs = []
    for i in range(nseq):
        nv = rng.randint(2, 6)
        cents = [rng.randint(-2400, 2400) for _ in range(nv)]
        k = i % 5; j = rng.randint(0, nv - 2)
        if k == 0: cents[j], cents[j + 1] = -700, -1200
        elif k == 1: cents[j], cents[j + 1] = rng.choice([(-2182, -2183), (-2183, -2182), (-2181, -2183), (-2183, -2181)])
        elif k == 2:
            cents[j + 1] = 0
            if cents[j] == 0: cents[j] = 333
        elif k == 3: cents[j] = -1200
        rev = [False] * nv
        if i % 4 == 3:
            for v in range(nv): rev[v] = rng.random() < 0.5
            rev[rng.randrange(nv)] = True
            if k == 2 and rng.random() < 0.7: rev[j + 1] = True
        blocks = [rng.randint(1, 60) for _ in range(nv)]
        seqs.append([("voice", cents[v], blocks[v], rev[v]) for v in range(nv)])
    return seqs


def gap_noise(seed):
    """Both channels: uniform noise in runs of 400 samples alternating with 400 zeros (filter tails decay into the
    denormal range in the gaps, so flush-to-zero matters). Installed into the rig's reader stand-in."""
    rng = random.Random(seed)
    arr = np.zeros((2, LEN), dtype=F)
    for ch in (0, 1):
        v = np.array([rng.uniform(-1, 1) for _ in range(LEN)], dtype=F)
        arr[ch] = np.where((np.arange(LEN) // 400) % 2 == 0, v, F(0)).astype(F)
    H.VT.src_sample = lambda j, ch: float(arr[ch][j]) if 0 <= j < LEN else 0.0
    return tuple((lambda j, ch=ch: arr[ch][j] if 0 <= j < LEN else F(0)) for ch in (0, 1))


class SeqRig:
    """Real PlayerUnit (rig as above); records every Scratch engine call: block, n, 0xde7bc position, L/R output."""
    def __init__(self):
        self.p = H.PlayerRig(); e = self.e = self.p.e
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(self.p.pu + 0xf8, box)
        self.p.set_env(dict(H.ENVS["E0"]))
        self.scratch = e.u32(e.u32(self.p.pu + 0xfc) + 8)          # manager +8 = the TimeStretchScratch object
        self.p.snapshot("s")
        self.calls = []; self.pos = None; self.cur = None
        def upt(em):
            if em.r(0) == self.scratch: self.pos = VT_s32(em.r(1))
        def ent(em):
            if em.r(0) == self.scratch:
                self.cur = dict(blk=self.p.blk, n=em.r(2), dst=em.r(1), pos=self.pos); self.calls.append(self.cur)
            else: self.cur = None
        def ext(em):
            d = self.cur
            if d is None: return
            v = struct.unpack("<%df" % (2 * d["n"]), em.rd(d["dst"], 8 * d["n"]))
            d["L"] = [F(x) for x in v[0::2]]; d["R"] = [F(x) for x in v[1::2]]
        e.add_watch(UPT, upt); e.add_watch(SCRATCH_RENDER, ent); e.add_watch(SCRATCH_RENDER_END, ext)

    def run(self, ops):
        """Returns the engine calls and, per op, (index of the first call after it, PlayerUnit +0x94 before it)."""
        self.p.restore("s"); self.calls.clear(); ev = []
        for op in ops:
            ev.append((len(self.calls), self.e.rd(self.p.pu + 0x94, 1)[0], op))
            if op[0] == "voice":
                self.e.call(SETTER, self.p.pu, 0, op[1] & 0xffffffff, f2u(1.0))
                self.e.wr(self.p.pb + 0x31, bytes([1 if op[3] else 0]))     # reverse flag (PlaybackData stand-in)
                self.p.dispatch(0, 15)
                for _ in range(op[2]): self.p.render()
            elif op[0] == "stop":
                self.p.dispatch(op[1], 0)
                for _ in range(op[2]): self.p.render()
            elif op[0] == "render":
                for _ in range(op[1]): self.p.render()
        return list(self.calls), ev


def VT_s32(u): return u - (1 << 32) if u & 0x80000000 else u


def model_sequence(C, xs, calls, ev, plant=None):
    """Drive scratch_engine.Track through the same ops; the call sizes, blocks and the first call of each new voice
    (position argument = voice start right after a FULL) come from the rig (PlayerUnit behaviour, not engine output)."""
    if plant == "noftz": C.ftz = False
    if plant == "snap8": C.snap_k = F(0.125)
    T = SE.Track(C)
    ei = 0; pend = None; last_blk = None; exact = 0; total = 0; first_bad = None
    for i, d in enumerate(calls):
        while ei < len(ev) and ev[ei][0] <= i:
            _, pu94, op = ev[ei]; ei += 1
            if op[0] == "voice": T.setter(0, op[1]); pend = op
            elif op[0] == "stop" and plant == "f_reset_stop": T.e.f = F(0)
        if d["blk"] != last_blk:
            last_blk = d["blk"]
            if pend is None: T.block()
        if pend is not None:
            st = LEN if pend[3] else 0
            tail = i + 1 < len(calls) and calls[i + 1]["blk"] == d["blk"] and calls[i + 1]["pos"] == st
            if d["pos"] == st and not tail:
                T.new_voice(st, pend[3]); pend = None
                if plant == "g_reset": T.e.G = F(2.0)
        L, R = T.render(xs, d["n"])
        k = sum(1 for a, b in zip(L, d["L"]) if a.tobytes() == b.tobytes()) + \
            sum(1 for a, b in zip(R, d["R"]) if a.tobytes() == b.tobytes())
        exact += k; total += 2 * d["n"]
        if k != 2 * d["n"] and first_bad is None: first_bad = (i, d["blk"])
    return exact, total, first_bad


def check_sequence(quick, plant=None, seed=20261216, nseq=20):
    """A-H016: the persistent model over random voice sequences (held-out seed 20261216) plus the stop sequences."""
    rig = SeqRig(); xs = gap_noise(seed)
    seqs = gen_sequences(seed, nseq)[: 5 if quick else nseq] + STOP_SEQS
    rows = []; tot = ex = ok = 0
    for s in seqs:
        C = SE.load(os.environ["SP16_APP"])
        calls, ev = rig.run(s)
        e_, t_, fb = model_sequence(C, xs, calls, ev, plant)
        rows.append(dict(ops=s, exact=e_, samples=t_, first_bad=fb)); tot += t_; ex += e_; ok += e_ == t_
    return dict(seed=seed, sequences=len(seqs), all_exact=ok, samples=tot, bit_exact=ex, plant=plant,
                failing=[r for r in rows if r["exact"] != r["samples"]][:5])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quick", action="store_true", help="fewer cases (about a minute)")
    ap.add_argument("--only", choices=("ratio", "render", "carry", "sequence"))
    ap.add_argument("--plant", choices=("snap8", "g_reset", "f_reset_stop", "noftz"),
                    help="sequence check with a deliberate model error (must FAIL)")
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
        print("carry : %d previous/next pairs, %d of %d frames bit-exact with fresh filter state (report only)"
              % (len(r["pairs"]), r["bit_exact_with_fresh_filter_state"], r["frames"]))
        print("carry : the rest differ because the engine keeps more state than the read fraction (A-F016, A-F018);"
              " the persistent model is checked by 'sequence'")
    if a.only in (None, "sequence"):
        res["sequence"] = r = check_sequence(a.quick, a.plant)
        print("sequence: seed %(seed)d, %(sequences)d sequences (%(all_exact)d all bit-exact), %(samples)d samples, "
              "%(bit_exact)d bit-exact%(pl)s" % dict(r, pl=(" [planted error: %s]" % a.plant) if a.plant else ""),
              [(f["ops"][:2], f["first_bad"]) for f in r["failing"]] or "")
    ok = all(v.get("mismatches", 0) == 0 for v in res.values()) and \
        res.get("render", {}).get("frames", 0) == res.get("render", {}).get("bit_exact", 0) and \
        res.get("sequence", {}).get("samples", 0) == res.get("sequence", {}).get("bit_exact", 0)
    print("PASS" if ok else "FAIL")
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        json.dump(res, open(a.out, "w"), indent=1)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
