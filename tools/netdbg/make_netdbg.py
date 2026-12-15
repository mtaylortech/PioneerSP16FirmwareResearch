#!/usr/bin/env python3
"""make_netdbg.py — build the netdbg USB-stick autoexec.bin: key-only root SSH on the SP-16's LINK port, RAM only.

It assembles a feature folder from feature/feature.sh and the OpenSSH public key you give it, then calls
tools/upd/autoexec/make_autoexec.py to build and verify the encrypted autoexec.bin. Like make_autoexec.py, it needs
$SP16_BASE prepared with tools/upd/prepare_base.py (the key file comes from there and is checked; it is never
printed, copied or written to the output). This repository ships no key of any kind: you make your own key pair.

  make_netdbg.py build --pubkey ~/.ssh/sp16_netdbg.pub --out build-netdbg [--nonce HEX12]
  make_netdbg.py stage --pubkey ~/.ssh/sp16_netdbg.pub --out feature-dir      (only assemble the feature folder)

Refuses (exit 2) without a public key, with a private key, or with a file that is not exactly one OpenSSH ssh-rsa
public-key line. The SP-16's dropbear 0.52 accepts **ssh-rsa** keys only, so make an RSA key:
  ssh-keygen -t rsa -b 2048 -f ~/.ssh/sp16_netdbg -C sp16-netdbg
See README.md beside this file and docs/upd-agent-guide/NETDBG.md.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FEATURE_SH = os.path.join(HERE, "feature", "feature.sh")
MAKE_AUTOEXEC = os.path.join(HERE, "..", "upd", "autoexec", "make_autoexec.py")
KEYLINE = re.compile(r"^ssh-rsa [A-Za-z0-9+/]+={0,3}( [^\r\n]*)?$")


class Refuse(Exception):
    pass


def read_pubkey(path):
    if not path:
        raise Refuse("--pubkey is required: give the .pub file of a key pair you made (see --help)")
    try:
        with open(path, "rb") as fh:
            raw = fh.read(65536)
    except OSError as ex:
        raise Refuse("cannot read --pubkey %s: %s" % (path, ex.strerror))
    if b"PRIVATE KEY" in raw:
        raise Refuse("%s is a PRIVATE key. Give the .pub file; the private key never goes on the stick" % path)
    try:
        text = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        raise Refuse("%s is not a text public key" % path)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) != 1:
        raise Refuse("%s must hold exactly one key line (found %d)" % (path, len(lines)))
    line = lines[0].strip()
    if line.startswith("ssh-ed25519 ") or line.startswith("ecdsa-"):
        raise Refuse("the unit's dropbear 0.52 only accepts ssh-rsa keys; make one with "
                     "ssh-keygen -t rsa -b 2048 -f ~/.ssh/sp16_netdbg")
    if not KEYLINE.match(line):
        raise Refuse("%s is not an OpenSSH ssh-rsa public key line" % path)
    return line + "\n"


def stage(pubkey_path, out):
    line = read_pubkey(pubkey_path)
    if os.path.lexists(out) and not (os.path.isdir(out) and not os.listdir(out)):
        raise Refuse("--out %s exists and is not an empty directory; choose a fresh one" % out)
    os.makedirs(out, exist_ok=True)
    shutil.copyfile(FEATURE_SH, os.path.join(out, "feature.sh"))
    os.chmod(os.path.join(out, "feature.sh"), 0o755)
    with open(os.path.join(out, "authorized_keys"), "w") as fh:
        fh.write(line)
    os.chmod(os.path.join(out, "authorized_keys"), 0o644)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("build", "stage"):
        p = sub.add_parser(name)
        p.add_argument("--pubkey", required=False, help="your OpenSSH ssh-rsa public key (.pub)")
        p.add_argument("--out", required=True)
        if name == "build":
            p.add_argument("--nonce")
    a = ap.parse_args()
    try:
        if a.cmd == "stage":
            stage(a.pubkey, a.out)
            print("feature folder ready: %s (feature.sh, authorized_keys)" % a.out)
            return 0
        read_pubkey(a.pubkey)                       # refuse before doing any work
        with tempfile.TemporaryDirectory(prefix="sp16-netdbg-") as td:
            feat = stage(a.pubkey, os.path.join(td, "feature"))
            cmd = [sys.executable, "-I", MAKE_AUTOEXEC, "build", "--feature", feat, "--out", a.out]
            if a.nonce:
                cmd += ["--nonce", a.nonce]
            rc = subprocess.call(cmd)
        if rc == 0:
            print("Copy %s/autoexec.bin ALONE to the root of a FAT32 stick, then hot-plug the stick into a "
                  "RUNNING SP-16. See tools/netdbg/README.md." % a.out)
        return rc
    except Refuse as ex:
        sys.stderr.write("make_netdbg: REFUSE: %s\n" % ex)
        return 2


if __name__ == "__main__":
    sys.exit(main())
