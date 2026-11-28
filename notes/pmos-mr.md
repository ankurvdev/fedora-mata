# MR draft: essential-mata: port to mainline and move to testing

(Paste below the line as the MR description on gitlab.postmarketos.org. Fill in the
"Tested" section after the first pmOS install.)

---

This brings the Essential PH-1 (`essential-mata`, MSM8998) back from `archived` with a
mainline-based kernel, and unarchives the MSM8998 SoC and kernel packages it needs.

**Commits**
- `soc-qcom-msm8998: unarchive`
- `linux-postmarketos-qcom-msm8998: unarchive, upgrade to 7.3-rc5`: builds
  github.com/ankurvdev/linux, branch `mata-v7.3` (81 patches on v7.3-rc5). The config is
  arm64 defconfig with the non-Qualcomm platforms off; `pmbootstrap kconfig check` passes.
- `essential-mata: port to mainline and move to testing`: replaces the downstream port. The
  deviceinfo screen width is 1312 because the glass shows only columns 64..1375 of the
  1440 px panel; the kernel exposes a centred 1312x2560 mode. A tmpfiles rule keeps both
  CPU clusters above the APM threshold (see the CPU DVFS limitation below).

**Status of the kernel (verified on the device with a Fedora userspace)**

| Works | Notes |
|---|---|
| Display | NT35597 DSC command mode panel, 60 fps page flips |
| GPU | Adreno 540, freedreno, up to 414 MHz |
| CPU DVFS | OSM + CPRh + LMh; floor at the APM threshold, see below |
| Storage, USB | UFS; USB 2 gadget; role and VBUS from the PMI8998 Type-C port (TCPM) |
| Battery | Charger (PMI8998 SMB2), read-only fuel gauge |
| Wi-Fi, Bluetooth | WCN3990 |
| Modem | Calls (CS voice, earpiece and speaker), mobile data over IPA; occasionally crashes once at first boot and recovers |
| Audio | Speaker (TFA9891), earpiece (WCD9335) |
| Other | Volume and power keys, vibrator, flash LED, s2idle suspend |

| Partial or missing | |
|---|---|
| Touch | The QTC800S is driven by the SLPI. It works with a userspace daemon that loads the vendor touch skel over FastRPC; that daemon is not packaged here yet, so **touch does not work on pmOS with this MR** |
| CPU DVFS | Crossing the APM threshold (800 mV) under load resets the phone; until the root cause is found the clusters are kept at or above 1.67 / 1.80 GHz |
| USB-C PD, DP alt mode | Drivers present, untested (no PD/DP partner yet) |
| Headphones, microphones, sensors, cameras | Not working / untested |

**Firmware**: everything is loaded from the device's own partitions (modem_a, vendor_a,
persist) by the existing soc-qcom/msm-firmware-loader packages; nothing is redistributed.

**Bootloader notes** (also on the wiki page):
- The ABL needs `qcom,msm-id`, `qcom,board-id` and Essential's `essential,hw-id` in the DTB
  (all in the board DTS) and does not implement `fastboot boot`.
- A/B: flash the boot partition of the active slot.

**Tested with pmOS**: _TODO after the first install (boot, display, Wi-Fi, modem)._
