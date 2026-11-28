#!/bin/bash
# Pack $ROOT into a raw ext4 image exactly the size of system_a (4096 MiB),
# then make a sparse copy for fastboot.
. "$(dirname "$0")/common.sh"

log "creating $IMG ($IMG_SIZE bytes, label $IMG_LABEL)"
rm -f "$IMG" "$SIMG"
truncate -s "$IMG_SIZE" "$IMG"
# lazy_*_init=0: inode tables and journal are written out in full, so stale
# data already on the partition (blocks a sparse flash skips) is never parsed.
mkfs.ext4 -F -q -L "$IMG_LABEL" -b 4096 -m 1 \
    -E lazy_itable_init=0,lazy_journal_init=0,root_owner=0:0 \
    -d "$ROOT" "$IMG"

# The build tree lives on the host's SELinux-labeled disk, so every file has a
# host security.selinux label that mke2fs -d copies into the image. Strip them
# (the target kernel has no SELinux; the rootfs is unlabeled by design).
# File capabilities (security.capability) are kept.
log "removing host SELinux labels from the image"
python3 - "$ROOT" > "$CACHE/ea-rm.debugfs" <<'EOF'
import os, sys
root = sys.argv[1]
def emit(p):
    rel = p[len(root):] or "/"
    try:
        if "security.selinux" in os.listxattr(p, follow_symlinks=False):
            if '"' in rel:
                print("skipping path with a quote: %r" % rel, file=sys.stderr)
                return
            print('ea_rm "%s" security.selinux' % rel)
    except OSError:
        pass
emit(root)
for dp, dns, fns in os.walk(root):
    for n in dns + fns:
        emit(os.path.join(dp, n))
EOF
echo "$(wc -l < "$CACHE/ea-rm.debugfs") labels to remove"
debugfs -w -f "$CACHE/ea-rm.debugfs" "$IMG" > "$CACHE/ea-rm.log" 2>&1
grep -v -E '^debugfs [0-9.]+|^debugfs: ea_rm' "$CACHE/ea-rm.log" | head -20 || true

log "fsck"
e2fsck -fn "$IMG"

log "sparse image"
img2simg "$IMG" "$SIMG"
ls -l "$IMG" "$SIMG"
