# Fedora 44 + Phosh root filesystem for the Essential PH-1 (system_a)

A Fedora 44 aarch64 rootfs with the Phosh mobile shell. It runs on our own
mainline kernel: boot_a holds the kernel, and our initramfs mounts this
partition and `switch_root`s into `/usr/lib/systemd/systemd`. The image holds
no kernel, initramfs, or modules. Everything here was built on the host, and
nothing has been tested on the phone yet.

## Outputs

| File | What |
|------|------|
| `system_a.img`  | raw ext4, label `fedora-mata`, exactly 4294967296 bytes (= system_a, 4096 MiB) |
| `system_a.simg` | the same as an Android sparse image (img2simg), ~1.13 GiB, for `fastboot flash` |
| `verify.txt`    | build-time checks: enabled units, `e2fsck -fn`, sizes, diag-router run |
| `installed-packages.txt` | the full package list (492 packages, NVRA) |

Filesystem: 4 KiB blocks, 262144 inodes, 1 % reserved, default Fedora ext4
features (`metadata_csum`, `orphan_file`, ...). About 1.26 GiB is used (1222 MiB
of files), which leaves about 2.7 GiB free. Inode tables and the journal are
written out in full (`lazy_*_init=0`), so stale data on the partition never gets
interpreted. `e2fsck -fn` reports the image clean.

## Flashing (NOT done; it writes to the phone, so ask first)

system_a belongs to slot A. LineageOS is on slot B, so flashing system_a does
not touch it.

    [host] fastboot flash system_a ~/mata/fedora/system_a.simg

The initramfs has to change before this image can boot (see "Initramfs
requirements").

## Logins

- SSH (key only): `ssh root@172.16.42.1` or `ssh ankur@172.16.42.1`.
  `authorized_keys` is copied from `alpine/root/.ssh/authorized_keys`.
- User `ankur`: uid/gid 1000, in `wheel`. **Password / Phosh unlock PIN:
  `1234`**. It is used for sudo, the tty2 console login, and the Phosh lock
  screen if it ever shows. Password SSH logins are disabled because this PIN
  is trivial. Change it with `passwd`.
- root has no password (locked: `!unprovisioned`).
- A getty runs on tty1 (Fedora default). Phosh runs on tty7; GNOME (GDM autologin) on tty2.
  (No getty on tty2: it took the VT from GDM's autologin session, which then was not the
  active session and had no /dev/snd access, so GNOME showed "Dummy Output".)

## How Phosh starts

Fedora packages Phosh for display managers (gdm, or greetd + phrog). It has
no autologin unit: upstream's `phosh.service` is only in `phosh-devel`. This
image uses:

1. `/etc/systemd/system/phosh.service`, based on upstream 0.57.0
   `data/phosh.service`. It runs `/usr/bin/phosh-session` as `User=ankur` with
   `PAMName=login`, which gives a real logind session through `pam_systemd`, on
   `TTYPath=/dev/tty7`, followed by `chvt 7`. It sets `XDG_CURRENT_DESKTOP=Phosh:GNOME`
   and `XDG_SESSION_TYPE=wayland`. It is enabled as
   `Alias=display-manager.service`, and the default target is
   `graphical.target`. It is ordered after `mata-firmware.service`, so the
   Adreno firmware is reachable when phoc first opens the GPU. Changes from
   upstream: a user name instead of uid 1000, no `capsh`, and no
   `Conflicts=getty@tty1`.
2. `phosh-session` starts phoc with `/etc/phosh/phoc.ini` (DSI-1 `scale = 3`),
   which starts `gnome-session --session=phosh` in the systemd user instance,
   which starts the user unit `mobi.phosh.Shell.service`.
3. The lock screen cannot block (there is no touchscreen or keyboard yet):
   - `/etc/systemd/user/mobi.phosh.Shell.service.d/mata-unlocked.conf` runs
     `/usr/libexec/phosh --unlocked`. Without it, Phosh locks at startup unless
     a display manager set `GDMSESSION=phosh`.
   - `/usr/share/glib-2.0/schemas/90_mata.gschema.override` sets
     `org.gnome.desktop.screensaver lock-enabled=false` and
     gsd-power `sleep-inactive-*-type='nothing'` (no auto-suspend). These keys
     are set both generically and as `:Phosh` overrides, because phosh ships
     its own `00_mobi.Phosh` override. The screen blanks after the default idle
     delay (GNOME 5 min, Phosh 1 min). I checked the result with
     `gsettings` in the chroot.
   - If a lock screen appears anyway, the PIN is `1234`.

To get a greeter later, mask `phosh.service` and use greetd + phrog (both are in
Fedora 44).

## Custom files in the rootfs

Overlay (`overlay/`, copied with `tar --no-overwrite-dir`, owner root):

| Path | Purpose |
|------|---------|
| `/usr/local/sbin/mata-firmware` | Waits for `/dev/disk/by-partlabel/{modem_a,vendor_a,persist}`, runs `blockdev --setro` on each, then mounts modem_a (vfat, `ro`) at /mnt/modem and vendor_a and persist (ext4, `ro,noload`) at /mnt/vendor and /mnt/persist. Fills `/run/mata-fw` with symlinks to every `/mnt/modem/image/*` file and to `/mnt/vendor/firmware/{a530_pm4.fw,a530_pfp.fw,a540_gpmu.fw2}`, then writes `/run/mata-fw` (no newline) to `/sys/module/firmware_class/parameters/path`. It never mounts anything read-write. |
| `/etc/systemd/system/mata-firmware.service` | oneshot unit that runs the script. Wants/After the three partlabel device units. Ordered before pd-mapper, tqftpserv, diag-router, rmtfs, display-manager and phosh. |
| `/etc/systemd/system/diag-router.service` | `/usr/local/bin/diag-router`, After mata-firmware, Before rmtfs, Restart=always. Without it the modem's DOG_HB watchdog kills it about 25 s after boot. |
| `/etc/systemd/system/pd-mapper.service` | `/usr/local/bin/pd-mapper` (Fedora does not package it). Requires/After mata-firmware: it reads the `*.jsn` files through the firmware path. |
| `/etc/systemd/system/tqftpserv.service.d/mata.conf` | Requires/After mata-firmware (serves `wlanmdsp.mbn` and other files from the firmware path). |
| `/etc/systemd/system/rmtfs.service.d/mata.conf` | `ExecStart=/usr/bin/rmtfs -r -P -s`. Requires mata-firmware. Wants and is ordered After diag-router, pd-mapper and tqftpserv. This also covers starts from Fedora's `rmtfs.rules`, which starts the unit when `/dev/qcom_rmtfs_mem*` appears. |
| `/etc/systemd/system/phosh.service` | Phosh autologin for `ankur` on tty7 (see above). |
| `/etc/systemd/user/mobi.phosh.Shell.service.d/mata-unlocked.conf` | `phosh --unlocked`. |
| `/etc/systemd/system-preset/10-mata.preset` | Keeps the units above (and getty@tty1/tty2) enabled if `systemctl preset-all` is ever run, and keeps rmtfs-dir disabled. |
| `/etc/systemd/logind.conf.d/50-mata.conf` | `HandlePowerKey=ignore`, so a power-button press never powers off the phone. Phosh handles the key itself (blank/unblank). |
| `/etc/udev/rules.d/70-mata-persist-mac.rules` + `/usr/local/sbin/mata-persist-mac` | On `add` of `wlan0`, waits up to 30 s for `/mnt/persist/wlan_mac.bin`, parses `Intf0MacAddress=<12 hex>`, and runs `ip link set dev wlan0 address aa:bb:...`; udev only marks the device initialized after RUN finishes, so NetworkManager sees the factory MAC from the start. On `add` of `hci0`, reads the Bluetooth address from `/mnt/persist/bluetooth/.bt_nv.bin` and sets it with `btmgmt public-addr` (the WCN3990 stays unconfigured without one). |
| `/etc/NetworkManager/conf.d/90-mata.conf` | `wifi.scan-rand-mac-address=no` for wlan0, so the factory MAC is kept. |
| `/etc/phosh/phoc.ini` | `[output:DSI-1] scale = 3` (1440x2560 at ~534 ppi gives 480x853 logical). |
| `/usr/share/glib-2.0/schemas/90_mata.gschema.override` | No auto-lock, no auto-blank, no auto-suspend (compiled with `glib-compile-schemas`). |
| `/etc/ssh/sshd_config.d/40-mata.conf` | `PermitRootLogin prohibit-password`, `PasswordAuthentication no`, `KbdInteractiveAuthentication no`. |
| `/etc/selinux/config` | `SELINUX=disabled`. selinux-policy is not installed, and the kernel has no SELinux. |
| `/etc/fstab` | `PARTLABEL=system_a / ext4 defaults,noatime 0 1` |
| `/etc/hostname`, `/etc/locale.conf`, `/etc/vconsole.conf` | `mata`, `LANG=en_US.UTF-8`, `KEYMAP=us` |
| `/etc/rpm/macros.image-language-conf` | `%_install_langs en:en_US:C.UTF-8`, so later `dnf install`s on the phone stay small too. |
| `/mnt/{modem,vendor,persist}` | empty mount points |

Generated by `scripts/03-configure.sh`. These contain secrets, so they are not
kept in the overlay:

| Path | Purpose |
|------|---------|
| `/etc/NetworkManager/system-connections/usb0.nmconnection` (0600) | ethernet on `usb0`, static 172.16.42.1/24, no gateway, never-default, IPv6 off, autoconnect |
| `/etc/NetworkManager/system-connections/<wifi-ssid>.nmconnection` (0600) | WPA-PSK, autoconnect, `cloned-mac-address=preserve`. `psk=` is the 64-hex precomputed PSK, taken only from the `psk=` line of `alpine/etc/wpa_supplicant.conf` (never printed). |
| `/etc/udev/rules.d/86-mata-usb0-nm-managed.rules` | Sets `NM_UNMANAGED=0` for usb0. NetworkManager's `85-nm-unmanaged.rules` ignores USB gadget netdevs (`DEVTYPE=gadget`), so the usb0 profile would otherwise never apply. |
| `/root/.ssh/authorized_keys`, `/home/ankur/.ssh/authorized_keys` | the same key |
| `/usr/lib/firmware/updates/ath10k/WCN3990/hw1.0/{board-2.bin,firmware-5.bin}` | Uncompressed copies of Fedora's `.xz` files. The kernel has no `CONFIG_FW_LOADER_COMPRESS`, and `/lib/firmware/updates` is searched first. `regulatory.db` is already uncompressed. |
| `/usr/local/bin/diag-router`, `/usr/local/bin/pd-mapper` | Built from the local checkouts `build/alpine-dev/root/diag` (23c12c1) and `build/alpine-dev/root/pd-mapper` (5ecd2fe) for glibc in `buildroot/`. Commits are recorded in `/usr/local/share/mata/tools-source-versions`. |
| `/etc/localtime` | → `America/Los_Angeles` |
| `/etc/machine-id` | Empty. systemd generates the ID on first boot and commits it once root is rw. An empty file does not count as "first boot", so no preset-all runs. |
| `/etc/systemd/system/...` symlinks | Enabled: mata-firmware, diag-router, pd-mapper, tqftpserv, rmtfs, sshd, NetworkManager, phosh (as display-manager). Default target graphical.target. Masked: systemd-firstboot (everything is pre-seeded, so it can never prompt) and rmtfs-dir (it would run a second, read-write rmtfs). |

## Packages

The list is in `packages.txt`. It was installed with `dnf5 --installroot
--forcearch=aarch64 --releasever=44`, with weak deps off, `tsflags=nodocs`,
English-only langs, and `kernel*`, `selinux-policy*`, `linux-firmware`,
ModemManager and plymouth excluded. That gives 492 packages.

- Base: systemd (+udev, pam), util-linux, e2fsprogs, dosfstools, shadow-utils,
  passwd, sudo, dbus-broker, polkit, coreutils and friends, procps-ng, psmisc,
  less, vim-minimal, htop, usbutils, iproute, iputils, iw, NetworkManager (+wifi),
  wpa_supplicant, openssh-server/clients, glibc-langpack-en, tzdata, kbd (for
  `chvt`), chrony (NTP: the PMIC RTC is not settable), dnf5, rootfiles.
- Shell: phosh 0.57.0, phoc 0.57.0, stevia (OSK), gnome-console, Mesa 26.2.3
  (dri drivers incl. freedreno, EGL, GBM, GLES), dconf,
  gsettings-desktop-schemas, adwaita icons and fonts, upower.
- Qualcomm: qrtr, qrtr-libs, rmtfs 1.3, tqftpserv 1.2. pd-mapper and
  diag-router are built from source (see above).
- Firmware: atheros-firmware (only the two decompressed ath10k WCN3990 files are
  usable, see above) and wireless-regdb.
- Heavy hard dependencies of phosh/gnome-session/gnome-settings-daemon (no weak
  deps): llvm-libs (Mesa), two WebKitGTK builds (evolution-data-server),
  ghostscript libs (evince document libs used by a phosh plugin), python3,
  geoclue2, iio-sensor-proxy.

## Decisions and deviations

- **squeekboard is not in Fedora 44** (nor in 45 or rawhide). I used **stevia**
  (`phosh-osk-stevia`) instead. It is Fedora's provider of phosh's required
  `phosh-osk`.
- **pd-mapper is not packaged in Fedora**, so it is built from the same local
  checkout the Alpine initramfs uses, and the unit is ours.
- **rmtfs**: Fedora's rmtfs 1.3 is used as requested. The Alpine initramfs
  binary (`build/alpine-dev/root/rmtfs`, v1.3) carries an uncommitted local patch that
  also serves `modem_fsg_oem_1/2` from `fsg`. CLAUDE.md lists fsg_oem as ruled
  out for the modem crash, so I left the patch out. If the modem misbehaves
  only under Fedora, build that patched rmtfs the same way as pd-mapper and point
  the drop-in's ExecStart at it.
- Fedora's firmware is xz-compressed and this kernel cannot load compressed
  firmware. Only the two ath10k files are decompressed. Turning on
  `CONFIG_FW_LOADER_COMPRESS_XZ` (and `_ZSTD`) in the kernel would make all of
  `/lib/firmware` usable.
- The build tree sits on the host's SELinux-labeled disk, so `mke2fs -d`
  copies `security.selinux` labels into the image. `scripts/04-image.sh` strips
  them all with debugfs and keeps the 5 file capabilities (arping, clockdiff,
  newuidmap, newgidmap, gst-ptp-helper).
- qemu-user limits during the build:
  - `systemd-hwdb update` and `journalctl --update-catalog` fail in the chroot.
    I removed `/etc/udev/hwdb.bin` and the catalog DB, and removed
    `/etc/.updated` and `/var/.updated`. On first boot, `systemd-hwdb-update` (ordered
    before udevd), `ldconfig` and `systemd-journal-catalog-update` rebuild them,
    which adds a few seconds once.
  - `useradd` could not copy `/etc/skel`, so it is copied from the container side.
  - Scriptlets created a regular file `/dev/null`. It is deleted, because
    devtmpfs is mounted over /dev at boot anyway.
- `systemd-pstore.service` is enabled (Fedora default). On every boot it
  **moves** ramoops records from /sys/fs/pstore to `/var/lib/systemd/pstore/`.
  After a crash, look there instead of mounting pstore by hand.
- systemd-oomd is enabled but is skipped by its conditions (the kernel has no
  PSI). systemd-homed is enabled but idle (no homed users).

## Initramfs requirements (not done here: the initramfs is outside this directory)

The current `alpine/init` does everything itself. To boot this image it should
instead:

1. Set up the USB gadget as today (configfs; usb0 survives `switch_root`, and
   NetworkManager takes it over with the same 172.16.42.1/24).
2. Mount `/dev/disk/by-partlabel/system_a` (create the partlabel links as
   today) at e.g. /newroot, read-only so that systemd-fsck-root can run.
   `systemd-remount-fs` remounts it rw from fstab.
3. **Not** start dropbear, pd-mapper, tqftpserv, diag-router or rmtfs, and
   not mount modem/vendor/persist. (Or kill and unmount them all before
   switching: sshd needs port 22, and a second rmtfs/diag-router would
   conflict.) The Fedora units do all of this.
4. `mount --move` /dev, /proc and /sys into /newroot (optional, systemd
   mounts them otherwise), then `exec switch_root /newroot /usr/lib/systemd/systemd`.

The ABL-appended `root=/dev/dm-0 skip_initramfs` is ignored by systemd outside
an initrd. ADSP and SLPI still fail their auto-boot at probe time (the firmware
is not reachable that early), the same as with the Alpine initramfs. Start them
by hand if needed: `echo start > /sys/class/remoteproc/remoteprocN/state`.
IPA is not bound, and ModemManager is not installed.

## Rebuild

    [host]      podman start mata-build
    [container] podman exec mata-build bash /work/fedora/build.sh

Steps (in `scripts/`, sharing `common.sh`):

1. `01-rootfs.sh`: dnf5 installroot. A no-op if everything is already installed.
   For a clean rebuild: `podman exec mata-build rm -rf /work/fedora/rootfs`.
2. `02-build-tools.sh`: creates `buildroot/` once (gcc, make, systemd-devel,
   qrtr-devel, xz-devel), builds diag-router and pd-mapper under qemu, and
   installs them into the rootfs.
3. `03-configure.sh`: overlay, user, keys, NM keyfiles, firmware, units, schemas.
4. `04-image.sh`: `mkfs.ext4 -d` into a 4294967296-byte file, strips SELinux
   labels, runs `e2fsck -fn`, then `img2simg`.
5. `05-verify.sh`: writes `verify.txt` and `installed-packages.txt`.

Host tools installed into the `mata-build` container: e2fsprogs and rsync.
qemu-aarch64-static comes from the host's binfmt registration (F flag).
`cache/` holds the dnf caches, Fedora source RPMs used for research
(phosh, rmtfs, tqftpserv, qrtr) and build logs.

## Not done or unverified (all of these need the phone)

- Nothing has been booted. Untested: switch_root into systemd, the Phosh
  session (logind seat on tty7, phoc on the msm DRM device), GPU firmware
  loading through `/run/mata-fw`, the modem/Wi-Fi chain under systemd, the
  wlan0 MAC rule, NetworkManager taking over usb0, and chrony.
- The initramfs changes above, and flashing system_a (ask before writing to
  the phone).
- If phoc picks the wrong DRM device, set `WLR_DRM_DEVICES=/dev/dri/cardN` in
  a `phosh.service` drop-in.
