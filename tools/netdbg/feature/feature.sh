#!/bin/sh
# netdbg feature: key-only root SSH on the SP-16's LINK Ethernet port, held in RAM only.
#
# Started by the stock autoexec dispatcher (autoexec_slot.py), detached, from a RAM copy in /tmp/hf2.
# $1 = the stick's mount point. Writes nothing to NAND, eMMC or /root/data; a power cycle removes it all.
# See tools/netdbg/README.md and docs/upd-agent-guide/NETDBG.md.
#
# Optional flag files on the stick (empty files, in the stick's root folder):
#   NETDBG_DIAG      record Ethernet/PHY state to NETDBG/netdiag.txt for about a minute (cable/link problems)
#   NETDBG_PHYRESET  only together with NETDBG_DIAG: if there is no carrier after 60 s, pulse the PHY reset
#                    line (GPIO 2.14, as the stock start script does) and bring eth0 down and up once
STICK="$1"
export PATH=/sbin:/usr/sbin:/bin:/usr/bin
HERE=$(cd "$(dirname "$0")" && pwd)
RUN=/tmp/netdbg
ALIAS_IP=10.16.16.2
ALIAS_MASK=255.255.255.0
OUT="$STICK/NETDBG"
mkdir -p "$RUN" "$OUT" 2>/dev/null
LOG="$RUN/netdbg.log"
log() { echo "[$(cut -d' ' -f1 /proc/uptime)] $*" >> "$LOG"; }
tostick() {
  [ -d "$OUT" ] || return 0
  cp "$LOG" "$OUT/netdbg.log" 2>/dev/null
  cp "$RUN/status.txt" "$OUT/status.txt" 2>/dev/null
  sync
}

# Only one copy at a time. A second hot-plug only refreshes the status files; to start again, power-cycle.
if [ -f "$RUN/loop.pid" ] && kill -0 "$(cat "$RUN/loop.pid")" 2>/dev/null; then
  log "already running (pid $(cat "$RUN/loop.pid")); refreshing the status files only"
  tostick; exit 0
fi
echo $$ > "$RUN/loop.pid"
log "netdbg start; kernel $(uname -r)"

umask 077
# 1) The user's public key for root, in RAM (/ is tmpfs). dropbear insists that ~, ~/.ssh and the file
#    are not group- or world-writable.
chmod go-w /root 2>/dev/null
mkdir -p /root/.ssh && chmod 700 /root/.ssh
cp "$HERE/authorized_keys" /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys
log "authorized_keys installed ($(wc -l < /root/.ssh/authorized_keys) key line(s))"

# 2) Interactive logins get the sbin directories too (dropbear's default PATH is /usr/bin:/bin).
#    /root is RAM on the SP-16, so this file disappears at the next power cycle.
if ! grep -q "netdbg" /root/.profile 2>/dev/null; then
  echo 'export PATH=/sbin:/usr/sbin:/bin:/usr/bin:$PATH   # netdbg' >> /root/.profile
fi

# 3) ptys for interactive shells.
grep -q " /dev/pts " /proc/mounts || { mkdir -p /dev/pts; mount -t devpts -o gid=5,mode=620 devpts /dev/pts && log "mounted devpts"; }

# 4) Host key: generated once per boot, in RAM. It is new after every power cycle.
if [ ! -s "$RUN/host_rsa" ]; then
  log "generating RSA-2048 host key"
  dropbearkey -t rsa -s 2048 -f "$RUN/host_rsa" > "$RUN/hostkey.txt" 2>&1
  log "host key done rc=$?"
fi

ensure_net() {
  ifconfig eth0 2>/dev/null | grep -q " UP " || { ifconfig eth0 up && log "brought eth0 up"; }
  ifconfig eth0:1 2>/dev/null | grep -q "$ALIAS_IP" || { ifconfig eth0:1 $ALIAS_IP netmask $ALIAS_MASK up && log "alias eth0:1 $ALIAS_IP set"; }
}
ensure_ssh() {
  if [ -f "$RUN/dropbear.pid" ] && kill -0 "$(cat "$RUN/dropbear.pid")" 2>/dev/null; then return 0; fi
  # -s: no password logins at all (public key only). -r: the RAM host key. -P: pid file. Port 22 on every address.
  dropbear -s -r "$RUN/host_rsa" -P "$RUN/dropbear.pid" -p 22 >> "$LOG" 2>&1
  log "dropbear started rc=$?"
}

status() {
  {
    echo "netdbg status at uptime $(cut -d' ' -f1 /proc/uptime)"
    echo "connect: ssh -i <your private key> root@$ALIAS_IP   (computer side: 10.16.16.1/24 on the cable)"
    echo; ifconfig eth0; ifconfig eth0:1
    echo; netstat -ltn 2>/dev/null
    echo; echo "host key (new every boot):"
    dropbearkey -y -f "$RUN/host_rsa" 2>/dev/null | grep -i -E "fingerprint|^ssh-rsa" | cut -c1-120
  } > "$RUN/status.txt" 2>&1
}

ensure_net; ensure_ssh; status; tostick

# Optional Ethernet/PHY diagnostics, only with NETDBG_DIAG on the stick.
if [ -f "$STICK/NETDBG_DIAG" ]; then
  DIAG="$OUT/netdiag.txt"
  PHYRESET=0; [ -f "$STICK/NETDBG_PHYRESET" ] && PHYRESET=1
  log "diagnostics on (phy reset allowed: $PHYRESET)"
  snap() {
    {
      echo "=== $1 @ uptime $(cut -d' ' -f1 /proc/uptime)"
      for f in carrier operstate speed duplex flags dormant; do echo "eth0 $f: $(cat /sys/class/net/eth0/$f 2>&1)"; done
      ifconfig eth0 2>&1 | grep -E "flags|UP|RX packets|TX packets"
      grep eth0 /proc/net/dev
      for d in /sys/bus/mdio_bus/devices/*; do echo "$d phy_id=$(cat "$d/phy_id" 2>/dev/null)"; done
      command -v ethtool >/dev/null 2>&1 && { echo "-- ethtool"; ethtool eth0 2>&1; }
      dmesg | grep -iE "fec|phy|eth0|mii|link" | tail -25
    } >> "$DIAG" 2>&1
    [ -d "$OUT" ] && sync
  }
  ( snap start
    i=0; while [ $i -lt 6 ]; do sleep 10; i=$((i+1)); snap "t+${i}0s"; done
    if [ "$(cat /sys/class/net/eth0/carrier 2>/dev/null)" != "1" ] && [ $PHYRESET = 1 ]; then
      echo "### no carrier after 60 s: pulsing the PHY reset (GPIO 2.14) and eth0 down/up" >> "$DIAG"
      /usr/bin/gpio -o 2 14 0; usleep 100; /usr/bin/gpio -o 2 14 1
      sleep 2; ifconfig eth0 down; sleep 1; ifconfig eth0 up
      ifconfig eth0:1 $ALIAS_IP netmask $ALIAS_MASK up
      i=0; while [ $i -lt 6 ]; do sleep 10; i=$((i+1)); snap "after-reset t+${i}0s"; done
    fi
    echo "=== diag done" >> "$DIAG"; sync ) &
fi

# Keep it alive: the application runs link-local addressing on eth0 and could drop the alias.
# Stop with:  touch /tmp/netdbg/stop   (or power-cycle the unit)
n=0
while [ ! -f "$RUN/stop" ]; do
  sleep 10
  ensure_net; ensure_ssh
  n=$((n+1)); [ $n -le 6 ] && { status; tostick; }   # refresh the stick copy for the first minute
done
log "stop file seen; stopping"
[ -f "$RUN/dropbear.pid" ] && kill "$(cat "$RUN/dropbear.pid")" 2>/dev/null
ifconfig eth0:1 down 2>/dev/null
rm -f "$RUN/loop.pid"
