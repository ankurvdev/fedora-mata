#!/bin/bash
# Build the Fedora/Phosh system_a image for the Essential PH-1.
# Run on the host:  podman start mata-build; podman exec mata-build bash /work/fedora/build.sh
# Steps can also be run one by one (scripts/0N-*.sh). A clean rebuild:
#   podman exec mata-build rm -rf /work/fedora/rootfs     (buildroot and cache can stay)
set -euo pipefail
S=/work/fedora/scripts
bash $S/01-rootfs.sh        # dnf5 --installroot (skipped by dnf if already installed)
bash $S/02-build-tools.sh   # diag-router + pd-mapper -> /usr/local/bin
bash $S/03-configure.sh     # overlay, user, keys, NM keyfiles, firmware, units
bash $S/04-image.sh         # system_a.img (4096 MiB ext4) + system_a.simg
bash $S/05-verify.sh        # verify.txt, installed-packages.txt
