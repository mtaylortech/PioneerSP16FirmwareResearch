#!/bin/sh
# Builds the ARM test VM image (initramfs + stick image) from this folder. Cloud-only test rig.
set -e
HF=$(cd "$(dirname "$0")/.." && pwd)
VM=${VM:-/home/user/vm}
TC=${TC:-/home/user/tc/gcc-4.6.2-glibc-2.13-linaro-multilib-2011.12/fsl-linaro-toolchain}
R=$VM/rootfs
rm -rf $R; mkdir -p $R/proc $R/sys $R/dev $R/bin $R/root/pdj $R/root/recs $R/lib/modules $R/payload
cp $VM/busybox $R/bin/busybox
for a in $(qemu-arm-static $VM/busybox --list); do [ "$a" = busybox ] || ln -s busybox $R/bin/$a; done
cp $HF/test/vm_tests.sh $R/init; chmod 755 $R/init
zstd -dqf $VM/mods/lib/modules/*/kernel/fs/nls/nls_iso8859-1.ko.zst -o $R/lib/modules/nls_iso8859-1.ko
# Fake app, built with the vendor compiler; record where its crash functions are.
${TC}/bin/arm-fsl-linux-gnueabi-gcc -static -O1 -g -march=armv7-a -funwind-tables -o $R/root/pdj/EP085_Main_R $HF/test/fake_app.c -lpthread
NM=${TC}/bin/arm-fsl-linux-gnueabi-nm
OD=${TC}/bin/arm-fsl-linux-gnueabi-objdump
a() { $NM $R/root/pdj/EP085_Main_R | awk -v s="$1" '$3 == s { print "0x" $1 }'; }
echo "$(a crash_leaf) $(a crash_mid)" > $R/root/sym_leaf
echo "$(a crash_mid) $(a crash_top)" > $R/root/sym_mid
# return address of the bl crash_mid inside crash_top
ret=$($OD -d --start-address=$(a crash_top) --stop-address=$(( $(a crash_top) + 32 )) $R/root/pdj/EP085_Main_R | awk '/bl.*<crash_mid>/ { sub(":", "", $1); print $1; exit }')
printf "%08x\n" $(( 0x$ret + 4 )) > $R/root/sym_top_hex
cp $TC/arm-fsl-linux-gnueabi/debug-root/usr/bin/gdbserver $R/root/pdj/gdbserver
cp $HF/test/fake_decrypt_autoexec.sh $R/root/pdj/decrypt_autoexec.sh
cp $HF/loader/hf-loader.sh $R/root/pdj/hf-loader.sh
cp $HF/loader/apl_start.hook $R/root/apl_start.hook
cp $HF/out/hf-boot $R/root/hf-boot
chmod 755 $R/root/pdj/*
# Payload (what autoexec.bin carries): dispatcher + feature.sh + tools. Test format: plain tar.
P=$VM/payload; rm -rf $P; mkdir -p $P
cp $HF/test/dispatcher_autoexec.sh $P/autoexec.sh
cp $HF/payload/feature.sh $HF/payload/hf-crashd.sh $HF/out/hf-boot $HF/out/hf-stackscan $P/
chmod 755 $P/*
( cd $P && tar cf $R/root/autoexec.bin . )
python3 $HF/test/make_records.py $R/root/recs >/dev/null
python3 $HF/test/make_logo.py $R/root/logo.rgb565
( cd $R && find . | cpio -o -H newc --quiet | gzip -1 > $VM/initrd.gz )
# 64 MB stick with one FAT32 partition
rm -f $VM/stick.img; truncate -s 64M $VM/stick.img
printf 'label: dos\nstart=2048, type=c\n' | sfdisk -q $VM/stick.img
mkfs.fat -F 32 --offset 2048 -n HFSTICK $VM/stick.img $((62*1024)) >/dev/null
ls -la $VM/initrd.gz $VM/stick.img; cat $R/root/sym_leaf $R/root/sym_mid $R/root/sym_top_hex
