#!/bin/sh
# Record the SP-16's control-panel input (128-byte records) and touch-strip messages for N seconds
# while someone uses the panel. Run on the computer, with the netdbg stick running on the unit.
#
#   panel_capture.sh <seconds 1-60> <label> [output folder, default ./panel-runs]
#
# Read-only on the unit: strace attaches to ONE thread (the application's UIThread, which reads both the
# panel and the strip), the trace streams to this computer, nothing is stored on the unit, and strace is
# stopped with SIGINT (never the application). Audio may glitch briefly while it is attached.
#
# WARNING: never use `strace -f -p <pid>` on the SP-16 application. With the unit's strace 4.5.x that
# left EVERY thread of the application stopped (state T) after strace exited, freezing pads, screen and
# sound until `kill -CONT <pid>`. This script attaches to a single thread and, as a safety net, sends
# SIGCONT if any thread is left stopped.
#
# Settings: SP16_KEY (default ~/.ssh/sp16_netdbg), SP16_HOST (default 10.16.16.2).
set -e
SECS=${1:?seconds}; LABEL=${2:?label}; DEST=${3:-./panel-runs}
case $SECS in ''|*[!0-9]*) echo "seconds must be a number"; exit 2;; esac
[ "$SECS" -ge 1 ] && [ "$SECS" -le 60 ] || { echo "seconds must be 1-60"; exit 2; }
LABEL=$(printf %s "$LABEL" | tr -c 'A-Za-z0-9_.-' '_')
HERE=$(cd "$(dirname "$0")" && pwd)
KEY=${SP16_KEY:-$HOME/.ssh/sp16_netdbg}
HOST=${SP16_HOST:-10.16.16.2}
OUT="$DEST/$(date -u +%Y%m%dT%H%M%SZ)-$LABEL"
mkdir -p "$OUT"
ssh -i "$KEY" -o IdentitiesOnly=yes -o KexAlgorithms=+diffie-hellman-group1-sha1 -o HostKeyAlgorithms=+ssh-rsa \
  -o PubkeyAcceptedAlgorithms=+ssh-rsa -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
  -o LogLevel=ERROR -o ConnectTimeout=10 -o BatchMode=yes root@"$HOST" \
"export PATH=/sbin:/usr/sbin:/bin:/usr/bin
command -v strace >/dev/null || { echo 'strace not found on the unit' >&2; exit 3; }
P=\$(pidof EP085_Main_R) || { echo 'application not running' >&2; exit 3; }
T=''; for t in /proc/\$P/task/*; do [ \"\$(cat \$t/comm)\" = UIThread ] && T=\${t##*/}; done
[ -n \"\$T\" ] || { echo 'UIThread not found' >&2; exit 3; }
PFD=''; SFD=''
for f in /proc/\$P/fd/*; do case \$(readlink \$f) in /dev/subucom_spi0.1) PFD=\${f##*/};; /dev/cdc_spi2.0) SFD=\${f##*/};; esac; done
echo \"# pid \$P UIThread \$T panel_fd \$PFD strip_fd \$SFD secs $SECS label $LABEL uptime \$(cut -d' ' -f1 /proc/uptime)\"
strace -p \$T -e trace=read,write,ioctl -xx -tt -s 256 2>&1 & SP=\$!
sleep $SECS; kill -INT \$SP; wait \$SP; sleep 1
for t in /proc/\$P/task/*; do grep -q 'T (stopped)' \$t/status && { kill -CONT \$P; echo 'WARNING: a thread was left stopped; sent SIGCONT' >&2; break; }; done; true" \
  < /dev/null > "$OUT/capture.strace" 2> "$OUT/ssh.err" || { cat "$OUT/ssh.err"; exit 1; }
cat "$OUT/ssh.err"
python3 "$HERE/panel_events.py" "$OUT/capture.strace" "$OUT/capture"
echo "saved in $OUT"
