#!/usr/bin/env bash
# gate_a.sh — Gate A on any Linux host: run the device's own 1.60 check_sig under qemu-arm on one package.
#
# Public, portable rewrite (2026-12-12) of the research harness's gate_a.sh, which ran check_sig inside an OrbStack
# VM on macOS. The verdict rules are the same; the VM path-mirroring checks are replaced by a private copy step.
#
#   tools/upd/gate_a.sh <package.UPD>
# Needs: SP16_BASE prepared with `prepare_base.py --sysroot` (supplies extracted/check_sig and extracted/lib/),
#        qemu-arm (Debian/Ubuntu: apt install qemu-user), sha256sum, mktemp.
# On macOS, run this inside any Linux VM or container that can see the files.
#
# Prints the sha256 of the exact bytes check_sig reads, the raw exit code and messages, then one line:
#   VERDICT: ACCEPT | REJECT(1) | REJECT(255) | ERROR(255:io) | HARNESS-ERROR(<raw rc>)
# Exit status: check_sig's own code (0 / 1 / 255) ONLY when its stderr carries the matching check_sig message
# (signature ok / signature is not found / "sinature error" (sic) / open|fstat|malloc|read error). Anything else
# (qemu missing, sysroot broken, unexpected output) is HARNESS-ERROR with exit 125, so a tool failure can never be
# mistaken for a rejection. Refuses (exit 2) if check_sig is not the pinned 1.60 binary.
#
# What a Gate A ACCEPT means: the trailer marker and CRC32 are what the device checks before decrypting. It does
# NOT show that the package decrypts, mounts, installs or boots — see docs/upd-agent-guide/VALIDATION.md.
# Not covered: the identity of the qemu-arm binary and the sysroot libraries it loads (record them yourself).
set -u
set -o pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="${SP16_BASE:-$PWD/sp16-base}"
PIN_CHECKSIG=217835e2a5903a9b68905635416c7ea5e234d6550bd7d324350c9513b929ac11
CS="$BASE/extracted/check_sig"
SYSROOT="$BASE/extracted"
PKG="${1:-}"
refuse() { echo "gate_a: REFUSE: $*" >&2; exit 2; }
harness_error() { echo "gate_a: raw_exit=$1"; echo "gate_a: stderr=[$2]"; echo "VERDICT: HARNESS-ERROR($1)"; exit 125; }
[ -n "$PKG" ] || refuse "usage: gate_a.sh <package.UPD>   (SP16_BASE=$BASE)"
[ -f "$CS" ] || refuse "missing $CS — run prepare_base.py first"
[ -e "$SYSROOT/lib/ld-linux.so.3" ] || refuse "missing $SYSROOT/lib/ld-linux.so.3 — run prepare_base.py --sysroot"
Q="$(command -v qemu-arm-static || command -v qemu-arm || true)"
[ -n "$Q" ] || harness_error 127 "qemu-arm not found (apt install qemu-user)"

work="$(mktemp -d "${TMPDIR:-/tmp}/sp16_gate_a.XXXXXXXX")" || harness_error 90 "mktemp failed"
trap 'rm -rf -- "$work"' EXIT
cp -- "$CS" "$work/check_sig" && chmod 0755 "$work/check_sig" || harness_error 91 "cannot copy check_sig"
cs_sha="$(sha256sum < "$work/check_sig" | cut -c1-64)"
[ "$cs_sha" = "$PIN_CHECKSIG" ] || refuse "check_sig sha256 $cs_sha != pinned $PIN_CHECKSIG"
if [ -f "$PKG" ]; then
  cp -- "$PKG" "$work/pkg" || harness_error 92 "cannot copy package"
  pkg_sha="$(sha256sum < "$work/pkg" | cut -c1-64)"; pkg_size="$(wc -c < "$work/pkg" | tr -d ' ')"
else
  pkg_sha="absent"; pkg_size="absent"          # check_sig's own I/O error path is then exercised
fi
echo "gate_a: package=$(basename -- "$PKG") sha256=$pkg_sha size=$pkg_size (hash of the private copy check_sig reads)"
echo "gate_a: check_sig sha256=$cs_sha (pinned) qemu=$("$Q" --version 2>/dev/null | head -n 1)"

out="$work/out"; err="$work/err"
"$Q" -L "$SYSROOT" "$work/check_sig" "$work/pkg" >"$out" 2>"$err"
rc=$?
so="$(cat "$out")"; se="$(cat "$err")"
echo "gate_a: raw_exit=$rc"
echo "gate_a: stdout=[$so]"
echo "gate_a: stderr=[$se]"

nlines=$(printf '%s' "$se" | grep -c '' || true)
verdict=""; code=125
if [ "$nlines" -eq 1 ]; then
  case "$rc:$se" in
    "0:signature ok. version = "*)   verdict="ACCEPT";        code=0;;
    "1:signature is not found.")     verdict="REJECT(1)";     code=1;;
    "255:sinature error.("*")")      verdict="REJECT(255)";   code=255;;
    "255:error: open("*|"255:error: fstat("*|"255:error: malloc("*|"255:error: read("*)
                                     verdict="ERROR(255:io)"; code=255;;
  esac
fi
[ -n "$verdict" ] || verdict="HARNESS-ERROR($rc)"
[ -z "$so" ] || { [ "$code" -eq 125 ] || { verdict="HARNESS-ERROR($rc:unexpected-stdout)"; code=125; }; }
if [ "$pkg_sha" != "absent" ]; then
  post="$(sha256sum < "$work/pkg" | cut -c1-64)"
  [ "$post" = "$pkg_sha" ] || { verdict="HARNESS-ERROR($rc:copy-changed)"; code=125; }
fi
echo "VERDICT: $verdict"
exit "$code"
