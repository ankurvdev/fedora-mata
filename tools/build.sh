#!/bin/bash
# Build the kernel + DTB and pack a boot image for the PH-1.
#   MATA_ROOT=system_a  add mata.root=system_a (/init switches to the OS on that partition)
#   KSRC=/path/to/tree  build another kernel tree (default /work/linux)
#   OUT=name.img  output file in /work/build/boot (default mainline-test.img)
#   EXTRA_CMDLINE="..."  append extra kernel command line arguments
set -e
KSRC=${KSRC:-/work/linux}
OUT=${OUT:-mainline-test.img}
# The ABL refuses fastboot downloads above ~25 MiB, whatever max-download-size says
# (25,645,056 bytes flashed, 26,595,328 refused).
MAX_IMG=26214400

pushd "$KSRC"
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j$(nproc) Image.gz dtbs
cat arch/arm64/boot/Image.gz arch/arm64/boot/dts/qcom/msm8998-essential-mata.dtb > /work/build/Image.gz-dtb
popd
pushd /work/build/alpine
find . | cpio -o -H newc | xz -9e --check=crc32 > /work/build/initramfs.cpio.xz
popd
mkdir -p /work/build/boot
pushd /work/build
mkbootimg --header_version 0 --base 0x0 --kernel_offset 0x8000 \
  --ramdisk_offset 0x01000000 --tags_offset 0x100 --pagesize 4096 \
  --kernel Image.gz-dtb --ramdisk initramfs.cpio.xz \
  --cmdline "console=tty0 loglevel=7 ignore_loglevel clk_ignore_unused pd_ignore_unused fbcon=font:TER16x32 printk.devkmsg=on${MATA_ROOT:+ mata.root=$MATA_ROOT}${EXTRA_CMDLINE:+ $EXTRA_CMDLINE}" \
  -o "boot/$OUT"
ls -l "boot/$OUT"
size=$(stat -c %s "boot/$OUT")
if [ "$size" -gt "$MAX_IMG" ]; then
	echo "ERROR: $OUT is $size bytes, above the ABL's ~$MAX_IMG byte fastboot limit" >&2
	exit 1
fi
popd
