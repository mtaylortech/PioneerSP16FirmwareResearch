#!/bin/sh
# TEST STAND-IN for Pioneer's /root/pdj/decrypt_autoexec.sh. Same shape (mount the image at
# /mnt/iso, cd there, run ./autoexec.sh <stick>, cd /, unmount), but "autoexec.bin" is a plain
# tar instead of an AES cryptoloop image, because the test VM has no key and no cryptoloop.
filename=$1/autoexec.bin
pathname=`dirname $filename`
mntdir=/mnt/iso
result=1
[ -f $filename ] || exit 0
mkdir -p $mntdir
mount -t tmpfs -o size=8m tmpfs $mntdir && {
  tar xf $filename -C $mntdir
  cd $mntdir
  ./autoexec.sh $pathname
  result=$?
  cd /
  umount $mntdir
}
[ $result -ne 0 ] && echo "$0:autoexec error"
exit 0
