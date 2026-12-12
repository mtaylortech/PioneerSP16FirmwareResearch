#!/usr/bin/env python3
"""sp16base.py — where your own SP-16 1.60 inputs live, and the SHA-256 pins every tool checks.

All tools in tools/upd/ read the stock firmware from ONE directory that you prepare yourself (this repository
ships no firmware and no key). Point them at it with the environment variable SP16_BASE, or put the directory at
./sp16-base relative to where you run the tools. Layout (create it with prepare_base.py):

  $SP16_BASE/inputs/TORAIZSP16_ver160.UPD     official 1.60 update (you download it)
  $SP16_BASE/inputs/aes256.key                key file from Pioneer's SP-16 GPL source release (you extract it)
  $SP16_BASE/decrypted/sp16-1.60.iso          written by prepare_base.py
  $SP16_BASE/extracted/images/pdj.tar.gz      written by prepare_base.py
  $SP16_BASE/extracted/images/rootfs{1..4}.tar.gz  written by prepare_base.py (tmpfs estimator inputs)
  $SP16_BASE/extracted/check_sig              written by prepare_base.py (Gate A only)

Tools never write inside $SP16_BASE except prepare_base.py, and refuse output paths under it.
Pins are the values recorded by the original research (docs/upd-agent-guide/FORMAT.md, docs/firmware-reference.md).
A hash identifies the expected file; it says nothing about authenticity of anything you build from it.
"""
import hashlib
import os

ENV = "SP16_BASE"


def base_dir():
    return os.path.realpath(os.environ.get(ENV) or os.path.join(os.getcwd(), "sp16-base"))


BASE = base_dir()
STOCK_UPD = os.path.join(BASE, "inputs", "TORAIZSP16_ver160.UPD")
KEY_PATH = os.path.join(BASE, "inputs", "aes256.key")
STOCK_ISO = os.path.join(BASE, "decrypted", "sp16-1.60.iso")
IMAGES = os.path.join(BASE, "extracted", "images")
STOCK_PDJ = os.path.join(IMAGES, "pdj.tar.gz")
CHECK_SIG = os.path.join(BASE, "extracted", "check_sig")

PIN_UPD = "ff1cc60c4b6e2a3793196486826e78eb223e2f86cd95b5c968f6fca3ade537a4"   # 99,495,956 B
# The key file is NOT pinned by hash: CONTRIBUTING.md forbids publishing any hash of the key bytes. It is checked
# instead by known plaintext: decrypting ISO sectors 64-67 (the primary volume descriptor, byte 0x8000) of the
# pinned .UPD must give exactly these bytes. A wrong key cannot pass this; the hash reveals nothing about the key.
PVD_OFFSET, PVD_LEN = 0x8000, 0x800
PIN_PVD = "be86535f13cfb0fae1212a7763f704fc2146881d3bcad70e6001f3b5bed841eb"   # sha256 of decrypted ISO[0x8000:0x8800]
PIN_ISO = "6087b00add12936c4fe3964d62c72e61a3c2475c24b95dd1022fd17f87fac4eb"   # 99,495,936 B
PIN_PDJ = "c529afb5699a4d40926996423e12a2d4a618cfde7932c359a1dd29fa8408aee3"   # 4,561,658 B
PIN_CHECK_SIG = "217835e2a5903a9b68905635416c7ea5e234d6550bd7d324350c9513b929ac11"  # 8,905 B

PINS = {STOCK_UPD: PIN_UPD, STOCK_ISO: PIN_ISO, STOCK_PDJ: PIN_PDJ}   # file pins; the key file is checked by load_key()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def under_base(path):
    """True if path (after resolving symlinks) is the base directory or inside it. Case-insensitive, because the
    default macOS filesystem is."""
    rp = os.path.realpath(os.path.abspath(path)).lower()
    b = BASE.lower()
    return rp == b or rp.startswith(b + os.sep)


def rel(path):
    """Path for manifests: relative to the base for base files, else the bare file name (no private host paths)."""
    rp = os.path.realpath(os.path.abspath(path))
    if rp == BASE or rp.startswith(BASE + os.sep):
        return "$SP16_BASE/" + os.path.relpath(rp, BASE)
    return os.path.basename(rp)
