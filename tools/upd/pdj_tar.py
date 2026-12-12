#!/usr/bin/env python3
"""pdj_tar.py — rebuild and diff the SP-16 `images/pdj.tar.gz` payload without host extraction (H02).

Public port (2026-12-12) of the research tool of the same name (private 1.60 feature-building workspace, "HF" in
docs/upd-agent-guide/EVIDENCE.md). Logic unchanged; stock inputs are read from $SP16_BASE (sp16base.py).
Experiment IDs (H03, H05, ...) and finding IDs (U-F.., F..) refer to those private research ledgers.
Port change: the "gnu" compressor runs the host's own `gzip` (the research ran GNU gzip 1.14 inside a Linux VM).

Why no host extraction: a naive extract/re-tar on macOS loses uid/gid/uname/mode (U-F56 "metadata gotcha").
This tool works on the tar *stream*: every unchanged member's original 512-byte header(s) and data blocks are
copied byte-for-byte; only edited members get a patched header (size/mode field + checksum), and added members
get a GNU-format header with uid/gid 0, uname/gname root. The archive end (zero blocks + record padding) is
copied from the source, so a no-edit rebuild is byte-identical to the source tar.

Stock 1.60 pdj.tar.gz (sha256 c529afb5…): GNU tar (magic "ustar  \\0"), 22 members, all root:root uid/gid 0,
mtime 1569374867; gzip header FLG 0 (no name), MTIME 1569374867, XFL 0, OS 3 (Unix). Its deflate stream is
reproduced exactly by GNU gzip 1.14 `gzip -6 -n` (H02 probe), not by Python zlib at any level. Other gzip versions
are not verified to reproduce it; the builder records `gzip --version` in its manifest.

Library API (used by build_candidate.py):
  read_tar_gz(path) -> (tar_bytes, gzip_header_dict)
  rewrite_tar(tar_bytes, replace={member: bytes}, chmod={member: mode}, add=[(member, bytes, mode)]) -> tar_bytes
  gzip_bytes(tar_bytes, mtime, compressor="zlib"|"gnu") -> gz_bytes   (gnu: tar piped to host `gzip -6 -n -c`)
  members(tar_bytes) -> [dict]  ;  diff_members(a, b) -> [str]
CLI:
  pdj_tar.py diff <stock.tar.gz> <candidate.tar.gz>   exit 0 = no member-level difference, 1 = differences
  pdj_tar.py list <x.tar.gz>
"""
import gzip
import hashlib
import io
import os
import struct
import subprocess
import sys
import tarfile
import tempfile
import zlib

BLOCK = 512


class PdjError(Exception):
    pass


def read_tar_gz(path):
    b = open(path, "rb").read()
    if b[:3] != b"\x1f\x8b\x08":
        raise PdjError("not a gzip deflate stream: %s" % path)
    hdr = {"flg": b[3], "mtime": struct.unpack("<I", b[4:8])[0], "xfl": b[8], "os": b[9]}
    return gzip.decompress(b), hdr


def _members_raw(tar_bytes):
    t = tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:")
    ms = t.getmembers()
    out = []
    for m in ms:
        end = m.offset_data + ((m.size + BLOCK - 1) // BLOCK) * BLOCK if m.isreg() else m.offset_data
        out.append((m, m.offset, m.offset_data, end))
    return out


def _safe_member(name):
    if name.startswith("/") or ".." in name.split("/") or not name.startswith("pdj/"):
        raise PdjError("refusing member name outside pdj/: %r" % name)


def _set_field(h, off, width, value):
    s = ("%0*o" % (width - 1, value)).encode() + b"\0"
    if len(s) != width:
        raise PdjError("value %r does not fit tar field width %d" % (value, width))
    h[off:off + width] = s


def _fix_chksum(h):
    h[148:156] = b" " * 8
    c = sum(h)
    h[148:156] = ("%06o" % c).encode() + b"\0 "   # GNU tar layout, as in the stock headers


def rewrite_tar(tar_bytes, replace=None, chmod=None, add=None):
    replace = dict(replace or {})
    chmod = dict(chmod or {})
    add = list(add or [])
    for n in list(replace) + list(chmod) + [a[0] for a in add]:
        _safe_member(n)
    raw = _members_raw(tar_bytes)
    names = [m.name for m, _, _, _ in raw]
    for n in list(replace) + list(chmod):
        if n not in names:
            raise PdjError("member not in source tar: %s" % n)
    for n, _, _ in add:
        if n in names:
            raise PdjError("member already exists (use replace): %s" % n)
        if os.path.dirname(n) not in names:
            raise PdjError("parent directory of %s is not a member" % n)
    out = bytearray()
    for m, off, doff, end in raw:
        if m.name not in replace and m.name not in chmod:
            out += tar_bytes[off:end]
            continue
        if doff - off != BLOCK:
            raise PdjError("member %s uses extended headers; editing not supported" % m.name)
        h = bytearray(tar_bytes[off:doff])
        data = tar_bytes[doff:doff + m.size]
        if m.name in replace:
            if not m.isreg():
                raise PdjError("replace target is not a regular file: %s" % m.name)
            data = replace[m.name]
            _set_field(h, 124, 12, len(data))
        if m.name in chmod:
            _set_field(h, 100, 8, chmod[m.name] & 0o7777)
        _fix_chksum(h)
        out += h + data + bytes((-len(data)) % BLOCK)
    last_end = raw[-1][3] if raw else 0
    for n, data, mode in add:
        ti = tarfile.TarInfo(n)
        ti.size, ti.mode, ti.uid, ti.gid, ti.uname, ti.gname = len(data), mode & 0o7777, 0, 0, "root", "root"
        ti.mtime = raw[0][0].mtime if raw else 0
        ti.type = tarfile.REGTYPE
        out += ti.tobuf(tarfile.GNU_FORMAT, "utf-8", "surrogateescape") + data + bytes((-len(data)) % BLOCK)
    tail = tar_bytes[last_end:]                       # end-of-archive zero blocks + record padding
    if any(tail):
        raise PdjError("source tar has non-zero bytes after the last member")
    out += tail
    rec = 20 * BLOCK
    if len(out) % rec:                                 # keep whole 10240-byte records, like GNU tar
        out += bytes(rec - len(out) % rec)
    return bytes(out)


def gnu_gzip_version(cmd=None):
    cmd = cmd or os.environ.get("SP16_GZIP", "gzip")
    try:
        out = subprocess.run([cmd, "--version"], check=True, capture_output=True).stdout.decode("ascii", "replace")
    except (OSError, subprocess.CalledProcessError) as ex:
        raise PdjError("cannot run %s --version: %s" % (cmd, ex))
    return out.splitlines()[0].strip() if out else "unknown"


def gzip_bytes(tar_bytes, mtime, compressor="zlib", gzip_cmd=None):
    """Deterministic gzip with FLG 0 (no name), the given MTIME, OS 3 (Unix)."""
    if compressor == "zlib":
        co = zlib.compressobj(6, zlib.DEFLATED, -15, 8)
        body = co.compress(tar_bytes) + co.flush()
        return (b"\x1f\x8b\x08\x00" + struct.pack("<I", mtime) + b"\x00\x03" + body
                + struct.pack("<II", zlib.crc32(tar_bytes) & 0xFFFFFFFF, len(tar_bytes) & 0xFFFFFFFF))
    if compressor == "gnu":
        # Host GNU gzip (GNU gzip 1.14 reproduced the stock deflate stream in the research; other versions are not
        # verified). The tar goes in on stdin, so no temp file is created anywhere (H03: nothing may be written
        # before the payload-envelope check). Set SP16_GZIP to choose the gzip binary.
        cmd = gzip_cmd or os.environ.get("SP16_GZIP", "gzip")
        gz = subprocess.run([cmd, "-6", "-n", "-c"], input=tar_bytes, check=True, capture_output=True).stdout
        if gz[:4] != b"\x1f\x8b\x08\x00" or gzip.decompress(gz) != tar_bytes:
            raise PdjError("host gzip output does not round-trip")
        return gz[:4] + struct.pack("<I", mtime) + gz[8:9] + b"\x03" + gz[10:]
    raise PdjError("unknown compressor %r" % compressor)


def members(tar_bytes):
    rows = []
    for m, off, doff, end in _members_raw(tar_bytes):
        data = tar_bytes[doff:doff + m.size] if m.isreg() else b""
        rows.append({"name": m.name, "type": m.type.decode("latin1"), "mode": "%04o" % m.mode,
                     "uid": m.uid, "gid": m.gid, "uname": m.uname, "gname": m.gname, "mtime": m.mtime,
                     "size": m.size, "sha256": hashlib.sha256(data).hexdigest() if m.isreg() else "",
                     "linkname": m.linkname, "devmajor": m.devmajor, "devminor": m.devminor,
                     "hdr_sha256": hashlib.sha256(tar_bytes[off:doff]).hexdigest()})
    return rows


FIELDS = ("type", "mode", "uid", "gid", "uname", "gname", "mtime", "size", "sha256", "linkname",
          "devmajor", "devminor")


def diff_members(a_rows, b_rows):
    """Member-level diff: order, presence, and every FIELDS value. Header-byte differences alone are not
    reported here (they are a serialisation detail); see raw_header_diffs()."""
    out = []
    an = [r["name"] for r in a_rows]
    bn = [r["name"] for r in b_rows]
    for n in an:
        if n not in bn:
            out.append("ONLY-IN-A %s" % n)
    for n in bn:
        if n not in an:
            out.append("ONLY-IN-B %s" % n)
    common_a = [n for n in an if n in bn]
    common_b = [n for n in bn if n in an]
    if common_a != common_b:
        out.append("ORDER differs among common members")
    bmap = {r["name"]: r for r in b_rows}
    for r in a_rows:
        if r["name"] in bmap:
            s = bmap[r["name"]]
            for f in FIELDS:
                if r[f] != s[f]:
                    out.append("CHANGED %s %s: %r -> %r" % (r["name"], f, r[f], s[f]))
    return out


def raw_header_diffs(a_rows, b_rows):
    bmap = {r["name"]: r for r in b_rows}
    return [r["name"] for r in a_rows if r["name"] in bmap and r["hdr_sha256"] != bmap[r["name"]]["hdr_sha256"]]


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "list":
        tb, hdr = read_tar_gz(sys.argv[2])
        print("gzip header", hdr, "tar bytes", len(tb), "sha256", hashlib.sha256(tb).hexdigest())
        for r in members(tb):
            print("%s %s %s %d/%d %s/%s %d %d %s %s" % (r["type"], r["mode"], r["name"], r["uid"], r["gid"],
                  r["uname"], r["gname"], r["mtime"], r["size"], r["sha256"][:16], r["linkname"]))
    elif cmd == "diff":
        a, ah = read_tar_gz(sys.argv[2])
        b, bh = read_tar_gz(sys.argv[3])
        for p in sys.argv[2:4]:
            subprocess.run(["gzip", "-t", p], check=True)   # host gzip integrity test
        print("A %s gzip=%s tar_sha256=%s" % (sys.argv[2], ah, hashlib.sha256(a).hexdigest()))
        print("B %s gzip=%s tar_sha256=%s" % (sys.argv[3], bh, hashlib.sha256(b).hexdigest()))
        ra, rb = members(a), members(b)
        d = diff_members(ra, rb)
        print("members A=%d B=%d" % (len(ra), len(rb)))
        for x in d:
            print(x)
        hd = raw_header_diffs(ra, rb)
        print("raw-header-bytes differ for: %s" % (", ".join(hd) if hd else "none"))
        print("tar byte-identical: %s ; gz byte-identical: %s"
              % (a == b, open(sys.argv[2], "rb").read() == open(sys.argv[3], "rb").read()))
        print("MEMBER-DIFF: %s" % ("EMPTY" if not d else "%d difference(s)" % len(d)))
        sys.exit(0 if not d else 1)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
