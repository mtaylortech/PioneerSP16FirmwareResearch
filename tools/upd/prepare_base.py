#!/usr/bin/env python3
"""prepare_base.py — turn your own official 1.60 .UPD and GPL-release key file into the $SP16_BASE layout.

New for the public release (2026-12-12). The research workspace's base/ was prepared by hand; this script does the
same steps reproducibly and checks every pin. It writes ONLY inside $SP16_BASE and never prints key material.

Before running, place two files you obtained yourself:
  $SP16_BASE/inputs/TORAIZSP16_ver160.UPD   official 1.60 update (AlphaTheta support site; see docs/firmware-reference.md)
  $SP16_BASE/inputs/aes256.key              from Pioneer's SP-16 GPL source release (see tools/decode/README.md)

It then writes (each output is verified against its pin; an existing output is accepted only if it already matches):
  decrypted/sp16-1.60.iso                   decrypted stock ISO
  extracted/images/pdj.tar.gz               stock application archive (builder input)
  extracted/images/rootfs1..4.tar.gz        stock rootfs archives (tmpfs-estimator input)
  extracted/check_sig                       the device's container checker (Gate A input; mode 0755)
  extracted/lib/                            the ISO's /lib tree incl. symlinks (Gate A qemu-arm sysroot), with --sysroot

Usage:  SP16_BASE=/path/to/sp16-base python3 -I tools/upd/prepare_base.py [--sysroot]
Exit: 0 ready; 2 a pin mismatch, a missing input or a refusal (nothing half-written is left as a final name).
Everything this writes is Pioneer firmware or derived from it: keep $SP16_BASE out of any repository.
"""
import argparse
import gzip
import hashlib
import io
import os
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp16base         # noqa: E402
import upd_crypto       # noqa: E402
import payload_envelope  # noqa: E402  (ROOTFS pins and fixed read lengths)


class PrepError(Exception):
    pass


def write_pinned(path, data, pin, mode=0o644):
    """Write data to path via .partial + rename, unless path already holds exactly the pinned bytes."""
    got = hashlib.sha256(data).hexdigest()
    if pin is not None and got != pin:
        raise PrepError("%s: produced sha256 %s, expected %s" % (sp16base.rel(path), got, pin))
    if os.path.lexists(path):
        if not os.path.isfile(path) or os.path.islink(path):
            raise PrepError("%s exists and is not a regular file; refusing" % sp16base.rel(path))
        have = sp16base.sha256_file(path)
        if have == got:
            print("ok      %s (already present, sha256 %s)" % (sp16base.rel(path), got[:16]))
            return
        raise PrepError("%s exists with sha256 %s, not the expected %s; move it away and re-run"
                        % (sp16base.rel(path), have, got))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".partial"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("wrote   %s (%d B, sha256 %s)" % (sp16base.rel(path), len(data), got[:16]))


def check_input(path, pin, what):
    if not os.path.isfile(path):
        raise PrepError("missing %s: put it at %s (see tools/upd/README.md)" % (what, sp16base.rel(path)))
    got = sp16base.sha256_file(path)
    if got != pin:
        raise PrepError("%s at %s has sha256 %s, expected %s" % (what, sp16base.rel(path), got, pin))
    print("pin ok  %s" % sp16base.rel(path))


def iso_file(iso, rr_path):
    out = io.BytesIO()
    iso.get_file_from_iso_fp(out, rr_path=rr_path)
    return out.getvalue()


def extract_lib(iso, dest):
    """Copy the ISO's /lib subtree (files, dirs, Rock Ridge symlinks) to dest. Used only as a qemu-arm sysroot."""
    n = 0
    for dp, ds, fs in iso.walk(rr_path="/lib"):
        rel_dir = dp[len("/lib"):].lstrip("/")
        os.makedirs(os.path.join(dest, rel_dir), exist_ok=True)
        for name in fs:
            p = dp.rstrip("/") + "/" + name
            target = os.path.join(dest, rel_dir, name)
            rec = iso.get_record(rr_path=p)
            if os.path.lexists(target):
                continue
            if rec.rock_ridge is not None and rec.rock_ridge.is_symlink():
                link = rec.rock_ridge.symlink_path()
                if os.path.isabs(link) and not link.startswith("/lib/"):
                    print("skip    /lib symlink %s -> %s (points outside /lib)" % (p, link))
                    continue
                os.symlink(link, target)
            else:
                with open(target, "wb") as fh:
                    iso.get_file_from_iso_fp(fh, rr_path=p)
                os.chmod(target, 0o755 if name.endswith(".so") or ".so." in name or name.startswith("ld-") else 0o644)
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sysroot", action="store_true", help="also extract the ISO /lib tree for Gate A (qemu-arm -L)")
    a = ap.parse_args()
    try:
        import pycdlib
    except ImportError:
        sys.exit("prepare_base: needs pycdlib (pip install pycdlib cryptography)")
    print("SP16_BASE = %s" % sp16base.BASE)
    try:
        check_input(sp16base.STOCK_UPD, sp16base.PIN_UPD, "official 1.60 .UPD")
        if not os.path.isfile(sp16base.KEY_PATH):
            raise PrepError("missing GPL-release key file: put it at %s (see tools/upd/README.md)" % sp16base.rel(sp16base.KEY_PATH))
        key = upd_crypto.load_key()          # known-plaintext check against the pinned .UPD; never printed
        print("key ok  %s (decrypts the pinned package)" % sp16base.rel(sp16base.KEY_PATH))
        if os.path.isfile(sp16base.STOCK_ISO) and sp16base.sha256_file(sp16base.STOCK_ISO) == sp16base.PIN_ISO:
            print("ok      %s (already present)" % sp16base.rel(sp16base.STOCK_ISO))
        else:
            data = open(sp16base.STOCK_UPD, "rb").read()
            cipher, magic, ver, stored, comp = upd_crypto.split_package(data)
            if stored != comp:
                raise PrepError("stock .UPD trailer CRC mismatch (file damaged?)")
            iso_bytes = upd_crypto.decrypt_cipher(cipher[:len(cipher) - len(cipher) % 512], key)
            write_pinned(sp16base.STOCK_ISO, iso_bytes, sp16base.PIN_ISO)
            del iso_bytes, data, cipher
        iso = pycdlib.PyCdlib()
        iso.open(sp16base.STOCK_ISO)
        try:
            pdj = iso_file(iso, "/images/pdj.tar.gz")
            write_pinned(sp16base.STOCK_PDJ, pdj, sp16base.PIN_PDJ)
            for name, fixed, pin in payload_envelope.ROOTFS:
                write_pinned(os.path.join(sp16base.IMAGES, name), iso_file(iso, "/images/" + name), pin)
            if a.sysroot:
                n = extract_lib(iso, os.path.join(sp16base.BASE, "extracted", "lib"))
                ld = os.path.join(sp16base.BASE, "extracted", "lib", "ld-linux.so.3")
                if not os.path.lexists(ld):
                    raise PrepError("sysroot extracted (%d entries) but lib/ld-linux.so.3 is missing" % n)
                print("wrote   $SP16_BASE/extracted/lib/ (%d new entries)" % n)
        finally:
            iso.close()
        t = tarfile.open(fileobj=io.BytesIO(gzip.decompress(pdj)), mode="r:")
        cs = t.extractfile("pdj/versionup/check_sig").read()
        write_pinned(sp16base.CHECK_SIG, cs, sp16base.PIN_CHECK_SIG, mode=0o755)
    except (PrepError, upd_crypto.CryptoError) as ex:
        sys.stderr.write("prepare_base: REFUSE: %s\n" % ex)
        sys.exit(2)
    print("base ready. Keep %s private: it holds firmware and the key file." % sp16base.BASE)


if __name__ == "__main__":
    main()
