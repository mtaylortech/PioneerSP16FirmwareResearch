#!/usr/bin/env python3
"""make_autoexec.py — build, or inspect, an SP-16 USB-stick `autoexec.bin` on a host computer (firmware 1.5x/1.60).

New for the public release (2026-12-12). The stock firmware runs `<stick>/autoexec.bin` as root when a FAT USB stick
is hot-plugged into a running unit: `pdj/decrypt_autoexec.sh` attaches it with cryptoloop AES using the unit's own
key file and runs `./autoexec.sh <stick mountpoint>` from inside it. No flash is written. See
docs/upd-agent-guide/AUTOEXEC.md for the evidence and limits.

What this tool does (build):
  1. Validates a feature directory with autoexec_slot.py (needs an executable feature.sh; RAM bound 4,096 KiB; no
     symlinks; vfat-storable names) and generates the research's standard dispatcher `autoexec.sh` (copy payload to
     RAM, write a log and a marker to the stick, detach the feature, return quickly).
  2. Makes a FAT32 image of the size autoexec_slot.image_kib() gives, with 512-byte sectors and 1 sector per cluster
     (the layout of the research images, which the device's busybox mkdosfs made), using `mkfs.fat` (dosfstools) and
     puts the files in with `mcopy` (mtools). Both run without root.
  3. Encrypts it with the same per-sector AES-256-CBC as the .UPD container (upd_crypto.py). The research showed this
     is what the device's `losetup -e aes -N -p 0` produces with this key: decrypting two device-built research
     images with upd_crypto and re-encrypting them gave back byte-identical files (2026-12-12).
  4. Verifies: decrypts the output again, checks it equals the plain image, runs `fsck.fat -n`, extracts every file
     with `mcopy` and compares it with the source.
Writes <out>/autoexec.bin, <out>/manifest.json (hashes, sizes, nonce, tool versions; no key, no host paths).

Shown since 2026-12-15: host-made images (dosfstools instead of busybox mkdosfs) mounted and ran, both in the
emulator (1.60 kernel, unmodified stock script) and on one physical 1.60 unit (the netdbg feature, see
docs/upd-agent-guide/NETDBG.md). The FAT layout still differs from the device's in details (reserved sectors,
volume id); check for the marker file on the stick after the first use on your unit.

Usage (SP16_BASE prepared with ../prepare_base.py, so the key file is checked against the official package):
  make_autoexec.py build   --feature <dir> --out <dir> [--nonce HEX12]
  make_autoexec.py inspect <autoexec.bin>          decrypt in memory, report FAT type and list/hash the files
  make_autoexec.py selftest                        firmware-free checks (needs mkfs.fat, mcopy, fsck.fat)
Exit: 0 ok; 2 refusal or missing tool; 3 feature-contract refusal; 4 verification failed (nothing left at --out).
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import autoexec_slot  # noqa: E402

FIXED_MTIME = 1569374888          # stock 1.60 volume date; only for determinism of FAT timestamps
FIXED_VOLID = "5d8a8c28"          # deterministic FAT volume id


class Refuse(Exception):
    pass


def need(tool):
    p = shutil.which(tool)
    if not p:
        raise Refuse("needs `%s` on PATH (Debian/Ubuntu: apt install dosfstools mtools; macOS: brew install "
                     "dosfstools mtools)" % tool)
    return p


def run(cmd, **kw):
    env = dict(os.environ, MTOOLS_SKIP_CHECK="1", MTOOLS_NO_VFAT="0", TZ="UTC")
    r = subprocess.run(cmd, capture_output=True, env=env, **kw)
    if r.returncode != 0:
        raise Refuse("%s failed (rc %d): %s" % (os.path.basename(cmd[0]), r.returncode,
                                                (r.stderr or r.stdout).decode("utf-8", "replace").strip()[:300]))
    return r.stdout.decode("utf-8", "replace")


def version(tool, args=("--version",)):
    try:
        r = subprocess.run([tool] + list(args), capture_output=True)
        out = (r.stdout or r.stderr).decode("utf-8", "replace").strip().splitlines()
        return out[0] if out else "unknown"
    except OSError:
        return "unknown"


def fat_info(img):
    b = img[:512]
    if b[510:512] != b"\x55\xaa":
        return {"fat": "none"}
    bps, spc, res, nfats = struct.unpack_from("<HBHB", b, 11)
    spf16, = struct.unpack_from("<H", b, 22)
    tot16, = struct.unpack_from("<H", b, 19)
    tot32, = struct.unpack_from("<I", b, 32)
    fat = "FAT32" if spf16 == 0 else ("FAT12/16")
    return {"fat": fat, "bytes_per_sector": bps, "sectors_per_cluster": spc, "reserved_sectors": res,
            "fats": nfats, "total_sectors": tot16 or tot32}


def stage_payload(payload_tar, dst):
    """Unpack the deterministic payload.tar (dispatcher + feature files) into dst; return [(relpath, bytes)]."""
    files = []
    with tarfile.open(fileobj=io.BytesIO(payload_tar), mode="r:") as tf:
        for m in tf.getmembers():
            if not m.isreg() or m.name.startswith("/") or ".." in m.name.split("/"):
                raise Refuse("unexpected payload member %r" % m.name)
            data = tf.extractfile(m).read()
            p = os.path.join(dst, m.name)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(data)
            os.chmod(p, m.mode)
            os.utime(p, (FIXED_MTIME, FIXED_MTIME))
            files.append((m.name, data))
    return files


def make_fat_image(img_path, kib, stage, files):
    need("mkfs.fat"); need("mcopy")
    with open(img_path, "wb") as fh:
        fh.truncate(kib * 1024)
    # FAT32, 512-byte sectors, 1 sector/cluster: the research images' layout. dosfstools warns that this is below
    # the FAT32 cluster-count recommendation; the research images (busybox mkdosfs) are the same in that respect.
    run([shutil.which("mkfs.fat"), "-F", "32", "-S", "512", "-s", "1", "-i", FIXED_VOLID, "--invariant", img_path])
    dirs = sorted({os.path.dirname(r) for r, _d in files if os.path.dirname(r)}, key=lambda d: (d.count("/"), d))
    for d in dirs:
        run([shutil.which("mmd"), "-i", img_path, "::/" + d])
    for rel, _d in files:
        run([shutil.which("mcopy"), "-m", "-o", "-i", img_path, os.path.join(stage, rel), "::/" + rel])


def verify_image(img_path, files, workdir):
    out = run([shutil.which("fsck.fat"), "-n", img_path])
    back = os.path.join(workdir, "verify")
    os.makedirs(back)
    for rel, data in files:
        dst = os.path.join(back, rel.replace("/", "__"))
        run([shutil.which("mcopy"), "-n", "-i", img_path, "::/" + rel, dst])
        if open(dst, "rb").read() != data:
            raise Refuse("file %s reads back differently from the image" % rel)
    last = out.strip().splitlines()[-1] if out.strip() else ""
    return last.split(": ", 1)[-1]          # drop the temporary image path


def cmd_build(a):
    import upd_crypto
    for t in ("mkfs.fat", "mcopy", "mmd", "fsck.fat"):
        need(t)
    if os.path.lexists(a.out) and not (os.path.isdir(a.out) and not os.listdir(a.out)):
        raise Refuse("--out %s exists and is not an empty directory; choose a fresh one" % a.out)
    nonce = a.nonce or os.urandom(6).hex()
    if len(nonce) < 6 or any(c not in "0123456789abcdef" for c in nonce.lower()):
        raise Refuse("nonce must be hex (>= 6 characters)")
    try:
        payload, man = autoexec_slot.build_payload(__import__("pathlib").Path(a.feature).resolve(), nonce)
    except ValueError as ex:
        sys.stderr.write("make_autoexec: REFUSE (feature contract): %s\n" % ex)
        sys.exit(3)
    key = upd_crypto.load_key()                       # known-plaintext check; key never printed
    with tempfile.TemporaryDirectory(prefix="sp16-autoexec-") as td:
        stage = os.path.join(td, "stage")
        os.makedirs(stage)
        files = stage_payload(payload, stage)
        img_path = os.path.join(td, "plain.img")
        make_fat_image(img_path, man["image_kib"], stage, files)
        fsck_line = verify_image(img_path, files, td)
        plain = open(img_path, "rb").read()
        cipher = upd_crypto.encrypt_iso(plain, key)
        if upd_crypto.decrypt_cipher(cipher, key) != plain:
            sys.stderr.write("make_autoexec: VERIFY FAILED: decrypt(encrypt(image)) != image\n")
            sys.exit(4)
        info = fat_info(plain)
    os.makedirs(a.out, exist_ok=True)
    tmp = os.path.join(a.out, "autoexec.bin.partial")
    with open(tmp, "wb") as fh:
        fh.write(cipher)
    os.replace(tmp, os.path.join(a.out, "autoexec.bin"))
    man.update({
        "tool": "tools/upd/autoexec/make_autoexec.py (host route; slot logic from autoexec_slot.py)",
        "image_bytes": len(cipher),
        "image_sha256": hashlib.sha256(cipher).hexdigest(),
        "plain_image_sha256": hashlib.sha256(plain).hexdigest(),
        "plain_image_fat": info,
        "fsck": fsck_line,
        "cipher": "AES-256-CBC per 512-byte sector, IV = LE32(sector) + 12 zero bytes (cryptoloop -e aes, raw key)",
        "toolchain": {"python": sys.version.split()[0], "mkfs.fat": version("mkfs.fat"),
                      "mtools": version("mcopy"), "cryptography": __import__("importlib.metadata").metadata.version("cryptography")},
        "scope": "host-built; cipher shown equal to the device's; host-built images of this layout mounted in emulation and on one 1.60 unit (2026-12-15); this file itself not yet tried",
        "use": "copy autoexec.bin alone to the root of a FAT/FAT32 stick; hot-plug it into a RUNNING unit; "
               "cold boot with the stick inserted does not run it (U-F100)",
    })
    with open(os.path.join(a.out, "manifest.json"), "w") as fh:
        json.dump(man, fh, indent=2, sort_keys=True)
    print("autoexec.bin %d B sha256 %s (nonce %s, %s, image %d KiB, RAM footprint %d KiB)"
          % (len(cipher), man["image_sha256"], nonce, info.get("fat"), man["image_kib"], man["ram_footprint_kib"]))
    print("fsck: %s" % fsck_line)
    return 0


def cmd_inspect(a):
    import upd_crypto
    data = open(a.bin, "rb").read()
    if len(data) % 512:
        raise Refuse("%d bytes is not a whole number of 512-byte sectors" % len(data))
    plain = upd_crypto.decrypt_cipher(data, upd_crypto.load_key())
    info = fat_info(plain)
    print("autoexec.bin %d B sha256 %s -> decrypted %s" % (len(data), hashlib.sha256(data).hexdigest(), info))
    if info["fat"] == "none":
        print("RESULT: does not decrypt to a FAT image with this key (the unit's mount would fail; nothing would run)")
        return 1
    names = []
    if shutil.which("mdir") and shutil.which("mcopy"):
        with tempfile.TemporaryDirectory(prefix="sp16-autoexec-inspect-") as td:
            img = os.path.join(td, "plain.img")
            open(img, "wb").write(plain)
            listing = run([shutil.which("mdir"), "-/", "-b", "-i", img, "::/"]).split()
            for name in listing:
                rel = name.lstrip(":").lstrip("/")
                if rel.endswith("/"):
                    continue
                dst = os.path.join(td, "x")
                try:
                    run([shutil.which("mcopy"), "-n", "-i", img, "::/" + rel, dst])
                except Refuse:
                    continue
                b = open(dst, "rb").read()
                names.append(rel)
                print("  %-40s %8d B sha256 %s" % (rel, len(b), hashlib.sha256(b).hexdigest()))
                os.unlink(dst)
    else:
        print("(install mtools to list the files)")
        print("RESULT: decrypts to a FAT image")
        return 0
    if "autoexec.sh" in names:
        print("RESULT: decrypts to a FAT image containing autoexec.sh (what decrypt_autoexec.sh runs)")
        return 0
    print("RESULT: decrypts to a FAT image but has no autoexec.sh in its root: the unit would run nothing")
    return 1


def cmd_selftest(_a):
    """Firmware-free: build a FAT32 image from a tiny feature, round-trip it through the cipher with a random key,
    and check every file reads back. Does not need SP16_BASE."""
    import upd_crypto
    for t in ("mkfs.fat", "mcopy", "mmd", "fsck.fat"):
        need(t)
    ok = True
    with tempfile.TemporaryDirectory(prefix="sp16-autoexec-selftest-") as td:
        feat = os.path.join(td, "feat")
        os.makedirs(os.path.join(feat, "sub"))
        with open(os.path.join(feat, "feature.sh"), "w") as fh:
            fh.write('#!/bin/sh\necho hello > "$1/HELLO.txt"\n')
        os.chmod(os.path.join(feat, "feature.sh"), 0o755)
        with open(os.path.join(feat, "sub", "data.bin"), "wb") as fh:
            fh.write(os.urandom(70000))
        payload, man = autoexec_slot.build_payload(__import__("pathlib").Path(feat), "aabbccddeeff")
        stage = os.path.join(td, "stage")
        os.makedirs(stage)
        files = stage_payload(payload, stage)
        imgs = []
        for i in range(2):
            img = os.path.join(td, "p%d.img" % i)
            make_fat_image(img, man["image_kib"], stage, files)
            verify_image(img, files, os.path.join(td, "v%d" % i))
            imgs.append(open(img, "rb").read())
        info = fat_info(imgs[0])
        print("FAT image %d KiB: %s -> %s" % (man["image_kib"], info, "OK" if info["fat"] == "FAT32" else "BAD"))
        ok &= info["fat"] == "FAT32" and info["sectors_per_cluster"] == 1
        det = imgs[0] == imgs[1]
        print("two builds byte-identical: %s" % det)
        ok &= det
        key = os.urandom(32)
        c = upd_crypto.encrypt_iso(imgs[0], key)
        rt = upd_crypto.decrypt_cipher(c, key) == imgs[0]
        wrong = fat_info(upd_crypto.decrypt_cipher(c, os.urandom(32)))["fat"] == "none"
        print("cipher round trip: %s; wrong key gives no FAT boot sector: %s" % (rt, wrong))
        ok &= rt and wrong
    print("SELFTEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--feature", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--nonce")
    i = sub.add_parser("inspect")
    i.add_argument("bin")
    sub.add_parser("selftest")
    a = ap.parse_args()
    try:
        rc = {"build": cmd_build, "inspect": cmd_inspect, "selftest": cmd_selftest}[a.cmd](a)
    except Refuse as ex:
        sys.stderr.write("make_autoexec: REFUSE: %s\n" % ex)
        sys.exit(2)
    except Exception as ex:   # noqa: BLE001 — upd_crypto.CryptoError etc.; message only, never key bytes
        if type(ex).__name__ == "CryptoError":
            sys.stderr.write("make_autoexec: REFUSE: %s\n" % ex)
            sys.exit(2)
        raise
    sys.exit(rc or 0)


if __name__ == "__main__":
    main()
