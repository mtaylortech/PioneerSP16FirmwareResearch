#!/usr/bin/env python3
"""payload_envelope.py — the 1.60 boot-path envelope for a candidate images/pdj.tar.gz (H03).

Public port (2026-12-12) of the research tool of the same name (private 1.60 feature-building workspace, "HF" in
docs/upd-agent-guide/EVIDENCE.md). Logic unchanged; stock inputs are read from $SP16_BASE (sp16base.py).
Experiment IDs (H03, H05, ...) and finding IDs (U-F.., F..) refer to those private research ledgers.

Two independent, silent limits on a real unit's stock `rootfs=nand` boot (initramfs /init sha256 5d66323c…,
carved from the pinned uImage; updater study U-F78 / U-F79(e) / U-F82, re-verified in research
experiment H03, not published):

1. COMPRESSED READ LENGTH. /init L10 sets rapid_boot=on unconditionally, so the nand path is the RAPID arm
   (L307 else). L327 `PDJ_TAR_SIZE=4561658`, L329 `nanddump ... --length=${PDJ_TAR_SIZE} ... /dev/mtd6`.
   A larger pdj.tar.gz loses its tail (gunzip withholds the end -> last member apl_start cut, no app launch,
   U-F79e). The only other mtd6 reader in /init is L299 (0x500000 B into a 512m tmpfs), in the rapid_boot=off
   arm, unreachable. Bound: len(pdj.tar.gz) <= 4,561,658 B (the stock 1.60 pdj is exactly this size).

2. EXTRACTED tmpfs PEAK. L311 mounts the nand tmpfs with size=128m (131,072 KiB). L318-329 copy the five
   fixed-length tarballs into it, L339-345 extract all five in parallel + bare `wait`, L356 testmode_chk writes
   /mnt/flash/testmode, and only L372/L377 remove the tarballs. ENOSPC is ignored (U-F78), so an overflow
   silently drops files (no apl_start) or empties /mnt/flash/testmode (U-F82 critic R2-d).
   Estimator (KiB, 4 KiB pages, Linux 3.0 shmem accounting):
     peak = sum over the 5 in-tmpfs tarballs (rootfs1-4 at their L313-316 fixed lengths, pdj at PDJ_TAR_SIZE
            whatever the package size, because the read length is fixed)
          + sum over every regular-file member of rootfs1-4 (pinned stock; the safe envelope never ships them)
            and of the candidate pdj
          + 1 page per symlink whose target+NUL exceeds 64 B (3.0 SHMEM_SYMLINK_INLINE_LEN; stock has none)
          + 1 page for /mnt/flash/testmode
     where each file of N data pages costs N + index(N), index(N) = 0 if N <= 16 else 1 + ceil((N-16)/1024)
     (3.0 shmem swap-vector pages: SHMEM_NR_DIRECT 16, 1024 entries/page on 32-bit). Directories, hard links
     and device nodes cost 0 pages. Calibration against U-F82 (emulated, 1.60 kernel): after the five reads
     model 15,772 = measured 15,772; peak before testmode 68,232 = measured 68,232; at switch_root 52,464 =
     measured 52,464. With testmode (written while the tarballs are still present) the estimate is 68,236.
   Bound: peak <= 131,072 - MARGIN_KIB. MARGIN_KIB = 2,048 (2 MiB): 1 MiB for the U-F82 measurement bracket
   (critic plants +-1 MiB) plus 1 MiB for what the model does not cover (busybox tar transient state, runtime
   writes before L372; post-switch_root writes have the 15,772 KiB of removed tarballs on top of the margin).

3. DEVICE PARSER (H03 round 2). The pdj tree is counted from what the device's tar (initramfs BusyBox v1.20.2,
   /init L343) extracts, not from Python tarfile: tools/upd/pdj_strict.py parses the raw 512-B header stream with
   busybox's end-of-archive rule (a lone zero block is skipped; two consecutive ones end the archive) and REFUSES
   any payload outside a canonical subset on which busybox and tarfile provably list the same members (single gzip
   member with nothing after it; only regular/dir/symlink headers; no lone zero block, no empty-name header, no
   pax/GNU long-name/sparse/hard-link headers, no bytes after the end marker; ...). Ground truth: the device's
   busybox under qemu-user (research experiment H03; not published).

No bypass. Library: check(pdj_gz_bytes) -> dict(ok, reasons, lines, ...). CLI: payload_envelope.py <pdj.tar.gz>
| --calibrate. Exit 0 = inside the envelope, 1 = outside, 2 = refusal (pin mismatch / unparsable payload).
"""
import gzip
import hashlib
import io
import os
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pdj_strict  # noqa: E402
import sp16base    # noqa: E402
IMAGES = sp16base.IMAGES

INIT_SHA256 = "5d66323c786b3d27a1bb6be528c12ac12c4e6eaba8e730fea0a109040529dcf7"   # citation only
PDJ_TAR_SIZE = 4561658            # /init L327, read length at L329 (nanddump --length, /dev/mtd6)
TMPFS_BUDGET_KIB = 131072         # /init L311 mount -t tmpfs -o size=128m /dev/shm /mnt/flash
MARGIN_KIB = 2048                 # see docstring
U_F82_STOCK_PEAK_KIB = 68232      # UpdaterPOC U-F82, emulated-runtime, 1.60 kernel, after the L345 wait
PAGE = 4096
SHMEM_NR_DIRECT = 16
ENTRIES_PER_PAGE = 1024
SYMLINK_INLINE = 64
TESTMODE_PAGES = 1
# (image, /init fixed read length L313-316, sha256 pin = hook_inventory.py / F01)
ROOTFS = [
    ("rootfs1.tar.gz", 3970596, "1363744fd2a963c5db10742b4abb8f4d9e5193ccddf16f45c767c5d7f54f9b9c"),
    ("rootfs2.tar.gz", 2422834, "60a0da4890b7d13063a1637de8bb19b14d4903c8780b24b44cc0d3b660a5cfb7"),
    ("rootfs3.tar.gz", 3268503, "378bc26f78f81d6fc49dcfa86f606e75b7025e9a36e0dff99e1703e8543a0fe3"),
    ("rootfs4.tar.gz", 1871918, "a0ba9fdc3190e3ef73f78f56fa92b99b7ff49a88ef4054ee4032b7bcafa9fb13"),
]
STOCK_PDJ_PIN = "c529afb5699a4d40926996423e12a2d4a618cfde7932c359a1dd29fa8408aee3"


class EnvelopeError(Exception):
    pass


def file_pages(nbytes):
    n = (nbytes + PAGE - 1) // PAGE
    idx = 0 if n <= SHMEM_NR_DIRECT else 1 + (n - SHMEM_NR_DIRECT + ENTRIES_PER_PAGE - 1) // ENTRIES_PER_PAGE
    return n + idx


def strict_tree_pages(view):
    """tmpfs pages of the tree busybox extracts, from a pdj_strict view (the candidate pdj)."""
    pages = longsym = 0
    for m in view["members"]:
        if m["kind"] == "reg":
            pages += file_pages(m["size"])
        elif m["kind"] == "sym" and len(m["linkname"].encode("ascii")) + 1 > SYMLINK_INLINE:
            longsym += 1
            pages += 1
    return {"pages": pages, "files": view["files"], "long_symlinks": longsym, "entries": len(view["members"])}


def tree_pages(tar_bytes):
    """tmpfs pages the extracted tree of an uncompressed tar costs (see docstring). Used for the PINNED stock
    rootfs1-4 only (calibrated against U-F82); candidate pdj trees go through pdj_strict + strict_tree_pages."""
    try:
        t = tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:")
        ms = t.getmembers()
    except (tarfile.TarError, EOFError) as ex:
        raise EnvelopeError("payload tar does not parse: %s" % ex)
    pages = files = longsym = 0
    for m in ms:
        if m.isreg():
            files += 1
            pages += file_pages(m.size)
        elif m.issym() and len(m.linkname.encode("utf-8", "surrogateescape")) + 1 > SYMLINK_INLINE:
            longsym += 1
            pages += 1
    return {"pages": pages, "files": files, "long_symlinks": longsym, "entries": len(ms)}


_ROOTFS_CACHE = {}


def rootfs_pages():
    if "v" not in _ROOTFS_CACHE:
        tarballs = trees = 0
        for name, fixed, pin in ROOTFS:
            p = os.path.join(IMAGES, name)
            if not os.path.isfile(p):
                raise EnvelopeError("pinned base input missing: %s" % p)
            b = open(p, "rb").read()
            h = hashlib.sha256(b).hexdigest()
            if h != pin:
                raise EnvelopeError("pinned base input %s has sha256 %s, expected %s" % (p, h, pin))
            if len(b) != fixed:
                raise EnvelopeError("%s is %d B but /init L313-316 reads %d B" % (name, len(b), fixed))
            tarballs += file_pages(fixed)
            trees += tree_pages(gzip.decompress(b))["pages"]
        _ROOTFS_CACHE["v"] = (tarballs, trees)
    return _ROOTFS_CACHE["v"]


def check(pdj_gz):
    """Envelope verdict for the exact pdj.tar.gz bytes that go into the ISO."""
    n = len(pdj_gz)
    reasons = []
    comp_ok = n <= PDJ_TAR_SIZE
    if not comp_ok:
        reasons.append("pdj.tar.gz is %d B > %d B, the fixed mtd6 read length (/init L327 PDJ_TAR_SIZE, L329 "
                       "nanddump --length): the tail would be cut at boot (U-F78/U-F79e)" % (n, PDJ_TAR_SIZE))
    comp_line = ("envelope[compressed]: pdj.tar.gz %d B vs limit %d B (/init L327 PDJ_TAR_SIZE, L329 mtd6 read): "
                 "headroom %d B -> %s" % (n, PDJ_TAR_SIZE, PDJ_TAR_SIZE - n, "OK" if comp_ok else "OVER"))
    comp = {"bytes": n, "limit": PDJ_TAR_SIZE, "headroom": PDJ_TAR_SIZE - n, "ok": comp_ok}
    try:
        _, view = pdj_strict.check(pdj_gz)
    except pdj_strict.StrictError as ex:
        reasons.append("pdj.tar.gz is outside the busybox-1.20.2-safe tar subset (the device's tar, /init L343, could "
                       "extract something the estimate cannot see): %s" % ex)
        return {"ok": False, "reasons": reasons, "compressed": comp, "tmpfs": None, "tar": {"ok": False,
                "reason": str(ex)}, "lines": [comp_line, "envelope[tar]: REFUSED by the busybox-rule parser "
                                              "(tools/upd/pdj_strict.py): %s" % ex]}
    pdj = strict_tree_pages(view)
    rt, rtree = rootfs_pages()
    tarballs = rt + file_pages(PDJ_TAR_SIZE)
    peak_pages = tarballs + rtree + pdj["pages"] + TESTMODE_PAGES
    peak = peak_pages * PAGE // 1024
    limit = TMPFS_BUDGET_KIB - MARGIN_KIB
    tmpfs_ok = peak <= limit
    if not tmpfs_ok:
        reasons.append("estimated tmpfs peak %d KiB > %d KiB (128 MiB tmpfs /init L311 minus %d KiB margin): "
                       "extraction would hit ENOSPC silently (U-F82)" % (peak, limit, MARGIN_KIB))
    lines = [
        comp_line,
        "envelope[tar]: busybox-1.20.2-rule parse OK: %d members (%d files, %d dirs, %d symlinks, %d long), "
        "end-of-archive at %d of %d B, Python tarfile view identical" % (
            len(view["members"]), view["files"], view["dirs"], view["symlinks"], pdj["long_symlinks"], view["end"],
            view["tar_bytes"]),
        "envelope[tmpfs]: peak estimate %d KiB = tarballs %d + rootfs1-4 trees %d + pdj tree %d (%d files) + "
        "testmode %d; budget %d KiB (/init L311 size=128m) - margin %d = %d KiB: headroom %d KiB -> %s"
        % (peak, tarballs * 4, rtree * 4, pdj["pages"] * 4, pdj["files"], TESTMODE_PAGES * 4, TMPFS_BUDGET_KIB,
           MARGIN_KIB, limit, limit - peak, "OK" if tmpfs_ok else "OVER"),
    ]
    return {"ok": comp_ok and tmpfs_ok, "reasons": reasons, "lines": lines, "compressed": comp,
            "tar": {"ok": True, "members": len(view["members"]), "end": view["end"], "tar_bytes": view["tar_bytes"],
                    "file_bytes": view["file_bytes"], "parser": "tools/upd/pdj_strict.py (busybox 1.20.2 rule)"},
            "tmpfs": {"peak_kib": peak, "budget_kib": TMPFS_BUDGET_KIB, "margin_kib": MARGIN_KIB,
                      "limit_kib": limit, "headroom_kib": limit - peak, "ok": tmpfs_ok,
                      "tarballs_kib": tarballs * 4, "rootfs_trees_kib": rtree * 4,
                      "pdj_tree_kib": pdj["pages"] * 4, "pdj_files": pdj["files"], "pdj_entries": pdj["entries"],
                      "pdj_long_symlinks": pdj["long_symlinks"], "testmode_kib": TESTMODE_PAGES * 4}}


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        if sys.argv[1] == "--calibrate":
            b = open(os.path.join(IMAGES, "pdj.tar.gz"), "rb").read()
            if hashlib.sha256(b).hexdigest() != STOCK_PDJ_PIN:
                raise EnvelopeError("stock pdj.tar.gz sha256 != pin")
            r = check(b)
            print("\n".join(r["lines"]))
            pk = r["tmpfs"]["peak_kib"]
            print("calibration: stock estimate %d KiB (with testmode page; %d without) vs U-F82 measured %d KiB: "
                  "diff %+d KiB" % (pk, pk - 4, U_F82_STOCK_PEAK_KIB, pk - U_F82_STOCK_PEAK_KIB))
            sys.exit(0)
        r = check(open(sys.argv[1], "rb").read())
    except EnvelopeError as ex:
        sys.stderr.write("payload_envelope: REFUSE: %s\n" % ex)
        sys.exit(2)
    print("\n".join(r["lines"]))
    for x in r["reasons"]:
        print("OUTSIDE ENVELOPE: " + x)
    sys.exit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
