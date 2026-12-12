#!/usr/bin/env python3
"""pdj_strict.py — strict reader for a candidate images/pdj.tar.gz that follows the DEVICE's tar (H03 + H05).

Public port (2026-12-12) of the research tool of the same name (private 1.60 feature-building workspace, "HF" in
docs/upd-agent-guide/EVIDENCE.md). Logic unchanged; stock inputs are read from $SP16_BASE (sp16base.py).
Experiment IDs (H03, H05, ...) and finding IDs (U-F.., F..) refer to those private research ledgers.
This module is stdlib-only and needs no firmware. The differential tests cited below (h03_*/h05_* scripts and
runlogs) are research evidence that is not published.

Why: the 1.60 boot extracts pdj with initramfs /bin/tar = BusyBox v1.20.2 (sha256 ef08d4b4…, /init L343
`tar zxf /mnt/flash/pdj.tar.gz -C /mnt/flash/root`). Python `tarfile` and busybox disagree on some byte streams
(H03 critic: a lone zero block — tarfile stops, busybox skips it and extracts the next 64 MiB member). This
module (a) parses the raw 512-B header stream with busybox's end-of-archive rule, (b) REFUSES anything outside a
canonical subset on which busybox's extraction result is known to equal the member list this parser reports —
same names, types, symlink targets, file bytes and (header) mode/uid/gid, with nothing written outside the
extraction dir — and (c) cross-checks that Python tarfile sees exactly the same member list. The busybox rules
were observed on the device's own busybox binary under qemu-user (H03 h03_busybox_diff.py; H05 h05_probe.py and
h05_tree_diff.py, runlogs/h05_probe_run1.log) and are consistent with busybox 1.20.2 get_header_tar.c:
  * a header block whose name[0] == 0 and prefix[0] (byte 345) == 0 is an "empty header"; the FIRST is skipped,
    a SECOND CONSECUTIVE one ends the archive (rest of the stream drained);
  * the checksum field is verified WITHOUT null-terminating at the field boundary: it must carry a NUL or space
    terminator within the 8 bytes, else busybox reads on into the typeflag and computes a different value
    ("invalid tar header checksum", 0 files) while Python tarfile accepts the 8-digit field (H05 chk8_noterm);
  * extraction creates parent directories on demand but does NOT replace an existing non-directory with a dir:
    a regular member used as a later member's path prefix dies with ENOTDIR and the rest is lost (file_then_child),
    and a symlink used as a path prefix is FOLLOWED, writing the child at the link's target — possibly outside the
    -C dir (symlink_escape `pdj/s -> ../..`, symlink_abs_write `pdj/t -> /tmp`, H05 runlogs).
Accepted subset (anything else -> StrictError):
  gzip: exactly ONE member, CM 8, no reserved FLG bits, raw deflate ends exactly 8 B before the end of the
        file, CRC32 + ISIZE match (no trailing bytes, no second member);
  tar:  length a multiple of 512; every header: magic GNU "ustar  \\0" or POSIX "ustar\\0"+"00"; checksum = valid
        unsigned sum AND ≤7 octal digits (after optional leading spaces) terminated by NUL/space inside the field
        (H05-C2); other numeric fields plain octal (no base-256); bytes 345..511 all zero; name NUL-terminated
        inside the 100-B field and canonical in pdj/ (no '..', '.', '//');
        type '0' (regular, name not ending '/', empty linkname), '5' (directory, name ending '/', size 0) or
        '2' (symlink, size 0, printable target 1..99 B; SYMLINK RULE below);
        TREE (H05-C1, tightened H05 round 2): every proper path prefix of a member must be a directory member
        DECLARED EARLIER in the archive — never a regular or symlink member, never an implicit (undeclared) dir
        (busybox creates implicit parents with 0777 & ~umask, not chmod'ed, so their mode depends on the device
        umask); no duplicate declared path. Consequently 'pdj/' is the first member of any non-empty archive;
        PDJ ROOT (H05 r2, alt-2): the member 'pdj/' must be a directory, mode 0755, uid/gid 0 — identical to stock
        rootfs4.tar.gz (sha a0ba9fdc…) entry './root/pdj' (type 5, 0755, 0/0, root/root), which the device extracts
        into the same /mnt/flash/root/pdj concurrently (/init L339-345); a symlink or another mode would make the
        result depend on extraction order;
        OWNERSHIP/MODE policy (H05-C3 + r2): uid==0, gid==0, uname in {root,''}, gname in {root,''}, no setuid/
        setgid/sticky; directories mode EXACTLY 0755; regular files mode <= 0777 with no group/other WRITE bit
        (mode & 022 == 0: busybox-as-user applies umask 022 while busybox-as-root chmods the exact header mode,
        so only such modes extract identically both ways, h05r2_mode_probe.py); symlinks mode 0777. A dir without
        owner write/search (e.g. 0555/0500/0000) makes busybox-as-user exit 1 and lose members (critic H05);
        SYMLINK RULE (H05-C1 + r2): the target is relative (no leading '/'), and is resolved component by
        component starting at the link's parent directory, against the FINAL archive tree (members declared
        before or after the link): '' and '.' are skipped; '..' pops one level and may not pop above the -C dir;
        every named component that is followed by any further component (named or '..') must be a declared
        DIRECTORY member (never a symlink, a regular file or an undeclared path); the final component, if named,
        must not be a symlink member;
        the resulting path must be 'pdj' or lie under 'pdj/'. Because every traversed component (and, by the
        TREE rule, every ancestor of the link) is then a real directory, the kernel's physical resolution of the
        link equals this lexical resolution, so no accepted link resolves outside pdj/ (critic: pdj/a/b/q -> ../..
        with pdj/a/b/r -> q/../../.. is refused at r);
        end of archive: the first empty block is all-zero, followed by at least one more zero block, only zeros
        after it; cross-check: Python tarfile lists exactly the same members.
On this subset the H05 differential (h05_diff.py: device busybox under qemu-user, as an ordinary user AND as root
in a user namespace) observed busybox's extraction == the reported members (name, type, link target, per-file
sha256, mode, uid/gid) with nothing written outside the -C dir, on every named case and fuzz mutant it ran. That
is an emulated observation over the tested inputs, not a proof; uname lookup on the device and anything that
later writes through an accepted symlink are outside it.

API: gunzip_strict(gz) -> tar ; parse_tar_strict(tar) -> dict ; check(gz) -> (tar, view)
CLI: pdj_strict.py <pdj.tar.gz>   exit 0 = in subset (prints the view), 1 = refused (prints the reason)
"""
import io
import re
import struct
import sys
import tarfile
import zlib

BLOCK = 512
TYPES = {b"0": "reg", b"5": "dir", b"2": "sym"}
NAMED = {b"1": "hard link", b"L": "GNU long name", b"K": "GNU long link name", b"x": "pax extended header",
         b"g": "pax global header", b"S": "GNU sparse file", b"\0": "old-style regular ('\\0')",
         b"7": "contiguous file", b"3": "char device", b"4": "block device", b"6": "fifo", b"D": "GNU dumpdir",
         b"M": "GNU multivolume", b"N": "old GNU long name", b"V": "volume header"}
NAME_RX = re.compile(r"^pdj/([A-Za-z0-9._+@=,~-]+/)*([A-Za-z0-9._+@=,~-]+/?)?$")
MAX_FILE = 256 << 20
OWNER_NAMES = ("root", "")          # H05-C3 ownership policy: uname/gname must be root or empty
DIR_MODE = 0o755                    # H05 r2: every declared dir (and 'pdj/' = rootfs4 ./root/pdj) is exactly 0755


class StrictError(Exception):
    pass


def gunzip_strict(gz):
    if len(gz) < 18 or gz[0:3] != b"\x1f\x8b\x08":
        raise StrictError("not a gzip deflate stream")
    flg = gz[3]
    if flg & 0xE0:
        raise StrictError("gzip FLG has reserved bits set (0x%02x)" % flg)
    p = 10
    if flg & 0x04:                                     # FEXTRA
        xlen = struct.unpack("<H", gz[p:p + 2])[0]
        p += 2 + xlen
    for bit in (0x08, 0x10):                           # FNAME, FCOMMENT
        if flg & bit:
            q = gz.find(b"\0", p)
            if q < 0:
                raise StrictError("gzip header string not terminated")
            p = q + 1
    if flg & 0x02:                                     # FHCRC
        p += 2
    d = zlib.decompressobj(-15)
    try:
        tar = d.decompress(gz[p:])
    except zlib.error as ex:
        raise StrictError("gzip deflate stream invalid: %s" % ex)
    if not d.eof:
        raise StrictError("gzip deflate stream truncated")
    tail = d.unused_data
    if len(tail) != 8:
        raise StrictError("gzip member is followed by %d byte(s) (trailer + trailing data/second member); only a "
                          "single member with nothing after its 8-B trailer is accepted" % len(tail))
    crc, isize = struct.unpack("<II", tail)
    if crc != zlib.crc32(tar) & 0xFFFFFFFF or isize != len(tar) & 0xFFFFFFFF:
        raise StrictError("gzip CRC32/ISIZE mismatch")
    return tar


def _num(field, what, off):
    if field[:1] and field[0] & 0x80:
        raise StrictError("%s at header %d uses base-256 encoding" % (what, off))
    s = field.rstrip(b"\0 ")
    s2 = s.lstrip(b" ")
    if not s2 or not all(48 <= c <= 55 for c in s2):
        raise StrictError("%s at header %d is not plain octal: %r" % (what, off, bytes(field)))
    if b"\0" in s:
        raise StrictError("%s at header %d has an embedded NUL" % (what, off))
    return int(s2, 8)


def _cstr(field, what, off, allow_empty):
    if b"\0" not in field:
        raise StrictError("%s at header %d is not NUL-terminated inside its field" % (what, off))
    s, rest = field.split(b"\0", 1)
    if any(rest):
        raise StrictError("%s at header %d has non-zero bytes after its NUL" % (what, off))
    if not s and not allow_empty:
        raise StrictError("%s at header %d is empty" % (what, off))
    if not all(0x20 <= c < 0x7F for c in s):
        raise StrictError("%s at header %d has non-printable bytes" % (what, off))
    return s.decode("ascii")


def _checksum(field, off):
    """Parse the 8-byte checksum field the way busybox 1.20.2 does (H05-C2, verified in h05_probe.py).

    busybox does NOT null-terminate the field at its boundary for the checksum: it reads an octal run and relies
    on an in-field NUL/space terminator. If the 8 bytes are all octal digits (no terminator) it reads on into the
    typeflag and computes a different value -> "invalid tar header checksum", 0 files (while Python tarfile reads
    the 8 digits and accepts). So: optional leading spaces, then 1..7 octal digits, then a NUL or space WITHIN
    the field. Bytes after that first terminator are ignored by busybox."""
    if field[:1] and field[0] & 0x80:
        raise StrictError("checksum at header %d uses base-256 encoding" % off)
    i = 0
    while i < 8 and field[i] == 0x20:                   # leading spaces (busybox/GNU allow them)
        i += 1
    j = i
    while j < 8 and 0x30 <= field[j] <= 0x37:           # octal digits
        j += 1
    if j == i:
        raise StrictError("checksum at header %d has no octal digits (busybox: invalid checksum): %r"
                          % (off, bytes(field)))
    if j >= 8 or field[j] not in (0x00, 0x20):
        raise StrictError("checksum at header %d is not terminated by NUL/space within the 8-byte field: busybox "
                          "reads on into the typeflag and computes a different value (invalid tar header checksum, "
                          "0 files), Python tarfile accepts the field: %r" % (off, bytes(field)))
    return int(field[i:j], 8)


def _sym_resolves_inside_pdj(parent_comps, target):
    """Lexically resolve a symlink target from the directory that contains the link; True iff it stays under pdj/.

    parent_comps = path components of the link's parent dir, relative to the -C extraction dir (e.g. ['pdj'] for
    pdj/s). The extraction root (the -C dir) is the empty list. '..' popping past it, or a result whose first
    component is not 'pdj', is outside pdj/ (H05-C1: pdj/s -> .. resolves to the extraction root = outside)."""
    cur = list(parent_comps)
    for part in target.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not cur:
                return False
            cur.pop()
        else:
            cur.append(part)
    return bool(cur) and cur[0] == "pdj"


def _sym_component_violation(parent_comps, target, node):
    """H05 r2: walk the target from the link's parent against the final tree `node` (path -> kind). Return a
    reason string if a named component that is followed by any further component (named or '..') is not a
    declared directory, or the final component is a symlink member; else None. (Containment in pdj/ and '..' above the -C dir are checked by
    _sym_resolves_inside_pdj.)"""
    cur = list(parent_comps)
    parts = [p for p in target.split("/") if p not in ("", ".")]
    last = len(parts) - 1                              # only the final element may be a non-directory
    for i, part in enumerate(parts):
        if part == "..":
            if cur:
                cur.pop()
            continue
        cur.append(part)
        k = node.get("/".join(cur))
        if i != last and k != "dir":
            return ("passes through %r, which is %s, not a declared directory" %
                    ("/".join(cur), {"sym": "a SYMLINK member", "reg": "a regular file"}.get(k, "undeclared")))
        if i == last and k == "sym":
            return "ends at %r, which is itself a SYMLINK member (chain)" % "/".join(cur)
    return None


def parse_tar_strict(tar):
    if len(tar) % BLOCK:
        raise StrictError("tar length %d is not a multiple of 512" % len(tar))
    off, members = 0, []
    declared = set()        # explicitly declared member paths (for duplicate detection)
    node = {}               # path (norm) -> 'dir'|'reg'|'sym'; includes implicit parent dirs busybox creates
    while True:
        if off + BLOCK > len(tar):
            raise StrictError("tar ends at %d without an end-of-archive marker" % off)
        h = tar[off:off + BLOCK]
        if h[0] == 0 and h[345] == 0:                  # busybox "empty header" test (name[0], prefix[0])
            if any(h):
                raise StrictError("header at %d has an empty name but non-zero bytes: busybox treats it as an empty "
                                  "block and parses the next block as a header, Python tarfile does not" % off)
            if off + 2 * BLOCK > len(tar) or any(tar[off + BLOCK:off + 2 * BLOCK]):
                raise StrictError("lone zero block at %d not followed by a second zero block: busybox 1.20.2 skips a "
                                  "lone zero block and keeps reading, Python tarfile stops there" % off)
            if any(tar[off:]):
                raise StrictError("non-zero bytes after the end-of-archive marker at %d" % off)
            end = off
            break
        magic = h[257:265]
        if magic != b"ustar  \0" and not (h[257:263] == b"ustar\0" and h[263:265] == b"00"):
            raise StrictError("header at %d has magic %r (not GNU/POSIX ustar)" % (off, bytes(magic)))
        stored = _checksum(h[148:156], off)
        if stored != sum(h[:148]) + 8 * 32 + sum(h[156:]):
            raise StrictError("header at %d has an invalid (unsigned) checksum" % off)
        if any(h[345:512]):
            raise StrictError("header at %d has non-zero bytes in 345..511 (prefix/GNU sparse/atime fields)" % off)
        ty = h[156:157]
        if ty not in TYPES:
            raise StrictError("header at %d has type %r (%s): outside the accepted subset (only regular '0', "
                              "directory '5', symlink '2')" % (off, ty.decode("latin1"), NAMED.get(ty, "unknown")))
        kind = TYPES[ty]
        name = _cstr(h[0:100], "name", off, False)
        if not NAME_RX.match(name) or "/./" in name or "/../" in name or name.endswith(("/.", "/..")):
            raise StrictError("header at %d has name %r outside pdj/ or not canonical" % (off, name))
        mode = _num(h[100:108], "mode", off)
        uid = _num(h[108:116], "uid", off)
        gid = _num(h[116:124], "gid", off)
        _num(h[136:148], "mtime", off)
        for fld, what in ((h[329:337], "devmajor"), (h[337:345], "devminor")):
            if any(fld) and _num(fld, what, off) != 0:
                raise StrictError("header at %d has a non-zero %s" % (off, what))
        uname = _cstr(h[265:297], "uname", off, True)
        gname = _cstr(h[297:329], "gname", off, True)
        # H05-C3 ownership/mode policy (stock pdj and the builder's own rewrite are root:root 0755/0644):
        if uid != 0 or gid != 0:
            raise StrictError("header at %d has uid/gid %d/%d; policy requires 0/0 (stock pdj is root:root; and "
                              "qemu-user cannot chown, so non-zero ids are untestable here)" % (off, uid, gid))
        if uname not in OWNER_NAMES or gname not in OWNER_NAMES:
            raise StrictError("header at %d has uname/gname %r/%r; policy requires root or empty" %
                              (off, uname, gname))
        if mode & 0o7000:
            raise StrictError("header at %d mode %04o has a setuid/setgid/sticky bit; policy forbids them (and "
                              "qemu-user drops setuid on extraction, so they are untestable here)" % (off, mode))
        if mode > 0o777:
            raise StrictError("header at %d mode > 0777" % off)
        if kind == "dir" and mode != DIR_MODE:
            raise StrictError("directory header at %d has mode %04o; policy requires exactly %04o (busybox run as a "
                              "user exits 1 and drops members under a dir without u+wx; as root it does not, so any "
                              "other dir mode is refused)" % (off, mode, DIR_MODE))
        if kind == "reg" and mode & 0o022:
            raise StrictError("regular header at %d has mode %04o with a group/other WRITE bit: busybox as a user "
                              "applies umask 022 but as root sets the exact mode, so the result differs" % (off, mode))
        if kind == "sym" and mode != 0o777:
            raise StrictError("symlink header at %d has mode %04o; policy requires 0777" % (off, mode))
        size = _num(h[124:136], "size", off)
        link = _cstr(h[157:257], "linkname", off, True)
        if kind == "reg":
            if name.endswith("/"):
                raise StrictError("regular header at %d has a name ending in '/': busybox (OLDGNU compat) makes it "
                                  "a directory and does not skip its data, Python tarfile does" % off)
            if link:
                raise StrictError("regular header at %d has a linkname" % off)
            if size > MAX_FILE:
                raise StrictError("regular member at %d is %d B (> %d)" % (off, size, MAX_FILE))
        elif kind == "dir":
            if not name.endswith("/") or size or link:
                raise StrictError("directory header at %d must end in '/', have size 0 and no linkname" % off)
        else:
            if size or not link or len(link) > 99:
                raise StrictError("symlink header at %d must have size 0 and a 1..99 B target" % off)
        norm = name.rstrip("/")
        comps = norm.split("/")
        if norm == "pdj" and kind != "dir":
            raise StrictError("member %r at %d declares the pdj root as a %s; it must be a directory 0755 0/0, "
                              "identical to rootfs4's ./root/pdj (otherwise the result depends on the concurrent "
                              "extraction order, /init L339-345)" % (name, off, kind))
        # H05-C1 symlink-target containment: refuse absolute targets and targets that resolve (lexically, from
        # the link's parent dir) outside pdj/. busybox follows such a target if a later member sits under the
        # link (symlink_escape / symlink_abs_write), writing outside the -C dir.
        if kind == "sym":
            if link.startswith("/"):
                raise StrictError("symlink %r at %d has an ABSOLUTE target %r (busybox would follow it out of the "
                                  "extraction dir if a child member sits under it)" % (name, off, link))
            if not _sym_resolves_inside_pdj(comps[:-1], link):
                raise StrictError("symlink %r at %d has target %r that resolves (from its parent) outside pdj/ "
                                  "(e.g. to the extraction root or above): busybox could write outside the -C dir"
                                  % (name, off, link))
        # H05-C1 tree/containment: every proper path prefix must be a directory (declared or implicit) — never a
        # regular file (busybox: ENOTDIR, the member and the rest are lost) or a symlink (busybox follows it,
        # writing the child at the link's target, outside the listed path).
        for i in range(1, len(comps)):
            pre = "/".join(comps[:i])
            pk = node.get(pre)
            if pk == "reg":
                raise StrictError("member %r at %d has parent %r that an earlier header made a REGULAR file: "
                                  "busybox fails with ENOTDIR and drops this and the following members" %
                                  (name, off, pre))
            if pk == "sym":
                raise StrictError("member %r at %d has parent %r that an earlier header made a SYMLINK: busybox "
                                  "follows it and writes the child at the link's target, not the listed path" %
                                  (name, off, pre))
            if pk is None:
                raise StrictError("member %r at %d has parent %r that is not a directory member declared earlier: "
                                  "busybox would create it implicitly with mode 0777 & ~umask (not chmod'ed), so its "
                                  "mode depends on the device umask; declare every parent dir first" %
                                  (name, off, pre))
        if norm in declared:
            raise StrictError("duplicate member %r at %d" % (name, off))
        existing = node.get(norm)
        if existing == "reg" or existing == "sym":
            raise StrictError("duplicate member %r at %d (already present as %s)" % (name, off, existing))
        if existing == "dir" and kind != "dir":
            raise StrictError("member %r at %d is a %s but an earlier member already used that path as a directory"
                              % (name, off, kind))
        declared.add(norm)
        node[norm] = kind
        dlen = ((size + BLOCK - 1) // BLOCK) * BLOCK if kind == "reg" else 0
        if off + BLOCK + dlen > len(tar):
            raise StrictError("member %r at %d runs past the end of the tar" % (name, off))
        members.append({"name": norm, "kind": kind, "size": size if kind == "reg" else 0, "linkname": link,
                        "offset": off, "mode": mode, "uid": uid, "gid": gid, "uname": uname, "gname": gname})
        off += BLOCK + dlen
    # H05 round 2 SYMLINK RULE, against the FINAL tree (a symlink declared later can still be traversed later)
    for m in members:
        if m["kind"] == "sym":
            why = _sym_component_violation(m["name"].split("/")[:-1], m["linkname"], node)
            if why:
                raise StrictError("symlink %r at %d has target %r whose resolution %s: the physical (kernel) "
                                  "resolution could differ from the lexical one and leave pdj/" %
                                  (m["name"], m["offset"], m["linkname"], why))
    # cross-check: Python tarfile must see exactly the same members
    try:
        tv = [(m.name.rstrip("/"), "reg" if m.isreg() else "dir" if m.isdir() else "sym" if m.issym() else "?",
               m.size if m.isreg() else 0, m.linkname if m.issym() else "")
              for m in tarfile.open(fileobj=io.BytesIO(tar), mode="r:").getmembers()]
    except (tarfile.TarError, EOFError) as ex:
        raise StrictError("Python tarfile cannot parse the tar: %s" % ex)
    sv = [(m["name"], m["kind"], m["size"], m["linkname"]) for m in members]
    if tv != sv:
        raise StrictError("Python tarfile and the busybox-rule parse disagree (%d vs %d members)" % (len(tv), len(sv)))
    return {"members": members, "end": end, "tar_bytes": len(tar),
            "files": sum(1 for m in members if m["kind"] == "reg"),
            "dirs": sum(1 for m in members if m["kind"] == "dir"),
            "symlinks": sum(1 for m in members if m["kind"] == "sym"),
            "file_bytes": sum(m["size"] for m in members)}


def check(gz):
    tar = gunzip_strict(gz)
    return tar, parse_tar_strict(tar)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        _, v = check(open(sys.argv[1], "rb").read())
    except StrictError as ex:
        print("REFUSED: %s" % ex)
        sys.exit(1)
    print("OK: %d members (%d files %d dirs %d symlinks), %d file bytes, end-of-archive at %d of %d"
          % (len(v["members"]), v["files"], v["dirs"], v["symlinks"], v["file_bytes"], v["end"], v["tar_bytes"]))
    for m in v["members"]:
        print("  %s %s %d %s" % (m["kind"], m["name"], m["size"], m["linkname"]))


if __name__ == "__main__":
    main()
