"""Check that a 1.60 sample track has no glide (tools/player/glide.py) against your own app, statically and in emulation.

Static (recomputed from your app at run time):
  strings   every string matching glide|portamento|legato: no code reference inside the PlayerUnit (0x158000-0x16a000)
            or TimeStretch (0xdb000-0xe2000) code; positive control: the PlayerUnit "TimeStretch is Not Ready" string
            IS found there by the same search.
  midi_in   the MIDI-in CC dispatch table built by 0x145990: CC 5 has no handler, CC 65 -> 0x14556c -> 0x144730 (effect
            slot 1); positive control: CC 7 and CC 10 have handlers.
  push      the mode-0 rate push 0x167ff8 -> 0xdf098 passes flag 1 for the Scratch engine (0xdf0f4) and the Scratch rate
            setter 0xe02d0 writes target +0x40 and, with the flag, current +0x44 (so the 0xde63c ramp has nothing to do).
Emulated (real 1.60 PlayerUnit + PPM + Scratch engine via tools/seq/verify/H011_voice_trigger.PlayerRig):
  law       0x1648d4 (voice / live pitch setter) in mode 0 for -2600..+2600 cents == scratch_engine.pitch_ratio.
  scenarios two or more successive triggers (pad pitch at a voice start, pitch lock at a voice start, live pitch lock
            on type 8, interrupted notes, release in between, up / down / >1 octave), fixed list + random held-out
            sequences (seed 20261216): (a) PlayerUnit output identical with the CC-name table entries 5/37/65/68/84
            set to 0xff, (b) no data read in those tables, (c) no 0xde63c call takes its ramp branch, (d) the
            no-glide model (glide.Player) bit-exact on every Scratch output sample, L and R, (e) PU+0xc0 per block
            as the model's pitch path predicts.
  control   positive control: the Scratch current rate forced to the previous rate at a new voice (the state a flag-0
            push would leave): the rig shows a 0xde63c ramp and different output, glide.Player reproduces it exactly
            with that state, and linear-in-cents / one-pole versions do not.
  --plant X runs the scenarios with a planted glide or pitch-path error in the model; it must FAIL (exit 1):
            ratio512 cents_linear ratio_linear one_pole per_block (glides), late_block (live pitch one block late),
            start_prev (new voice starts at the previous pitch for one block).

Stand-ins (the rig's, plus): pad pitch written into the voice-data object (+0x34), PPM +0x7c = 0 written directly
(the ctor leaves 3), PU+0xf8 task box zeroed, envelope E0, synthetic gap noise through the reader stand-in. Mode 0
only; no worker threads (not used in mode 0).

Run from the repository root:
  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_glide.py [--quick]
Exit 0 = PASS. With --out the results are written as JSON (keep them outside tools/)."""
import argparse, json, os, random, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER, HERE]
sys.dont_write_bytecode = True

import numpy as np                                             # noqa: E402
import H011_voice_trigger as H                                 # noqa: E402  (installs darwin_ctr_fix)
from emu import f2u                                            # noqa: E402
from unicorn import UC_HOOK_MEM_READ                           # noqa: E402
import sp16img                                                 # noqa: E402
import scratch_engine as SE                                    # noqa: E402
import glide as G                                              # noqa: E402

F = np.float32
UPT, RATE_TABLE, SCRATCH_RENDER, SCRATCH_RENDER_END = 0xde7bc, 0xde63c, 0xe0d10, 0xe0fd4
LOCK_RECV, SETTER, PITCH_CHANGE = 0x156f48, 0x165210, 0x1648d4
AS1_TAB, GM_TAB, ENTRY = 0xf5bb14, 0xf5c918, 0x1c
LEN = H.LEN
EPS = F(2.0 ** -23)


def s32(u): return u - (1 << 32) if u & 0x80000000 else u


# ---------------------------------------------------------------------------------------------------- static
def static_checks(app):
    im = sp16img.Image(app); res = {}
    # strings
    rx = re.compile(rb"glide|portamento|legato", re.I); hits = {}
    for va, sz, o in im.segs:
        for m in re.finditer(rb"[\x20-\x7e]{4,}\x00", im.data[o:o + sz]):
            if rx.search(m.group()): hits[va + m.start()] = m.group()[:-1].decode()
    pos = None
    for va, sz, o in im.segs:
        k = im.data.find(b"TimeStretch is Not Ready", o, o + sz)
        if k >= 0:
            s = im.data.rfind(b"\0", o, k) + 1; pos = va + s - o; break
    cs = sp16img.const_sites(im, list(hits) + [pos])
    inwin = lambda a: 0x158000 <= a < 0x16a000 or 0xdb000 <= a < 0xe2000
    bad = {hex(a): hits[a] for a in hits if any(inwin(s) for _, s in cs[a])}
    res["strings"] = dict(matched=len(hits), in_player_code=len(bad), bad=bad,
                          control_found=bool(pos) and any(inwin(s) for _, s in cs[pos]))
    # MIDI-in CC table
    lr = None; tab = {}
    for i in im.disasm(0x145990, 0x145c40):
        g = re.match(r"lr, \[pc, #(-?0x[0-9a-f]+|\d+)\]$", i.op_str)
        if i.mnemonic == "ldr" and g: lr = im.u32(i.address + 8 + int(g.group(1), 0)); continue
        g = re.match(r"lr, \[ip(?:, #(0x[0-9a-f]+|\d+))?\]$", i.op_str)
        if i.mnemonic == "str" and g: tab[int(g.group(1) or "0", 0) // 8] = lr
    h65 = tab.get(65); tail = None
    if h65:
        for i in im.disasm(h65, h65 + 0x60):
            if i.mnemonic == "b": tail = int(i.op_str[1:], 16); break
    res["midi_in"] = dict(entries=len(tab), cc5=hex(tab[5]) if 5 in tab else None, cc65=hex(h65) if h65 else None,
                          cc65_tail=hex(tail) if tail else None, control=(7 in tab and 10 in tab))
    # rate push flags
    t = lambda a: (lambda i: "%s %s" % (i.mnemonic, i.op_str))(im.disasm(a, a + 4)[0])
    res["push"] = dict(scratch_flag=t(0xdf0f4), scratch_obj=t(0xdf0f8), call=t(0xdf0fc), mode0_tail=t(0x168074),
                       setter=[t(0xe02d4), t(0xe02d8)])
    ok = (res["strings"]["in_player_code"] == 0 and res["strings"]["control_found"] and res["midi_in"]["cc5"] is None
          and res["midi_in"]["cc65_tail"] == "0x144730" and res["midi_in"]["control"]
          and res["push"]["scratch_flag"] == "mov r2, #1" and res["push"]["scratch_obj"] == "ldr r0, [r4, #8]"
          and res["push"]["call"] == "bl #0xde328" and res["push"]["mode0_tail"] == "b #0xdf098"
          and res["push"]["setter"] == ["str r1, [r0, #0x40]", "strne r1, [r0, #0x44]"])
    res["ok"] = ok
    return res


# ---------------------------------------------------------------------------------------------------- rig
class Rig:
    def __init__(self):
        self.p = H.PlayerRig(); e = self.e = self.p.e
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(self.p.pu + 0xf8, box)
        self.p.set_env(dict(H.ENVS["E0"]))
        e.w32(self.p.ppm + 0x7c, 0)                                  # stand-in: PPM stretch mode 0
        self.scratch = e.u32(e.u32(self.p.pu + 0xfc) + 8)
        self.p.snapshot("s")
        self.calls = []; self.rt = []; self.pos = None; self.cur = None; self.poke = None; self.cc_reads = 0
        self.last_rate = None

        def upt(em):
            if em.r(0) != self.scratch: return
            self.pos = s32(em.r(1))
            if self.poke is not None and em.u32(self.scratch + 0x40) != self.poke:
                prev = self.poke; self.poke = None
                em.w32(self.scratch + 0x44, prev); em.w32(self.scratch + 0x60, prev)

        def rtab(em):
            if em.r(0) != self.scratch: return
            self.rt.append((self.p.blk, em.f32(em.r(0) + 0x40), em.f32(em.r(2))))
            self.last_rate = em.u32(em.r(0) + 0x40)

        def ent(em):
            if em.r(0) == self.scratch:
                self.cur = dict(blk=self.p.blk, n=em.r(2), dst=em.r(1), pos=self.pos); self.calls.append(self.cur)
            else: self.cur = None

        def ext(em):
            d = self.cur
            if d is None: return
            v = struct.unpack("<%df" % (2 * d["n"]), em.rd(d["dst"], 8 * d["n"]))
            d["L"] = [F(x) for x in v[0::2]]; d["R"] = [F(x) for x in v[1::2]]

        e.add_watch(UPT, upt); e.add_watch(RATE_TABLE, rtab)
        e.add_watch(SCRATCH_RENDER, ent); e.add_watch(SCRATCH_RENDER_END, ext)

        def mread(uc, access, addr, size, value, user): self.cc_reads += 1
        e.uc.hook_add(UC_HOOK_MEM_READ, mread, begin=AS1_TAB, end=GM_TAB + 128 * ENTRY - 1)
        self.semi_reads = 0                                          # control for the read hook: the SEMI table
        def sread(uc, access, addr, size, value, user): self.semi_reads += 1
        e.uc.hook_add(UC_HOOK_MEM_READ, sread, begin=SE.A_SEMI, end=SE.A_SEMI + 49 * 4 - 1)

    def padobj(self):
        e = self.e; so = e.u32(self.p.ppm + 0x80); j = e.u32(e.u32(so + 8))
        return e.u32(so + 0xc + 4 * e.u32(so + 4 * (0x14 + j)))

    def run(self, ops):
        p, e = self.p, self.e
        p.restore("s"); self.calls.clear(); self.rt.clear(); self.cc_reads = 0; self.poke = None; self.semi_reads = 0
        out = []; blocks = []; ev = []
        for op in ops:
            ev.append((len(self.calls), op)); k = op[0]
            if k == "setter": e.call(SETTER, p.pu, op[1], op[2] & 0xffffffff, f2u(1.0))
            elif k == "pad": e.wr(self.padobj() + 0x34, struct.pack("<i", op[1]))
            elif k == "lock": e.call(LOCK_RECV, p.ppm, 0, 0, op[1] & 0xffffffff)
            elif k == "trig": p.dispatch(0, op[1])
            elif k == "ccmax":
                for tb, ccs in ((AS1_TAB, (5, 65)), (GM_TAB, (5, 37, 65, 68, 84))):
                    for c in ccs: e.wr(tb + ENTRY * c, b"\xff" * ENTRY)
            elif k == "poke": self.poke = self.last_rate
            elif k == "render":
                for _ in range(op[1]):
                    _, raw = p.render(); out.append(raw); blocks.append((p.blk, s32(e.u32(p.pu + 0xc0))))
        return dict(out=out, calls=list(self.calls), rt=list(self.rt), blocks=blocks, ev=ev, cc_reads=self.cc_reads,
                    semi_reads=self.semi_reads)


# ---------------------------------------------------------------------------------------------------- scenarios
S0 = [("setter", 0, 0)]
SCEN = {
    "up_pad":         S0 + [("pad", 0), ("trig", 4), ("render", 8), ("pad", 700), ("trig", 4), ("render", 12)],
    "down_pad":       S0 + [("pad", 700), ("trig", 4), ("render", 8), ("pad", -500), ("trig", 4), ("render", 12)],
    "jump_up_2500":   S0 + [("pad", -1200), ("trig", 4), ("render", 8), ("pad", 1300), ("trig", 4), ("render", 12)],
    "jump_down_4oct": S0 + [("pad", 2400), ("trig", 4), ("render", 8), ("pad", -2400), ("trig", 4), ("render", 12)],
    "lock_voice":     S0 + [("pad", 0), ("trig", 4), ("render", 8), ("lock", 700), ("trig", 12), ("render", 12)],
    "live_type8":     S0 + [("pad", 0), ("trig", 4), ("render", 8), ("lock", -900), ("trig", 8), ("render", 12)],
    "interrupt_pad":  S0 + [("pad", 0), ("trig", 4), ("render", 8), ("pad", 1200), ("trig", 4), ("render", 2),
                            ("pad", -700), ("trig", 4), ("render", 12)],
    "interrupt_live": S0 + [("pad", 0), ("trig", 4), ("render", 6), ("lock", 1200), ("trig", 8), ("render", 1),
                            ("lock", -1200), ("trig", 8), ("render", 10)],
    "same_pitch":     S0 + [("pad", 300), ("trig", 4), ("render", 6), ("pad", 300), ("trig", 4), ("render", 8)],
    "release_then":   S0 + [("pad", 0), ("trig", 4), ("render", 6), ("trig", 0), ("render", 4), ("pad", 700),
                            ("trig", 4), ("render", 8)],
}


def heldout(seed=20261216, n=8):
    rng = random.Random(seed); out = {}
    for s in range(n):
        ops = list(S0) + [("pad", rng.randint(-2400, 2400)), ("trig", 4), ("render", rng.randint(1, 10))]
        for _ in range(rng.randint(2, 4)):
            kind = rng.choice(("pad", "lock", "live"))
            c = rng.randint(-2400, 2400)
            if kind == "pad": ops += [("pad", c), ("trig", 4)]
            elif kind == "lock": ops += [("lock", c), ("trig", 12)]
            else: ops += [("lock", c), ("trig", 8)]
            ops.append(("render", rng.randint(1, 10)))
        out["heldout_%d" % s] = ops
    return out


# ---------------------------------------------------------------------------------------------------- model
def model_run(C, xs, d, glide=None, gparam=None, plant=None, poke=False):
    """Drive glide.Player through the rig's ops. The engine-call sizes, blocks and voice-start calls (position 0, not
    the old voice's tail) come from the rig (PlayerUnit scheduling, not engine output); every pitch comes from the
    ops through the model's own trigger-path rules."""
    P = G.Player(C, glide, gparam)
    calls, ev = d["calls"], d["ev"]
    ei = 0; pend = None; last_blk = None; pad = 0; lock = None
    late = None; deferred = None                      # plants late_block / start_prev
    exact = total = 0; first_bad = None; cents_by_blk = {}; poke_done = not poke; last_target = None
    for i, c in enumerate(calls):
        while ei < len(ev) and ev[ei][0] <= i:
            op = ev[ei][1]; ei += 1; k = op[0]
            if k == "setter": P.setter(op[1], op[2])
            elif k == "pad": pad = op[1]
            elif k == "lock": lock = op[1]
            elif k == "trig":
                t = op[1]
                if t & 4:                              # voice start: lock (0x15f74c) or pad pitch (0x15edec, type 4)
                    pitch = lock if lock is not None else (pad if not t & 8 else None)
                    lock = None; pend = pitch if pitch is not None else "same"
                elif t & 8 and lock is not None:       # live: 0x15f7f0 -> 0x1648d4
                    if plant == "late_block": late = [lock, None]
                    else: P.live_pitch(lock)
                    lock = None
        if c["blk"] != last_blk:
            last_blk = c["blk"]
            if pend is None: P.block()
            if late is not None:
                if late[1] is None: late[1] = c["blk"]
                elif late[1] != c["blk"]: P.live_pitch(late[0]); P.T.push(); late = None
            if deferred is not None and deferred[1] != c["blk"]:
                P._apply(deferred[0]); P.T.push(); deferred = None
        if pend is not None:
            tail = i + 1 < len(calls) and calls[i + 1]["blk"] == c["blk"] and calls[i + 1]["pos"] == 0
            if c["pos"] == 0 and not tail:
                if plant == "start_prev" and pend != "same":
                    deferred = (pend, c["blk"]); P.T.new_voice(0, False)
                else:
                    if pend != "same": P.voice_pitch(pend)
                    P.new_voice(0)
                pend = None
        if not poke_done and last_target is not None and P.T.e.target != last_target:   # control: flag-0 state
            P.T.e.cur = last_target; P.T.e.last_target = last_target; poke_done = True
        last_target = P.T.e.target
        L, R = P.render(xs, c["n"])
        k = sum(1 for a, b in zip(L, c["L"]) if a.tobytes() == b.tobytes()) + \
            sum(1 for a, b in zip(R, c["R"]) if a.tobytes() == b.tobytes())
        exact += k; total += 2 * c["n"]
        if k != 2 * c["n"] and first_bad is None: first_bad = (i, c["blk"])
        cents_by_blk[c["blk"]] = P.T.cents
    pitch_bad = [(b, cb, cents_by_blk.get(b)) for b, cb in d["blocks"] if b in cents_by_blk and cents_by_blk[b] != cb]
    return dict(exact=exact, samples=total, first_bad=first_bad, pitch_bad=pitch_bad[:3])


def gap_noise(seed):
    rng = random.Random(seed); arr = np.zeros((2, LEN), dtype=F)
    for ch in (0, 1):
        v = np.array([rng.uniform(-1, 1) for _ in range(LEN)], dtype=F)
        arr[ch] = np.where((np.arange(LEN) // 400) % 2 == 0, v, F(0)).astype(F)
    H.VT.src_sample = lambda j, ch: float(arr[ch][j]) if 0 <= j < LEN else 0.0
    return tuple((lambda j, ch=ch: arr[ch][j] if 0 <= j < LEN else F(0)) for ch in (0, 1))


def law_check(rig, C, quick):
    p, e = rig.p, rig.e; n = bad = 0
    for c in range(-2600, 2601, 7 if quick else 1):
        p.restore("s"); e.call(SETTER, p.pu, 0, 0, f2u(1.0)); e.call(PITCH_CHANGE, p.pu, c & 0xffffffff)
        mc, mr = SE.pitch_ratio(C, 0, c); n += 1
        if s32(e.u32(p.pu + 0xc0)) != mc or e.u32(p.pu + 0xc8) != struct.unpack("<I", F(mr).tobytes())[0]: bad += 1
    return dict(cases=n, mismatches=bad)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--plant", choices=tuple(G.GLIDES) + ("late_block", "start_prev"))
    ap.add_argument("--out")
    a = ap.parse_args()
    app = os.environ["SP16_APP"]; C = SE.load(app); res = {}; ok = True
    st = static_checks(app); res["static"] = st; ok &= st["ok"]
    print("static: strings %d matched, %d referenced from PlayerUnit/TimeStretch code (control found: %s); MIDI-in CC "
          "table %d entries, CC5 %s, CC65 %s -> %s; Scratch push %r / setter %r -> %s"
          % (st["strings"]["matched"], st["strings"]["in_player_code"], st["strings"]["control_found"],
             st["midi_in"]["entries"], st["midi_in"]["cc5"], st["midi_in"]["cc65"], st["midi_in"]["cc65_tail"],
             st["push"]["scratch_flag"], st["push"]["setter"], "ok" if st["ok"] else "FAIL"))
    rig = Rig(); xs = gap_noise(20261216)
    if not a.plant:
        r = law_check(rig, C, a.quick); res["law"] = r; ok &= r["mismatches"] == 0
        print("law   : 0x1648d4 mode 0, %(cases)d cents values, %(mismatches)d mismatches vs pitch_ratio" % r)
    scen = dict(SCEN); scen.update(heldout(n=4 if a.quick else 8))
    tot = ex = 0; rows = {}
    glide = a.plant if a.plant in G.GLIDES else None
    plant = a.plant if a.plant in ("late_block", "start_prev") else None
    for name, ops in scen.items():
        d = rig.run(ops)
        m = model_run(C, xs, d, glide, None, plant)
        row = dict(samples=m["samples"], exact=m["exact"], first_bad=m["first_bad"], pitch_bad=m["pitch_bad"],
                   ramp_calls=sum(1 for _, T, cu in d["rt"] if abs(F(T - cu)) > EPS), cc_reads=d["cc_reads"],
                   semi_reads=d["semi_reads"])
        if not a.plant:
            d2 = rig.run(ops[:1] + [("ccmax",)] + ops[1:])
            row["ccmax_identical"] = d2["out"] == d["out"]; row["cc_reads_ccmax"] = d2["cc_reads"]
        rows[name] = row; tot += m["samples"]; ex += m["exact"]
    res["scenarios"] = rows
    good = all(r["exact"] == r["samples"] and not r["pitch_bad"] and r["ramp_calls"] == 0 and r["cc_reads"] == 0
               and r.get("ccmax_identical", True) and r.get("cc_reads_ccmax", 0) == 0 for r in rows.values())
    nbad = sum(1 for r in rows.values() if r["exact"] != r["samples"] or r["pitch_bad"])
    print("scen  : %d scenarios (%d held-out), %d samples, %d bit-exact, %d scenarios failing; ramp calls %d; CC-table "
          "reads %d; PU output identical with CC entries at 0xff: %s%s"
          % (len(rows), sum(1 for k in rows if k.startswith("heldout")), tot, ex, nbad,
             sum(r["ramp_calls"] for r in rows.values()), sum(r["cc_reads"] for r in rows.values()),
             all(r.get("ccmax_identical", True) for r in rows.values()) if not a.plant else "n/a",
             (" [planted: %s]" % a.plant) if a.plant else ""))
    for k, r in rows.items():
        if r["exact"] != r["samples"] or r["pitch_bad"]: print("        %-16s %d/%d first bad %s pitch %s" % (k, r["exact"], r["samples"], r["first_bad"], r["pitch_bad"]))
    hook_ctl = all(r["semi_reads"] > 0 for r in rows.values())
    print("hook  : read-hook control: SEMI table (0x%x) reads seen in every scenario: %s (min %d)"
          % (SE.A_SEMI, hook_ctl, min(r["semi_reads"] for r in rows.values())))
    ok &= good and hook_ctl
    if not a.plant:
        res["control"] = {}
        for cname in ("up_pad", "jump_up_2500", "live_type8"):
            base = rig.run(SCEN[cname]); ops = list(SCEN[cname]); ops.insert(-1, ("poke",))
            d = rig.run(ops)
            ramp = sum(1 for _, T, cu in d["rt"] if abs(F(T - cu)) > EPS)
            m = model_run(C, xs, d, poke=True)
            alt = {g: model_run(C, xs, d, g, None) for g in ("cents_linear", "one_pole")}
            res["control"][cname] = dict(ramp_calls=ramp, output_differs=d["out"] != base["out"],
                                         model_exact=m["exact"], samples=m["samples"],
                                         alt_exact={g: r["exact"] for g, r in alt.items()})
            cok = ramp >= 1 and d["out"] != base["out"] and m["exact"] == m["samples"] and \
                all(r["exact"] < r["samples"] for r in alt.values())
            print("ctrl  : %-13s forced flag-0 state at the pitch change: %d ramp call(s), output differs %s, "
                  "model %d/%d, cents_linear %d, one_pole %d -> %s"
                  % (cname, ramp, d["out"] != base["out"], m["exact"], m["samples"], alt["cents_linear"]["exact"],
                     alt["one_pole"]["exact"], "ok" if cok else "FAIL"))
            ok &= cok
    print("PASS" if ok else "FAIL")
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        json.dump(res, open(a.out, "w"), indent=1, default=str)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
