# postmarketOS: getting essential-mata merged

## State (2026-10-15)
- pmaports clone: /work/pmaports, branch essential-mata (3 commits on main bbcd4e5b5f):
  1. soc-qcom-msm8998: unarchive (keeps diag-router enabled at boot: the modem's DOG_HB
     watchdog kills it ~25 s after boot without it)
  2. linux-postmarketos-qcom-msm8998: unarchive, upgrade to 7.3-rc5: builds commit
     f01147119164 (tag mata-v7.3-r1, branch mata-v7.3) from github.com/ankurvdev/linux;
     config = ref/config-mata-typec + DEBUG_INFO_BTF (pmOS requires BTF)
  3. essential-mata: port to mainline and move to testing (pkgver 5; deviceinfo width 1312;
     tmpfiles rule /usr/lib/tmpfiles.d/device-essential-mata-cpufreq.conf = the DVFS floor)
- `pmbootstrap kconfig check` passes (INFO only: INPUT_EVDEV=y preferred m).
- MR description draft: notes/pmos-mr.md. Touch needs mata-touchd packaged (not done), so
  pmOS has no touch yet.

## Boot image size
The ABL refuses fastboot downloads above ~25 MiB (25,645,056 bytes ok, 26,595,328 refused).
With BTF the kernel Image.gz + DTB is ~18.5 MB (fuel gauge + audio included), so the pmOS
initramfs must stay below ~7 MB (zstd); check the generated boot.img size before flashing. If
it doesn't fit, build more drivers as modules (pmOS loads them from the initramfs).

## Steps left (need you)
1. Push the kernel branch and tag (only the 81 patches are new to GitHub):
       cd ~/mata/linux && git push ankurvdev mata-v7.3 mata-v7.3-r1
   Never push mata-debug-msm-submit.
2. Fill in the tarball checksum (replaces the TODO line in the kernel APKBUILD), then build:
       pmbootstrap checksum linux-postmarketos-qcom-msm8998
       pmbootstrap build linux-postmarketos-qcom-msm8998 device-essential-mata soc-qcom-msm8998
   (pmbootstrap needs sudo/chroot; install it from git: gitlab.postmarketos.org/postmarketOS/pmbootstrap)
3. Test an install. Careful with A/B and data:
   - `pmbootstrap flasher flash_kernel` writes the *active slot's* boot partition. Make slot A
     active first (`fastboot --set-active=a`), never flash slot B (LineageOS).
   - `pmbootstrap flasher flash_rootfs` writes userdata by default, which erases LineageOS
     data. Alternative: `pmbootstrap install --split` / export the rootfs and flash it to
     system_a (4 GiB; replaces our Fedora image). Decide first.
   - Things to verify on pmOS: msm-firmware-loader finds modem_a/vendor_a firmware (GPU
     a530_pm4.fw etc. live in vendor_a/firmware), Wi-Fi MAC (we read persist/wlan_mac.bin;
     pmOS will use a random MAC unless a helper is added), the Essential NV region is in the
     DTS so the modem boots, and the 40 s Wi-Fi delay (see wifi-boot-delay.md: rmtfs
     fsg_oem mapping).
4. Fork pmaports on gitlab.postmarketos.org, push essential-mata, open the MR, and add/update
   the wiki page https://wiki.postmarketos.org/wiki/Essential_PH-1_(essential-mata).

## kconfig check without installing pmbootstrap
    git clone --depth 1 https://gitlab.postmarketos.org/postmarketOS/pmbootstrap.git
    mkdir -p work && echo 8 > work/version
    printf '[pmbootstrap]\naports = %s\ndevice = essential-mata\nui = none\n' ~/mata/pmaports > pmb.cfg
    # pmbootstrap requires an openssl binary at startup; the host has none, a stub is enough
    python3 pmbootstrap/pmbootstrap.py -c pmb.cfg -w work -p ~/mata/pmaports --as-root \
        kconfig check linux-postmarketos-qcom-msm8998
