#!/usr/bin/env python3
"""upd_trailer.py — read / verify / recompute the SP-16 .UPD container trailer (marker + CRC32).

Public port (2026-12-12) of the research tool of the same name from the private 1.60 feature-building workspace
("HF" in docs/upd-agent-guide/EVIDENCE.md). Algorithm and refusals unchanged; only the input location changed:
the stock inputs are read from $SP16_BASE (see sp16base.py) instead of the research folder's base/. Finding IDs
such as U-F55 / HF-F12 / H03 refer to the research ledgers summarized in docs/upd-agent-guide/EVIDENCE.md.

Never decrypts, never reads the AES key. Stdlib only. Run with:  python3 -I tools/upd/upd_trailer.py ...

Trailer model (static-source, from check_sig 1.60 sha256 217835e2…929ac11 `main`@0x8564 and
`common_crc32`@0x8900, re-derived in the research experiment HF H01; cf. U-F14/U-F51):
  T = size - 0x14
  [T, T+4)        marker; check_sig compares only these 4 bytes against "LIVE" (memcmp n=4)
  [T+4, T+0xb)    rest of the 11-byte tag "LIVESAMPLER" — NOT compared
  [T+0xb, T+0x10) 5-byte version string printed by check_sig ("signature ok. version = %s")
  [T+0x10, size)  CRC32 little-endian (32-bit int load) of [0, T)
  CRC32 = reflected poly 0xEDB88320, init/xorout 0xFFFFFFFF (== zlib.crc32).
check_sig return codes: 0 accept; 1 marker absent; 255 (0xff) CRC mismatch; -1 (also exit 255) I/O error.

Subcommands
  info    <pkg>                      print fields + predicted check_sig verdict (exit 0)
  verify  <pkg>                      predict check_sig: exit 0 ACCEPT, 1 REJECT(1) marker, 255 REJECT(255) crc,
                                     3 UNDEFINED (file shorter than the trailer), 2 usage/IO error
  recompute <in> -o <out>            copy <in> to <out> (unless same path) and store CRC32([0,T)) at size-4
  xor     <in> -o <out> --offset N --value V   copy and XOR one byte (offset may be negative = from end)
  truncate <in> -o <out> --drop N    copy without its last N bytes
  append  <in> -o <out> --bytes HEX  copy and append bytes
Writes refuse any output path under $SP16_BASE and so never overwrite a pinned base input.
Any input that resolves under $SP16_BASE must be the pinned 1.60 .UPD (sp16base.py) or it refuses.
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys
import zlib

TRAILER = 0x14
MARKER4 = b"LIVE"
TAG11 = b"LIVESAMPLER"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sp16base  # noqa: E402
PINNED = {sp16base.STOCK_UPD: sp16base.PIN_UPD}
EXIT_USAGE = 2
EXIT_UNDEF = 3
CHUNK = 1 << 20


def die(msg, code=EXIT_USAGE):
    sys.stderr.write("upd_trailer: REFUSE/ERROR: %s\n" % msg)
    sys.exit(code)


def under_base(path):
    return sp16base.under_base(path)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(CHUNK), b""):
            h.update(c)
    return h.hexdigest()


def check_input(path):
    if not os.path.isfile(path):
        die("no such file: %s" % path)
    rp = os.path.realpath(path)
    if under_base(rp):
        pin = PINNED.get(rp)
        if pin is None:
            die("input under $SP16_BASE is not the pinned 1.60 package: %s" % rp)
        got = sha256_file(rp)
        if got != pin:
            die("pinned base input hash mismatch for %s (got %s)" % (rp, got))
    return rp


def check_output(path):
    rp = os.path.realpath(path)
    if under_base(rp) or under_base(os.path.dirname(rp)):
        die("refusing to write under $SP16_BASE: %s" % rp)
    return rp


def crc_body(path, body_end):
    crc = 0
    left = body_end
    with open(path, "rb") as fh:
        while left > 0:
            c = fh.read(min(CHUNK, left))
            if not c:
                break
            crc = zlib.crc32(c, crc)
            left -= len(c)
    return crc & 0xFFFFFFFF


def inspect(path):
    size = os.path.getsize(path)
    r = {"path": path, "size": size}
    if size < TRAILER:
        r["verdict"], r["code"] = "UNDEFINED(file shorter than 0x14-byte trailer)", EXIT_UNDEF
        return r
    t = size - TRAILER
    with open(path, "rb") as fh:
        fh.seek(t)
        tr = fh.read(TRAILER)
    r["trailer_off"] = t
    r["marker4"] = tr[:4]
    r["tag11"] = tr[:11]
    r["version5"] = tr[0xb:0x10]
    r["stored_crc"] = struct.unpack("<I", tr[0x10:0x14])[0]
    if tr[:4] != MARKER4:
        r["verdict"], r["code"] = "REJECT(1) marker", 1
        return r
    r["computed_crc"] = crc_body(path, t)
    if r["computed_crc"] != r["stored_crc"]:
        r["verdict"], r["code"] = "REJECT(255) crc", 255
    else:
        r["verdict"], r["code"] = "ACCEPT", 0
    return r


def show(r):
    out = ["path=%s" % r["path"], "size=%d" % r["size"]]
    if "trailer_off" in r:
        out += ["trailer_off=0x%x" % r["trailer_off"],
                "marker4=%r ok=%s" % (r["marker4"], r["marker4"] == MARKER4),
                "tag11=%r full_tag=%s" % (r["tag11"], r["tag11"] == TAG11),
                "version5=%r" % r["version5"],
                "stored_crc=%08x" % r["stored_crc"]]
        if "computed_crc" in r:
            out.append("computed_crc=%08x" % r["computed_crc"])
        else:
            out.append("computed_crc=(not computed: check_sig stops at marker)")
    out.append("predicted_check_sig=%s" % r["verdict"])
    return "\n".join(out)


def copy_to(src, dst):
    if os.path.realpath(src) != dst:
        shutil.copyfile(src, dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("info", "verify"):
        p = sub.add_parser(name)
        p.add_argument("pkg")
    p = sub.add_parser("recompute"); p.add_argument("pkg"); p.add_argument("-o", "--out", required=True)
    p = sub.add_parser("xor"); p.add_argument("pkg"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--offset", required=True, type=lambda s: int(s, 0))
    p.add_argument("--value", required=True, type=lambda s: int(s, 0))
    p = sub.add_parser("truncate"); p.add_argument("pkg"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--drop", required=True, type=int)
    p = sub.add_parser("append"); p.add_argument("pkg"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--bytes", required=True)
    a = ap.parse_args()

    src = check_input(a.pkg)
    if a.cmd in ("info", "verify"):
        r = inspect(src)
        print(show(r))
        sys.exit(0 if a.cmd == "info" else r["code"])

    dst = check_output(a.out)
    if a.cmd == "recompute":
        copy_to(src, dst)
        size = os.path.getsize(dst)
        if size < TRAILER:
            die("file shorter than trailer")
        crc = crc_body(dst, size - TRAILER)
        with open(dst, "r+b") as fh:
            fh.seek(size - 4)
            old = struct.unpack("<I", fh.read(4))[0]
            fh.seek(size - 4)
            fh.write(struct.pack("<I", crc))
        print("recompute: %s stored_crc %08x -> %08x over [0,0x%x)" % (dst, old, crc, size - TRAILER))
    elif a.cmd == "xor":
        if not 0 < a.value <= 0xFF:
            die("--value must be 1..255")
        copy_to(src, dst)
        size = os.path.getsize(dst)
        off = a.offset if a.offset >= 0 else size + a.offset
        if not 0 <= off < size:
            die("offset out of range")
        with open(dst, "r+b") as fh:
            fh.seek(off); b = fh.read(1)[0]
            fh.seek(off); fh.write(bytes([b ^ a.value]))
        print("xor: %s offset 0x%x (size-0x%x) ^= 0x%02x" % (dst, off, size - off, a.value))
    elif a.cmd == "truncate":
        copy_to(src, dst)
        size = os.path.getsize(dst)
        if not 0 < a.drop < size:
            die("--drop out of range")
        with open(dst, "r+b") as fh:
            fh.truncate(size - a.drop)
        print("truncate: %s %d -> %d bytes" % (dst, size, size - a.drop))
    elif a.cmd == "append":
        extra = bytes.fromhex(a.bytes)
        copy_to(src, dst)
        with open(dst, "ab") as fh:
            fh.write(extra)
        print("append: %s +%d bytes" % (dst, len(extra)))
    print("sha256=%s" % sha256_file(dst))


if __name__ == "__main__":
    main()
