# Touchscreen (Qualcomm HBTP, QTC800S AFE)

Research only (2026-10-07). Nothing on the phone was changed. Vendor files copied from the phone
(vendor_a, read-only) to `ref/hbtp/` (`SHA256SUMS` there; 5.1 MB of proprietary blobs, not
gitignored). Tools added there: `hbcf_dump.py` (HBTP config dumper) and
`hbtpcfg_qtc800s.platform.txt` (decoded board/pin section).

## Summary

- Touch is a Qualcomm "host based touch processing" design. The analog front end
  (Qualcomm QTC800S, semi-incell, Sharp panel) hangs off an **SLPI-owned SPI bus**. The
  SLPI (sensors DSP) reads the raw capacitance frames **and runs the touch algorithm**.
  The AP only receives finished touch points through FastRPC.
- So raw AFE data never reaches the AP, and nothing on the AP side drives the SPI bus. A fully
  open driver (option c) is not possible on this hardware.
- Recommended: keep Qualcomm's code on the SLPI. Write our own small glibc daemon that loads
  the vendor SLPI skel `libFastRPC_UTF_Forward_skel.so` over mainline FastRPC
  (`/dev/fastrpc-sdsp`), feeds it the vendor config and AFE firmware, and turns the touch
  events into a uinput multitouch device. The `hbtp_input` kernel driver does not need to be
  ported. Estimate: 1.5-2.5 weeks, most of it reverse engineering the config/init packets.

## 1. Hardware path

| Item | Value | Evidence |
|---|---|---|
| AFE | Qualcomm QTC800S (semi-incell). Config name "Essential-PM1-8998-SLPI-Sharp-Sharp-QTC800S-v1" | `ref/hbtp/etc/hbtp/hbtpcfg_qtc800s.dat` @0x5c; skel strings `qtc800s.c`, `QTC800S semi-incell`, `../tafe/qtc/hal/src/qtc_driver.c` |
| Second source | ROHM BU21150 AFE with a JDI panel (OTM2503 driver IC): "Essential-PM1-8998-SLPI-JDI-JDI-BU21150-v2", skel `libFastRPC_UTF_Forward_Qtc2_skel.so` (`afe_hal_driver_bu21150.c`). **Not used on this unit** (NT35597 panel) | `etc/hbtp/loader.cfg`: NT35597 panel -> `libFastRPC_UTF_Forward_skel.so` + `hbtpcfg_qtc800s.dat`; OTM2503 -> Qtc2 skel + `hbtpcfg_rohm.dat` |
| Bus | SPI, max 16 MHz (4.8 MHz second clock), 16-bit words (ROHM: 8). Owned and driven by the **SLPI**, through the touch QDI driver in the SLPI root PD | `slpi_v2.b04` @868104 `TOUCH_DRIVER`, @868600 `Z:/b/slpi_proc/touch/platform/src/touch_qdi.c`, @871040 "Summary of Touch AFE HW configuration" (IRQ/Reset/SPI MOSI/MISO/CS/CLK/SPI Device/Power Rail); no touch strings in any `adsp.b*` |
| SPI pins | Board pin list: 125, 89, 6, 7, 4, 5. Pins 6/7/4/5 have mux function 2. Main TLMM GPIO 4-7 are the debug UART (`blsp_uart8_a`, func2, see `/sys/kernel/debug/gpio` and downstream.dts:10380), so these are almost certainly **SSC TLMM** pins on an SSC QUP (SLPI strings `SSC_BLSP_BLSP_QUP0..2`, `SSC_TLMM_GPIO`, `scc_qup_spi1..3_clk`). Inferred, not proven | `ref/hbtp/hbtpcfg_qtc800s.platform.txt` |
| Interrupt | Main TLMM GPIO 125: input, pull-up, 8 mA active; pull-down, 2 mA suspend. The **SLPI** registers it through GPIOInt (`/dev/GPIOIntQdi`) | platform.txt pin 0; downstream.dts:12626-12657 `pmx_ts_int_*` (not referenced by any AP node) |
| Reset | Main TLMM GPIO 89: output, pull-up, 8 mA. Driven by the SLPI. The AP `hbtp` node also has pinctrl for it (msm8998_gpio89_active = output-high, `_suspend` = output-low; downstream.dts:16579-16610), but that pinctrl is only applied in "power sync" mode, which mata does not use (no "power_sync"/"sync_signal" lines in `ref/dmesg.txt`) | platform.txt pin 1; `hbtp_input.c:590-620,769-833` |
| Supplies | vcc_ana = PM8998 **L28 3.008 V** (load 50 mA), vcc_dig = PM8998 **L6 1.808 V** (15 mA). The AP enables them on `HBTP_SET_POWERSTATE`. The SLPI also votes NPA rail `/pmic/client/touch_screen` (its PMIC NPA table lists ldo28/ldo6/ldo19/ldo1/vs2) | downstream.dts:21965-21979 (hbtp node), 3935-3951 (L28 = phandle 0x2e6), 3478-3494 (L6 = 0x2e7); source `downstream/arch/arm64/boot/dts/essential/msm8998-mata.dtsi:1126-1139`; platform.txt power rail |
| AP SPI | `spi@c175000` (BLSP1 QUP1, GPIO 0-3) is "ok" downstream but has no child and never probes anything for touch. GPIO 0-3 and 81-84 are reserved on every msm8998 board (mainline `gpio-reserved-ranges`). This is unrelated to touch | downstream.dts:20929-20950 |

Mainline state today: `l6` and `l28` exist as regulators (disabled, 0 users). GPIO 89 reads
in/low/pull-down and GPIO 125 reads in/low/no-pull (`/sys/kernel/debug/gpio`). SLPI
(remoteproc1) is **offline** in the current Fedora boot: its auto-boot at probe time failed
with request_firmware -2, the same as ADSP (fedora/README.md:200).

## 2. Software path (Android)

```
QTC800S --SPI/IRQ--> SLPI root PD: touch QDI driver (SPI xfer, GPIO/IRQ, NPA, uImage votes)
                     SLPI user PD: libFastRPC_UTF_Forward_skel.so (QTC HAL + UTF framework
                                   + hbtp_* touch algorithm + AUE gestures)
        --FastRPC (glink "dsps", fastrpcglink-apps-dsp)--> hbtp_daemon (AP, bionic)
        --ioctl HBTP_SET_TOUCHDATA--> /dev/hbtp_input --> input "hbtp_input" (input7)
```

- **Service**: `service vendor.hbtp /vendor/bin/hbtp_daemon` (user system, cap SYS_NICE,
  ioprio rt 4), `ref/hbtp/etc/init/init.mata.rc:619-624`. `hbtp_cmd.sh` uses
  `hbtp_daemon tool sendCommand enableGripRejection|setSmoothing` (rc:626-630). Both segfault
  under LineageOS (`ref/dmesg.txt:3767,3788`), which does not matter. Nodes:
  `ueventd.rc:288-289` (`/dev/hbtp_input`, `/dev/hbtp_vm`). The daemon starts at 9.04 s and
  `hbtp_input` appears at 9.30 s (dmesg.txt:3001-3002, 3108).
- **Libraries**: `hbtp_daemon` (only CLI plus HIDL glue; options `-c cfg`, `-a` "arm touch
  processor", `-d` "arm dsp processor") -> `libhbtpfrmwk.so` (config, loader, InputDevice,
  EventMonitor) -> `libhbtp%s.so` = `libhbtpdsp.so` (DSPTouchProcessor, PA_DSP) ->
  `libfastrpc_utf_stub.so` -> vendor `libadsprpc.so`.
- **/dev/hbtp_input ioctls** (all in `libhbtpfrmwk.so` `improveTouch::InputDevice`, matching
  `downstream/include/uapi/linux/hbtp_input.h:65-79`):

  | ioctl | number | caller |
  |---|---|---|
  | HBTP_SET_ABSPARAM | 0x400854c9 | InputDevice::init (creates the input device) |
  | HBTP_SET_POWER_CTRL | 0x400454ce | init, only if POWER_CONTROL_WITH_DDIC (not on mata) |
  | HBTP_SET_TOUCHDATA (struct hbtp_input_mt, 0x298 B) | 0x429854ca | injectTouch |
  | HBTP_SET_KEYDATA | 0x400854cc | injectButton |
  | HBTP_SET_SENSORDATA | 0x422054cf | injectSensor (ROI/accel for sysfs capdata/vib_data) |
  | HBTP_SET_POWERSTATE ON/OFF | 0x400454cb | wakeup / suspend (L28 + L6 on/off) |
  | HBTP_SET_SYNCSIGNAL | 0x400454cd | signalResume / signalSuspend |

  The kernel driver (`downstream/drivers/input/misc/hbtp_input.c`, 1561 lines) is only a
  relay. It has a misc device (:883), an input device built from the daemon's ABS params
  (:260-316), MT slot reporting (:319-379), regulator on/off (:391-472), and an fb notifier
  that sends `EVENT_TYPE=HBTP_DISPLAY` ONLINE/OFFLINE uevents on unblank/blank (:108-187,
  :1202-1345). The daemon uses those uevents to stop or start touch scanning.
- **sysfs/files read**: `/sys/class/graphics/fb0/msm_fb_panel_info` (panel name matched against
  loader.cfg), `msm_fb_panel_status`, `/sys/devices/soc0/{soc_id,hw_platform,
  platform_subtype_id,platform_version}`, `/sys/class/power_supply/{usb,qpnp-dc,battery}/`
  (charger noise mitigation, `notifyDeviceStatusChange`), `/sys/devices/virtual/switch/hdmi/`,
  uevent netlink, `/vendor/etc/hbtp/{loader.cfg,hbtpcfg_qtc800s.dat,qtc800s_dsp.bin}`, and logs
  in `/data/vendor/hbtp`, `/data/misc/hbtp`.
- **FastRPC**: `PA_DSP.cpp` opens `"\attachuserpd&_dom=sdsp"` and then
  `file:///libFastRPC_UTF_Forward_skel.so?FastRPC_Touch_skel_handle_invoke&_modver=1.0&_dom=sdsp`
  (strings in `libhbtpdsp.so`). In libadsprpc, "attachuserpd" means a normal **dynamic user PD**
  on the SLPI, not the static sensors PD (qualcomm/fastrpc `remote_handle_open_domain`). The
  SLPI image carries its own `fastrpc_shell_2`. The skel is fetched from the AP through the
  in-process listener (`listener_android.c`, `apps_std`), using the rfsa path
  `/vendor/lib/rfsa/adsp`, which is shared by all DSPs. Downstream has one device node
  `/dev/adsprpc-smd` for every domain (adsprpc.c:74,336-361), so dmesg.txt:3026 "opened
  /dev/adsprpc-smd" does not tell which DSP is used. The SDSP channel hyp-assigns every
  buffer to HLOS + **VMID 38** (`adsprpc.c:60,355,808-815`).
- **FastRPC interface** `FastRPC_Touch` (method = scalars >> 24, from
  `libfastrpc_utf_stub.so` disassembly): 2 UTF_OpenSys, 3 UTF_Init, 4 DeInit, 5 Start, 6 Stop,
  7 GetLogBufSize, 8 SetLogMask, 9 ToggleLogging, 10 GetConfigProperty, 11 SetParams,
  12 GetTouchEvent (blocking, 0x974-byte output), 13 CloseSys, 14 FlushLog, 15 DownloadFirmware,
  16 SetTTW, 17 Debug_ReadAfeReg, 18 Debug_WriteAfeReg, 19 SendCommand, 20 SetInputEvent,
  21+ AUE_* (gestures, hand biometrics; 31 = extended methods). IDL field names: numTouch,
  hasTouch, numFrame, frameID, isDropFrame, buttonStatus, sTouchOutput{id, pt, area, major,
  minor, orientation, bStylus}, sSensorData{accelBuffer, ROI}, usbState, hdmiState, fw_image,
  pConfigPkt, pInitParam, pOpenParam.
- **Order** (from `libhbtpdsp.so` DSPTouchProcessor strings): PA_Create (open skel) -> PA_Open
  (OpenSys) -> PA_DownloadFirmware(`qtc800s_dsp.bin`, 20 KiB "MaxQ" AFE firmware) -> PA_Init ->
  PA_SetParams(config packet) -> PA_Start -> touch thread loops PA_GetTouchEvent (SCHED_FIFO)
  -> InputDevice::injectTouch. Display off -> PA_Stop (+ SetTTW for tap-to-wake); display on ->
  PA_Start.
- **Android dependencies**: bionic (`/system/bin/linker64`), libc++, libutils, libcutils, liblog,
  libcrypto (BoringSSL), libhwbinder, libhidlbase(-v32 shim), libhidltransport,
  libhidlmemory, android.hidl.allocator/memory. The daemon also registers three HIDL services
  (`vendor.qti.hardware.improvetouch.{touchcompanion,gesturemanager,blobmanager}@1.0`, "start
  thread pool for hwbinder"), so it needs hwservicemanager and binder. The vendor
  `libadsprpc.so` speaks the downstream `/dev/adsprpc-smd` ioctl ABI and uses ION, neither of
  which exists in mainline.
- **Config file** (`hbtpcfg_qtc800s.dat`, magic `ImTc`): a 'meta' chunk (parameter
  descriptions with obfuscated names) followed by TLVs (u16 id, u8 group, u8 type, u32 len).
  Sections: algorithm params (0x0100-0x0129), 0x0200-0x020b, AFE blobs 0xc100 (264 KB), 0xc400,
  0xc500, 0xd100, 0xe100, 0xf100, 0x4216, and **0x3c20 = board config** (pins, SPI, power rail,
  `g=8`: 2560 / 1312, meaning unknown). Dump it with
  `python3 ref/hbtp/hbcf_dump.py <file> [start end]`.

## 3. ADSP role

None for touch on mata. The skel lives in `lib/rfsa/adsp` only because that directory is the
generic DSP library path. The target is the **SLPI (sdsp)**. Evidence: the config name says
"8998-SLPI"; the URIs carry `_dom=sdsp`; the touch QDI driver exists only in `slpi_v2.b04`.
`vendor.adsprpcd` serves the ADSP for other clients (audio, camera). The ADSP skels
(`libadsp_fd_skel`, `libscve*`, `libvpp*`) are camera/video. Not decoded: the code path in
`libhbtpfrmwk` that picks TARGET_DSP (probably a built-in table keyed by soc_id). The other
evidence is consistent with SDSP.

Data flow: **AFE -> SLPI directly**. The AP never sees raw frames, only the processed touch
points.

## 4. Prior art

- No public Linux, libhybris or Halium use of `hbtp_daemon` or QTC800S was found. Searches for
  "hbtp_daemon" and "QTC800S" return nothing relevant. The only public trace of QTC800S is a CPE
  entry for its firmware (https://cpe.gcve.eu/cpes/658902). `libhbtpfrmwk` lists other HBTP
  reference configs: msm8937, sdm630, sdm660 (800S/800H), sdm845 (800S).
- postmarketOS: the old downstream essential-mata port had `CONFIG_INPUT_HBTP_INPUT=y`
  (`pmaports/device/archived/linux-essential-mata/config-essential-mata.aarch64:1871`) but no
  way to run the userspace. The current port is our own mainline one.
- `hbtp_input.c` source: our LineageOS tree (`downstream/drivers/input/misc/hbtp_input.c`,
  `hbtp_vm.c`, binding `Documentation/devicetree/bindings/input/hbtp-input.txt`).
- Mainline FastRPC for the SLPI exists for SDM845: "[PATCH 0/2] FastRPC reserved memory
  assignment for SDM845 SLPI" (Dylan Van Assche, 2023-03-25,
  https://lkml.iu.edu/hypermail/linux/kernel/2303.3/01584.html). The resulting DT template is
  `linux/arch/arm64/boot/dts/qcom/sdm845.dtsi:3511-3526` (label "sdsp", non-secure,
  `qcom,vmids`, `memory-region = <&fastrpc_mem>` at :894-900, compute-cb without iommus).
  The driver has SDSP region assignment (`drivers/misc/fastrpc.c:2583-2597`) and
  `FASTRPC_IOCTL_INIT_ATTACH_SNS`. Nothing has been done for msm8998 (its SLPI glink-edge has
  no fastrpc node: `msm8998.dtsi:1688-1693`).
- Userspace: hexagonrpcd (Richard Acayan; Debian/pmOS package, SDM670/SDM845 sensors; `-f`
  device, `-R` root dir, `-s` attach sensorspd,
  https://dyn.manpages.debian.org/trixie/hexagonrpcd/hexagonrpcd.1.en.html), and Qualcomm's
  open-source libadsprpc/libsdsprpc + listener (https://github.com/qualcomm/fastrpc, Debian
  `libfastrpc1`). The second is the closer match because it understands the same URIs
  (`attachuserpd`, `_dom=sdsp`) as the vendor library.

## 5. Options

**(a) Vendor `hbtp_daemon` unmodified.** Needs:
- an Android userspace in a container: linker64, ~15 system libraries, binder/binderfs and
  hwservicemanager for its HIDL services;
- the vendor `libadsprpc.so` replaced with a bionic build of qualcomm/fastrpc for
  `/dev/fastrpc-sdsp` (the vendor one needs the downstream ioctl ABI and ION);
- a fake `/sys/class/graphics/fb0/msm_fb_panel_info`;
- a ported `hbtp_input` with a DRM-based blank notifier instead of the fb notifier.

Pro: no config reverse engineering. Con: a large, fragile Halium-like stack. Effort 3-6
weeks, high risk.

**(b) Our own daemon + vendor SLPI skel (recommended).** Needs:
- mainline FastRPC SDSP node + SLPI running;
- qualcomm/fastrpc (glibc);
- a ~1-2 kLOC C daemon making the calls above;
- uinput (no kernel port; the regulators come from DT);
- reverse engineering of the Init/SetParams/OpenSys parameter formats and of the 0x974-byte
  event struct.

Effort 1.5-2.5 weeks. Risks:
- SDSP memory assignment on 8998 (VMID 38 vs mainline's SSC_Q6 = 5);
- whether a dynamic user PD can be created on this SLPI under mainline;
- getting the config packet exactly right.

Porting the downstream `hbtp_input` instead of using uinput gains nothing.

**(c) Fully open driver.** Not feasible. The AFE SPI is SLPI-private (SSC QUP and pins),
and we cannot run our own code on the SLPI (signed PDs; mainline only allows unsigned PDs
on the CDSP/GDSP). On top of that come an undocumented AFE protocol, the MaxQ firmware
download, panel-synchronized scanning, and a full capacitive-image algorithm (baseline,
noise, charger noise, grip/palm). That is months of work even if the bus were reachable.

## 6. Recommended plan (option b)

Each step ends with the check that proves it worked.

1. **Kernel config**: `CONFIG_QCOM_FASTRPC=y` (now `=m`), `CONFIG_INPUT_UINPUT=y` (now unset).
   Check: both are `y` in `/proc/config.gz`; `/dev/uinput` exists.
2. **SLPI up**: start remoteproc slpi after the firmware is mounted (as is done for the ADSP).
   Check: `/sys/class/remoteproc/remoteproc1/state` = running for more than 60 s with no crash
   in dmesg; `/sys/bus/rpmsg/devices/` lists `5800000.remoteproc:glink-edge.fastrpcglink-apps-dsp`;
   `qrtr-lookup` shows node-9 services.
3. **DT fastrpc node**: under `&remoteproc_slpi` glink-edge, use the sdm845 template:
   `compatible "qcom,fastrpc"`, `qcom,glink-channels "fastrpcglink-apps-dsp"`, label "sdsp",
   `qcom,non-secure-domain`, compute-cb@0, and a reusable shared-dma-pool `fastrpc_mem`
   (downstream used an 8 MiB `adsp_region`, downstream.dts:22101). Start with
   `qcom,vmids = <QCOM_SCM_VMID_HLOS 38>` (downstream SDSP VMID; try 5 if 38 is rejected).
   Check: `/dev/fastrpc-sdsp` exists; no qcom_scm assign errors in dmesg.
4. **FastRPC userspace**: build qualcomm/fastrpc. Put the skel in a library dir
   (`DSP_LIBRARY_PATH`). From a test program, call
   `remote_handle64_open("file:///libFastRPC_UTF_Forward_skel.so?FastRPC_Touch_skel_handle_invoke&_modver=1.0&_dom=sdsp")`.
   Check: returns 0; the listener log shows the SLPI reading the skel (sha256
   0b2b2f7a...41f); method 2 (UTF_OpenSys) returns 0 and a handle.
5. **Power**: two `regulator-output` nodes (as for the OTG VBUS) or always-on for L28 3.008 V and
   L6 1.808 V. Do **not** reference GPIO 89/125 from AP pinctrl or IRQs: the SLPI programs them,
   and an AP IRQ request would retarget GPIO 125's interrupt to the APSS. Check: both
   regulators `enabled`; step 6 finds the AFE.
6. **Bring-up sequence**: OpenSys -> DownloadFirmware(`qtc800s_dsp.bin`) -> Init -> SetParams ->
   Start, with arguments taken from reverse engineering `libhbtpdsp.so` (DSPTouchProcessor::init,
   setPAParam) and `libhbtpfrmwk.so` (ConfigManager / HBCFParser::getConfig). Alternative,
   which needs your OK because it writes to LineageOS userdata: capture the real call sequence
   on LineageOS with an LD_PRELOAD logger around `remote_handle64_invoke`. Check: SendCommand
   "version" or Debug_ReadAfeReg reports the AFE product ID (skel prints "AFE ID: 0x%04X" /
   "Product ID") rather than "AFE not detected!"; Start returns 0.
7. **Event loop**: method 12 in a SCHED_FIFO thread; decode the 0x974-byte struct. Check:
   with the screen on, numFrame increases; one finger gives numTouch = 1; corners map to about
   0/1439 and 0/2559 (or a known scale; config group 8 says 2560/1312).
8. **uinput**: MT protocol B, INPUT_PROP_DIRECT, 10 slots, X 0-1439, Y 0-2559. Check:
   `libinput list-devices` shows a touch device; `libinput debug-events` shows
   TOUCH_DOWN/MOTION/UP; Phosh responds to taps and swipes.
9. **Display/charger state**: Stop on panel blank, Start on unblank (DRM DPMS or backlight
   `bl_power`); forward USB online state (usbState). Check: 20 blank/unblank cycles with touch
   working each time and no SLPI crash; no ghost touches while charging.
10. **Packaging**: systemd unit after mata-firmware and SLPI start, before phosh. Check: touch
    works after a cold boot without manual steps.

## Open questions

- SPI pins 4-7 are taken to be SSC TLMM pins and the bus an SSC QUP (inferred: main-TLMM
  4-7 are the UART). The "SPI Device" field value is unknown.
- Which VMID the msm8998 hypervisor uses for SLPI-shared buffers: 38 (downstream) or 5
  (mainline constant). Also whether every session buffer must be assigned. Mainline only
  assigns the reserved region; user-PD init memory comes from the cb device.
- Whether the SLPI creates a dynamic user PD under mainline when no shell file is passed
  (filelen 0 is allowed by `fastrpc_init_create_process`). The SLPI has a built-in
  `fastrpc_shell_2`.
- Exact Init/Open/SetParams payloads and the event struct layout (not yet reverse engineered).
- Whether the AP needs to vote L28/L6 at all, given the SLPI's own NPA vote.
- The in-cell panel must be powered and scanning for the AFE to work: the order relative to
  the NT35597 driver's power-on/reset needs testing.
