# Essential PH-1 (mata) mainline Linux bringup

Workspace notes for the bring-up. They describe the working directory ~/mata (mounted as /work
in the build container), which holds this repository as ~/mata/fedora-mata next to the linux,
pmaports and callaudiod clones; ~/mata/CLAUDE.md and ~/mata/build.sh are symlinks to
fedora-mata/CLAUDE.md and fedora-mata/tools/build.sh. Private details live in the local
~/mata/CLAUDE.local.md.

Bringing up mainline Linux on an Essential PH-1. Display, GPU and Wi-Fi work; remaining:
fuel gauge, touch, audio, USB host (see Status).

## Working style (user preferences)
- Keep explanations short: at most two paragraphs at a time.
- Show commands in clean blocks, labeled by where they run: [host], [container], [phone].
- Ask before anything that writes to the phone's storage (see Safety).

## Hardware facts
- SoC MSM8998 v2.1. Bootloader (ABL) matches DTBs on: `qcom,msm-id = <0x124 0x20001>`,
  `qcom,board-id = <0x08 0x00>`, and Essential-specific `essential,hw-id = <0x00 0x07 0x00>`
  (without hw-id ABL silently rejects the image and drops to fastboot).
- Panel: Novatek NT35597, 1440x2560, DSC, command mode, single DSI; the glass shows only
  columns 64..1375 (1312 px, measured; Android reported 1316). mata exposes a 1312x2560 mode
  and centers it (panel_essential_nt35597.layout=center default; =full gives 1440, =window is
  experimental), fedora-mata/notes/display-1312.md. The touch controller reports the visible glass (0..1311); mata-touchd adds
  (mode width - 1312)/2, i.e. 0 for the 1312 mode, 64 for layout=full.
  (downstream: `qcom,mdss_dsi_nt35597_dsc_wqxga_cmd_mata`).
- Storage: UFS, LUNs sda–sdf. Partitions by label under /dev/disk/by-partlabel (created by /init).
- A/B slots. All slotted firmware partitions (xbl, tz, hyp, rpm, modem, dsp, vendor, ...) are
  byte-identical between A and B. LineageOS was removed on 2026-10-07 (user's choice): userdata
  holds the Fedora root, boot_b a fallback Fedora kernel (see Flash / boot / recover).
- Phone serial number appears in the kernel cmdline: never paste it publicly.

## Layout (host ~/mata == /work in the container)
Top level (2026-11-27 cleanup):
- Repositories on github.com/ankurvdev: linux (kernel, mata-v7.3 / mata-dp), pmaports
  (essential-mata), callaudiod (patched fork), fedora-mata (image recipe, CI, release images,
  and all bring-up material: notes/, ref/ (redacted), tools/ (our device tool sources and
  the initramfs init), docs/ (prompt.md, wiki pages), legacy/fedora-phosh (old recipe)).
- This directory (local git repo, no remote): CLAUDE.md, build.sh, and
  backup/ (device backups, backup/fw modem firmware copy, backup/ref-full = the unredacted
  ref/ including the stock boot.img, SMEM dumps and vendor touch/speaker files),
  backup/history (old build logs, wip diffs), backup/known-good-boot_a.img,
  backup/initramfs-private (initramfs wpa_supplicant.conf, dropbear host key, authorized_keys),
  build/ (only things downloaded from public sources or built from the repositories,
  gitignored; how to regenerate each item: fedora-mata/tools/README.md).
- /work/linux       mainline kernel (7.3-rc5). MAIN BRANCH: mata-v7.3 (tag mata-v7.3-r1, 2026-10-15):
                    the consolidated series, 81 commits on e767a4ea70a3 grouped by subsystem,
                    SoC dtsi changes, then ONE board commit (all board DTS changes go there:
                    amend/fixup it). Tree identical to mata-dvfs. Older branches (mata,
                    mata-dvfs, mata-*) are history only. Author Ankur Verma
                    <ankur.verma@outlook.com> (the old "Lance" identity was rewritten). Board
                    DTS: arch/arm64/boot/dts/qcom/msm8998-essential-mata.dts. Other branches:
                    mata-debug-msm-submit (DEBUG only), mata-display (old), temp (user's orphan
                    snapshot). USB-C DisplayPort work: branch mata-dp (on mata-v7.3-r2; fixes,
                    then one DEBUG and one TEST commit last; fedora-mata/notes/usb-c.md). No worktrees
                    (removed 2026-10-15; their branches remain, their
                    .configs are in fedora-mata/ref/config-mata-*-worktree). Remote ankurvdev = github.com/ankurvdev/linux (push needs the
                    user's GitHub login). .config is not in git; fedora-mata/ref/config-* keep copies.
- /work/pmaports    postmarketOS pmaports clone, branch essential-mata (soc-qcom-msm8998 and
                    linux-postmarketos-qcom-msm8998 unarchived, device-essential-mata ported to
                    mainline). The kernel package builds the mata commit from GitHub; its config is
                    a copy of /work/linux/.config (passes `pmbootstrap kconfig check`).
- /work/fedora-mata/legacy/fedora-phosh      Fedora 44 + Phosh image recipe (README.md); fedora-mata/notes/ holds per-feature notes
- /work/build/downstream  LineageOS kernel source (android_kernel_essential_msm8998), reference only
- /work/fedora-mata/ref         reference data: downstream.dts/.dtb, Android dmesg.txt, cmdline, stock
                    boot.img + unpacked, boot logs (mainline-boot*.txt), SMEM dumps, built images
- /work/build/alpine      initramfs root (Alpine aarch64, installed with /work/build/sbin/apk.static
                    `--arch aarch64 --no-scripts`), init script at /work/build/alpine/init
- /work/build/alpine-dev  Alpine aarch64 build chroot (gcc, make); runs via host qemu-user-static.
                    Build there with `chroot /work/build/alpine-dev /bin/sh -c '...'`
- ~/mata/backup/fw/modem_a copy of the modem partition firmware; ~/mata/backup: modemst1/2, fsg, fsc,
  persist images + SHA256SUMS (restore source if modem storage gets corrupted)

## Build
- FASTBOOT DOWNLOADS: on 2026-10-06 the ABL refused every image (23.9-28.9 MB) with "Requested
  download size is more than max allowed" while connected at USB 2 (480M, bus 3); on Oct 3-5 it
  ran at SuperSpeed (bus 2) and 25.6 MB images flashed fine. So check the link speed
  (/sys/bus/usb/devices/*/speed for 2e17:c009) before flashing. C-to-C cables on this laptop
  enumerated nothing at all that day (Type-C partner + power, no USB device). build.sh still
  caps images at 26,214,400 bytes as a precaution. A refused flash writes nothing; a failed
  flash + reboot can make the ABL fall back to slot B (now a Fedora fallback kernel). Without
  fastboot: write boot_a from the running Fedora with dd to /dev/disk/by-partlabel/boot_a,
  verify sha256 (the usual way now).
- Never kill fastboot commands with short timeouts (e.g. a `timeout 5 fastboot getvar` wait
  loop): it desynchronised the ABL's fastboot until a button reboot. Wait on lsusb instead. backup/known-good-boot_a.img = byte copy of a
  working boot_a (old kernel, boots Fedora): the fallback that always fits.
- `bash /work/build.sh` (in container; KSRC=<tree>, OUT=<name>, MATA_ROOT=<partlabel>):
  builds Image.gz + dtbs, appends the DTB (Image.gz-dtb), packs /work/build/boot/mainline-test.img with
  mkbootimg (initramfs xz-compressed):
  header v0, base 0x0, kernel_offset 0x8000, ramdisk_offset 0x01000000, tags_offset 0x100,
  pagesize 4096, ramdisk initramfs.cpio.gz, cmdline
  `console=tty0 loglevel=7 ignore_loglevel clk_ignore_unused pd_ignore_unused fbcon=font:TER16x32 printk.devkmsg=on`.
  ABL appends Android args (root=/dev/dm-0, skip_initramfs); harmless with our initramfs.
- Repack initramfs before build.sh after changing fedora-mata/tools/initramfs/init (copy it to
  /work/build/alpine/init first):
  `cd /work/build/alpine && find . | cpio -o -H newc | gzip > /work/build/initramfs.cpio.gz`
- Cross compile: `make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-`. Config based on
  defconfig, all non-Qualcomm ARCH_* platforms disabled. Needed drivers are built in (=y)
  because there are no modules in the initramfs. Kernel config is in /proc/config.gz.
- Display stack built in: DRM_MSM (=y needs QCOM_LLCC=y and QCOM_OCMEM=y),
  DRM_PANEL_ESSENTIAL_NT35597, BACKLIGHT_CLASS_DEVICE, BACKLIGHT_QCOM_WLED, REGULATOR_QCOM_LABIBB.
  FONT_TER16x32 is off, so fbcon=font:TER16x32 falls back to the (tiny) 8x16 font.
- The phone build has DEBUG_INFO_BTF off (BTF adds ~3 MB to Image.gz and breaks the size limit);
  the pmaports kernel config keeps it (pmOS requires it). Otherwise the configs are identical.
- The config also carries postmarketOS' required options (BTF + DWARF5 debug info, kprobes, PSI,
  BPF LSM, dm-crypt built in, zstd module compression, xz/zstd firmware decompression). BTF
  needs pahole in the container (dwarves package). Copy .config to the pmaports kernel package
  after config changes and re-run the kconfig check (pmbootstrap from git, see fedora-mata/notes/pmos.md).
- Kernel log buffer is 128 KiB (LOG_BUF_SHIFT=17); /init's set -x output and drm.debug wrap it.
  Grab dmesg early, or add log_buf_len=4M to the cmdline.
- msm8998 `soc` node uses 1 address cell + 1 size cell: nodes under &soc use `reg = <addr size>`
  (a 2-cell reg once made IPA map address 0 and hard-froze a CPU).

## Flash / boot / recover
- `fastboot boot` is NOT supported by this ABL. Slot switching from fastboot DOES work in the
  form `fastboot reboot --set_active=b` (2026-10-12, recovered a bricked boot_a); the
  `fastboot --set-active=a` form answers "unknown command". Test images go to boot_a:
  `fastboot flash boot_a mainline-test.img && fastboot reboot` (or dd from Fedora).
- Slot B = fallback: boot_b holds build/boot/mainline-userdata.img (stable `mata` kernel,
  mata.root=userdata), so the ABL's fallback to B boots the same Fedora. system_b still has
  the old LineageOS system image (unused). The ABL falls back to B after repeated failed
  boots of A and after ~7 boots of A that nobody marks successful (slot A retry count lives
  in boot_a's GPT attributes: bits 51-53; decode with the python snippet in
  fedora-mata/notes/test-session.md). Marking needs `qbootctl -m` (Fedora package; the user runs it, the
  sandbox blocks GPT writes for the agent). This ABL (version-bootloader 0.5) does NOT
  implement set_active: `fastboot --set-active=a` answers "unknown command" even as the
  first command of a fresh session. Unsupported getvars (slot-retry-count, has-slot,
  slot-suffixes, ...) desync the replies; slot-count works. Switch slots from Linux with
  `qbootctl -s a` (GPT flags + UFS boot LUN via /dev/bsg/ufs-bsg0), then `qbootctl -m`
  after a good boot. Fastboot from Fedora: `systemctl reboot --reboot-argument=bootloader`.
- Fastboot: Volume Down + Power, or `ssh root@172.16.42.1 reboot-bootloader`
  (may hang if the modem is stuck in remoteproc recovery). Fastboot USB ID 2e17:c009.
- `reboot -f` on the phone (plain `reboot` does nothing: PID 1 is a shell script).
- RESCUE MODE (no fastboot needed): hold Volume Up during boot (from the logo until ~10 s).
  /init then stays in the initramfs with only the USB gadget, dropbear (ssh root@172.16.42.1,
  initramfs host key) and the serial shell: no OS, no modem. Repair userdata or dd a kernel into
  boot_a from there, then `reboot -f`. Uses alpine/usr/bin/keyheld (EVIOCGKEY, source in
  build/alpine-dev/root/keyheld). In both boot_a and boot_b since 2026-10-08 (build/boot/mainline-userdata.img, sha256 10bdbd92).
- FASTBOOT DOWNLOADS FAIL AT USB 2 ON THIS LAPTOP (observation, not a fastboot requirement):
  Oct 3-5 the link came up at SuperSpeed and 25 MB images flashed; at USB 2 (Oct 6/8/10) the
  ABL refused >=16 MB and smaller downloads hung, even 4 KB (stuck at "Sending"). Likely the
  laptop's xHCI USB 2 path vs this old ABL. To try: another host, a USB 2.0 hub in between,
  a USB-A port, or a USB 3 cable. Available cables only reach 480M in fastboot.

## Talking to the phone
- USB gadget 1d6b:0104: NCM network + ACM serial (/dev/ttyACM0, needs sudo).
- Phone 172.16.42.1, laptop 172.16.42.2/24 on the interface with MAC 02:00:00:4d:41:01;
  re-add the address after each phone boot if NetworkManager drops it, or create a static
  profile once: `sudo nmcli connection add type ethernet con-name mata-usb
  ethernet.mac-address 02:00:00:4d:41:01 ipv4.method manual ipv4.addresses 172.16.42.2/24
  ipv4.never-default yes ipv6.method disabled`.
- `ssh root@172.16.42.1` (dropbear, key auth). No scp/sftp server: copy with
  `ssh root@172.16.42.1 'cat > /tmp/x' < file` (or add dropbear-scp, then `scp -O`).
- Crash logs: ramoops at 0xa0800000 (same layout as downstream). After a failed boot, warm
  reset (Volume Down + Power) to keep RAM, then either boot mainline again and
  `mount -t pstore pstore /sys/fs/pstore` (console-ramoops-0, dmesg-ramoops-* of the previous
  boot); Fedora's systemd-pstore copies them to /var/lib/systemd/pstore/. A long
  power-off can wipe them.

## Current DTS highlights
- simple-framebuffer at 0x9d400000: 1440x2560, a8r8g8b8, stride 1440*4 (splash reserved 0x2400000)
- ramoops reserved node; ipa_fws_mem at 0xf6900000 (0x10000)
- &usb3_dwc3: dr_mode "otg" + usb-role-switch, USB 2 only (qusb2phy, UTMI pipe clock); role and
  VBUS from TCPM via the PMI8998 Type-C port (mata-dvfs, fedora-mata/notes/usb-c.md). PMI8998 OTG boost
  usb-vbus-regulator@1100 (raw 1.5 A setting = 750 mA) is the connector's vbus-supply.
- Volume keys (gpio-keys, PM8998 GPIO 6/10), charger (pmi8998_charger + simple-battery),
  Essential NV area reserved for the modem (see Modem notes).
- &pcie0, &pcie_phy, &sdhc2 disabled (inherited from MTP template; PH-1 has no SD slot)
- &remoteproc_slpi firmware-name "slpi_v2.mdt"; ADSP/SLPI boot fine from modem partition fw
- IPA v3.1 node (qcom,msm8998-ipa, anoc2_smmu SID 0x18e0, SPI 333/432, smp2p "ipa" entries)
- Display: &mdss, &mdss_dsi0 with panel@0 (essential,mata-nt35597; reset GPIO 94 active low,
  TE GPIO 10 as mdp_vsync_a), &mdss_dsi0_phy; panel supplies l14 (1.88 V) + LAB/IBB (5.5 V);
  &pmi8998_wled strings 0-1 (same settings as downstream / sdm845 Tama)
- Still MTP-derived: regulator list (voltages compared with downstream: they match), reserved
  GPIO ranges <0 4>, <81 4>, CoreSight nodes. Treat as unverified for this board.

## /init (initramfs)
Mounts proc/sys/devtmpfs/devpts/configfs, sets up USB gadget (ACM + NCM, 172.16.42.1), starts
dropbear, creates /dev/disk/by-partlabel symlinks, mounts modem_a read-only at /mnt/modem and
vendor_a read-only at /mnt/vendor (setro + noload) and links their firmware into /lib/firmware,
then starts pd-mapper, tqftpserv, diag-router and `rmtfs -r -P -s` (which starts the modem once
EFS is served; -r keeps EFS read-only). IPA is not bound (only needed for mobile data).
A background job waits for wlan0, sets the MAC, then runs wpa_supplicant + udhcpc -b.
With `mata.root=<partlabel>` on the cmdline it instead switch_roots into systemd on that
partition right after the USB gadget and partition symlinks (falls back if that fails).
Check the current file before assuming details.

## Status
Working: boot, display (DPU -> 2x DSC merge -> DSI0 -> NT35597 command mode, WLED backlight,
fbcon on msmdrmfb), UFS, USB gadget (USB2), SSH, ADSP, SLPI, IPA setup.
GPU (Adreno 540): works with Mesa freedreno (kmscube: FD540, GLES 3.1, 60 fps; 60 s soak pinned
at 342 MHz clean, GPU 32 C). Every client exit under GNOME used to fault gnome-shell's GPU work
(a5xx has one GPU VM for all processes; msm_gem_close() unmapped buffers the compositor still
drew), escalating to a hard hang: fixed on mata-dp e2b8fa5251fd (2026-10-29).
CPU: DVFS (CPR3/CPRh + OSM from the LG V30 tree) on branch mata-dvfs, running on slot B since
2026-10-12 (silver 0.3-1.9, gold 0.3-2.36 GHz, schedutil). The running OSM disturbs the modem's
boot at low CPU corners; q6v5_mss holds the CPUs at max for 60 s on every modem start
(qcom,boost-cpus-during-boot), leaving occasional recovered crashes. Crossing the APM threshold
under load (e.g. Chromium) hard-resets the phone; /etc/tmpfiles.d/mata-cpucap.conf therefore sets a
floor at the threshold (silver >= 1.6704, gold >= 1.8048 GHz): arrays always on APC, modem boots fine.
fedora-mata/notes/cpufreq.md.
GNOME frame pacing: fedora-mata/notes/frame-pacing.md (command mode flip fix gives
60 fps animations; remaining drops are CPU bound).
Buttons: volume up/down (PM8998 GPIO 6/10, gpio-keys) and power (PON) work.
Charger: PMI8998 (qcom_smbx, CHARGER_QCOM_SMB2 + QCOM_SPMI_RRADC) charges; float voltage 4.395 V
(driver off-by-one fixed); input limit follows the USB-C Rp advertisement (3 A chargers: 3 A,
mata 2026-10-10, charge current at low battery not measured yet); no fuel gauge in mainline, so no battery % / voltage.
Wi-Fi: WCN3990 via ath10k_snoc works: connects (WPA2), DHCP, internet. /init sets the factory
MAC from persist/wlan_mac.bin (persist mounted ro) and auto-connects if /etc/wpa_supplicant.conf
exists in the initramfs (alpine/etc/ is gitignored; config holds only the hashed PSK).
Fedora 44 boots from userdata (102 GiB ext4) with Phosh or GNOME Shell (`mata-ui`), see
the Fedora section.
USB host: TCPM switches role and VBUS itself (docks and USB-C monitors DR_SWAP the phone to
host); keyboard and mouse behind a monitor's hub work. USB-C DisplayPort (mata-dp, 2026-10-29,
fedora-mata/notes/usb-c.md): HP 727pk at 3840x2160@60 over 4 lanes HBR2 next to the panel or alone (its
USB-C setting must favour resolution, else it gives 2 lanes: 4K@30 / 1440p@60 max); the
Lenovo TB3 dock never raises HPD. Open: stuck CTL flush ("vblank timeout") after a DP modeset
that reuses the panel's CTL; after a warm reboot with DP active AUX is dead until a Type-C
detach (echo sink, then dual > /sys/class/typec/port0/port_type).
Fuel gauge: PMI8998 FG read-only driver (BATTERY_PMI8998_FG, on mata) reports capacity,
voltage, current, temp, status; upower/Phosh see it (qcom-battery).
Audio (on mata since 2026-10-07, built in; mata-adsp starts the ADSP at boot): the speaker (TFA9891, DSP bypass, no boost: clips
at 0 dBFS) and the earpiece (WCD9335 RX0 -> EAR, 1 SLIMbus channel) play (fedora-mata/notes/audio.md
section 9). Installed on the phone: UCM, WirePlumber rule 51-mata-s16.conf (24-bit plays
silently: q6asm/ADSP alignment) and mata-adsp enabled. PipeWire: profile "HiFi (Mic,
Speaker)" by default, earpiece/headphones are separate profiles. Headphones/mics untested.
Wi-Fi under load: ath10k "failed to extract amsdu: -11" -> hardware restart -> WCN3990
firmware crash loop (key removal -110). Candidate fix: upstream RFC v3 "make in-order rx amsdu
buffers persistent" on branch ath10k-amsdu-rfc (not on mata, awaiting review). Workaround for
downloads: `ssh -R 1080 root@phone` + dnf proxy socks5h.
Touch (since 2026-10-08): the QTC800S is driven by the SLPI; mata-touchd runs the vendor touch
skel (vendor_a rfsa/adsp) over mainline FastRPC with Fedora's fastrpc (libsdsprpc) and feeds a
uinput multitouch device; works in GNOME (fedora-mata/notes/touch-fastrpc.md sections 8-9, touch-init.md).
GPU clocks (2026-10-08): 257/342/414 MHz at a fixed 772 mV, GFX mem-acc driver
(CONFIG_QCOM_GFX_MEM_ACC; the bootloader already leaves the bit at 0), downstream VDD_MX levels,
GPU thermal throttle 90 C / critical 110 C. 300 s kmscube at 414 MHz: 59 fps, 40 C, no faults.
Stages 2/3 (832 mV / 515 MHz, 968 mV / 710 MHz) on branch mata-gpu, untested
(fedora-mata/notes/gpu-clocks.md).
Cellular (2026-10-08): ModemManager + NetworkManager-wwan (Fedora packages) drive the modem over
QRTR (qcom-soc plugin, ports qrtr0 + rmnet_ipa0); the Airtel SIM registers on LTE. mata-firmware
binds IPA (1e40000.ipa) before rmtfs starts the modem; CONFIG_RMNET=y. Mobile DATA WORKS
(mata: 9 IPA commits, 5 GSI fixes + QMI acks from the LG V30 port, system header table, ifdown
fix, QSB fix; old history incl. the dropped IOVA-0 scratch on branch mata-ipa): Airtel SIM (404-97, band 40)
10 MB HTTPS at 1-1.7 MB/s via NetworkManager profile "Airtel" (autoconnect off: connecting
early in boot coincided with modem crashes). A BSNL/CellOne SIM here loses most LTE packets
> ~100 B: radio/network side (PHY HARQ failures), not the AP. fedora-mata/notes/modem-data.md.
Voice calls (2026-10-09, on mata since 6537ad8f4525; dev history on mata-voice): GNOME Calls places and
answers CS calls (Airtel falls back to 2G), audio both ways on earpiece and speaker (toggle
works). q6voice CVD client + CS-Voice front end, UCM Voice Call verb, WirePlumber rule,
patched callaudiod 0.1.99-3.mata1 (fedora-mata/notes/callaudiod; replaced by any Fedora update!),
fedora-mata/notes/calls.md. The hangs around calls (2026-10-09) were a q6voice deadlock (hrtimer softirq
calling snd_pcm_period_elapsed on nonatomic DPCM links), fixed on mata 9137431903ad; the
config keeps the soft/hard lockup detectors with panic.
Suspend (s2idle, 2026-10-10): Wi-Fi and touch come back (ath10k TXBF fix d7650a5adcca;
mata-touchd restarts itself after a resume). The screen blanks after the desktop's idle delay.
boot_b (active, marked) = build/boot/mainline-dp11d.img (#110, mata-dp 25be43ea590c plus the
uncommitted DEBUG prints and CTL reset; cmdline adds drm.debug=0x100 log_buf_len=4M);
boot_a = build/boot/mainline-mata.img (#80, mata 8b01bb99f936: no Type-C/DP, so after a
fallback to A there is no USB host and no monitor). Switch slots with /root/qbootctl-patched
-s a|b (+ -m after a good boot) or `fastboot reboot --set_active=a`.
Bluetooth (mata #78, 2026-10-10): WCN3990 over UART (hci_qca), BT + RFCOMM/BNEP/HIDP built
in; address from persist via mata-persist-mac. In-band sleep is off (qcom,no-inband-sleep: the
controller never woke from it, BT died ~20 s after boot), fedora-mata/notes/bluetooth.md. GPS: modem GNSS via ModemManager (QMI LOC) after
mata-gps-unlock; satellites seen indoors, no fix yet; GNOME needs a SIM (fedora-mata/notes/gps.md).
Flash/torch: PMI8998 flash channels 1 (yellow) and 2 (white) as /sys/class/leds/yellow:flash
and white:flash (leds-qcom-flash, torch 100 mA max).
Vibrator: PMI8998 haptics (LRA) via the unmerged sdm845-mainline qcom-spmi-haptics driver
(compatible narrowed to qcom,pmi8998-haptics), input device "spmi_haptics" (force feedback).
Touch power management (2026-10-10): mata-touchd sets the controller up only while the DSI panel
is On and again after every unblank/resume (set up with the panel off it reports touch-down only).
Not yet: sensors (SLPI, pre-SEE protocol; VL53L0 is the rear laser AF), CPU DVFS (above),
DisplayLink (paused, see below).

## Fedora (userdata; system_a = old copy)
- userdata (/dev/sda16, ext4 label fedora-mata) holds the live Fedora 44 root, copied from
  system_a on 2026-10-07 (fstab PARTLABEL=userdata). Boot images use mata.root=userdata
  (`MATA_ROOT=userdata bash /work/build.sh`). boot_a and boot_b both hold
  build/boot/mainline-userdata.img (mata branch incl. audio, fuel gauge and touch/FastRPC, config
  fedora-mata/ref/config-mata; mata-test is identical to mata as of 2026-10-08).
  Update kernels via the idle slot: write it, `qbootctl -s <slot>`, reboot, `qbootctl -m`,
  then copy to the other slot. As of 2026-10-07 slot A is marked unbootable (retries used
  up); on 2026-10-08 slot A was revived with a patched qbootctl (dtbo made optional,
  build/alpine-dev/root/qbootctl) and both slots are marked successful.
- system_a still holds the original Fedora + Phosh image (recipe: fedora-mata/legacy/fedora-phosh/README.md,
  `podman exec mata-build bash /work/fedora-mata/legacy/fedora-phosh/build.sh`) as a rescue root: boot an image built
  with MATA_ROOT=system_a (build/boot/mainline-fedora-test.img). Rescue without any root:
  build/boot/mainline-initramfs-only.img.
- Sessions: `mata-ui phosh|gnome|status` (fedora-mata/legacy/fedora-phosh/overlay/usr/local/sbin/mata-ui) switches
  the display-manager.service alias between phosh.service and GDM (autologin ankur,
  /etc/gdm/custom.conf) and restarts the session.
- Units: mata-firmware (mounts modem_a/vendor_a/persist ro, sets firmware_class.path to
  /run/mata-fw), diag-router, pd-mapper, tqftpserv, rmtfs -r -P -s, mata-adsp, mata-touchd
  (starts the SLPI, then the touch daemon), phosh (autologin ankur,
  scale 3). NetworkManager: usb0 static 172.16.42.1, Wi-Fi profile; MAC from persist via udev.
- SSH: keys only (root, ankur); user ankur's password / lock PIN: see CLAUDE.local.md. Host key differs
  from the initramfs dropbear one (`ssh-keygen -R 172.16.42.1` after switching).
- Wi-Fi associates ~48 s after boot. It used to take ~95 s: the modem, started by rmtfs -s
  ~0.2 s after diag-router/pd-mapper/tqftpserv, stayed completely silent on its first boot (no
  QRTR traffic at all) and crashed ~40 s later; recovery then worked. rmtfs now waits for the
  servreg locator (64) and TFTP (4096) services via ExecStartPre=mata-wait-qrtr; verified on
  two clean boots; a third boot (2026-10-07) still crashed once at ~41 s (Wi-Fi up by ~2 min).
  (fsg_oem rejection is harmless.)
- WCN3990 firmware crashed (err_qdi.c:450 wlan_process) on every disconnect: ath10k cleared
  the TXBF vdev param after vdev down (fixed on mata d7650a5adcca, found by spacing WMI commands
  300 ms apart). Key removal still times out (-110, 3 s) on disconnect but is harmless.
  After 4 failed WMI commands in recovery ath10k shuts down for good (-108) until reboot.
- Extra Wi-Fi networks are added on the phone only (nmcli, hashed PSK); 90-mata.conf forces
  cloned-mac-address=preserve on wlan0 (Fedora defaults to stable-ssid random MACs).
- Do not restart the modem by hand: a manual stop/start once hung the phone.
- System suspend (GNOME power button, rtcwake -m freeze) works; the USB gadget drops while
  suspended. dmesg timestamps pause in s2idle. Wi-Fi reconnects after resume (TXBF fix).
  mata-touchd exits after a resume and systemd restarts it (RestartSec=1): setting the
  controller up again in the same process hangs. Never kill a hung mata-touchd: its FastRPC
  buffer (CMA) stays allocated and no new daemon can load the skel until a reboot.
- Crash logs: systemd-pstore moves ramoops into /var/lib/systemd/pstore/.

## DisplayLink notes (paused)
- evdi built out of tree (~/mata/build/displaylink/evdi, gitignored; evdi_gem.c patched
  IS_ENABLED->IS_BUILTIN(CONFIG_DRM_TTM_HELPER)); rebuild + install into
  /lib/modules/$(uname -r)/extra after every kernel build (needs Module.symvers = vmlinux.symvers,
  modules_prepare). Userspace: negativo17 displaylink + libevdi, installed with rpm --nodeps.
- evdi + DisplayLinkManager work (monitor EDID read, 3840x2160 modeset), but phoc's multi-GPU
  copy fails: Mesa "submit failed: -22" (DRM_IOCTL_MSM_GEM_SUBMIT EINVAL) when rendering into
  the buffer shared from evdi; monitor shows no signal. phosh.service.d/mata-drm.conf pins phoc
  to the MSM DPU (WLR_DRM_DEVICES) so Phosh doesn't crash-loop with the dock attached.
- Next step: kernel branch mata-debug-msm-submit (mata + one DEBUG commit) adds pr_err
  "msm submit failed: <err> at <step>" to msm_ioctl_gem_submit (never publish it). Build that
  branch, reinstall evdi for its release, flash, dock, run phoc with
  WLR_DRM_DEVICES=<dpu card>:<evdi card> and read dmesg. Fallback: GNOME Shell (mutter).
- Native DP alt mode works (mata-dp, fedora-mata/notes/usb-c.md), which makes DisplayLink optional.

## GPU notes
- Firmware: a530_pm4.fw, a530_pfp.fw, a540_gpmu.fw2 from vendor_a/firmware (/init mounts
  vendor_a with blockdev --setro + `-o ro,noload`), a540_zap.mdt/.b0x from modem_a/image.
  The GPU loads lazily on the first open of /dev/dri/renderD128 (the fbdev client's open at
  boot fails harmlessly because /init hasn't linked the firmware yet).
- VDD_GFX = PM8005 S1, no CPR in mainline (the bootloader leaves 752 mV). Board DTS pins it at
  772 mV (downstream's max CPR ceiling for 257/342 MHz on any fuse row) and keeps only those two
  OPPs, with VDD_MX at SVS. This unit's fused open-loop voltages (dmesg.txt CPR, fuse rev 2):
  652/660/720/804/868/924/956 mV for 257/342/414/515/596/670/710 MHz. 414 MHz and up also need
  the GFX mem-acc bit (TCSR 0x01fcf004 bit 0) checked; busybox has no devmem applet.
- Test userspace: ~/mata/build/gputest (Alpine v3.24 root with Mesa 26.1.6 + LLVM, kmscube, modetest,
  eglinfo; 80 MB tarball, 227 MB in RAM). Deploy:
  `cat ~/mata/build/gputest/gputest.tar.gz | ssh root@172.16.42.1 'mkdir -p /tmp/gputest && tar xz -C /tmp/gputest'`,
  run: `ssh root@172.16.42.1 sh /tmp/gputest/run-kmscube.sh 10` (frees fbcon, chroots, restores).
- State: /sys/kernel/debug/dri/1/gpu (rbbm-status, ring rptr/wptr, fences);
  /sys/class/devfreq/5000000.gpu (cur_freq, trans_stat, min_freq); thermal zones 11/12 = GPU.

## Display notes
- Fixes it needed (branch mata-display): mmcc-msm8998 lacked the byte intf /2 dividers
  (0x237c/0x2380), so DSI's byte_intf request halved the link rate and the panel dropped all HS
  frames while LP commands worked; arm-smmu-qcom identity domain for qcom,msm8998-mdss (splash
  fetch faults could panic at ~0.9 s); DPU stops bootloader autorefresh at mode_set (else the
  first panel init times out).
- Debug: the panel driver logs "power mode after init: 0x9c" (0x9c = awake, display on).
  debugfs /sys/kernel/debug/dri/1/DSI-1/panel/: `echo 0a > dcs_read; cat dcs_read`,
  `echo 29 > dcs_write`, `lpm` (Y/N) for debug transfers. DCS 0x05 = panel's DSI error count.
- Flip events (command mode): DPU sends the page-flip event at the TE where the frame's
  transfer starts (mata 23a916603e24), not at pp_done 11.35 ms later; with the old timing mutter
  ran at 30 fps (fedora-mata/notes/frame-pacing.md).
- Rough edges: ~10 SMMU faults when DPU attaches its domain (splash still fetching; the msm
  snapshot-before-registration crash they triggered is fixed); one pair of "rcg didn't update its
  configuration" WARNs at first DSI power-on; WLED "Unbalanced enable for IRQ 87". (crtc-0
  "vblank fps" is an average since the last read, not the TE rate.)
- Follow-ups suggested by the investigation: regulator-allow-set-load on l1/l2/l14; downstream
  8998 PLL init values (IFILT 0x82 etc.); disable autorefresh on PP1 too; maybe
  MIPI_DSI_MODE_NO_EOT_PACKET (downstream sends no EoT); probe with the reset GPIO as-is instead
  of asserting it (keeps the splash until the first modeset); dt-binding YAML and vendor prefix
  for the panel before upstreaming. Evidence and logs: fedora-mata/ref/diag-display-1/.

## Modem / Wi-Fi notes
WCN3990 Wi-Fi firmware runs inside the modem (MPSS): the modem loads wlanmdsp.mbn via tqftpserv
and announces WLFW (QRTR service 69); ath10k_snoc then brings up wlan0. Two fixes were needed:
- Early crash ("fatal error without message" ~130-300 ms after "is now up"): the Essential
  modem firmware uses an NV area at 0xa0000000 (8 MiB) that downstream assigns to HLOS + MSS
  (CONFIG_ESSENTIAL_NV in pil-msa.c, before the MBA). The DTS now reserves it as a second
  qcom,rmtfs-mem region (client 2, vmid MSS_MSA) to get that SCM assignment, plus the
  neighbouring essential_mem at 0xa0a00000.
- Crash ~25 s later ("dog_hb.c:266: DOG_HB detects starvation"): the modem needs an AP-side
  DIAG router. diag-router (linux-msm/diag, built in /work/build/alpine-dev/root/diag, installed in
  /usr/bin) talks to it over QRTR; start it before the modem. RPMSG_CHAR/RPMSG_CTRL are built in
  and /usr/bin/rpmsgexport exists (exports DIAG channels on rpmsg_ctrl), but the QRTR path is
  what works; diag-router's rpmsg open fails with EINVAL.
- Earlier ruled-out list (rmtfs -r/rw, fsg_oem, tqftpserv, pd-mapper, ADSP/SLPI order, IPA,
  proxy votes, PCIe, CoreSight, slots, regulators, QRTR, SSM, ...) was all downstream of the NV
  area.
- Debug: qrtr-lookup lists modem services (node 0); /tmp/diag-router.log.

## Safety rules (learned the hard way)
- 2026-10-10: a test kernel that hangs before USB comes up (mata-dvfs with
  qcom_cpufreq_osm.debug_skip=1: OSM enabled without its sequencer setup) bricked boot_a.
  With both slots marked successful (qbootctl -m) the ABL never falls back to boot_b;
  `fastboot erase boot_a` is refused ("Check device console") and at USB 2 every fastboot
  download stalls on this laptop, even 4 KB. Recovery needs a fastboot download that works
  (another host, USB 2.0 hub, or SuperSpeed link).
  Rules: never flash a kernel variant that can hang early unless boot_a is unmarked
  (so the ABL falls back after failed boots) or a working fastboot path exists; never
  enable OSM with partial setup.
- UFS runtime PM must stay off for the UFS device WLUN (0:0:0:49488, power/control=on;
  set by /init and fedora-mata/legacy/fedora-phosh/overlay/etc/udev/rules.d/60-mata-ufs.rules). With it on (mainline
  default, autosuspend delay 0), the device's runtime resume after an idle gap failed under
  write load (BKOPS query error / commands never answered), host reset then failed (PHY init
  timeout or -12) and root went read-only. Recover with `echo b > /proc/sysrq-trigger` (shell
  builtin; binaries can't load). Also seen: an UNMAP of the whole 102 GB userdata
  (mkfs.ext4 discard) timing out. Proper kernel fix (ufs-qcom quirk for msm8998) still to do.
- Never write to firmware partitions (xbl, abl, tz, hyp, rpm, modem, dsp, ...). Only boot_a.
- Mount phone partitions read-only (`mount -o ro`). Back up before letting rmtfs write.
- Never read SMEM (0x86000000) blindly through /dev/mem: partitions between other processors
  are firewalled and reading them freezes a CPU core. Safe: global area 0x86000000 size 0xc1000
  and APPS<->modem partition 0x860f3000 size 0x94000 (per the $TOC at 0x861ff000).
  Use /work/build/alpine-dev/root/memdump (mmap-based, page-by-page).
- Never read the GSI register space of other execution environments (modem EE1+: 0x1e24000 and
  up, i.e. GSI base 0x1e04000 + 0x1c000 + 0x4000 * ee for ee >= 1): it is firewalled and the read
  froze the phone (2026-10-08). EE0 (AP) GSI registers and IPA registers at 0x1e40000 are safe
  with the IPA clock on (build/alpine-dev/root/peek).
- With remoteproc recovery enabled, a modem crash right after start can leave recovery stuck
  (IPA crash handling); then state reads hang and only a forced reboot helps.
  