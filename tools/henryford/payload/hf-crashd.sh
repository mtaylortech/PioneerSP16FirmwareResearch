#!/bin/sh
# hf-crashd: Henry Ford crash collector for the SP-16 (1.60).
# Usage: hf-crashd.sh STICK BIN    (started by feature.sh; BIN holds hf-stackscan)
#
# Watches the app. When it crashes, saves logs and a backtrace into RAM first, then copies
# them to STICK/HF-CRASH/crash-NNN/ (never overwriting an earlier crash). If the stick is
# missing or full, the crash waits in RAM and is copied when the stick is back.
#
# Two kinds of crash:
#   handler  Pioneer's handler caught SIGSEGV/SIGBUS/SIGFPE/SIGILL: it writes
#            /root/pdj/SIGSEGV.txt, saves its own copy to the reserve4 partition, then
#            freezes the app under /root/pdj/gdbserver on localhost:2345. We wait for that
#            gdbserver, then read the backtrace through it (read-only) and close; the app
#            stays frozen until a power cycle, as with stock 1.60.
#   gone     The app process disappeared without the handler (for example an abort or the
#            OOM killer). We save the logs; there is nothing left to backtrace.
#
# Reads only: /proc, /root/pdj/SIGSEGV.txt, /var/log, dmesg, /dev/fb0 (screen grab).
# Writes only: /tmp/hf-crash (RAM) and the stick. Never touches reserve4, flash, fw_setenv,
# /dev/watchdog or /proc/udev_usb*.
# Stop it: touch /tmp/hf-crash/stop
STICK="$1"
BIN="${2:-/tmp/hf-crash/bin}"
APP=EP085_Main_R
SIGF=/root/pdj/SIGSEGV.txt
W=/tmp/hf-crash
OUT="$STICK/HF-CRASH"
FB=${HF_CRASH_FB:-1}            # 1 = save a screen grab (750 KB) with each crash
export PATH=/sbin:/usr/sbin:/bin:/usr/bin

mkdir -p $W/pending
# One collector only: mkdir is atomic. A lock left by a dead collector is taken over.
if ! mkdir $W/lock 2>/dev/null; then
  if [ -f $W/pid ] && kill -0 "$(cat $W/pid)" 2>/dev/null; then exit 0; fi
fi
echo $$ > $W/pid
rm -f $W/stop

up() { cut -d' ' -f1 /proc/uptime; }
log() { echo "[$(up)] $*" >> $W/crashd.log; }

# Alive = /proc entry present and not a zombie.
alive() { [ -n "$1" ] && [ -r /proc/$1/stat ] && [ "$(awk '{ print $3 }' /proc/$1/stat 2>/dev/null)" != Z ]; }

stick_ok() { grep -q " $STICK " /proc/mounts && [ -w "$STICK" ]; }

# gdbserver listening on port 2345 (0x0929)?
gdb_listening() { awk '$2 ~ /:0929$/ && $4 == "0A" { f = 1 } END { exit !f }' /proc/net/tcp 2>/dev/null; }

ps_list() {
  for p in /proc/[0-9]*; do
    [ -r $p/stat ] || continue
    echo "${p#/proc/} $(cat $p/comm 2>/dev/null) :: $(tr '\0' ' ' < $p/cmdline 2>/dev/null)"
  done
}

collect() {   # $1 = event, $2 = app pid
  ev=$1; pid=$2
  id="up$(up | cut -d. -f1)s-$ev"
  d=$W/pending/$id
  mkdir -p $d
  log "collecting $id (pid $pid)"
  {
    echo "event=$ev"
    echo "uptime=$(up)"
    echo "app_pid=$pid"
    echo "collector=hf-crashd 1"
    uname -a
    echo "release=$(cat /tmp/release.txt 2>/dev/null) system=$(cat /tmp/system.rev 2>/dev/null)"
    echo "app.rev:"; cat /root/pdj/app.rev 2>/dev/null
  } > $d/info.txt 2>&1
  [ -f $SIGF ] && cp $SIGF $d/SIGSEGV.txt
  for f in /var/log/messages*; do [ -f "$f" ] && cp "$f" $d/; done
  dmesg > $d/dmesg.txt 2>&1
  cat /proc/mounts > $d/mount.txt
  free > $d/free.txt 2>&1
  cat /proc/meminfo > $d/meminfo.txt
  ps_list > $d/ps.txt 2>&1
  if [ -n "$pid" ] && [ -d /proc/$pid ]; then
    cp /proc/$pid/maps $d/maps.txt 2>/dev/null
    cp /proc/$pid/status $d/status.txt 2>/dev/null
    for t in /proc/$pid/task/*; do
      echo "${t##*/} $(cat $t/comm 2>/dev/null) wchan=$(cat $t/wchan 2>/dev/null) :: $(cat $t/stat 2>/dev/null)"
    done > $d/threads.txt 2>&1
    if gdb_listening; then
      "$BIN/hf-stackscan" -t 240 "$pid" > $d/backtrace.txt 2>&1
    else
      "$BIN/hf-stackscan" -P "$pid" > $d/backtrace.txt 2>&1
    fi
    echo "hf-stackscan rc=$?" >> $d/info.txt
  fi
  [ "$FB" = 1 ] && [ -c /dev/fb0 ] && dd if=/dev/fb0 of=$d/fb0.rgb565 bs=1600 count=480 2>/dev/null
  cp $W/crashd.log $d/collector.log 2>/dev/null
  echo ok > $d/COMPLETE
  log "collected $id ($(du -sk $d | cut -f1) KB)"
}

flush() {   # copy finished crashes from RAM to the stick
  for d in $W/pending/*; do
    [ -f "$d/COMPLETE" ] || continue
    stick_ok || return 0
    need=$(( $(du -sk "$d" | cut -f1) + 1024 ))
    free_kb=$(df -k "$STICK" 2>/dev/null | awk 'NR == 2 { print $4 }')
    if [ -z "$free_kb" ] || [ "$free_kb" -lt "$need" ]; then
      log "stick full or unreadable (${free_kb:-?} KB free, need $need): keeping ${d##*/} in RAM"
      return 0
    fi
    mkdir -p "$OUT" || return 0
    n=1
    while [ -e "$OUT/crash-$(printf %03d $n)" ]; do n=$((n + 1)); done
    dst="$OUT/crash-$(printf %03d $n)"
    if mkdir "$dst" && cp -r "$d"/. "$dst"/ && echo "${d##*/}" > "$dst/ID.txt"; then
      sync
      rm -rf "$d"
      log "saved to $dst"
    else
      log "copy to $dst failed; will retry"
      return 0
    fi
  done
  stick_ok && cp $W/crashd.log "$OUT/collector.log" 2>/dev/null
}

log "start: stick $STICK, bin $BIN"
apid=
handled=
# A crash from earlier in this boot (before the stick came in) still counts. /root/pdj is unpacked
# into RAM at every boot, so SIGSEGV.txt cannot be left over from an earlier boot.
[ -f $SIGF ] && log "SIGSEGV.txt already present"
mkdir -p "$OUT" 2>/dev/null && cp $W/crashd.log "$OUT/collector.log" 2>/dev/null

while [ ! -f $W/stop ]; do
  if [ -z "$apid" ]; then
    for q in $(pidof $APP 2>/dev/null); do
      alive $q && { apid=$q; log "app pid $apid"; break; }   # pidof also lists zombies
    done
  fi
  if [ -z "$handled" ] && [ -f $SIGF ] && [ "$(md5sum < $SIGF)" = "$(cat $W/handled.md5 2>/dev/null)" ]; then
    handled=1; log "this boot's crash was already saved by an earlier run"
  fi
  if [ -f $SIGF ] && [ -z "$handled" ]; then
    # Pioneer's handler is running. Wait for it to freeze the app under gdbserver (up to 90 s),
    # so its reserve4 copy is finished before we read anything.
    log "crash handler started"
    i=0; while ! gdb_listening && [ $i -lt 90 ]; do sleep 1; i=$((i + 1)); done
    gdb_listening && log "gdbserver listening after ${i}s" || log "no gdbserver after ${i}s"
    p=$apid
    [ -z "$p" ] && for q in $(pidof $APP 2>/dev/null); do alive $q && { p=$q; break; }; done
    collect handler "$p"
    md5sum < $SIGF > $W/handled.md5
    handled=1
  elif [ -n "$apid" ] && ! alive $apid; then
    # At power-off everything is killed, this collector too: waiting 3 s first keeps a normal
    # shutdown from being saved as a crash.
    sleep 3
    collect gone "$apid"
    apid=
  fi
  flush
  sleep 1
done
log "stop file seen"
rm -f $W/pid; rmdir $W/lock 2>/dev/null
