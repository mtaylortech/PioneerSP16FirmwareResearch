#!/bin/sh
# Runs inside the ARM test VM as /init. Prints "RESULT <name> PASS|FAIL <detail>" lines.
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
mkdir -p /tmp /var/log /mnt /media/usb1 /dev/pts; mount -t tmpfs tmp /tmp
ifconfig lo 127.0.0.1 up
for m in /lib/modules/*.ko; do [ -f "$m" ] && insmod "$m" 2>/dev/null; done
echo "test kernel $(uname -r), busybox $(busybox | head -1)"
S=/media/usb1/sda1
pass=0; fail=0
res() { if [ "$2" = PASS ]; then pass=$((pass+1)); else fail=$((fail+1)); fi; echo "RESULT $1 $2 $3"; }
up() { cut -d' ' -f1 /proc/uptime; }
ms() { awk -v a="$1" -v b="$2" 'BEGIN { printf "%d", (b - a) * 1000 }'; }

# Screen stand-in: a regular file at /dev/fb0 holding the "logo".
rm -f /dev/fb0; cp /root/logo.rgb565 /dev/fb0
LOGO=$(md5sum /root/logo.rgb565 | cut -d' ' -f1)
# Panel stand-in: a FIFO at the panel device path.
rm -f /dev/subucom_spi0.1; mkfifo /dev/subucom_spi0.1
echo "boot log line" > /var/log/messages

# The exact hook line from loader/apl_start.hook, inside a cut-down apl_start.
HOOK=$(cat /root/apl_start.hook)
cat > /root/apl_start_excerpt.sh <<EOF
#!/bin/sh
cat /root/logo.rgb565 > /dev/fb0
$HOOK
echo "#### Application Start!! ###"
EOF
chmod 755 /root/apl_start_excerpt.sh

stick_mount() { mount -t vfat /dev/sda1 /mnt/stick 2>/dev/null || mount -t vfat /dev/sda /mnt/stick; }
mkdir -p /mnt/stick
set_cfg() {   # $1 = HENRYFORD.CFG content or "none"; $2 = autoexec.bin yes/no
  umount $S 2>/dev/null; stick_mount
  rm -f /mnt/stick/HENRYFORD.CFG /mnt/stick/HF-BOOT.LOG
  [ "$1" != none ] && printf "$1" > /mnt/stick/HENRYFORD.CFG
  if [ "$2" = yes ]; then cp /root/autoexec.bin /mnt/stick/; else rm -f /mnt/stick/autoexec.bin; fi
  sync; umount /mnt/stick
}
boot() {   # $1 = panel record file or "", sets T (ms), C (choice)
  rm -rf /tmp/hf-boot /tmp/hf2
  [ "$KEEP" = 1 ] || while grep -q " $S " /proc/mounts; do umount $S || umount -l $S || break; done
  cat /root/logo.rgb565 > /dev/fb0
  feeder=
  # Feed one 128-byte record every 50 ms, like a panel reporting.
  if [ -n "$1" ]; then ( sleep 1; n=$(( $(wc -c < /root/recs/$1.bin) / 128 )); k=0
      while [ $k -lt $n ]; do dd if=/root/recs/$1.bin bs=128 skip=$k count=1 2>/dev/null; usleep 50000; k=$((k+1)); done > /dev/subucom_spi0.1 ) & feeder=$!; fi
  a=$(up); /root/apl_start_excerpt.sh > /tmp/apl.out 2>&1; b=$(up)
  [ -n "$feeder" ] && kill $feeder 2>/dev/null
  T=$(ms $a $b); C=$(cat /tmp/hf-boot/done 2>/dev/null)
  FBOK=no; [ "$(md5sum /dev/fb0 | cut -d' ' -f1)" = "$LOGO" ] && FBOK=yes
  MNT=no; grep -q " $S " /proc/mounts && MNT=yes
}
CFG3='timeout=3\nlabel=Henry Ford test\n'

# ---------- boot chooser ----------
echo 1 > /sys/block/sda/device/delete; sleep 1
boot ""
[ ! -e /sys/block/sda ] && grep -q "no USB disk" /tmp/hf-boot/loader.log && [ "$T" -lt 500 ] && [ "$FBOK" = yes ] \
  && res T01_no_stick PASS "${T} ms" || res T01_no_stick FAIL "${T} ms $(cat /tmp/hf-boot/loader.log)"
echo "- - -" > /sys/class/scsi_host/host0/scan; sleep 2
ls /sys/block

set_cfg none yes; boot ""
grep -q "not a Henry Ford stick" /tmp/hf-boot/loader.log && [ "$MNT" = no ] \
  && res T02_plain_stick PASS "${T} ms, unmounted again" || res T02_plain_stick FAIL "$(cat /tmp/hf-boot/loader.log)"

set_cfg "$CFG3" no; boot ""
grep -q "not a Henry Ford stick" /tmp/hf-boot/loader.log && [ "$MNT" = no ] \
  && res T03_cfg_without_autoexec PASS "${T} ms" || res T03_cfg_without_autoexec FAIL "$(cat /tmp/hf-boot/loader.log)"

set_cfg "$CFG3" yes
rm -f /dev/sda1 /dev/sda    # as at a real cold boot: udev never made the nodes
boot neutral
[ "$C" = stock ] && [ "$MNT" = no ] && [ "$FBOK" = yes ] && grep -q "mounted /tmp/hf-boot/sda1" /tmp/hf-boot/loader.log \
  && grep -q "choice: STOCK 1.60 (timeout)" /tmp/hf-boot/hf-boot.log && [ "$T" -gt 3000 ] && [ "$T" -lt 6000 ] \
  && res T04_timeout_stock_nodes_missing PASS "${T} ms, private node, screen restored" \
  || res T04_timeout_stock_nodes_missing FAIL "C=$C MNT=$MNT FB=$FBOK T=$T $(cat /tmp/hf-boot/loader.log /tmp/hf-boot/hf-boot.log)"
mknod /dev/sda b 8 0 2>/dev/null; mknod /dev/sda1 b 8 1 2>/dev/null

stick_mount; grep -q "choice: STOCK" /mnt/stick/HF-BOOT.LOG && res T05_log_on_stick PASS "" || res T05_log_on_stick FAIL "$(cat /mnt/stick/HF-BOOT.LOG 2>&1 | tail -5)"; umount /mnt/stick

for t in "pad2 stock PAD.2" "back stock BACK" "tap_right stock tap" "badcrc_pad1 stock timeout" "held_pad1 stock timeout"; do
  set -- $t
  boot $1
  [ "$C" = $2 ] && grep -q "($3)" /tmp/hf-boot/hf-boot.log && [ "$FBOK" = yes ] && [ "$MNT" = no ] \
    && res T06_input_$1 PASS "${T} ms -> $C" || res T06_input_$1 FAIL "C=$C FB=$FBOK MNT=$MNT $(tail -4 /tmp/hf-boot/hf-boot.log)"
done

boot pad1
[ "$C" = henryford ] && grep -q "(PAD 1)" /tmp/hf-boot/hf-boot.log && [ "$MNT" = yes ] && [ "$FBOK" = yes ] \
  && res T07_pad1_henryford PASS "${T} ms, stick left mounted" || res T07_pad1_henryford FAIL "C=$C MNT=$MNT FB=$FBOK $(tail -4 /tmp/hf-boot/hf-boot.log)"
sleep 2
[ -f /tmp/hf-crash/pid ] && kill -0 $(cat /tmp/hf-crash/pid) && res T08_crashd_running PASS "pid $(cat /tmp/hf-crash/pid)" || res T08_crashd_running FAIL "$(cat /tmp/hf-crash/crashd.out 2>&1)"
grep -q "HF2-SLOT-MARKER" $S/HF2_SLOT_MARKER.txt && res T09_dispatcher_ran PASS "" || res T09_dispatcher_ran FAIL ""

# ---------- crash collector ----------
mkdir -p /root/pdj
/root/pdj/EP085_Main_R & APP=$!
sleep 3
touch /tmp/crash-now
i=0; while [ ! -f $S/HF-CRASH/crash-001/COMPLETE ] && [ $i -lt 120 ]; do sleep 1; i=$((i+1)); done
B=$S/HF-CRASH/crash-001/backtrace.txt
if [ -f $S/HF-CRASH/crash-001/COMPLETE ]; then
  res T10_crash_saved PASS "after ${i}s: $(ls $S/HF-CRASH/crash-001 | tr '\n' ' ')"
else
  res T10_crash_saved FAIL "$(cat /tmp/hf-crash/crashd.log)"
fi
echo "----- backtrace.txt -----"; cat $B; echo "----- end -----"

CPC=$(awk '/#0 .*crash pc/ { print $2; exit }' $B)
CLR=$(awk '/#1 .*crash lr/ { print $2; exit }' $B)
echo "crash pc $CPC lr $CLR (crash_leaf=$(cat /root/sym_leaf) crash_mid=$(cat /root/sym_mid))"
inrange() { [ -n "$1" ] && [ $(($1)) -ge $(($2)) ] && [ $(($1)) -lt $(($3)) ]; }
grep -q "SIGNAL FRAME" $B && inrange "$CPC" $(cat /root/sym_leaf) && inrange "$CLR" $(cat /root/sym_mid) \
  && res T11_backtrace_crash_frame PASS "pc $CPC in crash_leaf, lr $CLR in crash_mid" || res T11_backtrace_crash_frame FAIL "pc=$CPC lr=$CLR"
grep -q "after bl" $B && awk '/crash backtrace/,/handler stack/' $B | grep -q "$(cat /root/sym_top_hex)" \
  && res T12_backtrace_caller_chain PASS "crash_top return address found" || res T12_backtrace_caller_chain FAIL ""
grep -q "received SIG11" $S/HF-CRASH/crash-001/SIGSEGV.txt && res T13_vendor_txt_copied PASS "" || res T13_vendor_txt_copied FAIL ""
sleep 2
st=$(awk '{ print $3 }' /proc/$APP/stat 2>/dev/null)
kill -0 $APP 2>/dev/null && awk '$2 ~ /:0929$/ && $4 == "0A" { f = 1 } END { exit !f }' /proc/net/tcp \
  && res T14_app_still_frozen PASS "app state $st, gdbserver listening again" || res T14_app_still_frozen FAIL "state=$st"

kill -9 $APP; sleep 4
i=0; while [ ! -f $S/HF-CRASH/crash-002/COMPLETE ] && [ $i -lt 30 ]; do sleep 1; i=$((i+1)); done
grep -q "event=gone" $S/HF-CRASH/crash-002/info.txt 2>/dev/null && [ -f $S/HF-CRASH/crash-001/COMPLETE ] \
  && res T15_second_crash_new_folder PASS "crash-002 (gone), crash-001 kept" || res T15_second_crash_new_folder FAIL "$(ls $S/HF-CRASH)"

# Stick away during a crash: kept in RAM, copied when it is back.
while grep -q " $S " /proc/mounts; do umount $S || break; done
grep " $S " /proc/mounts && echo "STICK STILL MOUNTED"
/root/pdj/EP085_Main_R & APP=$!
sleep 3; kill -ABRT $APP
i=0; while [ -z "$(ls /tmp/hf-crash/pending)" ] && [ $i -lt 15 ]; do sleep 1; i=$((i+1)); done
sleep 2; HELD=$(ls /tmp/hf-crash/pending); echo "held in RAM: $HELD"
mount -t vfat -o rw,noatime,dmask=000,fmask=000,shortname=mixed,utf8 /dev/sda1 $S
i=0; while [ ! -f $S/HF-CRASH/crash-003/COMPLETE ] && [ $i -lt 30 ]; do sleep 1; i=$((i+1)); done
[ -n "$HELD" ] && grep -q "event=gone" $S/HF-CRASH/crash-003/info.txt 2>/dev/null && [ -z "$(ls /tmp/hf-crash/pending)" ] \
  && res T16_stick_absent_then_back PASS "held in RAM, saved as crash-003" || res T16_stick_absent_then_back FAIL "$(ls $S/HF-CRASH /tmp/hf-crash/pending)"

# Hot-plug while running: a second dispatch must not start a second collector.
P1=$(cat /tmp/hf-crash/pid)
/root/pdj/decrypt_autoexec.sh $S; sleep 3
[ "$(cat /tmp/hf-crash/pid)" = "$P1" ] && kill -0 $P1 && grep -q "already running" $S/HF2_SLOT.log \
  && res T17_single_collector PASS "" || res T17_single_collector FAIL "pid $P1 vs $(cat /tmp/hf-crash/pid); $(ps | grep hf-crash[d])"
touch /tmp/hf-crash/stop; sleep 2

# ---------- more chooser input paths ----------
grep -q " $S " /proc/mounts || mount -t vfat /dev/sda1 $S
KEEP=1 boot pad1
[ -z "$C" ] && grep -q "already mounted: stock" /tmp/hf-boot/loader.log && [ ! -e /tmp/hf-boot/started ] \
  && res T21_already_mounted_no_second_run PASS "${T} ms" || res T21_already_mounted_no_second_run FAIL "C=$C $(cat /tmp/hf-boot/loader.log)"
umount $S
for t in "tap_left henryford tap" "enc_push henryford encoder.push"; do
  set -- $t
  boot $1
  [ "$C" = $2 ] && grep -q "($3)" /tmp/hf-boot/hf-boot.log && [ "$FBOK" = yes ] \
    && res T18_input_$1 PASS "${T} ms -> $C" || res T18_input_$1 FAIL "C=$C FB=$FBOK $(tail -4 /tmp/hf-boot/hf-boot.log)"
done
touch /tmp/hf-crash/stop; sleep 2

# Turning the encoder pauses the countdown; with no final choice the hard cap still starts stock.
boot enc_only
[ "$C" = stock ] && grep -q "(no final choice)" /tmp/hf-boot/hf-boot.log && [ "$T" -lt 32000 ] \
  && res T19_paused_hard_cap PASS "${T} ms" || res T19_paused_hard_cap FAIL "C=$C T=$T $(tail -3 /tmp/hf-boot/hf-boot.log)"

# Payload never answers (wrong feature.sh): the loader still returns.
mkdir -p /tmp/bad && cd /tmp/bad && tar xf /root/autoexec.bin && printf '#!/bin/sh\nsleep 600\n' > feature.sh && tar cf /tmp/bad.bin . && cd /
umount $S 2>/dev/null; stick_mount; cp /tmp/bad.bin /mnt/stick/autoexec.bin; sync; umount /mnt/stick
boot ""
[ -z "$C" ] && grep -q "choice 'none'" /tmp/hf-boot/loader.log && [ "$T" -lt 13000 ] \
  && res T20_silent_payload_bounded PASS "${T} ms" || res T20_silent_payload_bounded FAIL "C=$C T=$T"
for q in $(pidof sleep); do grep -q 600 /proc/$q/cmdline && kill $q; done; sleep 1   # the stand-in payload keeps the stick's log open
# Payload that starts late (after the loader gave up): it must not open the screen or the panel.
mkdir -p /tmp/late && cd /tmp/late && tar xf /root/autoexec.bin && sed -i '2i sleep 12' autoexec.sh && tar cf /tmp/late.bin . && cd /
umount $S 2>/dev/null; stick_mount; cp /tmp/late.bin /mnt/stick/autoexec.bin; sync; umount /mnt/stick
boot pad1
i=0; while [ ! -e /tmp/hf-boot/done ] && [ $i -lt 40 ]; do sleep 1; i=$((i+1)); done; sleep 2
FBNOW=$(md5sum /dev/fb0 | cut -d' ' -f1)
DONE=$(cat /tmp/hf-boot/done 2>/dev/null)
echo "T22 debug: done='$DONE' log=$([ -e /tmp/hf-boot/hf-boot.log ] && echo yes || echo no) fb=$([ "$FBNOW" = "$LOGO" ] && echo same || echo changed)"
[ "$DONE" = stock ] && [ ! -e /tmp/hf-boot/hf-boot.log ] && [ "$FBNOW" = "$LOGO" ] \
  && res T22_late_payload_keeps_off_screen PASS "loader returned after ${T} ms; payload saw it was too late" \
  || res T22_late_payload_keeps_off_screen FAIL "done=$(cat /tmp/hf-boot/done 2>&1) fb=$FBNOW logo=$LOGO log=$(ls /tmp/hf-boot/hf-boot.log 2>&1)"
umount $S 2>/dev/null
set_cfg "$CFG3" yes

# Screenshot of the chooser for a visual check.
rm -rf /tmp/hf-boot; mkdir -p /tmp/hf-boot
umount $S 2>/dev/null; stick_mount
cp /root/logo.rgb565 /tmp/shot.fb
( /root/hf-boot --stick /mnt/stick --fb /tmp/shot.fb --panel /dev/null --log /tmp/shot.log & )
sleep 1; cp /tmp/shot.fb /tmp/shot1.fb
sleep 9
cat /tmp/shot.log
umount /mnt/stick
echo "SHOT $(md5sum /tmp/shot1.fb)"
dd if=/tmp/shot1.fb bs=4096 2>/dev/null | gzip -c | base64 > /tmp/shot.b64
echo "SHOT-BEGIN"; cat /tmp/shot.b64; echo "SHOT-END"

echo "----- crashd.log -----"; cat /tmp/hf-crash/crashd.log; cat /tmp/hf-crash/crashd.out
echo "SUMMARY pass=$pass fail=$fail"
sync
poweroff -f
