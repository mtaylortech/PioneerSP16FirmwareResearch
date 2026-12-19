#!/bin/sh
# Builds the Henry Ford boot and crash tools with Pioneer's own compiler
# (Freescale GCC 4.6.2 / glibc 2.13, linked static so nothing depends on the unit's libraries).
# Usage: CROSS=/path/to/fsl-linaro-toolchain/bin/arm-fsl-linux-gnueabi- ./build.sh
set -e
CROSS=${CROSS:-arm-fsl-linux-gnueabi-}
HERE=$(cd "$(dirname "$0")" && pwd)
OUT="$HERE/out"
mkdir -p "$OUT"
CFLAGS="-std=gnu99 -static -O2 -Wall -Wextra -march=armv7-a -mtune=cortex-a9"
${CROSS}gcc $CFLAGS -o "$OUT/hf-boot" "$HERE/src/hf-boot.c" -lrt
${CROSS}gcc $CFLAGS -o "$OUT/hf-stackscan" "$HERE/src/hf-stackscan.c"
${CROSS}strip "$OUT/hf-boot" "$OUT/hf-stackscan"
( cd "$OUT" && sha256sum hf-boot hf-stackscan )
