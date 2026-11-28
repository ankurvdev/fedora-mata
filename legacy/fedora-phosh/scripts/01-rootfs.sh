#!/bin/bash
# Install the Fedora aarch64 package set into $ROOT.
. "$(dirname "$0")/common.sh"

PKGS=$(sed 's/#.*//' "$TOP/packages.txt" | tr -s ' \n' ' ')

log "installing $(echo $PKGS | wc -w) packages into $ROOT (Fedora $RELEASEVER aarch64)"
mkdir -p "$ROOT"
"${DNF[@]}" --installroot="$ROOT" \
    --exclude='kernel*' --exclude='selinux-policy*' --exclude=linux-firmware \
    --exclude=ModemManager --exclude=plymouth \
    install $PKGS

# Scriptlets that redirect to /dev/null create regular files in $ROOT/dev
# (there is no devtmpfs here and the rootless container cannot mknod/mount).
# devtmpfs is mounted over /dev at boot anyway; keep the directory empty.
find "$ROOT/dev" -mindepth 1 -maxdepth 1 ! -type d -print -delete || true
