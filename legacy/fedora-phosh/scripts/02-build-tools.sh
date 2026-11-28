#!/bin/bash
# Build diag-router and pd-mapper for Fedora aarch64/glibc in a throwaway
# installroot ($BUILDROOT, run under qemu-user via chroot) and install the
# binaries into $ROOT/usr/local/bin. Neither tool is packaged by Fedora.
#   diag-router: /work/build/alpine-dev/root/diag     (linux-msm/diag, local checkout)
#   pd-mapper:   /work/build/alpine-dev/root/pd-mapper (linux-msm/pd-mapper, local checkout)
. "$(dirname "$0")/common.sh"

if [ ! -x "$BUILDROOT/usr/bin/gcc" ]; then
    log "creating build root $BUILDROOT"
    mkdir -p "$BUILDROOT"
    "${DNF[@]}" --setopt=cachedir="$CACHE/dnf-build" --installroot="$BUILDROOT" \
        install gcc make binutils glibc-devel systemd-devel qrtr-devel xz-devel coreutils sed
    find "$BUILDROOT/dev" -mindepth 1 -maxdepth 1 ! -type d -delete || true
fi

log "copying sources"
mkdir -p "$BUILDROOT/src"
rsync -a --delete --exclude='*.o' --exclude=.git \
    --exclude=/diag-router --exclude=/send_data /work/build/alpine-dev/root/diag/ "$BUILDROOT/src/diag/"
rsync -a --delete --exclude='*.o' --exclude=.git \
    --exclude=/pd-mapper /work/build/alpine-dev/root/pd-mapper/ "$BUILDROOT/src/pd-mapper/"
git -C /work/build/alpine-dev/root/diag log -1 --format='diag %H %s' > "$BUILDROOT/src/VERSIONS" 2>/dev/null || true
git -C /work/build/alpine-dev/root/pd-mapper log -1 --format='pd-mapper %H %s' >> "$BUILDROOT/src/VERSIONS" 2>/dev/null || true

log "building diag-router"
in_buildroot sh -c 'cd /src/diag && make clean >/dev/null && make -j"$(nproc)" diag-router'
log "building pd-mapper"
in_buildroot sh -c 'cd /src/pd-mapper && make clean >/dev/null && make -j"$(nproc)"'

in_buildroot strip /src/diag/diag-router /src/pd-mapper/pd-mapper
install -D -m 755 "$BUILDROOT/src/diag/diag-router" "$ROOT/usr/local/bin/diag-router"
install -D -m 755 "$BUILDROOT/src/pd-mapper/pd-mapper" "$ROOT/usr/local/bin/pd-mapper"
mkdir -p "$ROOT/usr/local/share/mata"
cp "$BUILDROOT/src/VERSIONS" "$ROOT/usr/local/share/mata/tools-source-versions"
file "$ROOT/usr/local/bin/diag-router" "$ROOT/usr/local/bin/pd-mapper"
