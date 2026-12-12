#!/usr/bin/env python3
"""build_candidate.py — assemble a custom candidate .UPD from the pinned 1.60 base (H02).

Public port (2026-12-12) of the research builder (private 1.60 feature-building workspace, "HF" in
docs/upd-agent-guide/EVIDENCE.md). Layout, envelope guard, determinism and refusals are unchanged. Port changes:
stock inputs come from $SP16_BASE (sp16base.py); `--gzip gnu` runs the host gzip instead of a VM; the manifest
records tool versions and uses base-relative paths only (no private host paths). The docstring below is the
original, with paths updated. Finding IDs (U-F38, F09, H03...) refer to the research ledgers.

Layout (the spec is docs/candidate-layout.md; this file's LAYOUT table is the source of truth, print it with
--print-layout): start from the pinned stock ISO ($SP16_BASE/decrypted/sp16-1.60.iso, = decrypt of the pinned .UPD,
U-F54), REMOVE the safe-envelope omissions (U-F38: u-boot.bin.nand, PANELCOM1/2.mot, rootfs1-4, *.sfs), REPLACE
the payload images/pdj.tar.gz, keep every other entry (data + Rock Ridge/Joliet directory records) as parsed from
the stock ISO, re-encrypt with the pinned shipped key (per-sector AES-256-CBC, U-F55) and append the 20-byte
LIVESAMPLER trailer (version field default "1.60", CRC32 of the ciphertext, F09).

Determinism: pycdlib stamps "now" into new records and into the volume-descriptor modification date. The
builder freezes time.time() (TZ forced to UTC) while mastering, gives the new payload records the stock pdj
record's ISO/Joliet dates and Rock Ridge TF times, and afterwards restores the stock PVD/SVD modification-date
bytes. The pdj payload is rebuilt header-preserving (pdj_tar.py) and gzipped deterministically.

Refusals (exit 2): any output path under $SP16_BASE (case-insensitive); any pinned base input whose sha256
differs from sp16base.py; a stock ISO entry without a disposition; a layout entry missing from
the stock ISO; a payload outside the 1.60 boot envelope (H03, payload_envelope.py: the exact
pdj.tar.gz bytes that go into the ISO must be <= 4,561,658 B, /init L327/L329, and the estimated 128 MiB tmpfs
peak, /init L311, must stay <= 131,072 - 2,048 KiB). The envelope check runs before any output file or
directory is created; there is no bypass flag. Since H03 round 2 the envelope check also parses the pdj with the
device tar's (busybox 1.20.2) rules and refuses any tar/gzip stream outside the busybox-safe subset
(pdj_strict.py) — on every route, --pdj-tarball and the builder's own rewrite alike.
Stale outputs (exit 3, REFUSE-STALE): if <out>, <out>.manifest.json, <out>.iso or any of their .partial files
already exists, the build is refused before anything else runs — nothing is overwritten or deleted, so a refused
run can never leave an earlier candidate looking like its own output. Move old outputs away or pick a fresh --out.
Outputs are written via <name>.partial + rename. The AES key is never printed.

Usage (python3 -I; SP16_BASE set):
  build_candidate.py --out builds/<name>.UPD [--keep-iso] [--version 1.60]
      [--pdj-tarball <file.tar.gz>]                      # use a prebuilt payload verbatim, or edit stock:
      [--pdj-replace pdj/<member>=<file>]... [--pdj-chmod pdj/<member>=<octal>]...
      [--pdj-add pdj/<member>=<file>:<octal>]... [--gzip zlib|gnu]
  build_candidate.py --print-layout
Writes <out>, <out>.manifest.json (hashes + dispositions; no firmware bytes) and, with --keep-iso, <out>.iso.
"""
import argparse
import copy
import gzip
import hashlib
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import payload_envelope  # noqa: E402
import pdj_tar      # noqa: E402
import upd_crypto   # noqa: E402
import sp16base     # noqa: E402

BASE = sp16base.BASE
STOCK_UPD = sp16base.STOCK_UPD
STOCK_ISO = sp16base.STOCK_ISO
STOCK_PDJ = sp16base.STOCK_PDJ
PINS = dict(sp16base.PINS)
PAYLOAD = "/images/pdj.tar.gz"
FROZEN_EPOCH = 1569374888.0   # 2019-09-25 01:28:08 UTC = the stock volume dates (JST +9); only seeds pycdlib

# (Rock Ridge path, disposition, reason). Directories cover their whole subtree.
LAYOUT = [
    ("/update", "copied", "the installer ELF; decrypt_update.sh L46 runs ./update USB <lang> (exec bit needed)"),
    ("/pre_update.sh", "copied", "sourced by update (system '. ./pre_update.sh' bl@0xa620); stock per U-F38"),
    ("/mot2bin", "copied", "only run by SpiDownloader ctor when a .mot exists (access@0x1790c); kept stock, inert"),
    ("/UPDATEAGAIN.rgb565", "copied", "shown by update on the need_update_again path (system@0xbad4)"),
    ("/.log", "copied", "1-byte stock file; kept to minimise the diff"),
    ("/gui", "copied", "update's Display/Lcd/Image read gui/fontdata, gui/imagedata/png (0x1e1c8, 0x206f8)"),
    ("/lib", "copied", "decrypt_update.sh L43 cp -rpva /mnt/iso/lib/* /lib/ before ./update"),
    ("/usr", "copied", "decrypt_update.sh L44 cp -rpva /mnt/iso/usr/lib/* /usr/lib/ (DirectFB etc.)"),
    ("/images", "copied", "directory record kept; every child below has its own disposition"),
    ("/images/pdj.tar.gz", "payload", "the feature payload -> mtd6, md5-verified (U-F38, U-F61)"),
    ("/images/uImage", "copied", "stock kernel to the inactive bank; finEnv flips kernel_bank anyway (U-F38)"),
    ("/images/fw_env.txt", "copied", "pre_update.sh L7 + finEnv set partition/loadaddr from it (U-F24); stock"),
    ("/images/release.txt", "copied", "getVersion@0xe5e4 + finEnv@0xcdf8 (absent -> finEnv returns -1)"),
    ("/images/system.rev", "copied", "getNextRevision@0xed60 / finEnv rev_system"),
    ("/images/app.rev", "copied", "getNextRevision@0xed60 / finEnv rev_app"),
    ("/images/subucom1.rev", "copied", "getNextRevision@0xed60 / finEnv rev_subucom1"),
    ("/images/subucom2.rev", "copied", "getNextRevision@0xed60 / finEnv rev_subucom2"),
    ("/images/subucom.rev", "copied", "no update string references it; stock, inert"),
    ("/images/u-boot.bin.nand", "omitted", "U-F38: avoids the whole-mtd0 erase (operate skips absent image)"),
    ("/images/PANELCOM1.mot", "omitted", "U-F38: no panel-MCU flash (SpiDownloader skips absent .mot)"),
    ("/images/PANELCOM2.mot", "omitted", "U-F38: no panel-MCU flash"),
    ("/images/rootfs1.tar.gz", "omitted", "U-F38: rootfs is all-or-none; not touched"),
    ("/images/rootfs2.tar.gz", "omitted", "U-F38"),
    ("/images/rootfs3.tar.gz", "omitted", "U-F38"),
    ("/images/rootfs4.tar.gz", "omitted", "U-F38"),
    ("/images/bin.sfs", "omitted", "U-F38: misc (mtd11, UBIFS, unverified) not touched"),
    ("/images/lib.sfs", "omitted", "U-F38"),
    ("/images/share.sfs", "omitted", "U-F38"),
]


class BuildError(Exception):
    pass


class StaleOutputError(BuildError):
    pass


def output_paths(out):
    base = [out, out + ".manifest.json", out + ".iso"]
    return base + [p + ".partial" for p in base]


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def under_base(path):
    return sp16base.under_base(path)


def verify_pins():
    for p, pin in PINS.items():
        if not os.path.isfile(p):
            raise BuildError("pinned base input missing: %s" % p)
        got = sha256_file(p)
        if got != pin:
            raise BuildError("pinned base input %s has sha256 %s, expected %s" % (p, got, pin))


def disposition(rr_path):
    best = None
    for p, d, _ in LAYOUT:
        if rr_path == p or rr_path.startswith(p + "/"):
            if best is None or len(p) > len(best[0]):
                best = (p, d)
    return best[1] if best else None


def iso_entries(iso):
    """All Rock Ridge paths (dirs, files, symlinks) of an open pycdlib ISO, excluding '/'."""
    out = []
    for dp, ds, fs in iso.walk(rr_path="/"):
        for n in ds + fs:
            out.append((dp.rstrip("/") + "/" + n))
    return sorted(out)


def _write_atomic(path, data):
    tmp = path + ".partial"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def build_pdj(a_tarball=None, replace=None, chmod=None, add=None, compressor="zlib"):
    stock_tar, hdr = pdj_tar.read_tar_gz(STOCK_PDJ)
    if a_tarball:
        with open(a_tarball, "rb") as fh:
            gz = fh.read()
        if gz[:3] != b"\x1f\x8b\x08":
            raise pdj_tar.PdjError("not a gzip deflate stream: %s" % a_tarball)
        return gz   # parsed (busybox rule, strict) by payload_envelope.check on these same bytes, one read
    tar = pdj_tar.rewrite_tar(stock_tar, replace=replace, chmod=chmod, add=add)
    return pdj_tar.gzip_bytes(tar, hdr["mtime"], compressor=compressor)


def _tf(rec):
    rr = rec.rock_ridge
    return rr.dr_entries.tf_record if rr.dr_entries.tf_record is not None else rr.ce_entries.tf_record


def _set_tf(rec, tf):
    rr = rec.rock_ridge
    if rr.dr_entries.tf_record is not None:
        rr.dr_entries.tf_record = tf
    else:
        rr.ce_entries.tf_record = tf


def vd_offsets(buf):
    """[(type, byte offset)] of the volume descriptors starting at sector 16."""
    out, off = [], 16 * 2048
    while off + 2048 <= len(buf):
        t = buf[off]
        if buf[off + 1:off + 6] != b"CD001":
            break
        out.append((t, off))
        if t == 255:
            break
        off += 2048
    return out


def remaster_iso(pdj_bytes, iso_mutate=None):
    """-> candidate ISO bytes. iso_mutate(iso) is a test hook applied just before mastering."""
    import pycdlib
    old_time, old_tz = time.time, os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    time.time = lambda: FROZEN_EPOCH
    try:
        iso = pycdlib.PyCdlib()
        iso.open(STOCK_ISO)
        entries = iso_entries(iso)
        undisposed = [e for e in entries if disposition(e) is None]
        if undisposed:
            raise BuildError("stock ISO entries without a disposition: %s" % undisposed)
        for p, d, _ in LAYOUT:
            if p not in entries:
                raise BuildError("layout entry not in stock ISO: %s" % p)
        for p, d, _ in LAYOUT:
            if d == "omitted":
                iso.rm_file(iso_path=iso.full_path_from_dirrecord(iso.get_record(rr_path=p)))
        srec = iso.get_record(rr_path=PAYLOAD)
        sj = iso.get_record(joliet_path=PAYLOAD)
        s_iso_path = iso.full_path_from_dirrecord(srec)
        s_date, s_jdate, s_tf = copy.deepcopy(srec.date), copy.deepcopy(sj.date), copy.deepcopy(_tf(srec))
        s_mode = srec.rock_ridge.get_file_mode()
        iso.rm_file(iso_path=s_iso_path)
        lvl = iso.interchange_level
        iso.interchange_level = 4          # name check only: the stock ISO uses lowercase genisoimage names
        try:
            iso.add_fp(io.BytesIO(pdj_bytes), len(pdj_bytes), iso_path=s_iso_path, rr_name="pdj.tar.gz",
                       joliet_path=PAYLOAD, file_mode=s_mode)
        finally:
            iso.interchange_level = lvl
        nrec = iso.get_record(rr_path=PAYLOAD)
        nj = iso.get_record(joliet_path=PAYLOAD)
        nrec.date, nj.date = s_date, s_jdate
        _set_tf(nrec, s_tf)
        if iso_mutate:
            iso_mutate(iso)
        out = io.BytesIO()
        iso.write_fp(out)
        iso.close()
        buf = bytearray(out.getvalue())
    finally:
        time.time = old_time
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()
    # restore the stock volume-descriptor modification dates (pycdlib writes "now" there)
    with open(STOCK_ISO, "rb") as fh:
        head = fh.read(32 * 2048)
    stock_vds = {t: o for t, o in vd_offsets(head)}
    for t, o in vd_offsets(buf):
        if t in (1, 2) and t in stock_vds:
            so = stock_vds[t]
            buf[o + 830:o + 847] = head[so + 830:so + 847]
    return bytes(buf)


def build(out, version="1.60", keep_iso=False, pdj_tarball=None, replace=None, chmod=None, add=None,
          compressor="zlib", iso_mutate=None, key=None, log=print):
    if under_base(out) or under_base(out + ".manifest.json") or under_base(out + ".iso"):
        raise BuildError("refusing to write under $SP16_BASE: %s" % out)
    stale = [p for p in output_paths(out) if os.path.lexists(p)]
    if stale:
        raise StaleOutputError("output already exists (NOT produced by this run, left untouched): %s -- refusing so "
                               "that no earlier candidate can pass as this run's result; move it away or choose a "
                               "fresh --out" % ", ".join(stale))
    verify_pins()
    log("base pins OK (UPD, ISO, pdj); key file checked by known plaintext")
    pdj = build_pdj(pdj_tarball, replace, chmod, add, compressor)
    log("payload pdj.tar.gz %d B sha256 %s (compressor %s)" % (len(pdj), hashlib.sha256(pdj).hexdigest(),
                                                              "prebuilt" if pdj_tarball else compressor))
    # H03 payload-envelope guard: on the exact bytes that go into the ISO, before anything is written
    try:
        env = payload_envelope.check(pdj)
    except payload_envelope.EnvelopeError as ex:
        raise BuildError("payload envelope: %s" % ex)
    for line in env["lines"]:
        log(line)
    if not env["ok"]:
        raise BuildError("payload outside the 1.60 boot envelope (no output written): " + "; ".join(env["reasons"]))
    iso = remaster_iso(pdj, iso_mutate)
    ok, label = upd_crypto.iso_signature(iso)
    if not ok:
        raise BuildError("mastered ISO has no PVD")
    log("iso %d B sha256 %s label %r" % (len(iso), hashlib.sha256(iso).hexdigest(), label))
    k = key if key is not None else upd_crypto.load_key()
    cipher = upd_crypto.encrypt_iso(iso, k)
    tr, crc = upd_crypto.build_trailer(cipher, version)
    upd = cipher + tr
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    _write_atomic(out, upd)
    if keep_iso:
        _write_atomic(out + ".iso", iso)
    man = {
        "tool": "tools/upd/build_candidate.py", "base": {sp16base.rel(p): s for p, s in PINS.items()},
        "toolchain": toolchain_versions(compressor),
        "upd": {"path": sp16base.rel(out), "bytes": len(upd),
                "sha256": hashlib.sha256(upd).hexdigest(), "trailer_version": version, "crc32": "%08x" % crc},
        "iso": {"bytes": len(iso), "sha256": hashlib.sha256(iso).hexdigest(), "label": label},
        "payload": {"path": PAYLOAD, "bytes": len(pdj), "sha256": hashlib.sha256(pdj).hexdigest(),
                    "source": "prebuilt" if pdj_tarball else "stock-rewrite", "compressor": compressor,
                    "replace": sorted(replace or []), "chmod": {k2: "%o" % v for k2, v in (chmod or {}).items()},
                    "add": [a[0] for a in (add or [])]},
        "layout": [{"path": p, "disposition": d, "reason": r} for p, d, r in LAYOUT],
        "envelope": {"compressed": env["compressed"], "tmpfs": env["tmpfs"], "tar": env["tar"], "init_sha256": payload_envelope.INIT_SHA256,
                     "source": "tools/upd/payload_envelope.py (H03)"},
    }
    _write_atomic(out + ".manifest.json", json.dumps(man, indent=1, sort_keys=True).encode())
    log("upd %s %d B sha256 %s crc %08x version %s" % (out, len(upd), man["upd"]["sha256"], crc, version))
    return man


def toolchain_versions(compressor):
    import platform
    import zlib
    v = {"python": platform.python_version(), "zlib_runtime": zlib.ZLIB_RUNTIME_VERSION}
    for mod in ("cryptography", "pycdlib"):
        try:
            from importlib.metadata import version
            v[mod] = version(mod)
        except Exception:   # noqa: BLE001 - version capture must never fail a build
            v[mod] = "unknown"
    if compressor == "gnu":
        v["gzip"] = pdj_tar.gnu_gzip_version()
    return v


def _kv(s, what):
    if "=" not in s:
        raise BuildError("%s expects MEMBER=VALUE: %r" % (what, s))
    return s.split("=", 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    ap.add_argument("--version", default="1.60")
    ap.add_argument("--keep-iso", action="store_true")
    ap.add_argument("--pdj-tarball")
    ap.add_argument("--pdj-replace", action="append", default=[])
    ap.add_argument("--pdj-chmod", action="append", default=[])
    ap.add_argument("--pdj-add", action="append", default=[])
    ap.add_argument("--gzip", default="zlib", choices=["zlib", "gnu"])
    ap.add_argument("--print-layout", action="store_true")
    a = ap.parse_args()
    if a.print_layout:
        for p, d, r in LAYOUT:
            print("%-26s %-8s %s" % (p, d, r))
        return
    try:
        if not a.out:
            raise BuildError("--out is required")
        if a.pdj_tarball and (a.pdj_replace or a.pdj_chmod or a.pdj_add):
            raise BuildError("--pdj-tarball cannot be combined with member edits")
        replace = {}
        for s in a.pdj_replace:
            m, f = _kv(s, "--pdj-replace")
            replace[m] = open(f, "rb").read()
        chmod = {}
        for s in a.pdj_chmod:
            m, v = _kv(s, "--pdj-chmod")
            chmod[m] = int(v, 8)
        add = []
        for s in a.pdj_add:
            m, v = _kv(s, "--pdj-add")
            f, mode = v.rsplit(":", 1)
            add.append((m, open(f, "rb").read(), int(mode, 8)))
        build(a.out, a.version, a.keep_iso, a.pdj_tarball, replace, chmod, add, a.gzip)
    except StaleOutputError as ex:
        sys.stderr.write("build_candidate: REFUSE-STALE: %s\n" % ex)
        sys.exit(3)
    except (BuildError, pdj_tar.PdjError, upd_crypto.CryptoError) as ex:
        sys.stderr.write("build_candidate: REFUSE: %s\n" % ex)
        sys.exit(2)


if __name__ == "__main__":
    main()
