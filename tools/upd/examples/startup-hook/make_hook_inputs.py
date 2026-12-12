#!/usr/bin/env python3
"""make_hook_inputs.py — worked example: a persistent startup hook for SP-16 1.60 (one added line in pdj/apl_start).

Public port (2026-12-12) of the research generator for HF experiment H11 ("feature" variant), which passed Gates A–C
in emulation (HF-F54–F57). It reads the STOCK pdj/apl_start out of YOUR $SP16_BASE/extracted/images/pdj.tar.gz
(refusing anything but the pinned 1.60 bytes), inserts exactly one line directly after the line
`./usb_gadget.sh mass_storage remove` (apl_start L233, after the eMMC mount and before the application launch), and
writes the two files build_candidate.py needs:

  <out>/apl_start         the hooked script (Pioneer's script + 1 line; keep it private, do not commit it)
  <out>/hook_payload.sh   the demo payload (this project's code)

The hook line is guarded (no-op if the payload is missing or not executable), takes stdin from /dev/null, sends its
output to /dev/console, and runs in the background, because a foreground hook delays the application launch
(HF H11 control "fg": 34.6 s delay). The demo payload prints a marker and four heartbeats to the console and exits.
On a physical unit /dev/console is the serial console, so you will not see this output without serial access;
change the payload to something observable (for example write a file to the internal storage) before a hardware
test, and validate that change through Gates A–C again.

Usage:
  SP16_BASE=... python3 -I make_hook_inputs.py --out <dir> [--nonce TEXT]
  then: python3 -I ../../build_candidate.py --out builds/hook-01/candidate.UPD --gzip zlib \\
          --pdj-replace pdj/apl_start=<dir>/apl_start --pdj-add pdj/hook_payload.sh=<dir>/hook_payload.sh:0755
"""
import argparse
import difflib
import gzip
import hashlib
import io
import os
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import sp16base  # noqa: E402

STOCK_APL_SHA = "d18864a3b8d60a105fbacc32d6b76f36a79e0224b168dd2304716657c01f9f91"
ANCHOR = b"./usb_gadget.sh mass_storage remove"      # apl_start L233 (eMMC mount, U-F90)
PAYLOAD = "/root/pdj/hook_payload.sh"                 # archive member pdj/hook_payload.sh, mode 0755
HOOK = "[ -x %s ] && %s </dev/null >/dev/console 2>&1 &  # sp16-startup-hook" % (PAYLOAD, PAYLOAD)

DEMO = """#!/bin/sh
# SP-16 startup-hook demo payload. Started once per boot by pdj/apl_start, in the background.
N=@N@
echo "SP16-HOOK-START nonce=$N uid=`id -u 2>/dev/null` kernel=`uname -r 2>/dev/null`"
i=1
while [ $i -le 4 ]; do
  sleep 3
  echo "SP16-HOOK-BEAT nonce=$N n=$i"
  i=$((i+1))
done
echo "SP16-HOOK-DONE nonce=$N"
exit 0
"""


def sha(b):
    return hashlib.sha256(b).hexdigest()


def stock_apl():
    raw = open(sp16base.STOCK_PDJ, "rb").read()
    if sha(raw) != sp16base.PIN_PDJ:
        sys.exit("REFUSE: %s is not the pinned stock 1.60 pdj.tar.gz" % sp16base.rel(sp16base.STOCK_PDJ))
    t = tarfile.open(fileobj=io.BytesIO(gzip.decompress(raw)), mode="r:")
    data = t.extractfile("pdj/apl_start").read()
    if sha(data) != STOCK_APL_SHA:
        sys.exit("REFUSE: stock pdj/apl_start sha256 mismatch")
    return data


def hooked(old):
    lines = old.split(b"\n")
    idx = [i for i, l in enumerate(lines) if l == ANCHOR]
    if idx != [232]:
        sys.exit("REFUSE: anchor line not unique at L233: %r" % idx)
    launch = [i for i, l in enumerate(lines) if l.strip().startswith(b"/root/pdj/EP085_Main_R")]
    if not launch or min(launch) <= idx[0]:
        sys.exit("REFUSE: application launch not found after the anchor")
    return b"\n".join(lines[:233] + [HOOK.encode()] + lines[233:])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--nonce", default="demo", help="text the payload prints (default 'demo'; fixed => reproducible)")
    a = ap.parse_args()
    if sp16base.under_base(a.out):
        sys.exit("REFUSE: --out may not be under $SP16_BASE")
    if not all(c.isalnum() or c in "-_" for c in a.nonce):
        sys.exit("REFUSE: --nonce may contain only letters, digits, '-' and '_'")
    os.makedirs(a.out, exist_ok=True)
    targets = [os.path.join(a.out, n) for n in ("apl_start", "hook_payload.sh")]
    if any(os.path.lexists(t) for t in targets):
        sys.exit("REFUSE: output files already exist in %s; choose a fresh --out" % a.out)
    old = stock_apl()
    new = hooked(old)
    pay = DEMO.replace("@N@", a.nonce).encode()
    for path, data in zip(targets, (new, pay)):
        with open(path, "wb") as fh:
            fh.write(data)
        os.chmod(path, 0o755)
    diff = [l for l in difflib.unified_diff(old.decode("utf-8", "replace").split("\n"),
                                           new.decode("utf-8", "replace").split("\n"), lineterm="", n=0)
            if l[:1] in "+-" and l[:3] not in ("+++", "---")]
    print("apl_start      sha256 %s (%d B) diff vs stock: %s" % (sha(new), len(new), diff))
    print("hook_payload.sh sha256 %s (%d B)" % (sha(pay), len(pay)))


if __name__ == "__main__":
    main()
