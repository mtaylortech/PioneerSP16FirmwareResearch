#!/usr/bin/env python3
"""upd_crypto.py — SP-16 .UPD container: per-sector AES-256-CBC <-> ISO, plus the 20-byte trailer.

Public port (2026-12-12) of the research tool of the same name from the private 1.60 feature-building workspace
("HF" in docs/upd-agent-guide/EVIDENCE.md). Algorithm and refusals unchanged; only the input location changed:
the stock inputs are read from $SP16_BASE (see sp16base.py) instead of the research folder's base/. Finding IDs
such as U-F55 / HF-F12 / H03 refer to the research ledgers summarized in docs/upd-agent-guide/EVIDENCE.md.

Ported 2026-11-17 (H02) from ClaudeSP16UpdaterPOC tools/decode/upd_decrypt.py + upd_encrypt.py (copied, not
edited in place; same algorithm, cf. U-F54/U-F55): ciphertext = for each 512-byte sector i of the ISO,
AES-256-CBC with IV = LE32(i) + 12 zero bytes; trailer = b"LIVESAMPLER" + 5-byte version (NUL-padded) +
LE32 zlib.crc32(ciphertext). Key handling = the updater's losetup: bytes up to the first LF or NUL, at most
31 bytes, zero-padded to 32.

THE KEY IS NEVER PRINTED, LOGGED OR WRITTEN by this module, and no hash of it is recorded anywhere. A key file is
accepted only if it decrypts the pinned 1.60 package's ISO volume descriptor to the known bytes (sp16base.PIN_PVD);
the research copy pinned the key file by SHA-256 instead. A deliberately-wrong key for negative tests is derived in memory with
derive_flipped_key(); it is never written to disk.

CLI (python3 -I):
  upd_crypto.py decrypt --input <pkg.UPD> --output <out.iso>     (exit 0 = CD001 found; 3 = no ISO9660 PVD)
  upd_crypto.py encrypt --iso <in.iso> --output <pkg.UPD> [--version 1.60]
Outputs may not be under $SP16_BASE.
"""
import argparse
import hashlib
import os
import struct
import sys
import zlib

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sp16base  # noqa: E402

SECTOR = 512
TRAILER = 20
MAGIC = b"LIVESAMPLER"
KEY_PATH = sp16base.KEY_PATH


class CryptoError(Exception):
    pass


def under_base(path):
    return sp16base.under_base(path)


def load_key(path=KEY_PATH, stock_upd=None):
    """Return the 32-byte AES key exactly as the device's losetup derives it. Refuses a key file that does not
    decrypt the pinned stock package's ISO volume descriptor to the known bytes (known-plaintext check)."""
    raw = open(path, "rb").read()
    line = raw.split(b"\n", 1)[0].split(b"\0", 1)[0]
    if not line:
        raise CryptoError("key file is empty or starts with LF/NUL")
    key = line[:31].ljust(32, b"\0")
    upd = stock_upd or sp16base.STOCK_UPD
    if not os.path.isfile(upd):
        raise CryptoError("cannot check the key file: stock 1.60 .UPD missing at %s" % sp16base.rel(upd))
    with open(upd, "rb") as fh:
        fh.seek(sp16base.PVD_OFFSET)
        block = fh.read(sp16base.PVD_LEN)
    plain = _sectors(block, key, False, first_sector=sp16base.PVD_OFFSET // SECTOR)
    if hashlib.sha256(plain).hexdigest() != sp16base.PIN_PVD:
        raise CryptoError("key file does not decrypt the pinned 1.60 package (wrong file? see tools/upd/README.md)")
    return key


def derive_flipped_key(key, bit=0):
    """Negative-test key: the real key with one bit flipped (in memory only)."""
    k = bytearray(key)
    k[bit // 8] ^= 1 << (bit % 8)
    return bytes(k)


def _sectors(data, key, encrypt, first_sector=0):
    if len(data) % SECTOR:
        raise CryptoError("payload size %d is not a multiple of 512" % len(data))
    out = bytearray(len(data))
    alg = algorithms.AES(key)
    for off in range(0, len(data), SECTOR):
        iv = struct.pack("<I", (first_sector + off // SECTOR) & 0xFFFFFFFF) + bytes(12)
        c = Cipher(alg, modes.CBC(iv))
        op = c.encryptor() if encrypt else c.decryptor()
        out[off:off + SECTOR] = op.update(data[off:off + SECTOR]) + op.finalize()
    return bytes(out)


def encrypt_iso(iso, key):
    return _sectors(iso, key, True)


def decrypt_cipher(cipher, key):
    return _sectors(cipher, key, False)


def check_version(version):
    vb = version.encode("ascii", "strict")
    if len(vb) > 5 or any(c < 0x20 or c > 0x7e for c in vb):
        raise CryptoError("version must be <=5 printable ASCII bytes, single line (H01 critic A2)")
    return vb.ljust(5, b"\0")


def build_trailer(cipher, version="1.60"):
    crc = zlib.crc32(cipher) & 0xFFFFFFFF
    return MAGIC + check_version(version) + struct.pack("<I", crc), crc


def split_package(data):
    """-> (cipher, version_str, stored_crc, computed_crc). Never refuses on CRC; caller decides."""
    if len(data) < TRAILER:
        raise CryptoError("package shorter than the 20-byte trailer")
    cipher, tr = data[:-TRAILER], data[-TRAILER:]
    version = tr[11:16].split(b"\0", 1)[0].decode("ascii", "replace")
    stored = struct.unpack("<I", tr[16:20])[0]
    return cipher, tr[:11], version, stored, zlib.crc32(cipher) & 0xFFFFFFFF


def iso_signature(iso):
    """(has_pvd, label): ISO9660 PVD = type 1 'CD001' version 1 at byte 0x8000 (so 'CD001' at 0x8001)."""
    pvd = iso[0x8000:0x8007]
    ok = pvd == b"\x01CD001\x01"
    label = iso[0x8000 + 40:0x8000 + 72].decode("ascii", "replace").strip() if ok else None
    return ok, label


def _out_ok(path):
    if under_base(path):
        raise CryptoError("refusing to write under $SP16_BASE: %s" % path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("decrypt")
    d.add_argument("--input", required=True)
    d.add_argument("--output", required=True)
    e = sub.add_parser("encrypt")
    e.add_argument("--iso", required=True)
    e.add_argument("--output", required=True)
    e.add_argument("--version", default="1.60")
    a = ap.parse_args()
    try:
        _out_ok(a.output)
        key = load_key()
        if a.cmd == "decrypt":
            data = open(a.input, "rb").read()
            cipher, magic, ver, stored, comp = split_package(data)
            print("input   %s  %d B  sha256 %s" % (a.input, len(data), hashlib.sha256(data).hexdigest()))
            print("trailer magic=%r version=%r crc stored=%08x computed=%08x %s"
                  % (magic, ver, stored, comp, "OK" if stored == comp else "MISMATCH"))
            # the device's loop device ignores a trailing partial sector; decrypt whole sectors only
            whole = cipher[:len(cipher) - (len(cipher) % SECTOR)]
            iso = decrypt_cipher(whole, key)
            ok, label = iso_signature(iso)
            print("plain   %d B  sha256 %s  CD001@0x8001=%s label=%r"
                  % (len(iso), hashlib.sha256(iso).hexdigest(), "yes" if ok else "NO", label))
            open(a.output, "wb").write(iso)
            print("wrote   %s" % a.output)
            sys.exit(0 if ok else 3)
        else:
            iso = open(a.iso, "rb").read()
            cipher = encrypt_iso(iso, key)
            tr, crc = build_trailer(cipher, a.version)
            upd = cipher + tr
            open(a.output, "wb").write(upd)
            print("upd     %s  %d B  sha256 %s  crc %08x" % (a.output, len(upd), hashlib.sha256(upd).hexdigest(), crc))
    except CryptoError as ex:
        sys.stderr.write("upd_crypto: REFUSE/ERROR: %s\n" % ex)
        sys.exit(2)


if __name__ == "__main__":
    main()
