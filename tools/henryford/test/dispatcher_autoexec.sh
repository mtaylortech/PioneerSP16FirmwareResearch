#!/bin/sh
# H10 USB-autoexec feature-slot dispatcher (generalised from U-F99).  $1 = stick mountpoint.
STICK="$1"
ISO=`pwd`
RAM=/tmp/hf2
NONCE="test"
LOG="$STICK/HF2_SLOT.log"
MARK="$STICK/HF2_SLOT_MARKER.txt"
: > "$LOG" 2>/dev/null
read U0 _ < /proc/uptime 2>/dev/null
echo "dispatch_start nonce=$NONCE iso=$ISO up=$U0" >> "$LOG"
# (1) copy payload to RAM BEFORE the stock script unmounts /mnt/iso
rm -rf "$RAM" 2>/dev/null; mkdir -p "$RAM"
cp -a "$ISO"/. "$RAM"/ 2>>"$LOG"
sync
RUNDIR="$RAM"
# (2) proof marker: the dispatcher ran, as root, from this build
{
  echo "HF2-SLOT-MARKER"
  echo "nonce=$NONCE"
  echo "uid=`id -u 2>/dev/null`"
} > "$MARK" 2>>"$LOG"
sync
# (3) detach + run the feature, record its exit; return to decrypt_autoexec.sh fast.
if [ -x "$RUNDIR/feature.sh" ]; then
  ( ( cd "$RUNDIR"; ./feature.sh "$STICK" >> "$LOG" 2>&1; echo "feature_exit=$?" >> "$LOG"; sync ) & ) </dev/null >/dev/null 2>&1
  read U1 _ < /proc/uptime 2>/dev/null
  echo "detached up=$U1" >> "$LOG"
else
  echo "no_feature_entry" >> "$LOG"
fi
