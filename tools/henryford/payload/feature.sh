#!/bin/sh
# Henry Ford payload entry. Pioneer's decrypt_autoexec.sh runs the autoexec dispatcher, which
# copies the payload to RAM (/tmp/hf2) and starts this detached. $1 = the stick's mount point.
#   HF_STAGE=boot (set by the installed hf-loader.sh at power-on): show the boot chooser,
#     start the Henry Ford features only if Henry Ford is chosen, then tell the loader.
#   Otherwise, early in a power-on (Pioneer's udev rule ran the stick before apl_start reached
#     the loader): hand the stick over to the loader, so the chooser can run at its point.
#   Otherwise (stick hot-plugged into a running unit): start the features.
# Writes nothing to flash.
STICK="$1"
HERE=$(pwd)
R=/tmp/hf-boot
C=/tmp/hf-crash
mkdir -p $C

start_features() {
  # Crash collector: one copy only. It runs from its own RAM folder, because a later hot-plug
  # makes the dispatcher replace /tmp/hf2.
  if [ -f $C/pid ] && kill -0 "$(cat $C/pid)" 2>/dev/null; then echo "hf-crashd already running"; return 0; fi
  [ -d $C/lock ] && [ ! -f $C/pid ] && { echo "hf-crashd starting elsewhere"; return 0; }
  mkdir -p $C/bin
  cp "$HERE/hf-crashd.sh" "$HERE/hf-stackscan" $C/bin/ && chmod 755 $C/bin/hf-crashd.sh $C/bin/hf-stackscan || return 1
  NICE=; nice -n 10 true 2>/dev/null && NICE="nice -n 10"
  ( ( $NICE $C/bin/hf-crashd.sh "$STICK" $C/bin </dev/null >>$C/crashd.out 2>&1 & ) & ) </dev/null >/dev/null 2>&1
  echo "hf-crashd started"
}

app_alive() {
  for q in $(pidof EP085_Main_R 2>/dev/null); do
    [ "$(awk '{ print $3 }' /proc/$q/stat 2>/dev/null)" != Z ] && return 0   # zombies do not count
  done
  return 1
}

E=/tmp/hf-early.log
up() { cut -d' ' -f1 /proc/uptime; }
handoff() {
  # Shown on the unit 2026-12-18: at power-on Pioneer's udev rule mounts the stick and runs
  # autoexec at about 6.5 s, before apl_start reaches the loader line, so the loader found the
  # stick already mounted and stepped aside. Unmount it here so the loader can take it.
  echo "early $(up): stick ran before the boot loader; handing it over"
  dev=$(awk -v s="$STICK" '$2 == s { print $1 }' /proc/mounts)
  i=0; while grep -q " /mnt/iso " /proc/mounts && [ $i -lt 100 ]; do usleep 100000; i=$((i+1)); done
  sync
  i=0; until umount "$STICK" 2>/dev/null; do
    i=$((i+1)); [ $i -lt 30 ] || break; usleep 100000
  done
  if grep -q " $STICK " /proc/mounts; then
    echo "umount failed $(up): hot-plug mode; open on the stick:"
    for d in /proc/[0-9]*; do
      ls -l $d/cwd $d/fd 2>/dev/null | grep -q " $STICK" && echo "  ${d#/proc/} $(tr '\0' ' ' < $d/cmdline)"
    done
    start_features; return
  fi
  echo "unmounted $dev $(up)"
  i=0; while [ ! -e $R/loader.done ] && [ $i -lt 900 ]; do usleep 100000; i=$((i+1)); done
  if grep -q "^choice " $R/loader.log 2>/dev/null; then
    echo "loader ran the chooser $(up)"
    # After a stock choice the loader unmounts the stick. Pioneer's app saw it mounted at power-on
    # and, on the unit (2026-12-18), then hung at power-off waiting to remove it. Put it back as
    # Pioneer's rule had it.
    if ! grep -q " $STICK " /proc/mounts && [ -n "$dev" ]; then
      mkdir -p "$STICK"
      mount -t vfat -o rw,noatime,dmask=000,fmask=000,shortname=mixed,utf8,usefree $dev "$STICK" ||
        mount -t vfat -o rw,noatime,dmask=000,fmask=000,shortname=mixed,utf8 $dev "$STICK" ||
        { echo "could not mount it again"; return; }
      echo "mounted again for the app $(up)"
      cat $E >> "$STICK/HF-BOOT.LOG" 2>/dev/null; sync
    fi
    return
  fi
  # The loader did not take the stick (it came too early, found no disk, or is not there):
  # mount it again as Pioneer's rule does and behave as a hot-plug.
  echo "loader did not take the stick $(up): $(tail -n 1 $R/loader.log 2>/dev/null)"
  if ! grep -q " $STICK " /proc/mounts && [ -n "$dev" ]; then
    mkdir -p "$STICK"
    mount -t vfat -o rw,noatime,dmask=000,fmask=000,shortname=mixed,utf8,usefree $dev "$STICK" ||
      mount -t vfat -o rw,noatime,dmask=000,fmask=000,shortname=mixed,utf8 $dev "$STICK" || return
    echo "mounted again $(up)"
  fi
  cat $E >> "$STICK/HF-BOOT.LOG" 2>/dev/null
  start_features
}

diag() {
  # Notes for boots where the stick was missed: what the loader saw (kept in RAM) and the
  # kernel's USB timing. Small; written to HF-DIAG on the stick.
  d="$STICK/HF-DIAG"; mkdir -p "$d" 2>/dev/null || return 0
  f="$d/diag-$(cut -d. -f1 /proc/uptime).txt"
  { echo "== $1, up $(up)"; echo "== loader.log"; cat $R/loader.log 2>/dev/null
    echo "== hf-early.log"; cat $E 2>/dev/null
    echo "== mounts"; grep -E "usb|sd[a-z]" /proc/mounts
    echo "== dmesg (usb/sd lines)"; dmesg 2>/dev/null | grep -i -E "usb|sd[a-z]|scsi|hub" | tail -n 80
    echo "== ps"; ps 2>/dev/null | grep -E "hf-|EP085|udev" | grep -v grep
  } > "$f" 2>&1
  sync
}

if [ "$HF_STAGE" = boot ]; then
  # Too late (the loader gave up and the app may be starting): never touch the screen or panel.
  if [ -e $R/abandoned ] || app_alive; then
    echo "boot stage too late: no chooser"; echo stock > $R/done; exit 0
  fi
  echo $$ > $R/started
  cat $E >> "$STICK/HF-BOOT.LOG" 2>/dev/null
  "$HERE/hf-boot" --stick "$STICK" --log $R/hf-boot.log
  rc=$?
  cat $R/hf-boot.log >> "$STICK/HF-BOOT.LOG" 2>/dev/null
  if [ $rc -eq 10 ]; then
    start_features
    echo henryford > $R/done
  else
    echo stock > $R/done
  fi
  sync
  exit 0
fi
if [ -x /root/pdj/hf-loader.sh ] && [ ! -e $R/loader.log ] && ! app_alive && [ -n "$STICK" ]; then
  # Run it detached and return at once: the dispatcher's subshell keeps its log on the stick
  # open until this script exits, and that would keep the stick from unmounting.
  # The loader's own run replaces /tmp/hf2, so keep what the fallback needs.
  mkdir -p /tmp/hf-early && cp "$HERE/hf-crashd.sh" "$HERE/hf-stackscan" /tmp/hf-early/ && HERE=/tmp/hf-early
  ( handoff ) </dev/null >>$E 2>&1 &
  exit 0
fi
diag hot-plug
start_features
exit 0
