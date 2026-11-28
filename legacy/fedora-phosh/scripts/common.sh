# Shared settings for the Fedora rootfs build. Sourced by the other scripts.
# Everything runs as root inside the podman container `mata-build`, where host
# ~/mata is /work. aarch64 binaries run through the host's qemu-aarch64-static
# binfmt handler (registered with the F flag, so chroot works in the container).

set -euo pipefail

TOP=/work/fedora
ROOT=$TOP/rootfs            # target root filesystem
BUILDROOT=$TOP/buildroot    # throwaway aarch64 root with gcc etc.
CACHE=$TOP/cache
RELEASEVER=${RELEASEVER:-44}
IMG=$TOP/system_a.img
SIMG=$TOP/system_a.simg
IMG_SIZE=4294967296         # system_a partition: 4096 MiB
IMG_LABEL=fedora-mata

# rpm reads ~/.rpmmacros: use it to keep only English translations/locales
# (smaller image) without touching the container's /etc/rpm.
export HOME=$CACHE/rpmhome
mkdir -p "$HOME"
printf '%%_install_langs en:en_US:C.UTF-8\n' > "$HOME/.rpmmacros"

DNF=(dnf5 -y --forcearch=aarch64 --releasever="$RELEASEVER" --use-host-config
     --setopt=install_weak_deps=False
     --setopt=tsflags=nodocs,nocontexts
     --setopt=keepcache=True
     --setopt=cachedir="$CACHE/dnf-root")

in_root() { chroot "$ROOT" /usr/bin/env -i PATH=/usr/sbin:/usr/bin HOME=/root LANG=C.UTF-8 "$@"; }
in_buildroot() { chroot "$BUILDROOT" /usr/bin/env -i PATH=/usr/sbin:/usr/bin HOME=/root LANG=C.UTF-8 "$@"; }
log() { printf '\n=== %s\n' "$*"; }
