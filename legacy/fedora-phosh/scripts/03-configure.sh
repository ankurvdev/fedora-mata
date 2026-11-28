#!/bin/bash
# Configure the installed rootfs for the Essential PH-1: overlay files, user,
# secrets (Wi-Fi PSK, SSH key) taken from the Alpine initramfs config,
# firmware decompression, enabled units.
. "$(dirname "$0")/common.sh"

ALPINE=/work/build/alpine
USER_NAME=ankur
USER_UID=1000
USER_PIN=1234     # password = Phosh unlock PIN (sudo, console login); SSH is key-only

log "copying overlay"
# tar --no-overwrite-dir: keep mode/owner of existing dirs (e.g. /usr is 0555).
tar -C "$TOP/overlay" --owner=0 --group=0 -cf - . | tar -C "$ROOT" --no-overwrite-dir -xf -
chmod 755 "$ROOT"/usr/local/sbin/mata-*

log "hostname / locale / timezone / machine-id"
ln -sfn ../usr/share/zoneinfo/America/Los_Angeles "$ROOT/etc/localtime"
# Empty machine-id: systemd generates one on first boot (and commits it, root is rw).
: > "$ROOT/etc/machine-id"
chmod 444 "$ROOT/etc/machine-id"
rm -f "$ROOT/var/lib/systemd/random-seed" "$ROOT"/etc/ssh/ssh_host_*

log "user $USER_NAME"
if ! grep -q "^$USER_NAME:" "$ROOT/etc/passwd"; then
    # useradd's /etc/skel copy fails under qemu-user ("Bad file descriptor"),
    # so the skeleton is copied from the container side below.
    in_root useradd -m -u "$USER_UID" -U -G wheel -c "Ankur" -s /bin/bash "$USER_NAME" || true
fi
if [ ! -s "$ROOT/home/$USER_NAME/.bashrc" ]; then
    cp -a --no-preserve=ownership "$ROOT/etc/skel/." "$ROOT/home/$USER_NAME/"
    chown -R "$USER_UID:$USER_UID" "$ROOT/home/$USER_NAME"
    chmod 700 "$ROOT/home/$USER_NAME"
fi
echo "$USER_NAME:$USER_PIN" | in_root chpasswd
# root stays without a password (locked): log in with the SSH key or sudo.

log "SSH keys"
install -d -m 700 "$ROOT/root/.ssh"
install -m 600 "$ALPINE/root/.ssh/authorized_keys" "$ROOT/root/.ssh/authorized_keys"
install -d -m 700 -o "$USER_UID" -g "$USER_UID" "$ROOT/home/$USER_NAME/.ssh"
install -m 600 -o "$USER_UID" -g "$USER_UID" "$ALPINE/root/.ssh/authorized_keys" \
    "$ROOT/home/$USER_NAME/.ssh/authorized_keys"

log "NetworkManager keyfiles"
NMDIR=$ROOT/etc/NetworkManager/system-connections
install -d -m 700 "$NMDIR"
uuid_of() { # stable UUID per connection name, so rebuilds don't churn
    printf '%s' "$1" | sha256sum | sed -E 's/^(.{8})(.{4}).(.{3}).(.{3})(.{12}).*/\1-\2-4\3-8\4-\5/'
}
umask 077
cat > "$NMDIR/usb0.nmconnection" <<EOF
# USB gadget network (NCM function set up by the initramfs, survives switch_root).
[connection]
id=usb0
uuid=$(uuid_of usb0)
type=ethernet
interface-name=usb0
autoconnect=true

[ethernet]

[ipv4]
method=manual
address1=172.16.42.1/24
never-default=true

[ipv6]
method=disabled
EOF
# Only the precomputed 64-hex PSK is used; it is never printed.
PSK=$(sed -n 's/^[[:space:]]*psk=\([0-9a-fA-F]\{64\}\)[[:space:]]*$/\1/p' "$ALPINE/etc/wpa_supplicant.conf" | head -n 1)
if [ ${#PSK} -ne 64 ]; then
    echo "no 64-hex psk= line in $ALPINE/etc/wpa_supplicant.conf" >&2
    exit 1
fi
cat > "$NMDIR/<wifi-ssid>.nmconnection" <<EOF
[connection]
id=<wifi-ssid>
uuid=$(uuid_of <wifi-ssid>)
type=wifi
autoconnect=true

[wifi]
mode=infrastructure
ssid=<wifi-ssid>
cloned-mac-address=preserve

[wifi-security]
key-mgmt=wpa-psk
psk=$PSK

[ipv4]
method=auto

[ipv6]
method=auto
addr-gen-mode=stable-privacy
EOF
unset PSK
umask 022
chown 0:0 "$NMDIR"/*.nmconnection
chmod 600 "$NMDIR"/*.nmconnection

log "USB gadget: let NetworkManager manage usb0"
# 85-nm-unmanaged.rules marks USB gadget netdevs (DEVTYPE=gadget) unmanaged.
cat > "$ROOT/etc/udev/rules.d/86-mata-usb0-nm-managed.rules" <<'EOF'
# Essential PH-1: NetworkManager's 85-nm-unmanaged.rules ignores USB gadget
# interfaces; manage usb0 so the "usb0" keyfile (172.16.42.1/24) applies.
SUBSYSTEM=="net", ACTION=="add|change|move", KERNEL=="usb0", ENV{DEVTYPE}=="gadget", ENV{NM_UNMANAGED}="0"
EOF

log "firmware: uncompressed copies (kernel has no FW_LOADER_COMPRESS)"
# Fedora ships linux-firmware files xz-compressed; this kernel cannot load
# those. /lib/firmware/updates is searched before /lib/firmware.
UPD=$ROOT/usr/lib/firmware/updates/ath10k/WCN3990/hw1.0
install -d "$UPD"
for f in board-2.bin firmware-5.bin; do
    xz -dc "$ROOT/usr/lib/firmware/ath10k/WCN3990/hw1.0/$f.xz" > "$UPD/$f"
done
chmod 644 "$UPD"/*

log "systemd units"
in_root systemctl enable mata-firmware.service diag-router.service pd-mapper.service \
    tqftpserv.service rmtfs.service sshd.service NetworkManager.service \
    phosh.service
in_root systemctl set-default graphical.target
# All first-boot settings are pre-seeded; never prompt on the console.
in_root systemctl mask systemd-firstboot.service
# rmtfs-dir.service would run a second, read-write rmtfs.
in_root systemctl mask rmtfs-dir.service

log "GSettings overrides (catalog and hwdb are built on first boot)"
in_root glib-compile-schemas /usr/share/glib-2.0/schemas
# journalctl --update-catalog also fails under qemu-user; systemd-journal-catalog-update.service
# rebuilds the catalog on first boot (ConditionNeedsUpdate=/var).
rm -f "$ROOT/var/lib/systemd/catalog/database"
# systemd-hwdb cannot build hwdb.bin under qemu-user (ENOSYS, or an empty
# 105-byte database). Leave it out: systemd-hwdb-update.service builds it on
# first boot (ConditionNeedsUpdate=/etc; ordered before systemd-udevd).
rm -f "$ROOT/etc/udev/hwdb.bin"

log "cleanup"
find "$ROOT/dev" -mindepth 1 -maxdepth 1 ! -type d -delete || true
rm -rf "$ROOT"/var/cache/dnf/* "$ROOT"/var/cache/libdnf5/* "$ROOT"/var/log/dnf5.log* "$ROOT"/tmp/* "$ROOT"/var/tmp/*
# Make sure first boot runs ldconfig/hwdb/catalog updates (ConditionNeedsUpdate=/etc).
rm -f "$ROOT/etc/.updated" "$ROOT/var/.updated"
