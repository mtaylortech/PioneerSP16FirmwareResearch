#!/usr/bin/env python3
"""apply_app_patch.py — apply or revert a hash-pinned byte patch to YOUR OWN copy of a 1.60 firmware file.

New for the public release (2026-12-12). It is how this project shares application changes without distributing
Pioneer's binaries: a patch file (patches/*.json) names the stock file by SHA-256, lists each edit by ARM virtual
address with the exact old and new bytes, and pins the expected result. Patterned on the research's fail-closed
per-feature patch tools (HF H22/H23/H65/H73), generalized to a data file. Stdlib only.

Patch file format ("sp16-app-patch/1"):
  {"format": "sp16-app-patch/1", "id": "...", "title": "...",
   "target": "pdj/EP085_Main_R",                  # archive member the file replaces (for build_candidate.py)
   "base_sha256": "...", "base_size": N,          # your stock copy must match exactly
   "result_sha256": "...",                        # the patched file must match exactly
   "edits": [{"vaddr": "0x31b5a8", "old": "7d2fa0e3", "new": "4b2fa0e3", "note": "..."}],
   "status": "...", "evidence": "...", "limits": ["..."]}
Each vaddr is converted to a file offset through the ELF32 PT_LOAD segment that maps it (never hard-coded), and must
lie in an executable segment when the edit is code. Old bytes are checked even when the base hash matches.

Usage:
  apply_app_patch.py apply  <patch.json> <stock copy> <out>
  apply_app_patch.py revert <patch.json> <patched copy> <out>
  apply_app_patch.py verify <patch.json> <file>          prints PATCH-VERIFY: STOCK | PATCHED | UNKNOWN
Refusals (exit 3, nothing written): input hash or old bytes are not what the patch expects; <out> exists; result
hash mismatch. Exit 2 = usage / unreadable patch file. Output is written to <out>.partial, re-read, then renamed.

Patch files should contain only the few bytes each edit needs. A patch that carries substantial copied firmware
code needs a rights review before publication (see NOTICE.md / DISCLAIMER.md).
"""
import hashlib
import json
import os
import struct
import sys

FORMAT = "sp16-app-patch/1"
PT_LOAD = 1
PF_X = 1


class PatchError(Exception):
    pass


def sha(b):
    return hashlib.sha256(b).hexdigest()


def load_segments(data):
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise PatchError("not a little-endian ELF32 file")
    e_phoff, = struct.unpack_from("<I", data, 0x1C)
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x2A)
    segs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_offset, p_vaddr, _p_paddr, p_filesz, _p_memsz, p_flags, _p_align = struct.unpack_from("<8I", data, off)
        if p_type == PT_LOAD:
            segs.append((p_vaddr, p_filesz, p_offset, p_flags))
    return segs


def file_offset(segs, vaddr, length):
    hits = [s for s in segs if s[0] <= vaddr and vaddr + length <= s[0] + s[1]]
    if len(hits) != 1:
        raise PatchError("vaddr 0x%x (+%d) is mapped by %d PT_LOAD segments, expected exactly 1" % (vaddr, length, len(hits)))
    v, _sz, off, flags = hits[0]
    return off + (vaddr - v), bool(flags & PF_X)


def load_patch(path):
    try:
        p = json.load(open(path))
    except (OSError, ValueError) as ex:
        raise SystemExit("apply_app_patch: cannot read patch file: %s" % ex)
    if p.get("format") != FORMAT:
        raise SystemExit("apply_app_patch: %s is not %s" % (path, FORMAT))
    for e in p["edits"]:
        e["_vaddr"] = int(e["vaddr"], 0)
        e["_old"], e["_new"] = bytes.fromhex(e["old"]), bytes.fromhex(e["new"])
        if len(e["_old"]) != len(e["_new"]) or not e["_old"]:
            raise SystemExit("apply_app_patch: edit at %s: old/new must be the same non-zero length" % e["vaddr"])
    return p


def transform(p, data, forward):
    want_in = p["base_sha256"] if forward else p["result_sha256"]
    want_out = p["result_sha256"] if forward else p["base_sha256"]
    if sha(data) != want_in:
        raise PatchError("input sha256 %s is not the expected %s (%s)" % (sha(data), want_in,
                         "stock base" if forward else "patched result"))
    segs = load_segments(data)
    buf = bytearray(data)
    for e in p["edits"]:
        src, dst = (e["_old"], e["_new"]) if forward else (e["_new"], e["_old"])
        off, _x = file_offset(segs, e["_vaddr"], len(src))
        if bytes(buf[off:off + len(src)]) != src:
            raise PatchError("bytes at vaddr %s are %s, expected %s" % (e["vaddr"], buf[off:off + len(src)].hex(), src.hex()))
        buf[off:off + len(dst)] = dst
    out = bytes(buf)
    if sha(out) != want_out:
        raise PatchError("result sha256 %s is not the expected %s" % (sha(out), want_out))
    return out


def classify(p, data):
    h = sha(data)
    return "STOCK" if h == p["base_sha256"] else "PATCHED" if h == p["result_sha256"] else "UNKNOWN"


def main():
    if len(sys.argv) < 4 or sys.argv[1] not in ("apply", "revert", "verify"):
        sys.exit(__doc__)
    cmd, patch_path = sys.argv[1], sys.argv[2]
    p = load_patch(patch_path)
    data = open(sys.argv[3], "rb").read()
    if cmd == "verify":
        c = classify(p, data)
        print("PATCH-VERIFY: %s (%s, sha256 %s)" % (c, p["id"], sha(data)))
        sys.exit(0 if c != "UNKNOWN" else 10)
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    out = sys.argv[4]
    try:
        if os.path.lexists(out) or os.path.lexists(out + ".partial"):
            raise PatchError("output %s (or its .partial) already exists; choose a fresh name" % out)
        res = transform(p, data, cmd == "apply")
        tmp = out + ".partial"
        with open(tmp, "wb") as fh:
            fh.write(res)
            fh.flush()
            os.fsync(fh.fileno())
        if sha(open(tmp, "rb").read()) != sha(res):
            raise PatchError("re-read of %s does not match" % tmp)
        os.chmod(tmp, 0o755)
        os.replace(tmp, out)
    except PatchError as ex:
        sys.stderr.write("apply_app_patch: REFUSE: %s\n" % ex)
        sys.exit(3)
    print("%s: %s -> %s sha256 %s (%d edit(s))" % (cmd, p["id"], out, sha(res), len(p["edits"])))


if __name__ == "__main__":
    main()
