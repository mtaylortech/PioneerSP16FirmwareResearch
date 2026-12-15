#!/bin/sh
# Record the SP-16's OUTPUT frames (application -> panel LEDs) together with the input records, for N seconds,
# WITHOUT stopping or tracing the application. Run on the computer, with the netdbg stick running on the unit.
#
#   out_capture.sh <seconds 1-600> <label> [hz, default 100] [output folder, default ./panel-runs]
#
# How: the application keeps its last output frame in a heap buffer at [UIThread object + 0xe0] and its last input
# record at [+0xd8] (transport.md). out_sampler.py (python 2.4 on the unit) reads both through /proc/<pid>/mem at
# up to 200 Hz -- no ptrace, no signals -- and streams only changes to this computer; nothing is stored on the unit.
# The UIThread object is found once per application start: a 1-second strace of the UIThread thread ALONE
# (-e trace=ioctl, never -f) gives the stack address of the output ioctl's descriptor, and out_findobj.py scans
# +-16 KB around it. The result is cached in <output folder>/uithread-obj.txt per pid.
# Decoding: out_events.py (time line of input events and named output-field changes).
#
# WARNING: never use `strace -f -p <pid>` on the SP-16 application (it can leave every thread stopped).
# Settings: SP16_KEY (default ~/.ssh/sp16_netdbg), SP16_HOST (default 10.16.16.2).
set -e
SECS=${1:?seconds}; LABEL=${2:?label}; HZ=${3:-100}; DEST=${4:-./panel-runs}
case $SECS in ''|*[!0-9]*) echo "seconds must be a number"; exit 2;; esac
[ "$SECS" -ge 1 ] && [ "$SECS" -le 600 ] || { echo "seconds must be 1-600"; exit 2; }
LABEL=$(printf %s "$LABEL" | tr -c 'A-Za-z0-9_.-' '_')
HERE=$(cd "$(dirname "$0")" && pwd)
KEY=${SP16_KEY:-$HOME/.ssh/sp16_netdbg}
HOST=${SP16_HOST:-10.16.16.2}
ssh_unit() {
  ssh -i "$KEY" -o IdentitiesOnly=yes -o KexAlgorithms=+diffie-hellman-group1-sha1 -o HostKeyAlgorithms=+ssh-rsa \
    -o PubkeyAcceptedAlgorithms=+ssh-rsa -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR -o ConnectTimeout=10 -o BatchMode=yes root@"$HOST" "export PATH=/sbin:/usr/sbin:/bin:/usr/bin; $1"
}
mkdir -p "$DEST"
CACHE="$DEST/uithread-obj.txt"
OUT="$DEST/$(date -u +%Y%m%dT%H%M%SZ)-$LABEL"
mkdir -p "$OUT"
PID=$(ssh_unit 'pidof EP085_Main_R' </dev/null) || { echo "application not running, or unit not reachable"; exit 3; }
OBJ=''
[ -f "$CACHE" ] && OBJ=$(awk -v p="$PID" '$1==p{print $2}' "$CACHE")
if [ -z "$OBJ" ]; then
  echo "finding the UIThread object for pid $PID (1 s ioctl-only strace of UIThread alone)..."
  ARG=$(ssh_unit "P=$PID; T=''; for t in /proc/\$P/task/*; do [ \"\$(cat \$t/comm)\" = UIThread ] && T=\${t##*/}; done
[ -n \"\$T\" ] || exit 3
strace -p \$T -e trace=ioctl 2>&1 & SP=\$!; sleep 1; kill -INT \$SP; wait \$SP; sleep 1
for t in /proc/\$P/task/*; do grep -q 'T (stopped)' \$t/status && { kill -CONT \$P; echo 'WARNING: a thread was left stopped; sent SIGCONT' >&2; break; }; done; true" </dev/null \
     | sed -n 's/.*ioctl([0-9]*, 0x40107000, \(0x[0-9a-f]*\)).*/\1/p' | sort | uniq -c | sort -rn | awk 'NR==1{print $2}')
  [ -n "$ARG" ] || { echo "no output ioctl seen"; exit 4; }
  OBJ=$(ssh_unit "python - $PID $ARG" < "$HERE/out_findobj.py" | awk '/^OBJ/{print $2; exit}')
  [ -n "$OBJ" ] || { echo "UIThread object not found near $ARG"; exit 4; }
  echo "$PID $OBJ $ARG $(date -u +%FT%TZ)" >> "$CACHE"
fi
echo "pid $PID UIThread object $OBJ; recording $SECS s at $HZ Hz -> $OUT"
ssh_unit "python - $PID $OBJ $SECS $HZ" < "$HERE/out_sampler.py" > "$OUT/capture.log" 2> "$OUT/ssh.err" || true
cat "$OUT/ssh.err"
grep '^E' "$OUT/capture.log" || true
python3 "$HERE/out_events.py" "$OUT/capture.log" "$OUT/capture"
echo "saved in $OUT"
