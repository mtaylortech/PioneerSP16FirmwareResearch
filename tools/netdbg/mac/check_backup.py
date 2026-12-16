#!/usr/bin/env python3
"""Check a read-only SP-16 NAND backup on the computer, without touching a unit.

Usage:
    python3 -I check_backup.py <backup-dir> [--package <dir holding uImage, rootfs1..4.tar.gz, pdj.tar.gz, u-boot.bin.nand>]

<backup-dir> is laid out as the NETDBG.md recipe leaves it: mtd/mtdN_<name>.bin (nanddump --bb=padbad),
optionally mtd_raw/mtd0_boot.noecc_oob.bin (nanddump --noecc --oob of mtd0) and info/proc_mtd.txt.
It reports, read-only:
  - each image's size against /proc/mtd, and whether mtd0..mtd12 joined equal mtd15 (block_all);
  - which partitions are fully erased (0xFF);
  - the U-Boot environment's CRC (single copy at mtd2+0, 128 KiB), without printing any variable;
  - mtd0: the four FCB copies from the raw dump (checksum, geometry, copy-to-copy bit differences),
    the four DBBT copies, the two U-Boot copies (equal?, IVT at 0x400, version string);
  - each UBI partition: PEBs with an EC header, image sequence numbers, maximum erase counter;
  - with --package: whether the kernel banks, rootfs1..4, pdj and the U-Boot copies equal the stock files.
It exits 1 if anything looks wrong (a missing or mis-sized partition, a bad CRC or FCB checksum, unequal
copies, a stock-file mismatch) and lists those problems at the end; 0 otherwise.
It never writes anything and never prints the unit's MAC address or other environment values.
See docs/upd-agent-guide/RESTORE.md for what the results mean. Firmware 1.60 layout only.
"""
import argparse
import binascii
import hashlib
import os
import re
import struct
import sys

PAGE, OOB, PEB = 2048, 64, 131072
RAW_PAGE = PAGE + OOB
PAGES_PER_PEB = PEB // PAGE
ENV_SIZE = 0x20000
NAMES_160 = ["boot", "reserve1", "env", "kernel_a", "kernel_b", "rootfs", "pdj", "data", "reserve2",
             "data_raw", "reserve3", "misc", "reserve4", "block_boot", "block_linux", "block_all"]
UBI_PARTS = (7, 11, 12)
ROOTFS_OFFSETS = (0x0, 0x800000, 0x1000000, 0x1800000)
FCB_FIELDS = [  # (name, word index after the checksum word), i.MX6 FCB as written by kobs-ng
    ("fingerprint", 1), ("version", 2), ("page_data_size", 5), ("total_page_size", 6),
    ("pages_per_block", 7), ("ecc_block_n_type", 11), ("ecc_block_0_size", 12), ("ecc_block_n_size", 13),
    ("ecc_block_0_type", 14), ("metadata_bytes", 15), ("ecc_blocks_per_page", 16),
    ("firmware1_start_page", 26), ("firmware2_start_page", 27), ("pages_in_firmware1", 28),
    ("pages_in_firmware2", 29), ("dbbt_search_area_page", 30), ("bad_block_marker_byte", 31),
    ("bad_block_marker_bit", 32), ("bb_marker_physical_offset", 33)]


def find_images(backup):
    """Map mtd number -> path of its padbad image."""
    out = {}
    d = os.path.join(backup, "mtd")
    for f in os.listdir(d) if os.path.isdir(d) else []:
        m = re.match(r"mtd(\d+)_.*\.bin$", f)
        if m:
            out[int(m.group(1))] = os.path.join(d, f)
    return out


def proc_mtd_sizes(backup):
    p = os.path.join(backup, "info", "proc_mtd.txt")
    sizes = {}
    if os.path.exists(p):
        for line in open(p):
            m = re.match(r"mtd(\d+):\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+\"([^\"]+)\"", line)
            if m:
                sizes[int(m.group(1))] = (int(m.group(2), 16), m.group(4))
    return sizes


def is_erased(path):
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                return True
            if b.count(0xFF) != len(b):
                return False


def env_crc_ok(block):
    """Single-copy U-Boot environment: CRC32 (LE) then ENV_SIZE-4 bytes of NUL-separated strings."""
    if len(block) < ENV_SIZE:
        return None
    stored = struct.unpack("<I", block[:4])[0]
    return (binascii.crc32(block[4:ENV_SIZE]) & 0xFFFFFFFF) == stored


def parse_fcb(raw_page):
    """Return a dict of FCB fields from one raw (no-ECC) page, or None. The struct starts 4 bytes before
    the 'FCB ' fingerprint; the checksum is ~(sum of the bytes after it). The span is 0x100 bytes: every field
    kobs-ng fills ends before 0x90, the rest is zero, and the boot ROM's own ECC (not this check) protects the
    page, so a span reaching into the ECC parity area would count parity bits as FCB data."""
    i = raw_page.find(b"FCB ", 0, 64)
    if i < 4:
        return None
    s = raw_page[i - 4:i - 4 + 0x100]
    words = struct.unpack("<64I", s)
    f = {name: words[idx] for name, idx in FCB_FIELDS}
    f["struct_offset"] = i - 4
    f["checksum_ok"] = ((~sum(s[4:])) & 0xFFFFFFFF) == words[0]
    return f


def parse_dbbt(page):
    i = page.find(b"DBBT", 0, 64)
    if i < 4:
        return None
    w = struct.unpack("<4I", page[i - 4:i + 12])
    return "version 0x%08x, pages of entries %d" % (w[2], w[3])


def ubi_scan(data):
    """EC headers ('UBI#'): count, image sequence numbers, max erase counter. Big-endian fields."""
    n_ec, seqs, max_ec, empty = 0, set(), 0, 0
    for off in range(0, len(data) - PEB + 1, PEB):
        h = data[off:off + 64]
        if h[:4] == b"UBI#":
            n_ec += 1
            ec = struct.unpack(">Q", h[8:16])[0]
            seqs.add(struct.unpack(">I", h[24:28])[0])
            max_ec = max(max_ec, ec)
        elif data[off:off + PEB].count(0xFF) == PEB:
            empty += 1
    return {"pebs": len(data) // PEB, "with_ec_header": n_ec, "erased": empty,
            "image_seq": sorted(seqs), "max_erase_counter": max_ec}


def bit_diff(a, b):
    return sum(bin(x ^ y).count("1") for x, y in zip(a, b))


def check_mtd0(ecc_path, raw_path, package, report, problems):
    ecc = open(ecc_path, "rb").read()
    if raw_path and os.path.exists(raw_path):
        raw = open(raw_path, "rb").read()
        report.append("mtd0 raw dump: %d raw pages of %d bytes" % (len(raw) // RAW_PAGE, RAW_PAGE))
        pages = [raw[b * PAGES_PER_PEB * RAW_PAGE:(b * PAGES_PER_PEB + 1) * RAW_PAGE] for b in range(4)]
        fcbs = [parse_fcb(p) for p in pages]
        for b, f in enumerate(fcbs):
            if not f:
                report.append("  FCB copy %d (block %d): NOT FOUND" % (b + 1, b))
                problems.append("FCB copy %d not found" % (b + 1))
                continue
            if not f["checksum_ok"]:
                problems.append("FCB copy %d checksum bad" % (b + 1))
            report.append("  FCB copy %d (block %d): checksum %s, bits differing from copy 1: %d"
                          % (b + 1, b, "ok" if f["checksum_ok"] else "BAD", bit_diff(pages[0], pages[b])))
        good = next((f for f in fcbs if f and f["checksum_ok"]), None)
        if good:
            report.append("  FCB fields: " + ", ".join("%s=0x%x" % (k, good[k]) for k, _ in FCB_FIELDS[2:]))
        for b in range(4, 8):
            d = parse_dbbt(ecc[b * PEB:b * PEB + PAGE])
            report.append("  DBBT copy %d (block %d): %s" % (b - 3, b, d if d else "NOT FOUND"))
    else:
        report.append("mtd0 raw dump missing: the FCB cannot be checked (the ECC-corrected image holds wrong "
                      "bytes for the FCB pages)")
        problems.append("no raw mtd0 dump (mtd_raw/mtd0_boot.noecc_oob.bin)")
    c1, c2 = ecc[0x100000:0x140000], ecc[0x200000:0x240000]
    if c1 != c2:
        problems.append("the two U-Boot copies differ")
    ver = re.search(rb"U-Boot 20\d\d\.\d\d[^\x00]{0,40}", c1)
    report.append("  U-Boot copies at 0x100000 and 0x200000: %s; IVT at 0x400: %s; %s"
                  % ("identical" if c1 == c2 else "DIFFERENT",
                     "yes" if c1[0x400:0x404] == b"\xd1\x00\x20\x40" else "no",
                     re.sub(r"[^ -~]", "?", ver.group(0).decode("latin1")) if ver else "no version string"))
    if package:
        u = os.path.join(package, "u-boot.bin.nand")
        if os.path.exists(u):
            ub = open(u, "rb").read()
            report.append("  U-Boot copy equals package u-boot.bin.nand: %s" % (c1[:len(ub)] == ub))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("backup")
    ap.add_argument("--package", help="directory holding the stock images (uImage, rootfs1..4.tar.gz, pdj.tar.gz)")
    a = ap.parse_args(argv)
    imgs = find_images(a.backup)
    if not imgs:
        sys.exit("no mtd/mtdN_*.bin files under %s" % a.backup)
    sizes = proc_mtd_sizes(a.backup)
    report, problems = [], []

    for n in sorted(imgs):
        size = os.path.getsize(imgs[n])
        exp = sizes.get(n)
        tag = "" if not exp else (" (= /proc/mtd)" if exp[0] == size else " (/proc/mtd says %d)" % exp[0])
        if exp and exp[0] != size:
            problems.append("mtd%d size differs from /proc/mtd" % n)
        report.append("mtd%-2d %-12s %10d B%s%s" % (n, os.path.basename(imgs[n]), size, tag,
                                                  ", erased" if is_erased(imgs[n]) else ""))

    missing = sorted(set(sizes) - set(imgs)) if sizes else sorted(set(range(16)) - set(imgs))
    for n in missing:
        problems.append("mtd%d has no image in mtd/" % n)
    if not sizes:
        report.append("info/proc_mtd.txt not found: sizes not checked against the unit")
    if all(n in imgs for n in range(13)) and 15 in imgs:
        h = hashlib.sha256()
        for n in range(13):
            with open(imgs[n], "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
        h15 = hashlib.sha256()
        with open(imgs[15], "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h15.update(b)
        joined = h.digest() == h15.digest()
        report.append("mtd0..mtd12 joined %s mtd15 (block_all)" % ("==" if joined else "!="))
        if not joined:
            problems.append("mtd0..mtd12 joined differ from mtd15")
    else:
        report.append("join check skipped: needs mtd0..mtd12 and mtd15")

    if 2 in imgs:
        ok = env_crc_ok(open(imgs[2], "rb").read(ENV_SIZE))
        report.append("env (mtd2+0, 128 KiB): CRC %s" % {True: "valid", False: "INVALID", None: "short image"}[ok])
        if ok is not True:
            problems.append("environment CRC not valid")

    if 0 in imgs:
        check_mtd0(imgs[0], os.path.join(a.backup, "mtd_raw", "mtd0_boot.noecc_oob.bin"), a.package, report, problems)

    for n in UBI_PARTS:
        if n in imgs:
            report.append("mtd%d UBI: %s" % (n, ubi_scan(open(imgs[n], "rb").read())))

    if a.package:
        def same(part, fname, off=0):
            # Raw offsets in a --bb=padbad image. A bad block inside the payload makes this report DIFFERENT
            # although the firmware (which reads with skipbad) would see the right bytes: check by hand then.
            p = os.path.join(a.package, fname)
            if part not in imgs:
                return "n/a (no mtd%d image)" % part
            if not os.path.exists(p):
                problems.append("--package has no %s" % fname)
                return "n/a (no %s in --package)" % fname
            ref = open(p, "rb").read()
            with open(imgs[part], "rb") as f:
                f.seek(off)
                if f.read(len(ref)) == ref:
                    return "equal"
            problems.append("mtd%d differs from stock %s (or a bad block lies inside it)" % (part, fname))
            return "DIFFERENT"
        report.append("kernel_a vs uImage: %s; kernel_b vs uImage: %s" % (same(3, "uImage"), same(4, "uImage")))
        report.append("rootfs1..4: %s" % ", ".join(same(5, "rootfs%d.tar.gz" % (i + 1), o)
                                                  for i, o in enumerate(ROOTFS_OFFSETS)))
        report.append("pdj vs pdj.tar.gz: %s" % same(6, "pdj.tar.gz"))

    print("\n".join(report))
    if problems:
        print("\nPROBLEMS:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print("\nNo problems found.")


if __name__ == "__main__":
    main()
