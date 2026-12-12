#!/usr/bin/env python3
"""iso_diff.py — compare a candidate's decrypted ISO with the pinned stock 1.60 ISO, entry by entry (H02).

Public port (2026-12-12) of the research tool; logic unchanged, stock ISO read from $SP16_BASE (sp16base.py).

Reads the CANDIDATE from either a .UPD (decrypted here with the pinned key, never printed; the ISO it compares
is the decryption of the bytes you pass, not anything under $SP16_BASE/extracted/) or an .iso. The STOCK side is the
pinned $SP16_BASE/decrypted/sp16-1.60.iso (sha256 checked). Compared per Rock Ridge path:
  type (f/d/l), RR PX mode / uid / gid / nlinks, RR symlink target, RR TF times, ISO-record date, file flags,
  ISO9660 file identifier, Joliet presence + name + date, data length, data sha256 (files),
plus volume-descriptor fields (system/volume/set/publisher/preparer/application ids, dates, block size, set
size/seq, file-structure version, Joliet SVD presence, Rock Ridge version, El Torito/UDF absence). Volume space
size and path-table size are reported as INFO (they follow the file set).

With --layout <candidate>.manifest.json (from build_candidate.py) it checks expectations:
  copied  -> present, every compared field identical to stock
  omitted -> absent
  payload -> present, every metadata field identical to stock; size/sha256 may differ (reported)
  and nothing may exist in the candidate that the stock ISO lacks.
Exit 0 = expectations met (or, without --layout, ISOs identical); 1 = violations/differences; 2 = refusal.
Also: --extract-pdj <file> writes the candidate's images/pdj.tar.gz (for pdj_tar.py diff); --tsv <file>.
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import upd_crypto   # noqa: E402
import sp16base     # noqa: E402

STOCK_ISO = sp16base.STOCK_ISO
STOCK_ISO_PIN = sp16base.PIN_ISO
META = ("type", "mode", "uid", "gid", "nlinks", "symlink", "tf", "date", "flags", "iso_name",
        "joliet", "joliet_date")
DATA = ("size", "sha256")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _rr_px_tf(rec):
    rr = rec.rock_ridge
    if rr is None:
        return None, None
    px = rr.dr_entries.px_record or rr.ce_entries.px_record
    tf = rr.dr_entries.tf_record or rr.ce_entries.tf_record
    tfv = None
    if tf is not None:
        tfv = tuple((a, getattr(tf, a).record() if getattr(tf, a) is not None else None)
                    for a in ("creation_time", "access_time", "modification_time", "attribute_change_time",
                              "backup_time", "expiration_time", "effective_time")) + (("flags", tf.time_flags),)
    return px, tfv


def entries(iso_path):
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.open(iso_path)
    rows = {}
    jmap = {}
    if iso.joliet_vd is not None:
        for dp, ds, fs in iso.walk(joliet_path="/"):
            for n in ds + fs:
                jp = dp.rstrip("/") + "/" + n
                jmap[jp] = iso.get_record(joliet_path=jp)
    for dp, ds, fs in iso.walk(rr_path="/"):
        for n, kind in [(x, "d") for x in ds] + [(x, "f") for x in fs]:
            p = dp.rstrip("/") + "/" + n
            rec = iso.get_record(rr_path=p)
            px, tf = _rr_px_tf(rec)
            rr = rec.rock_ridge
            t = "l" if (rr is not None and rr.is_symlink()) else kind
            r = {"type": t, "mode": "%o" % px.posix_file_mode if px else None,
                 "uid": px.posix_user_id if px else None, "gid": px.posix_group_id if px else None,
                 "nlinks": px.posix_file_links if px else None,
                 "symlink": rr.symlink_path() if t == "l" else "", "tf": tf, "date": rec.date.record(),
                 "flags": rec.file_flags, "iso_name": rec.file_identifier(), "size": None, "sha256": None}
            jr = jmap.get(p)
            r["joliet"] = jr.file_identifier() if jr is not None else None
            r["joliet_date"] = jr.date.record() if jr is not None else None
            if t == "f":
                r["size"] = rec.get_data_length()
                h = hashlib.sha256()
                with iso.open_file_from_iso(rr_path=p) as fh:
                    for c in iter(lambda: fh.read(1 << 20), b""):
                        h.update(c)
                r["sha256"] = h.hexdigest()
            rows[p] = r
    p = iso.pvd
    vd = {}
    for f in ("system_identifier", "volume_identifier", "volume_set_identifier", "log_block_size", "set_size",
              "seqnum", "file_structure_version", "application_use"):
        vd[f] = getattr(p, f)
    for f in ("publisher_identifier", "preparer_identifier", "application_identifier",
              "copyright_file_identifier", "abstract_file_identifier", "bibliographic_file_identifier"):
        v = getattr(p, f, None)
        vd[f] = v.record() if hasattr(v, "record") else v
    for f in ("volume_creation_date", "volume_modification_date", "volume_expiration_date",
              "volume_effective_date"):
        vd[f] = getattr(p, f).record()
    vd["joliet"] = iso.joliet_vd is not None
    if iso.joliet_vd is not None:
        j = iso.joliet_vd
        vd["joliet_escape"] = j.escape_sequences
        vd["joliet_volume_identifier"] = j.volume_identifier
        vd["joliet_modification_date"] = j.volume_modification_date.record()
    vd["rock_ridge"] = iso.rock_ridge
    vd["eltorito"] = iso.eltorito_boot_catalog is not None
    vd["udf"] = iso.has_udf()
    vd["interchange_level"] = iso.interchange_level
    info = {"space_size": p.space_size, "path_tbl_size": p.path_tbl_size}
    iso.close()
    return rows, vd, info


def load_candidate(path, tmpdir):
    with open(path, "rb") as fh:
        head = fh.read(0x8008)
    if head[0x8001:0x8006] == b"CD001":
        return path, "iso"
    data = open(path, "rb").read()
    cipher, magic, ver, stored, comp = upd_crypto.split_package(data)
    whole = cipher[:len(cipher) - (len(cipher) % upd_crypto.SECTOR)]
    iso = upd_crypto.decrypt_cipher(whole, upd_crypto.load_key())
    ok, label = upd_crypto.iso_signature(iso)
    print("candidate %s: .UPD %d B sha256 %s trailer version %r crc %s; decrypted %d B sha256 %s CD001@0x8001=%s"
          % (path, len(data), hashlib.sha256(data).hexdigest(), ver, "OK" if stored == comp else "MISMATCH",
             len(iso), hashlib.sha256(iso).hexdigest(), "yes" if ok else "NO"))
    if not ok:
        print("RESULT: NOT-AN-ISO (no ISO9660 PVD after decrypt with the pinned key)")
        sys.exit(1)
    out = os.path.join(tmpdir, "cand.iso")
    open(out, "wb").write(iso)
    return out, "upd"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("candidate")
    ap.add_argument("--layout")
    ap.add_argument("--tsv")
    ap.add_argument("--extract-pdj")
    a = ap.parse_args()
    if _sha(STOCK_ISO) != STOCK_ISO_PIN:
        print("REFUSE: stock ISO sha256 mismatch")
        sys.exit(2)
    if os.path.realpath(a.candidate) == os.path.realpath(STOCK_ISO):
        print("NOTE: candidate is the stock ISO itself")
    # the decrypted candidate ISO is plaintext firmware: it lives only in this private temp dir and is removed after
    with tempfile.TemporaryDirectory(prefix="sp16-iso-diff-") as td:
        cpath, kind = load_candidate(a.candidate, td)
        crow, cvd, cinfo = entries(cpath)
        srow, svd, sinfo = entries(STOCK_ISO)
        if a.extract_pdj:
            import pycdlib
            iso = pycdlib.PyCdlib()
            iso.open(cpath)
            with open(a.extract_pdj, "wb") as fh:
                iso.get_file_from_iso_fp(fh, rr_path="/images/pdj.tar.gz")
            iso.close()
    print("stock ISO %s (pinned) entries=%d ; candidate entries=%d" % (sp16base.rel(STOCK_ISO), len(srow), len(crow)))
    viol = []
    for k in sorted(set(svd) | set(cvd)):
        if svd.get(k) != cvd.get(k):
            viol.append("VD %s: stock %r != candidate %r" % (k, svd.get(k), cvd.get(k)))
    print("INFO volume space size stock %d -> candidate %d blocks; path table %d -> %d B"
          % (sinfo["space_size"], cinfo["space_size"], sinfo["path_tbl_size"], cinfo["path_tbl_size"]))
    layout = None
    if a.layout:
        layout = {e["path"]: e["disposition"] for e in json.load(open(a.layout))["layout"]}

    def disp(p):
        if layout is None:
            return "copied"
        best = None
        for q in layout:
            if p == q or p.startswith(q + "/"):
                if best is None or len(q) > len(best):
                    best = q
        return layout[best] if best else None

    counts = {"identical": 0, "omitted-absent": 0, "payload": 0}
    for p in sorted(set(srow) | set(crow)):
        d = disp(p)
        s, c = srow.get(p), crow.get(p)
        if s is None:
            viol.append("EXTRA in candidate (not in stock): %s" % p)
            continue
        if d is None:
            viol.append("NO DISPOSITION for stock entry %s" % p)
            continue
        if d == "omitted":
            if c is not None:
                viol.append("OMITTED entry present in candidate: %s" % p)
            else:
                counts["omitted-absent"] += 1
            continue
        if c is None:
            viol.append("MISSING in candidate (%s): %s" % (d, p))
            continue
        diffs = [f for f in META if s[f] != c[f]]
        ddiffs = [f for f in DATA if s[f] != c[f]]
        if d == "payload":
            counts["payload"] += 1
            print("PAYLOAD %s size %s -> %s sha256 %s -> %s (data %s)"
                  % (p, s["size"], c["size"], (s["sha256"] or "")[:16], (c["sha256"] or "")[:16],
                     "differs" if ddiffs else "identical"))
            for f in diffs:
                viol.append("PAYLOAD metadata %s %s: stock %r != candidate %r" % (p, f, s[f], c[f]))
            continue
        if diffs or ddiffs:
            for f in diffs + ddiffs:
                viol.append("CHANGED %s %s: stock %r != candidate %r" % (p, f, s[f], c[f]))
        else:
            counts["identical"] += 1
    if a.tsv:
        with open(a.tsv, "w") as fh:
            fh.write("path\tdisposition\tin_stock\tin_candidate\ttype\tmode\tuid\tgid\tnlinks\tsymlink\tsize\tsha256\n")
            for p in sorted(set(srow) | set(crow)):
                r = crow.get(p) or srow.get(p)
                fh.write("%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n" % (
                    p, disp(p), p in srow, p in crow, r["type"], r["mode"], r["uid"], r["gid"], r["nlinks"],
                    r["symlink"], r["size"], r["sha256"]))
    print("SUMMARY identical=%d omitted-absent=%d payload=%d violations=%d"
          % (counts["identical"], counts["omitted-absent"], counts["payload"], len(viol)))
    for v in viol:
        print(v)
    print("RESULT: %s" % ("PASS" if not viol else "FAIL"))
    sys.exit(0 if not viol else 1)


if __name__ == "__main__":
    main()
