# Installing Fedora on the Essential PH-1

Needs: an unlocked bootloader, a Linux PC (no root needed), a USB cable. Installing erases
the phone's userdata partition (Android user data); the firmware partitions are only read.

## 1. Download fastboot and the images

```
export W=$HOME/ph1 && mkdir -p $W && cd $W
curl -LO https://dl.google.com/android/repository/platform-tools-latest-linux.zip
unzip -oq platform-tools-latest-linux.zip && export PATH=$W/platform-tools:$PATH
U=https://github.com/ankurvdev/fedora-mata/releases/latest/download
curl -LO $U/boot.img -LO $U/rootfs.simg.xz -LO $U/SHA256SUMS
sha256sum -c --ignore-missing SHA256SUMS && xz -d rootfs.simg.xz
```

The release page names the Fedora release and kernel the images were built from.

## 2. Flash

Phone off, then hold Volume Down + Power until the bootloader screen appears; connect USB.

```
fastboot devices
fastboot flash userdata rootfs.simg
fastboot flash boot_a boot.img
fastboot reboot --set_active=a
```

If `fastboot devices` shows `no permissions`, your PC's udev does not give users access to
Android devices (systemd's `70-uaccess.rules` does on current Fedora).

## 3. First boot

GNOME starts after about a minute and runs its setup on the touchscreen: language, Wi-Fi,
user account. Wi-Fi networks appear about a minute after boot (the Wi-Fi firmware runs in
the modem).

## 4. Optional, on the phone (Terminal)

```
sudo systemctl enable --now sshd      # SSH access
sudo dnf upgrade                      # Fedora updates
sudo dnf install https://github.com/ankurvdev/fedora-mata/releases/latest/download/mata.aarch64.rpm   # newer device package
```

Kernel updates: download the new `boot.img` and repeat `fastboot flash boot_a boot.img`.

## Known limitations

- Touch is driven through the sensor DSP by a userspace daemon (`mata-touchd`); it pauses
  briefly after unblanking the screen.
- CPU frequencies are kept at or above 1.67/1.80 GHz (lower ones disturb the modem; a
  hardware voltage switch above them resets the phone under load).
- Speaker/earpiece switching during calls needs a patched callaudiod (not included yet).
- USB-C monitors work through DisplayPort alt mode (up to 3840x2160@60 when the monitor
  gives all four lanes; many keep two for their USB 3 hub, which limits them to 4K@30).
  After a reboot with a monitor attached, re-plug the USB-C cable if it stays dark.
- GPU buffers of closed applications are not freed yet (fix pending validation): memory use
  grows with every application closed; reboot if the phone gets slow.
- Cameras, sensors, headphones: not working.
