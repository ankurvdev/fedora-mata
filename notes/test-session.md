# Next phone session: Wi-Fi delay, fuel gauge, audio (one sequence)

Image: build/boot/mainline-fedora-test.img = branch mata-test (mata + mata-fg + mata-audio), boots
Fedora from system_a. Rescue: build/boot/mainline-fedora.img (clean mata) or
build/boot/mainline-initramfs-only.img. Details per feature: wifi-boot-delay.md, fuel-gauge.md,
audio.md.

1. Phone on the current kernel (Wi-Fi or USB SSH as root). Stage everything first:
   - Wi-Fi timing: wifi-staging/rmtfs-timing.conf -> /etc/systemd/system/rmtfs.service.d/
     zz-timing.conf (stock rmtfs, line-buffered + verbose); wifi-staging/rmtfs ->
     /usr/local/bin/rmtfs (not used yet); capture-wifi-timeline.sh -> /usr/local/bin/.
   - Audio userspace: copy audio-overlay/ into / (mata-adsp.service, mata-remoteproc, UCM),
     `systemctl daemon-reload`; do NOT enable mata-adsp yet (start it by hand first, see
     audio.md). Install: dnf install alsa-utils alsa-ucm-conf pipewire pipewire-pulseaudio
     wireplumber.
2. Laptop USB cable, `systemctl reboot --reboot-argument=bootloader`, flash
   mainline-fedora-test.img to boot_a, boot.
3. Wi-Fi baseline: capture-wifi-timeline.sh (expect fsg_oem rejections right after modem
   start, then the ~40 s gap).
4. Fuel gauge (fuel-gauge.md): qcom-battery uevent, current sign plugged/unplugged,
   voltage vs charger, capacity vs LineageOS, upower -d, Phosh indicator.
5. Audio (audio.md): mata-remoteproc start adsp, check APR services and the card, then
   speaker/earpiece/headphones at -30 dBFS, mic capture. Enable mata-adsp only once it works.
6. Wi-Fi fix: point zz-timing.conf ExecStart at /usr/local/bin/rmtfs, reboot, capture again.
7. Afterwards: fold what worked into mata (cherry-pick from mata-fg/mata-audio), the Fedora
   recipe (packages, overlay, rmtfs build), the pmaports config, and CLAUDE.md.

## Status 2026-10-06 (session interrupted)
- Staged on the phone's Fedora already: zz-timing.conf (stock rmtfs, -v, line-buffered),
  /usr/local/bin/rmtfs (patched, not active), capture-wifi-timeline.sh, audio overlay files
  (mata-adsp not enabled). JioFiber_5G NM profile added (hashed PSK).
- Test image to flash: build/boot/mainline-fedora-test.img (23.9 MB, BTF off). Not flashed yet:
  fastboot refused downloads on a USB 2 link. boot_a still holds the known-good image
  (build/boot/known-good-boot_a.img); the phone fell back to slot B (LineageOS) after the failed
  flash, so set slot A active again when flashing.

## Results 2026-10-07
- Flashed via LineageOS adb (dd to boot_a, sha256 verified, bootctl set-active-boot-slot 0);
  later rewrites from Fedora itself (dd to /dev/disk/by-partlabel/boot_a, verified).
- Wi-Fi delay: fixed (rmtfs waits for QRTR services; ~48 s, verified on two boots).
- Fuel gauge: works (88 %, 4.25 V, +243 mA charging, 35 C, upower OK); merged into mata.
- Audio: card up after DTS fix, no usable sound yet (audio.md section 8). Second image
  (mata-test a0568cafc65d, sha256 650488cf...): speaker and earpiece play (audio.md section 9).
- New: ath10k A-MSDU restart -> firmware crash loop under download load; modem DOG_HB crash
  when the ADSP was started.
- Same boot: the modem still crashed once ~41 s after start ("fatal error without message"
  at 80 s) although mata-wait-qrtr saw services 64/4096 at once; Wi-Fi was up by ~2 min. So the
  QRTR wait fixed 2 of 3 boots; the first-boot crash is not fully understood.
- ath10k A-MSDU: upstream RFC v3 (David Heidelberg, ath10k list 2026-08, stashes a split
  A-MSDU until the next indication) is on branch ath10k-amsdu-rfc (~/mata/linux), not on mata;
  waiting for review before it goes into a test image.

## 2026-10-07 evening: LineageOS replaced (user's choice)
- userdata (sda16, 102 GiB) reformatted ext4 (label fedora-mata); the running Fedora root
  (system_a) copied with `cp -ax` (26056 entries, same size, e2fsck clean), fstab ->
  PARTLABEL=userdata. boot_a = build/boot/mainline-userdata-test.img (mata-test incl. touch work),
  boot_b = build/boot/mainline-userdata.img (mata branch, fallback). Both verified by sha256 readback.
- GNOME Shell + GDM installed next to Phosh; `mata-ui phosh|gnome|status` selects the session.
- Slot retry counter, read-only decode on the phone (boot_a's GPT entry, LUN sde, 4 KiB LBA):

      python3 - <<'PY'
      import struct
      d = open("/dev/sde", "rb").read(1 << 20); ss = 4096
      lba, n, esz = struct.unpack_from("<QII", d, ss + 72)
      for i in range(n):
          e = d[lba*ss + i*esz: lba*ss + (i+1)*esz]
          name = e[56:128].decode("utf-16le").rstrip("\x00")
          if name.startswith("boot_"):
              b = struct.unpack_from("<Q", e, 48)[0] >> 48
              print(name, "active=%d retry=%d successful=%d unbootable=%d"
                    % ((b >> 2) & 1, (b >> 3) & 7, (b >> 6) & 1, (b >> 7) & 1))
      PY

  Before the userdata switch: boot_a retry=2, successful=0; boot_b retry=6, successful=1.
