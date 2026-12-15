"""H11 reconciler: per stimulus window, compare observed control changes (emulated hooks, scratch/<label>-events.jsonl,
windows from scratch/<label>-plan.json) with static predictions (h11_predictions.tsv). Stdlib only, host-side, no emulator.
Usage: python3 h11_reconcile.py <label> [--plant "S01_play_0x02b3=UIButton:7"] -> scratch/<label>-reconcile[-planted].json"""
import json, sys, collections
from pathlib import Path

HERE = Path(__file__).resolve().parent
label = sys.argv[1]
plant = sys.argv[sys.argv.index("--plant") + 1] if "--plant" in sys.argv else None
plan = json.loads((HERE / "scratch" / f"{label}-plan.json").read_text())
ev = [json.loads(l) for l in open(HERE / "scratch" / f"{label}-events.jsonl")]
pred = {}
for line in open(HERE / "h11_predictions.tsv"):
    if line.startswith("#") or line.startswith("stimulus"): continue
    s, cls, cid, pv, rv, mn, src = line.rstrip("\n").split("\t")
    pred[s] = {"ctl": None if cls == "-" else f"{cls}:{cid}", "press": pv, "release": rv, "must_not": mn, "src": src}
if plant:
    s, ctl = plant.split("="); pred[s] = dict(pred[s], ctl=ctl, src="PLANTED WRONG PREDICTION")
stim_of = {p["seq"]: (p["stimulus"], p["phase"]) for p in plan}
UPD = {"UIButton_update": "pressed", "UIPad_update": "value", "UIVolume_update": "value",
       "UIRotaryEncoder_rotate": "delta", "UIRotaryEncoder_press": "pressed"}
walked = {e["seq"] for e in ev if e.get("at") == "walker_entry" and e.get("seq") is not None}
first_walk = min(walked) if walked else None
obs = collections.defaultdict(list)          # stimulus -> [(seq, phase, ctl, value)]
notify = collections.defaultdict(list)       # stimulus -> observer calls
for e in ev:
    if e.get("kind") != "hook" or e.get("seq") is None: continue
    st, ph = stim_of[e["seq"]]
    if e["at"] in UPD:
        if e["at"] == "UIRotaryEncoder_press": continue
        obs[st].append((e["seq"], ph, f'{e["cls"]}:{e["id"]}', e[UPD[e["at"]]]))
    elif "obs" in e["at"] or "notify" in e["at"]:
        notify[st].append({"seq": e["seq"], "at": e["at"], "ctl": f'{e["cls"]}:{e["id"]}', "slot": e.get("slot"),
                           "value": e.get("value", e.get("pressed")), "rtti": e.get("rtti"),
                           "observers": [o.get("rtti") for o in e.get("observers", [])]})
out = {"label": label, "planted": plant, "first_walked_seq": first_walk, "results": {}}
base = [o for o in obs["BASE"] if o[0] != first_walk]
out["baseline_changes_after_first_frame"] = base
planned = {p["stimulus"] for p in plan}
delivered = {e["seq"] for e in ev if e.get("kind") == "rx_enqueue"}
for s, p in pred.items():
    if s not in planned: continue
    if not any(stim_of[q][0] == s for q in delivered):
        out["results"][s] = {"verdict": "NOT_DELIVERED", "problems": ["stimulus never injected"]}; continue
    rows = obs.get(s, [])
    seen = sorted({r[2] for r in rows})
    press_vals = [r[3] for r in rows if r[1] == "press" and r[2] == p["ctl"]]
    rel_vals = [r[3] for r in rows if r[1] == "release" and r[2] == p["ctl"]]
    problems = []
    if p["ctl"] is None:
        if rows: problems.append(f"expected no control change, saw {seen}")
    else:
        if p["ctl"] not in seen: problems.append(f"predicted {p['ctl']} not observed")
        if str(p["press"]) not in map(str, press_vals): problems.append(f"press value {p['press']} not in {press_vals}")
        if str(p["release"]) not in map(str, rel_vals): problems.append(f"release value {p['release']} not in {rel_vals}")
        extra = [c for c in seen if c != p["ctl"]]
        if extra: problems.append(f"other controls changed: {extra}")
    if p["must_not"] != "-" and p["must_not"] in seen: problems.append(f"original target {p['must_not']} was hit")
    out["results"][s] = {"verdict": "MATCH" if not problems else "MISMATCH", "problems": problems,
                         "predicted": p["ctl"], "observed_controls": seen, "press_values": press_vals,
                         "release_values": rel_vals, "seqs": sorted({r[0] for r in rows}), "source": p["src"],
                         "observer_calls": notify.get(s, [])[:12]}
# C1/C4 side facts
ui = [e for e in ev if e.get("kind") == "hook" and e["at"].startswith("UI")]
out["ui_events_outside_walk"] = sum(1 for e in ui if e.get("seq") is None)
out["ui_event_threads"] = dict(collections.Counter(e["thread"] for e in ui))
out["baseline_notify_after_first_frame"] = dict(collections.Counter(
    f'{e["at"]}:{e["cls"]}:{e["id"]}' for e in ui if e.get("seq") is not None and e["seq"] != first_walk
    and stim_of[e["seq"]][0] == "BASE" and ("notify" in e["at"] or "obs" in e["at"])))
ic = [e for e in ev if e.get("at") == "interceptor_dispatch"]
out["interceptors"] = {"dispatches": len(ic), "enabled": dict(collections.Counter(e["enabled_4"] for e in ic)),
                       "rtti": dict(collections.Counter(e.get("rtti") for e in ic)),
                       "first_t": ic[0]["t"] if ic else None}
out["masked_offsets"] = [(e["seq"], stim_of[e["seq"]], e["masked_offsets"]) for e in ev
                         if e.get("at") == "walker_after_interceptors"]
out["crc_fail_seqs"] = [e["rec_seq"] for e in ev if e.get("at") == "conv_crc_FAIL_path"]
out["walked_seqs_of_crc_fail"] = sorted(set(out["crc_fail_seqs"]) & walked)
for k in ("ui_events_outside_walk", "ui_event_threads", "baseline_notify_after_first_frame", "interceptors",
          "crc_fail_seqs", "walked_seqs_of_crc_fail"):
    print(k, json.dumps(out[k]))
print("masked_offsets", json.dumps(out["masked_offsets"]))
name = f"{label}-reconcile{'-planted' if plant else ''}.json"
(HERE / "scratch" / name).write_text(json.dumps(out, indent=1) + "\n")
for s, r in out["results"].items():
    print(f"{s:26s} {r['verdict']:8s} pred={r.get('predicted')} seen={r.get('observed_controls')} {'; '.join(r['problems'])}")
print("baseline changes after first frame:", len(base), base[:10])
print("->", HERE / "scratch" / name)
