"""H10 offline checker (plain python3, no emulator): validates captured Tx frames and Rx hook events from a
h10_tx_capture.py run. Usage: python3 -I h10_check_frames.py <label>. Writes scratch/<label>-check.json."""
import collections, json, statistics, struct, sys
from pathlib import Path

S = Path(__file__).resolve().parent / "scratch"
label = sys.argv[1]
res = json.loads((S / f"{label}-result.json").read_text())
ev = [json.loads(l) for l in (S / f"{label}-events.jsonl").read_text().splitlines()]


def crc_x25(d):
    v = 0xffff
    for b in d:
        v ^= b
        for _ in range(8): v = (v >> 1) ^ (0x8408 if v & 1 else 0)
    return v ^ 0xffff


def crc_ccitt_false(d):  # alternative variant (non-reflected, no xorout)
    v = 0xffff
    for b in d:
        v ^= b << 8
        for _ in range(8): v = ((v << 1) ^ 0x1021) & 0xffff if v & 0x8000 else (v << 1) & 0xffff
    return v


def crc_kermit(d):  # alternative variant (reflected, init 0, no xorout)
    v = 0
    for b in d:
        v ^= b
        for _ in range(8): v = (v >> 1) ^ (0x8408 if v & 1 else 0)
    return v


assert crc_x25(b"123456789") == 0x906E, "X-25 check value"


def check_frame(data):
    """Return list of problems for one 128-byte app->panel frame (F03/F18/F26-F28 expectations)."""
    p = []
    if len(data) != 128: p.append(f"len {len(data)}"); return p
    if data[0] != 2: p.append(f"byte0 0x{data[0]:02x} != 0x02")
    if data[0] >= 0xF0: p.append("byte0 in 0xF0-0xFF (command/mode range)")
    if data[0x77] != 0xAA: p.append(f"[0x77] 0x{data[0x77]:02x} != 0xAA")
    stored = struct.unpack_from("<H", data, 0x7c)[0]
    if crc_x25(data[:0x7c]) != stored: p.append(f"CRC mismatch stored 0x{stored:04x} computed 0x{crc_x25(data[:0x7c]):04x}")
    return p


deadline_t = next((e["t"] for e in ev if e["kind"] == "deadline_stop"), None)
frames_all = res["tx_frames"]
frames = [f for f in frames_all if deadline_t is None or f["t"] <= deadline_t]
out = {"label": label, "deadline_t": deadline_t, "frames_total_captured": len(frames_all),
       "frames_before_deadline": len(frames), "faults": res["faults"], "uithread": res["uithread"]}
bad, xfer_bad, buf_bad, stack_bad, alt_match = [], 0, 0, 0, collections.Counter()
payloads = collections.Counter()
for i, f in enumerate(frames):
    if len(f["parts"]) != 1: xfer_bad += 1; bad.append((i, "parts != 1")); continue
    pt = f["parts"][0]
    if (pt["multi_id"], pt["part_id"], pt["part_num"], pt["bytes"], f["cmd"]) != (0, 0, 1, 128, "0x40107000"): xfer_bad += 1
    data = bytes.fromhex(pt["data"])
    probs = check_frame(data)
    if probs: bad.append((i, probs))
    if not f.get("tx_buf_is_uithread_frame_buf", pt["tx_buf"] == res["uithread"]["frame_buf"]): buf_bad += 1
    if f.get("same_as_last_builder_stack_frame") is False: stack_bad += 1
    if crc_ccitt_false(data[:0x7c]) == struct.unpack_from("<H", data, 0x7c)[0]: alt_match["ccitt_false"] += 1
    if crc_kermit(data[:0x7c]) == struct.unpack_from("<H", data, 0x7c)[0]: alt_match["kermit"] += 1
    payloads[data.hex()] += 1
ts = [f["t"] for f in frames]
gaps = [b - a for a, b in zip(ts, ts[1:])]
out.update({
    "frames_with_problems": len(bad), "first_problems": bad[:5], "xfer_struct_mismatch": xfer_bad,
    "tx_buf_not_uithread_frame_buf": buf_bad, "not_equal_builder_stack_frame": stack_bad,
    "frames_matching_alt_crc": dict(alt_match),
    "threads": dict(collections.Counter(f.get("thread_name") for f in frames)),
    "fds": dict(collections.Counter(f["fd"] for f in frames)),
    "t_first": ts[0] if ts else None, "t_last": ts[-1] if ts else None,
    "gap_s": {"min": min(gaps), "median": statistics.median(gaps), "max": max(gaps)} if gaps else None,
    "distinct_payloads": len(payloads),
    "payload_examples": [{"count": c, "nonzero_offsets": [hex(i) for i, b in enumerate(bytes.fromhex(h)) if b][:40]}
                         for h, c in payloads.most_common(3)],
})
# Rx view from hook events
rx = collections.defaultdict(dict)
for e in ev:
    if e.get("kind") == "hook" and e.get("record"):
        r = rx[e["record"]]
        if e["at"] == "conv_crc_compare": r["stored"], r["computed"] = e["stored_le_7c"], e["computed"]
        elif e["at"] == "conv_crc_PASS_path": r["crc_path"] = "PASS"
        elif e["at"] == "conv_crc_FAIL_path": r["crc_path"] = "FAIL"
        elif e["at"] == "conv_return": r["ret"] = e["r0"]
        elif e["at"] == "listener_call": r["listener"] = e["target"]
        elif e["at"] == "conv_entry": r["byte0"] = e["byte0"]
out["rx"] = rx
F27_MAP = {0x00, 0x77, 0x7c, 0x7d} | set(range(0x01, 0x6c)) | {0x6e}
nz = sorted({i for f in frames for i, b in enumerate(bytes.fromhex(f["parts"][0]["data"])) if b})
out["nonzero_offsets_union"] = [hex(i) for i in nz if not 0x01 <= i <= 0x60] + (["0x01-0x60 (some)"] if any(0x01 <= i <= 0x60 for i in nz) else [])
out["nonzero_outside_F27_map"] = [hex(i) for i in nz if i not in F27_MAP]
trig = collections.Counter((e.get("thread_name"), e.get("lr"), e.get("count")) for e in ev if e["kind"] == "ipc_write")
out["ipc_write_sources_logged"] = [list(k) + [v] for k, v in trig.most_common(5)]
# C5 negative controls on a real captured frame
if frames:
    good = bytes.fromhex(frames[0]["parts"][0]["data"])
    flip = bytearray(good); flip[0x10] ^= 0x01
    f0 = bytearray(good); f0[0] = 0xF0
    f0crc = bytearray(f0); struct.pack_into("<H", f0crc, 0x7c, crc_x25(f0crc[:0x7c]))
    out["negative_controls"] = {"unmodified": check_frame(good), "byte_0x10_flipped": check_frame(bytes(flip)),
                                "byte0_F0_crc_stale": check_frame(bytes(f0)),
                                "byte0_F0_crc_recomputed": check_frame(bytes(f0crc))}
(S / f"{label}-check.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
print(json.dumps(out, indent=1, default=str)[:6000])
