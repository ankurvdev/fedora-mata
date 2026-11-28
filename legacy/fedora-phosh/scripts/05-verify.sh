#!/bin/bash
# Sanity checks; writes $TOP/verify.txt and $TOP/installed-packages.txt.
. "$(dirname "$0")/common.sh"
QEMU_NOISE='/proc/ is not mounted|invocation environment|mileage may vary'
{
    echo "# Fedora $RELEASEVER aarch64 rootfs for the Essential PH-1 ($(date -u +%Y-%m-%dT%H:%MZ))"
    echo "packages: $(rpm --root="$ROOT" -qa | wc -l)"
    echo "rootfs installed size: $(du -sx --block-size=1M "$ROOT" | cut -f1) MiB ($(du -sx -b "$ROOT" | cut -f1) bytes apparent)"
    echo "image: $(stat -c %s "$IMG") bytes ($IMG_SIZE allowed)"
    echo "sparse image: $(stat -c %s "$SIMG") bytes"
    echo
    echo "## default target: $(in_root systemctl get-default 2>&1 | grep -v -E "$QEMU_NOISE")"
    echo "## enabled system units"
    in_root systemctl list-unit-files --state=enabled --no-pager 2>&1 | grep -v -E "$QEMU_NOISE"
    echo "## masked"
    in_root systemctl list-unit-files --state=masked --no-pager --no-legend 2>&1 | grep -v -E "$QEMU_NOISE"
    echo "## enabled user units (global)"
    in_root systemctl --global list-unit-files --state=enabled --no-pager --no-legend 2>&1 | grep -v -E "$QEMU_NOISE"
    echo
    echo "## e2fsck -fn"
    e2fsck -fn "$IMG" 2>&1
    echo
    echo "## /usr/local/bin/diag-router -h (exits 1 after printing usage)"
    rc=0; in_root /usr/local/bin/diag-router -h 2>&1 || rc=$?; echo "exit status $rc"
    echo "## ldd diag-router pd-mapper"
    in_root ldd /usr/local/bin/diag-router /usr/local/bin/pd-mapper 2>&1
    echo "## tool sources"
    cat "$ROOT/usr/local/share/mata/tools-source-versions"
} > "$TOP/verify.txt"
rpm --root="$ROOT" -qa --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}\n' | sort > "$TOP/installed-packages.txt"
cat "$TOP/verify.txt"
