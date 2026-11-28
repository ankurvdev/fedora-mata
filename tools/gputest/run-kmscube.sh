#!/bin/sh
# run-kmscube.sh: run kmscube from the GPU test chroot on the Essential PH-1.
#
# Runs ON THE PHONE (busybox sh) after gputest.tar.gz was extracted to /tmp/gputest:
#   [host] cat gputest.tar.gz | ssh root@172.16.42.1 'mkdir -p /tmp/gputest && tar xz -C /tmp/gputest'
#   [host] ssh root@172.16.42.1 sh /tmp/gputest/run-kmscube.sh [SECONDS] [KMSCUBE OPTIONS]
#
# Runs kmscube (default: 10 s, legacy KMS, smooth-shaded cube) on /dev/dri/card1
# inside a chroot with /dev, /proc and /sys bind-mounted, with fbcon unbound
# from the display for the duration. Extra arguments go to kmscube, e.g.
# "-A" (atomic modesetting) or "-M rgba". Cleans up afterwards and prints a
# verdict plus the kernel log tail.
#
# Environment:
#   CARD=/dev/dri/card1       msm DRM primary node (card0 is the removed simpledrm)
#   GPUTEST_DIR=/tmp/gputest  chroot root
#   GPUTEST_FW=vendor         make the Adreno microcode a530_pm4.fw, a530_pfp.fw and
#                             a540_gpmu.fw2 visible in /lib/firmware, taken from
#                             vendor_a mounted read-only (Android loads them from
#                             /vendor/firmware; linux-firmware has no a540_gpmu.fw2)
#   GPUTEST_FW=/some/dir      same, but take the three files from /some/dir
#   GPUTEST_DEBUG=1           verbose Mesa loader / EGL messages
#
# Without the microcode, adreno_load_gpu() gives up before powering the GPU, so
# Mesa cannot use freedreno and GBM falls back to llvmpipe: kmscube then only
# exercises the KMS/display path. With it, opening the DRM device powers up the
# GPU (the GPU power-up test). Staged firmware links and the vendor mount are
# removed again at the end; the kernel keeps its own copy once loaded.

SECS=10
case "$1" in ''|*[!0-9]*) ;; *) SECS=$1; shift ;; esac
R=${GPUTEST_DIR:-/tmp/gputest}
CARD=${CARD:-/dev/dri/card1}
LOG=/tmp/gputest-kmscube.log
FWDIR=/lib/firmware
VMNT=/mnt/gputest-vendor
MICROCODE="a530_pm4.fw a530_pfp.fw a540_gpmu.fw2"

MOUNTS= FBCON= FWLINKS= VMOUNTED= ROSET= FIFO= SLEEP_PID=

say() { echo "gputest: $*"; }

# Never print the kernel command line or the serial number.
redact() { sed -e '/[Cc]ommand line/d' -e 's/serialno=[^ ]*/serialno=<redacted>/g'; }

cleanup() {
	trap - EXIT HUP INT TERM
	[ -n "$SLEEP_PID" ] && kill "$SLEEP_PID" 2>/dev/null
	[ -n "$FIFO" ] && rm -f "$FIFO"
	if [ -n "$FBCON" ]; then
		if echo 1 > "$FBCON/bind"; then say "rebound fbcon ($FBCON)"
		else say "WARNING: could not rebind fbcon: echo 1 > $FBCON/bind"; fi
	fi
	for m in $MOUNTS; do
		umount "$m" 2>/dev/null || umount -l "$m" || say "WARNING: could not unmount $m"
	done
	for l in $FWLINKS; do rm -f "$l"; done
	if [ -n "$VMOUNTED" ]; then umount "$VMNT" 2>/dev/null || umount -l "$VMNT"; fi
	[ -n "$ROSET" ] && blockdev --setrw "$ROSET"
	MOUNTS= FBCON= FWLINKS= VMOUNTED= ROSET= FIFO= SLEEP_PID=
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

# Where the kernel would find firmware $1. The microcode is requested as
# qcom/<name>, then <name>; the zap shader by its DTS firmware-name only ($2=flat).
fw_path() {
	for d in $(cat /sys/module/firmware_class/parameters/path 2>/dev/null) $FWDIR; do
		for p in "$d/qcom/$1" "$d/$1"; do
			[ -n "$2" ] && [ "$p" = "$d/qcom/$1" ] && continue
			[ -e "$p" ] && { echo "$p"; return 0; }
		done
	done
	return 1
}

stage_firmware() {
	case "$GPUTEST_FW" in
	vendor)
		vdev=$(readlink -f /dev/disk/by-partlabel/vendor_a 2>/dev/null)
		[ -b "$vdev" ] || { say "vendor_a partition not found"; return 1; }
		mkdir -p "$VMNT"
		if ! mountpoint -q "$VMNT"; then
			# read-only at the block layer too, so nothing can write to it
			if [ "$(blockdev --getro "$vdev")" = 0 ]; then
				blockdev --setro "$vdev" && ROSET=$vdev
			fi
			mount -t ext4 -o ro,noload "$vdev" "$VMNT" ||
				{ say "read-only mount of vendor_a ($vdev) failed"; return 1; }
			VMOUNTED=1
			say "mounted vendor_a ($vdev) read-only at $VMNT"
		fi
		src=$VMNT/firmware ;;
	/*)	src=$GPUTEST_FW ;;
	*)	say "GPUTEST_FW must be 'vendor' or an absolute directory"; return 1 ;;
	esac
	for f in $1; do
		if [ -f "$src/$f" ]; then
			ln -sfn "$src/$f" "$FWDIR/$f" && FWLINKS="$FWLINKS $FWDIR/$f" &&
				say "linked $FWDIR/$f -> $src/$f"
		else
			say "$src/$f not found"
		fi
	done
}

cd /
[ "$(id -u)" = 0 ] || { say "must run as root"; exit 1; }
[ -x "$R/usr/bin/kmscube" ] || { say "$R/usr/bin/kmscube not found; extract gputest.tar.gz to $R"; exit 1; }
if [ ! -c "$CARD" ]; then
	say "$CARD is not a DRM device node; /dev/dri has: $(ls /dev/dri 2>/dev/null | tr '\n' ' ')"
	exit 1
fi
klog_start=$(dmesg | wc -l)

cardname=${CARD##*/}
drv=$(readlink "/sys/class/drm/$cardname/device/driver" 2>/dev/null)
say "kernel $(uname -r), $CARD driver ${drv##*/}, /dev/dri: $(ls /dev/dri | tr '\n' ' ')"
for c in /sys/class/drm/"$cardname"-*; do
	[ -r "$c/status" ] || continue
	say "connector ${c##*/}: $(cat "$c/status"), $(cat "$c/enabled"), first mode $(head -n 1 "$c/modes")"
done

# Adreno firmware
missing=
for f in $MICROCODE; do fw_path "$f" > /dev/null || missing="$missing $f"; done
if [ -n "$missing" ] && [ -n "$GPUTEST_FW" ]; then
	stage_firmware "$missing"
fi
missing=
for f in $MICROCODE a540_zap.mdt; do
	flat=; [ "$f" = a540_zap.mdt ] && flat=1	# zap-shader firmware-name in the DTS
	if p=$(fw_path "$f" $flat); then say "firmware $f: $p"
	else say "firmware $f: MISSING"; missing="$missing $f"; fi
done
if [ -n "$missing" ]; then
	say "-> GPU will not be powered up (missing:$missing); expect llvmpipe, i.e. a KMS-only test."
	say "   GPUTEST_FW=vendor links the microcode from vendor_a (read-only), as Android loads it."
fi

# Free the display from fbcon (vtcon1 on this board; found by name).
for v in /sys/class/vtconsole/vtcon*; do
	[ -r "$v/name" ] || continue
	case "$(cat "$v/name")" in
	*"frame buffer"*)
		if [ "$(cat "$v/bind")" = 1 ]; then
			echo 0 > "$v/bind" && FBCON=$v && say "unbound fbcon: $v ($(cat "$v/name"))"
		fi ;;
	esac
done
[ -n "$FBCON" ] || say "fbcon is not bound to a vtcon; nothing to unbind"

for d in dev proc sys; do
	mkdir -p "$R/$d"
	if mountpoint -q "$R/$d"; then
		say "$R/$d is already a mount point; leaving it alone"
	else
		mount -o bind "/$d" "$R/$d" || { say "bind mount of /$d failed"; exit 1; }
		MOUNTS="$R/$d $MOUNTS"
	fi
done

export MESA_SHADER_CACHE_DISABLE=true
[ -n "$GPUTEST_DEBUG" ] && export EGL_LOG_LEVEL=debug LIBGL_DEBUG=verbose MESA_DEBUG=1

# kmscube stops cleanly ("user interrupted!") once its stdin becomes readable.
# Feed it a FIFO that reaches EOF when the sleep ends; ssh's stdin (often
# /dev/null for non-interactive callers) would stop it after one frame.
FIFO=/tmp/.gputest-stdin.$$
rm -f "$FIFO"
mkfifo "$FIFO" || exit 1
sleep "$SECS" > "$FIFO" &
SLEEP_PID=$!
say "running kmscube for ${SECS}s: chroot $R /usr/bin/kmscube -D $CARD $*"
timeout -s INT -k 5 $((SECS + 30)) chroot "$R" /usr/bin/kmscube -D "$CARD" "$@" \
	< "$FIFO" > "$LOG" 2>&1
rc=$?
cleanup

say "kmscube exit status $rc; output (long lines cut, full log in $LOG):"
cut -c 1-200 "$LOG"
echo
rend=$(sed -n 's/^ *renderer: "\(.*\)"$/\1/p' "$LOG" | head -n 1)
case "$rend" in
"")	say "RESULT: no GLES context; EGL/GBM setup failed (see output above)" ;;
*llvmpipe*|*softpipe*|*swrast*)
	say "RESULT: software rendering ($rend); KMS path only, GPU not used" ;;
FD*|*Adreno*|*freedreno*)
	say "RESULT: GPU rendering with freedreno ($rend)" ;;
*)	say "RESULT: renderer \"$rend\"" ;;
esac
fps=$(grep 'Rendered' "$LOG" | tail -n 1)
[ -n "$fps" ] && say "last frame-rate report: $fps"
grep -q 'user interrupted' "$LOG" && say "kmscube ran until the ${SECS}s timer ended"
if [ "$rc" -gt 128 ] && [ "$rc" -lt 255 ]; then
	say "kmscube was killed by signal $((rc - 128)) (2 or 9: the $((SECS + 30))s safety timeout)"
fi

n=$(( $(dmesg | wc -l) - klog_start ))
{ [ "$n" -gt 0 ] && [ "$n" -le 200 ]; } || n=80
say "kernel log, last $n lines:"
dmesg | tail -n "$n" | redact
exit "$rc"
