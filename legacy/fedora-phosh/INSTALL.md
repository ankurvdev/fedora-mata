# Installing Fedora on the Essential PH-1

Prerequisites: bootloader unlocked, phone in fastboot mode (Volume Down + Power) and listed by
`fastboot devices`. All commands run on a Fedora PC unless marked **[phone]**.

Untested so far: booting without an initramfs (`mata_defconfig`), GPU microcode from
`qcom-firmware`, MAC addresses set with `.link`/btmgmt (step 10). Everything else matches the
system running on the phone.

## 1. Settings

Press Enter to keep a default. Run everything below in the same shell. The work directory
gets `linux/` (kernel), `rootfs/` (Fedora root) and the images; put a copy of this
repository in it as `mata/`.

```
ask() { read -r -e -p "$2: " -i "$3" "$1"; }
ask W    "Work directory"             "$HOME/ph1"
ask NAME "User name"                  "user"
ask PIN  "User password / screen PIN" "1234"
ask SSID "Wi-Fi network name"         ""
ask PSK  "Wi-Fi password"             ""
ask KEY  "SSH public key file"        "$HOME/.ssh/id_ed25519.pub"
```

## 2. Host packages

```
sudo dnf install git make gcc bc flex bison openssl-devel elfutils-libelf-devel \
  gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu qemu-user-static android-tools e2fsprogs
sudo systemctl restart systemd-binfmt
```

## 3. Kernel and boot image

```
git clone -b mata-v7.3 https://github.com/ankurvdev/linux $W/linux
cd $W/linux
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- mata_defconfig
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j$(nproc) Image.gz dtbs
cat arch/arm64/boot/Image.gz arch/arm64/boot/dts/qcom/msm8998-essential-mata.dtb > $W/Image.gz-dtb
mkbootimg --header_version 0 --pagesize 4096 --base 0 --kernel_offset 0x8000 \
  --ramdisk_offset 0x01000000 --tags_offset 0x100 --kernel $W/Image.gz-dtb -o $W/boot.img
```

## 4. Install Fedora into $W/rootfs

```
sudo mkdir -p $W/rootfs
sudo dnf --installroot=$W/rootfs --forcearch=aarch64 --releasever=44 --use-host-config -y \
  install @workstation-product-environment
sudo dnf --installroot=$W/rootfs --forcearch=aarch64 --releasever=44 --use-host-config -y install \
  rmtfs tqftpserv qrtr libqmi-utils fastrpc ModemManager NetworkManager-wwan bluez \
  atheros-firmware qcom-firmware gcc make systemd-devel qrtr-devel xz-devel
```

## 5. pd-mapper and diag-router (needed by the modem; not packaged by Fedora)

```
sudo git clone https://github.com/linux-msm/pd-mapper $W/rootfs/root/pd-mapper
sudo git clone https://github.com/linux-msm/diag $W/rootfs/root/diag
sudo git -C $W/rootfs/root/diag apply $W/mata/notes/diag-router-fixes.patch
sudo chroot $W/rootfs make -C /root/pd-mapper
sudo chroot $W/rootfs make -C /root/diag diag-router
sudo install -m755 $W/rootfs/root/pd-mapper/pd-mapper $W/rootfs/root/diag/diag-router $W/rootfs/usr/local/bin/
```

## 6. System configuration

```
sudo mkdir -p $W/rootfs/mnt/modem $W/rootfs/mnt/vendor $W/rootfs/mnt/persist $W/rootfs/etc/systemd/system/rmtfs.service.d

sudo tee $W/rootfs/etc/fstab <<'EOF'
PARTLABEL=userdata  /             ext4  defaults,noatime  0 1
PARTLABEL=modem_a   /mnt/modem    vfat  ro                0 0
PARTLABEL=vendor_a  /mnt/vendor   ext4  ro,noload         0 0
PARTLABEL=persist   /mnt/persist  ext4  ro,noload         0 0
EOF

echo mata | sudo tee $W/rootfs/etc/hostname
sudo sed -i 's/^SELINUX=.*/SELINUX=disabled/' $W/rootfs/etc/selinux/config

# keep UFS out of runtime suspend (it failed under load)
sudo tee $W/rootfs/etc/udev/rules.d/60-ufs.rules <<'EOF'
ACTION=="add|change", SUBSYSTEM=="scsi", KERNEL=="*:49488", ATTR{power/control}="on"
EOF

# CPU frequency floor (lower frequencies reset the phone or disturb the modem)
sudo tee $W/rootfs/etc/tmpfiles.d/cpufreq-floor.conf <<'EOF'
w- /sys/devices/system/cpu/cpufreq/policy0/scaling_min_freq - - - - 1670400
w- /sys/devices/system/cpu/cpufreq/policy4/scaling_min_freq - - - - 1804800
EOF

sudo tee $W/rootfs/etc/systemd/system/pd-mapper.service <<'EOF'
[Unit]
Description=Qualcomm PD mapper
After=local-fs.target
[Service]
ExecStart=/usr/local/bin/pd-mapper
Restart=always
[Install]
WantedBy=multi-user.target
EOF

sudo tee $W/rootfs/etc/systemd/system/diag-router.service <<'EOF'
[Unit]
Description=Qualcomm DIAG router
After=local-fs.target
Before=rmtfs.service
[Service]
ExecStart=/usr/local/bin/diag-router
Restart=always
[Install]
WantedBy=multi-user.target
EOF

sudo tee $W/rootfs/etc/systemd/system/rmtfs.service.d/override.conf <<'EOF'
[Unit]
Wants=diag-router.service pd-mapper.service tqftpserv.service
After=diag-router.service pd-mapper.service tqftpserv.service ipa-bind.service local-fs.target
[Service]
ExecStart=
ExecStart=/usr/bin/rmtfs -r -P -s
KillSignal=SIGKILL
EOF

sudo tee $W/rootfs/etc/systemd/system/ipa-bind.service <<'EOF'
[Unit]
Description=Bind IPA (mobile data) after its firmware is mounted
After=local-fs.target
[Service]
Type=oneshot
ExecStart=/bin/sh -c 'echo 1e40000.ipa > /sys/bus/platform/drivers/ipa/bind'
[Install]
WantedBy=multi-user.target
EOF

sudo tee $W/rootfs/etc/systemd/system/adsp.service <<'EOF'
[Unit]
Description=Start the audio DSP
Wants=pd-mapper.service
After=local-fs.target pd-mapper.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'for r in /sys/class/remoteproc/*; do [ "$(cat $r/name)" = adsp ] && echo start > $r/state; done; true'
[Install]
WantedBy=multi-user.target
EOF

sudo tee $W/rootfs/etc/systemd/system/gps-unlock.service <<'EOF'
[Unit]
Description=Unlock the modem GPS engine
After=rmtfs.service
[Service]
Type=oneshot
ExecStart=/usr/bin/qmicli -d qrtr://0 --loc-set-engine-lock=none
Restart=on-failure
RestartSec=10
[Install]
WantedBy=multi-user.target
EOF
```

## 7. Touchscreen and audio (files from this repository)

```
sudo install -m755 $W/mata/fedora/overlay/usr/local/sbin/mata-touchd $W/rootfs/usr/local/sbin/
sudo tee $W/rootfs/etc/systemd/system/mata-touchd.service <<'EOF'
[Unit]
Description=Touchscreen (SLPI FastRPC to uinput)
After=local-fs.target
Before=display-manager.service
[Service]
ExecStartPre=/bin/sh -c 'for r in /sys/class/remoteproc/*; do [ "$(cat $r/name)" = slpi ] && [ "$(cat $r/state)" != running ] && echo start > $r/state; done; sleep 2'
Environment=ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp
ExecStart=/usr/local/sbin/mata-touchd
CPUSchedulingPolicy=fifo
CPUSchedulingPriority=1
Restart=on-failure
RestartSec=1
[Install]
WantedBy=graphical.target
EOF

sudo cp -r $W/mata/fedora/overlay/usr/share/alsa/ucm2/. $W/rootfs/usr/share/alsa/ucm2/
sudo mkdir -p $W/rootfs/etc/wireplumber/wireplumber.conf.d
sudo cp $W/mata/fedora/overlay/etc/wireplumber/wireplumber.conf.d/*.conf $W/rootfs/etc/wireplumber/wireplumber.conf.d/
```

## 8. User, SSH, Wi-Fi, services

```
sudo chroot $W/rootfs useradd -m -G wheel $NAME
echo "$NAME:$PIN" | sudo chroot $W/rootfs chpasswd
sudo install -d -m700 $W/rootfs/root/.ssh
sudo install -m600 $KEY $W/rootfs/root/.ssh/authorized_keys
sudo install -d -m700 -o 1000 -g 1000 $W/rootfs/home/$NAME/.ssh
sudo install -m600 -o 1000 -g 1000 $KEY $W/rootfs/home/$NAME/.ssh/authorized_keys

sudo tee $W/rootfs/etc/gdm/custom.conf <<EOF
[daemon]
AutomaticLoginEnable=True
AutomaticLogin=$NAME
EOF

sudo tee $W/rootfs/etc/NetworkManager/system-connections/wifi.nmconnection <<EOF
[connection]
id=wifi
type=wifi
[wifi]
ssid=$SSID
cloned-mac-address=preserve
[wifi-security]
key-mgmt=wpa-psk
psk=$PSK
[ipv4]
method=auto
EOF
sudo chmod 600 $W/rootfs/etc/NetworkManager/system-connections/wifi.nmconnection

sudo chroot $W/rootfs systemctl enable pd-mapper diag-router tqftpserv rmtfs ipa-bind adsp \
  gps-unlock mata-touchd sshd NetworkManager ModemManager bluetooth gdm
sudo chroot $W/rootfs systemctl set-default graphical.target
```

## 9. Flash

Erases the phone's userdata partition.

```
truncate -s 16G $W/rootfs.img
sudo mkfs.ext4 -L fedora-mata -d $W/rootfs $W/rootfs.img
img2simg $W/rootfs.img $W/rootfs.simg
fastboot flash userdata $W/rootfs.simg
fastboot flash boot_a $W/boot.img
fastboot reboot --set_active=a
```

## 10. First boot

Wait for GNOME (about a minute) and Wi-Fi, find the phone's IP on your router, then:

```
ssh root@<phone-ip>
```

**[phone]**
```
resize2fs /dev/disk/by-partlabel/userdata

WMAC=$(sed -n 's/^Intf0MacAddress=\(..\)\(..\)\(..\)\(..\)\(..\)\(..\).*/\1:\2:\3:\4:\5:\6/p' /mnt/persist/wlan_mac.bin)
BMAC=$(od -An -tx1 /mnt/persist/bluetooth/.bt_nv.bin | awk '$1=="01" && $2=="01" && $3=="06" {print $9":"$8":"$7":"$6":"$5":"$4; exit}')

mkdir -p /etc/systemd/network
printf '[Match]\nDriver=ath10k_snoc\n[Link]\nMACAddress=%s\n' "$WMAC" > /etc/systemd/network/10-wlan.link

cat > /etc/systemd/system/bt-address.service <<EOF
[Unit]
Description=Set the factory Bluetooth address
BindsTo=sys-subsystem-bluetooth-devices-hci0.device
After=sys-subsystem-bluetooth-devices-hci0.device
[Service]
Type=oneshot
ExecStart=/usr/bin/btmgmt --index 0 public-addr $BMAC
[Install]
WantedBy=sys-subsystem-bluetooth-devices-hci0.device
EOF
systemctl enable bt-address
reboot
```

## Optional: voice-call audio switching

GNOME Calls needs callaudiod with `$W/mata/notes/callaudiod/0001-callaudiod-profile-switch.patch`.

**[phone]**
```
dnf install -y rpm-build 'dnf5-command(builddep)'
dnf download --source callaudiod && rpm -i callaudiod-*.src.rpm
cp 0001-callaudiod-profile-switch.patch ~/rpmbuild/SOURCES/     # copy the patch over first
grep -q '%autosetup -p1' ~/rpmbuild/SPECS/callaudiod.spec && \
  sed -i '/^Source0\?:/a Patch100: 0001-callaudiod-profile-switch.patch' ~/rpmbuild/SPECS/callaudiod.spec
dnf builddep -y ~/rpmbuild/SPECS/callaudiod.spec
rpmbuild -bb ~/rpmbuild/SPECS/callaudiod.spec
dnf install -y ~/rpmbuild/RPMS/aarch64/callaudiod-[0-9]*.rpm
```
