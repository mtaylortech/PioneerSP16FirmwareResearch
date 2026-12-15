"""H17 (cycle 19) copy of h15r2_reconcile.py. Changes: default expect file scratch/h17_expect.tsv; usage name; expect values
may use "*" as the old value ("0xOO:*>n": must end at n from any prior value, still a change). Logic otherwise unchanged.
Fix after run1 (crash): judge() skips keys whose expectation is None (scan() passes {k: None} to collect EXTRA only).
H15 retry (cycle 17) STRICT reconciler. Host-side, stdlib only. Rewritten from h15_reconcile.py (cycle 16): the JOIN
check (element states -> F27 -> Tx bytes) is kept verbatim; the per-trigger window check is replaced by a strict
"no other payload byte changes" check (C1).

Per trigger window (one stimulus = press records + release records):
  before = Tx frame state just before the walk of the first press record (frame n_walk = walker tx_n_at_walk; logs
           without tx_n_at_walk fall back to the last logged frame tagged with a seq < first press seq, which is the
           same state because every changed frame is logged);
  A      = state at frame n_walk + N (N = --n, default 3) -> latency window; logs without tx_n_at_walk: state at the
           last logged frame tagged with a press seq (end of the press phase; N reported as "press phase");
  B      = state at the end of the stimulus (release/gap) phase: frame tx_n_at_walk of the next record's walk, else the
           last logged frame tagged with a seq of the stimulus.
  Changes before->A and before->B (endpoints AND every logged frame in between, see scan()) over payload 0x01-0x76 (bytes for 0x01-0x60, bits for 0x61-0x76; 0x77 = 0xAA and
  CRC 0x7C/0x7D excluded) are compared with the expectation. Every change not in the expectation is EXTRA, except the
  F41 pad blink: bytes 0x01-0x30 (RGB k16-31) are excused only if (i) before and after are each a uniform blink phase
  (all 16 pads [69,6,0] or all 16 pads [0,0,0]) and differ, and (ii) the matched control run (--control) has an
  all-16-pad blink toggle in the same seq window (control frames n_lo-TOL .. n_hi+TOL, n from the control's own walker
  tx_n_at_walk / tagged frames). Without --control nothing is excused.
Verdicts per window: MATCH (all expected keys changed exactly as predicted in A, and B obeys release rule, no EXTRA);
  MISMATCH (expected key missing / wrong values / release rule broken); EXTRA (unpredicted change); both -> MISMATCH+EXTRA.
Expect TSV columns: trigger, expect, release, counted, basis.
  expect: comma list of "0xOO.b:o>n" (bit, 0x61-0x76) or "0xOO:o>n" (byte, 0x01-0x60), optional "0xAA-0xBB:?" (byte
  range allowed to change with unpredicted values; such a window can never be counted), "none" (no change at all).
  release: latched (B == A changes) | return (B no change) | - (B only checked for EXTRA).
usage: h17_reconcile.py <label> [--logs DIR] [--control <label>] [--expect TSV] [--n N] [--plant "TRIG=EXPECT"]
       [--f27 TSV] [--out NAME]"""
import json, sys, csv
from pathlib import Path
HERE = Path(__file__).resolve().parent
F27 = HERE.parent / "H13-app-frame-producer-160-20261213/h13_payload_map.tsv"
args = sys.argv[1:]; label = args[0]
def opt(name, default=None): return args[args.index(name) + 1] if name in args else default
S = Path(opt("--logs", str(HERE / "scratch")))
ctl = opt("--control"); plant = opt("--plant"); N = int(opt("--n", "3"))
EXPECT = Path(opt("--expect", str(HERE / "scratch/h17r2_expect.tsv")))
if "--f27" in args: F27 = Path(opt("--f27"))
OUT = opt("--out", f"{label}-r2reconcile{'-planted' if plant else ''}.json")
BLINK_ON, BLINK_OFF = bytes([69, 6, 0] * 16), bytes(48)
TOL = 2


def load(lbl):
    ev = [json.loads(l) for l in open(S / f"{lbl}-events.jsonl")]
    plan = json.load(open(S / f"{lbl}-plan.json"))
    frames, elems = {}, {}
    for r in ev:
        if r["kind"] in ("tx_full", "tx_diff"): frames[r["n"]] = (bytes.fromhex(r["hex"]), r["seq"])
        if r.get("at") == "prod_exit": elems[r["prod_n"]] = r["changes"]
    walks = {}
    for r in ev:
        if r.get("at") == "walker_entry" and r["seq"] not in walks: walks[r["seq"]] = r
    return ev, plan, frames, elems, walks


# ---------------------------------------------------------------- JOIN (unchanged from h15_reconcile.py)
def join(frames, elems):
    f27 = list(csv.DictReader(open(F27), delimiter="\t"))
    state, bad, checked = {}, [], 0
    cur = None
    for n in sorted(set(frames) | set(elems)):
        for c in elems.get(n, []):
            if c["new"] is None: state.pop((c["kind"], c["k"]), None)
            else: state[(c["kind"], c["k"])] = c["new"]
        if n in frames: cur = frames[n][0]
        if cur is None or not state: continue
        checked += 1
        exp = bytearray(128); exp[0] = 2; exp[0x77] = 0xAA
        for row in f27:
            if row["kind"] == "fixed": continue
            k, off = int(row["k"]), int(row["off"], 16)
            v = state.get((row["kind"], k))
            if row["kind"] == "rgb":
                exp[off] = (v or [0, 0, 0])[{"c0": 0, "c1": 1, "c2": 2}[row["src"]]]
            elif v:
                bitv = (v[0] & 1) if row["src"] == "on" else (v[0] & v[1] & 1)
                exp[off] |= bitv << int(row["bit"])
        for i in list(range(0, 0x66)) + [0x69, 0x6a, 0x6b, 0x6c, 0x6d] + list(range(0x6f, 0x7c)):
            if exp[i] != cur[i]: bad.append({"n": n, "off": hex(i), "expected": exp[i], "tx": cur[i]})
    return {"frames_checked_at_change_points": checked, "mismatches": bad[:20], "mismatch_count": len(bad)}


# ---------------------------------------------------------------- frame state helpers
def state_at(frames, n):
    ks = [k for k in frames if k <= n]
    return frames[max(ks)][0] if ks else None


def last_n_with_seq(frames, pred):
    ks = [k for k, (_, s) in frames.items() if s is not None and pred(s)]
    return max(ks) if ks else None


def changes(a, b):  # -> dict key -> (old, new)
    out = {}
    for i in range(1, 0x77):
        if a[i] == b[i]: continue
        if i <= 0x60: out[f"0x{i:02x}"] = (a[i], b[i])
        else:
            for bit in range(8):
                o, nn = a[i] >> bit & 1, b[i] >> bit & 1
                if o != nn: out[f"0x{i:02x}.{bit}"] = (o, nn)
    return out


def phase(fr):
    p = fr[1:0x31]
    return "on" if p == BLINK_ON else "off" if p == BLINK_OFF else None


def blink_toggles(frames):  # frame numbers where the pad region toggles between the two uniform blink phases
    out, prev = [], None
    for n in sorted(frames):
        ph = phase(frames[n][0])
        if prev is not None and ph is not None and ph != prev: out.append(n)
        prev = ph
    return out


def window_frames(frames, walks, w):
    p0, plast, wlast = w["press"][0], w["press"][-1], max(w["seqs"])
    wk = walks.get(p0)
    if wk and "tx_n_at_walk" in wk:
        nb = wk["tx_n_at_walk"]; na = nb + N; mode = f"N={N}"
    else:
        nb = last_n_with_seq(frames, lambda s: s < p0)
        na = last_n_with_seq(frames, lambda s: s <= plast); mode = "press phase (no tx_n_at_walk in log)"
    nxt = walks.get(wlast + 1)  # end of window = last frame before the walk of the next record (when logged)
    nB = nxt["tx_n_at_walk"] if nxt and "tx_n_at_walk" in nxt else last_n_with_seq(frames, lambda s: s <= wlast)
    return nb, na, nB, mode


def parse_expect(tok):
    if tok in ("none", "-", ""): return {}, []
    exact, ranges = {}, []
    for t in tok.split(","):
        key, v = t.split(":")
        if v == "?":
            a, b = key.split("-"); ranges.append((int(a, 16), int(b, 16)))
        else:
            o, nn = v.split(">"); exact[key] = (None if o == "*" else int(o), int(nn))
    return exact, ranges


def in_ranges(key, ranges):
    off = int(key.split(".")[0], 16)
    return any(a <= off <= b for a, b in ranges)


def judge(ch, exact, ranges, before, after, ctl_toggle_ok):
    extra, excused = [], []
    for k, v in sorted(ch.items()):
        if k in exact or in_ranges(k, ranges): continue
        if int(k[2:4], 16) <= 0x30 and "." not in k:
            if phase(before) and phase(after) and phase(before) != phase(after) and ctl_toggle_ok:
                excused.append(k); continue
        extra.append((k,) + v)
    miss = [(k, exp, ch.get(k)) for k, exp in exact.items()
            if exp is not None and not (ch.get(k) is not None and ch[k][1] == exp[1] and (exp[0] is None or ch[k][0] == exp[0]))]
    return extra, miss, excused


def scan(frames, nb, nend, before, exact, ranges, ctl_ok):
    """Every logged frame inside (nb, nend] (unlogged frames equal the previous logged one): unpredicted changes vs
    'before' at ANY frame are EXTRA (added after the cycle-17 plant d4 showed that an endpoint-only comparison misses an
    extra change that reverts inside the window); expected keys must not revert once changed (single transition)."""
    extra, reverted = {}, []
    seen_new = {k: False for k in exact}
    for n in sorted(x for x in frames if nb < x <= nend):
        fr = frames[n][0]
        ex, _, _ = judge(changes(before, fr), {k: None for k in exact}, ranges, before, fr, ctl_ok)
        for row in ex: extra.setdefault(row[0], (row[0], row[1], row[2], f"frame {n}"))
        for k, (o, nn) in exact.items():
            off = int(k.split(".")[0], 16); val = (fr[off] >> int(k.split(".")[1]) & 1) if "." in k else fr[off]
            if val == nn: seen_new[k] = True
            elif seen_new[k] and k not in reverted: reverted.append(k)
    return list(extra.values()), reverted


ev, plan, frames, elems, walks = load(label)
exp = {r["trigger"]: r for r in csv.DictReader((l for l in open(EXPECT) if not l.startswith("#")), delimiter="\t")}
if plant:
    t, e = plant.split("=", 1); exp[t] = dict(exp[t], expect=e); print("PLANTED", t, e)
cev = cframes = cwalks = ctog = None
if ctl:
    cev, _, cframes, _, cwalks = load(ctl); ctog = blink_toggles(cframes)

windows = {}
for p in plan:
    if p["stimulus"] == "BASE": continue
    w = windows.setdefault(p["stimulus"], {"seqs": [], "press": [], "x25_ok": p["x25_ok"]})
    w["seqs"].append(p["seq"])
    if p["phase"] == "press": w["press"].append(p["seq"])

rep = {"label": label, "control": ctl, "logs": str(S), "N": N, "expect_file": str(EXPECT),
       "join": join(frames, elems), "windows": {}}
for name, w in windows.items():
    if not any(s in walks for s in w["seqs"]) and w["x25_ok"]:
        continue  # never injected (deadline)
    if not w["x25_ok"] and not any(r.get("seq") in w["seqs"] for r in ev if r["kind"] in ("rx_enqueue", "hook")):
        continue
    nb, na, nB, mode = window_frames(frames, walks, w)
    if nb is None or na is None or nB is None:
        rep["windows"][name] = {"verdict": "NO_FRAMES"}; print(f"{name:20s} NO_FRAMES"); continue
    before, A, B = state_at(frames, nb), state_at(frames, max(na, nb)), state_at(frames, max(nB, nb))
    chA, chB = changes(before, A), changes(before, B)
    ctl_ok_A = ctl_ok_B = False
    if ctl:
        cnb, cna, cnB, _ = window_frames(cframes, cwalks, w)
        if cnb is not None:
            ctl_ok_A = any(cnb - TOL <= t <= (cna or cnb) + TOL for t in ctog)
            ctl_ok_B = any(cnb - TOL <= t <= (cnB or cnb) + TOL for t in ctog)
    e = exp.get(name, {"expect": "none", "release": "-", "counted": "no", "basis": "no row"})
    exact, ranges = parse_expect(e["expect"])
    exA, miss, excA = judge(chA, exact, ranges, before, A, ctl_ok_A)
    rel = e["release"]
    exB_exact = dict(exact) if rel == "latched" else {} if rel == "return" else None
    if exB_exact is None:
        exB, missB, excB = judge(chB, {k: chB[k] for k in chB if k in exact}, ranges, before, B, ctl_ok_B); missB = []
    else:
        exB, missB, excB = judge(chB, exB_exact, ranges, before, B, ctl_ok_B)
    sA, revA = scan(frames, nb, max(na, nb), before, exact, ranges, ctl_ok_A)
    sB, revB = scan(frames, nb, max(nB, nb), before, exact, ranges, ctl_ok_B)
    exA = exA + [x for x in sA if x[0] not in {y[0] for y in exA}]
    exB = exB + [x for x in sB if x[0] not in {y[0] for y in exB}]
    if rel == "latched" and revB: missB = missB + [(k, "reverted inside window", None) for k in revB]
    first = None
    for k in (exact if mode.startswith("N=") else []):  # N only measurable with tx_n_at_walk  # latency: first frame after n_walk where the key has its new value
        for n in sorted(x for x in frames if nb < x <= (nB or nb)):
            fr = frames[n][0]; off = int(k.split(".")[0].split("-")[0], 16)
            val = (fr[off] >> int(k.split(".")[1]) & 1) if "." in k else fr[off]
            if val == exact[k][1]: first = (n, n - nb) if first is None or n < first[0] else first; break
    tags = []
    if miss or missB: tags.append("MISMATCH")
    if exA or exB: tags.append("EXTRA")
    verdict = "+".join(tags) or "MATCH"
    if name not in exp: verdict = "UNPREDICTED" + ("(changes)" if exA or exB else "(no change)")
    if ranges and verdict == "MATCH": verdict = "MATCH(range-allowed; not countable)"
    rep["windows"][name] = {
        "verdict": verdict, "counted": e.get("counted"), "expect": e["expect"], "release": rel, "mode": mode,
        "frame_before": nb, "frame_A": na, "frame_B": nB, "first_change_frame_and_N": first,
        "changes_A": {k: list(v) for k, v in chA.items()}, "changes_B_count": len(chB),
        "extra_A": exA, "extra_B": exB, "missing_or_wrong_A": miss, "missing_or_wrong_B": missB,
        "blink_excused_A": len(excA), "blink_excused_B": len(excB), "control_blink_in_window": [ctl_ok_A, ctl_ok_B]}
    note = (f"A:{sorted(chA)[:6]}{'…' if len(chA) > 6 else ''} excused {len(excA)}/{len(excB)}"
            + (f" EXTRA {(exA + exB)[:3]}" if exA or exB else "") + (f" MISS {(miss + missB)[:2]}" if miss or missB else "")
            + (f" first {first}" if first else ""))
    print(f"{name:20s} {verdict:10s} {note[:260]}")
print("JOIN", json.dumps(rep["join"])[:300])
(HERE / "scratch" / OUT).write_text(json.dumps(rep, indent=1) + "\n")
print("WROTE", HERE / "scratch" / OUT)
