# Building Fedora for the Essential PH-1

Produces the same files as a release: `boot.img`, `rootfs.simg.xz`, `mata.aarch64.rpm`,
`mata.src.rpm` and `SHA256SUMS` in `$W/out`. Flash them with [INSTALL.md](INSTALL.md) step 3.

The CI workflow runs every `sh` block of this file, in order, in the container from
step 1 (option A).

## 0. Host prerequisites

- An x86_64 PC with podman and git.
- aarch64 emulation for the phone's package scripts (one-time, needs root).
  Fedora: `sudo dnf install qemu-user-static`.

## 1. Build shell

```console
export W=$HOME/ph1 && mkdir -p $W
git clone https://github.com/ankurvdev/fedora-mata $W/fedora-mata
```

**A. Podman (recommended)**: a root shell inside a container, no root on the host.

```console
podman run -it --rm --privileged --arch amd64 -v $W:/work:Z -e W=/work \
  registry.fedoraproject.org/fedora:latest bash
```

**B. Host root shell** (Fedora x86_64 host; the image gets the host's Fedora release):

```console
sudo W=$W -s
```

Run all following blocks in that shell.

## 2. Build tools

```sh
dnf -y install git make gcc bc flex bison perl python3 openssl-devel elfutils-libelf-devel \
  gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu android-tools e2fsprogs xz \
  rpm-build rpmdevtools systemd
mkdir -p $W/out
FEDORA=$(rpm -E %fedora)      # the image is built for the release of the build shell
```

## 3. Kernel and boot image

```sh
KERNEL_REF=mata-v7.3.6-r1
git clone --depth 1 -b $KERNEL_REF https://github.com/ankurvdev/linux $W/linux
make -C $W/linux ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- mata_defconfig
make -C $W/linux ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j$(nproc) \
  Image.gz qcom/msm8998-essential-mata.dtb
cat $W/linux/arch/arm64/boot/Image.gz \
  $W/linux/arch/arm64/boot/dts/qcom/msm8998-essential-mata.dtb > $W/out/Image.gz-dtb
mkbootimg --header_version 0 --pagesize 4096 --base 0 --kernel_offset 0x8000 \
  --ramdisk_offset 0x01000000 --tags_offset 0x100 \
  --kernel $W/out/Image.gz-dtb -o $W/out/boot.img
rm $W/out/Image.gz-dtb
```

## 4. mata RPM

Source RPM:

```sh
rpmdev-setuptree
cp $W/fedora-mata/rpm/sources/* ~/rpmbuild/SOURCES/
spectool -g -C ~/rpmbuild/SOURCES $W/fedora-mata/rpm/mata.spec
rpmbuild -bs $W/fedora-mata/rpm/mata.spec
cp ~/rpmbuild/SRPMS/mata-*.src.rpm $W/out/mata.src.rpm
```

Binary RPM, built in an aarch64 build root (a downloaded `mata.src.rpm` works the same):

```sh
dnf -y --installroot=$W/rpmroot --forcearch=aarch64 --releasever=$FEDORA --use-host-config \
  install rpm-build gcc make qrtr-devel systemd-devel systemd-rpm-macros xz-devel
mount --bind /dev $W/rpmroot/dev
mount -t proc proc $W/rpmroot/proc
cp $W/out/mata.src.rpm $W/rpmroot/tmp/
chroot $W/rpmroot rpmbuild --rebuild /tmp/mata.src.rpm
umount $W/rpmroot/proc $W/rpmroot/dev
cp $W/rpmroot/root/rpmbuild/RPMS/aarch64/mata-[0-9]*.aarch64.rpm $W/out/mata.aarch64.rpm
```

## 5. Root filesystem image

```sh
dnf -y --installroot=$W/rootfs --forcearch=aarch64 --releasever=$FEDORA --use-host-config \
  --exclude='kernel*' --exclude=linux-firmware --exclude='selinux-policy*' \
  --exclude='plymouth*' --exclude='grub2*' --exclude='shim*' \
  install @core @gnome-desktop firefox gnome-calls $W/out/mata.aarch64.rpm

cat > $W/rootfs/etc/fstab <<'EOF'
PARTLABEL=userdata  /             ext4  defaults,noatime,x-systemd.growfs  0 1
PARTLABEL=modem_a   /mnt/modem    vfat  ro                                 0 0
PARTLABEL=vendor_a  /mnt/vendor   ext4  ro,noload                          0 0
PARTLABEL=persist   /mnt/persist  ext4  ro,noload                          0 0
EOF
echo ph1 > $W/rootfs/etc/hostname
: > $W/rootfs/etc/machine-id
rm -f $W/rootfs/etc/.updated $W/rootfs/var/.updated
systemctl --root=$W/rootfs set-default graphical.target
systemctl --root=$W/rootfs enable gdm.service
systemctl --root=$W/rootfs mask systemd-firstboot.service

truncate -s $(( $(du -sm $W/rootfs | cut -f1) * 12 / 10 + 1024 ))M $W/out/rootfs.img
mkfs.ext4 -q -L fedora-mata -d $W/rootfs $W/out/rootfs.img
img2simg $W/out/rootfs.img $W/out/rootfs.simg
rm $W/out/rootfs.img
xz -T0 -6 $W/out/rootfs.simg
cd $W/out && sha256sum boot.img rootfs.simg.xz mata.aarch64.rpm mata.src.rpm > SHA256SUMS
echo "Fedora $FEDORA, kernel $KERNEL_REF" > VERSION
```
