#!/bin/sh
# Henry Ford boot loader for the SP-16 (1.60). Installed once in /root/pdj; started by one line in
# apl_start after the boot logo. The work runs in a background child; this foreground part only
# waits for it, and returns after 60 s whatever happens (a stick stuck in the kernel cannot hold
# up the boot). No USB disk: returns at once. Writes nothing to flash; never touches fw_setenv,
# /dev/watchdog or /proc/udev_usb*. Everything Henry Ford runs comes from the stick's encrypted
# autoexec.bin, through Pioneer's own decrypt_autoexec.sh, as on a hot-plug.
S=/media/usb1/sda1; R=/tmp/hf-boot
rm -rf $R; mkdir -p $R
up() { cut -d' ' -f1 /proc/uptime; }
# Port 1-1 is the stick port (Pioneer's udev rule names it usb1).
ls /sys/block/sd? >/dev/null 2>&1 || [ -e /sys/bus/usb/devices/1-1 ] || { echo "hf-loader $(up): no USB disk" >> $R/loader.log; exit 0; }
(
exec >>$R/loader.log 2>&1
echo "hf-loader 2 start $(up)"
fin() { echo "$1" > $R/loader.done; }
disk() { for b in /sys/block/sd?; do [ -e "$b" ] && { d=${b##*/}; return 0; }; done; return 1; }
d=
# udevd starts too late to see a stick that is in at power-on, so look in /sys directly.
i=0; while ! disk && [ $i -lt 40 ]; do usleep 100000; i=$((i+1)); done
[ -n "$d" ] || { echo "no USB disk after $i tries: stock"; fin stock; exit 0; }
# The partition can show up a moment after the disk.
i=0; while [ ! -e /sys/block/$d/${d}1/dev ] && [ $i -lt 10 ]; do usleep 100000; i=$((i+1)); done
p=/sys/block/$d/${d}1; [ -e $p/dev ] || p=/sys/block/$d
echo "disk ${p##*/} $(up)"
if grep -q " $S " /proc/mounts; then
  # Someone (udev) mounted it already, so autoexec has probably run already: do not run it twice.
  echo "already mounted: stock"; fin stock; exit 0
fi
n=/dev/${p##*/}
[ -b $n ] || { n=$R/${p##*/}; mknod $n b $(sed 's/:/ /' $p/dev) || { fin stock; exit 0; }; }
mkdir -p $S
# Same options as Pioneer's 12-usb-memory-auto-mount.rules.
( mount -t vfat -o rw,noatime,dmask=000,fmask=000,shortname=mixed,utf8,usefree $n $S ||
  mount -t vfat -o rw,noatime,dmask=000,fmask=000,shortname=mixed,utf8 $n $S ) &
m=$!; i=0
while kill -0 $m 2>/dev/null && [ $i -lt 40 ]; do usleep 100000; i=$((i+1)); done
if ! grep -q " $S " /proc/mounts; then
  echo "mount of $n failed or too slow: stock"; fin stock
  # If a slow mount finishes later, take it down again so nobody is left with a mounted stick.
  wait $m 2>/dev/null; grep -q " $S " /proc/mounts && umount $S && echo "late mount undone $(up)"
  exit 0
fi
echo "mounted $n $(up)"
if [ ! -f $S/HENRYFORD.CFG ] || [ ! -f $S/autoexec.bin ]; then
  echo "not a Henry Ford stick: stock"; umount $S; fin stock; exit 0
fi
HF_STAGE=boot /root/pdj/decrypt_autoexec.sh $S </dev/null &
# The payload's feature.sh writes $R/started at once, shows the chooser and writes $R/done.
i=0; while [ ! -e $R/started ] && [ ! -e $R/abandoned ] && [ $i -lt 100 ]; do usleep 100000; i=$((i+1)); done
if [ -e $R/started ]; then
  i=0; while [ ! -e $R/done ] && [ ! -e $R/abandoned ] && [ $i -lt 400 ]; do usleep 100000; i=$((i+1)); done
fi
c=$(cat $R/done 2>/dev/null); c=${c:-none}
echo "choice '$c' $(up)"
cat $R/loader.log >> $S/HF-BOOT.LOG 2>/dev/null; sync
[ "$c" != henryford ] && umount $S
fin $c
) </dev/null &
# Foreground: wait for the child, at most 60 s.
i=0; while [ ! -e $R/loader.done ] && [ $i -lt 600 ]; do usleep 100000; i=$((i+1)); done
# From here on the app may start: a payload that shows up late must not open the screen or panel.
: > $R/abandoned
exit 0
