# Touch: why UTF_Init returns 1, and what makes it succeed

Offline analysis (2026-10-08), no phone access. Sources: the Hexagon skel
`ref/hbtp/rfsa/adsp/libFastRPC_UTF_Forward_skel.so` (has a symbol table), the SLPI image
`fw/modem_a/slpi_v2.*` (no symbols; reassembled with `ref/hbtp/disasm/mdt2elf.py`),
`ref/hbtp/lib64/libhbtpdsp.so` and `libhbtpfrmwk.so`. Disassembler: rizin 0.7.4 (installed in
the mata-build container); skel addresses are vaddrs, SLPI addresses are physical load
addresses (0xb0...). Excerpts and helper scripts are in `ref/hbtp/disasm/`.

## Result

1. **Root cause (certain): the test harness threw away every output buffer.**
   `touch_test.py`'s `buf()` wrapped output `bytearray`s with `from_buffer_copy()`, so the DSP
   wrote OpenSys' result into a temporary copy. The script read `dummy=0, utfHandle=0` and
   then passed `utf=0` to every later call. The skel answers a NULL handle with rc 1:
   `Utf_Init() : UTF Handle is NULL` (utf_api.c:780), the same in Utf_SetParams (:552) and
   Utf_Close. DownloadFirmware ignores the handle, so it returned 0. **The SLPI touch driver
   was never reached.** Fixed in `ref/hbtp/touch_test.py` (outputs now share memory).
2. **Next problem (certain): the call order.** The vendor order is
   OpenSys → SetParams → DownloadFirmware → Init → Start. Init sends the board config
   (`touch_platform`, 548 bytes: IRQ/reset GPIOs, SPI device, power rail) to the SLPI. Only
   SetParams fills it; before that it is all zeros. Calling Init first would make the SLPI
   configure **GPIO 0** (a reserved, TZ-owned pin) and open SPI device 0 and no rail. The
   fixed script uses the vendor order and refuses to call Init unless SetParams loaded the
   board config.
3. After that, the open risks are mainline FastRPC heap growth (Init allocates a lot) and AFE
   detection at Start (power, reset, SSC SPI, panel). Section 4 ranks them, with a cheap test
   for each.

OpenSys needs no input and no earlier call. The utfHandle is the DSP heap address of the UTF
context, so it is never 0 after a successful OpenSys.

## 1. Skel: what the UTF methods do

| Method (sc) | Skel function | What it does | Returns 1 when |
|---|---|---|---|
| dispatch | `FastRPC_Touch_skel_handle_invoke` 0x16000 | method 2 at 0x161cc: needs an out buffer ≥ 8 bytes, calls OpenSys(h, &dummy, &utf), stores `dummy` → out[0..3] (never written, stack garbage) and `utf` → out[4..7]. Method 3 at 0x16274: in[0..3] = utf, out[0..3] = dummy | bad sizes give 0xe (AEE_EBADPARM) |
| 0 open | `FastRPC_Touch_open` 0x39310 | `HAP_mem_set_grow_size(0x1000, …)`, logs "Loading %s skel" | — |
| 2 OpenSys | `FastRPC_Touch_UTF_OpenSys` 0x39460 → `Utf_Open` 0x68e00 | `MM_malloc(0x44898)` (280 KB UTF context), memset, `UtfAfe_Open` (log only), mutex at ctx+4, `ctx->state = 1`, `*ppDtf = ctx`. No QDI, no hardware | malloc or mutex creation fails |
| 15 DownloadFirmware | 0x39fa0 → `Utf_MaxQFirmwareDownload` 0x6bf24 → `afe_hal_MaxQ_fw_download` → `prepareToLoadfirmwareIn_init6` | copies the image into the static `fw_image` ("Copy firmware to static var fw_image, so when mcu.init(), you have the fw ready"). **Ignores utf** | — |
| 11 SetParams | 0x399c0 → `Utf_SetParams` 0x69258 | parses the ImTc packet and dispatches each sub-packet (table below). Accepted in any state except 0 | NULL handle (1), state 0 (3), parser errors (1). Rejected sub-packets only set bits in the error bitmap; rc stays 0 |
| 3 Init | 0x39650 → `Utf_Init` 0x69990 | needs state 1. `UtfAfe_Init` 0x37cc0 → `afe_hal_open` 0x1bd50 → `qtc_open` 0x189f0 (hardware open, below) → hw caps, buffer sizes, 3× `BQ_Init`; `UtfAlgo_Init` 0x6cc90; `Utf_ComponentInit` (signals, mutexes, thread "CONTROLLER_TOUCH", touch event queue); log buffers via `apps_mem_request_map64` (a reverse call to the AP; failure is non-fatal); `HAP_power_set` via `Utf_SetPowerState` (failure only logged); state 2 | NULL handle; any of UtfAfe_Init / UtfAlgo_Init / ComponentInit failing (e.g. MM_malloc NULL); worker thread launch failing. State ≠ 1 gives 3 |
| 5 Start | `Utf_Start` 0x6aee0 | needs state 2 or 4: `UtfAfe_Start` → `afe_hal_init` → **`qtc_init`** (AFE power, reset, product ID), state 3 | AFE not detected; NULL handle |
| 6 Stop | `Utf_Stop` 0x6b120 | needs state 3: `UtfAfe_Stop`, flushes the event queue, pushes an empty event and signals it (this **releases a blocked GetTouchEvent**), state 4 | |
| 4 DeInit | `Utf_DeInit` 0x6a804 | needs state 2 or 4 | |
| 12 GetTouchEvent | `Utf_GetTouchEvent` 0x6b8f4 | waits **without a timeout** (`MM_SignalQ_Wait`) for a touch event or the Stop/DeInit signal | |
| 13 CloseSys | 0x39560 → `Utf_Close` 0x69074 | **needs state 1** (so DeInit first) | NULL handle; wrong state gives 3 |

UTF states: 0 none, 1 opened, 2 initialized, 3 started, 4 stopped. Teardown is
Stop → DeInit → CloseSys.

**SetParams sub-packets** (`Utf_SetParams` 0x694e8-0x696ac):

| Sub-packet | Handler | Bitmap bit |
|---|---|---|
| `meta` | `Meta_SetConfig` | 7 (required) |
| 0xc100 | `UtfAlgo_SetConfig` (algorithm) | 1 (required) |
| 0x44313c20 board | `UtfAfe_SetConfig` → `afe_hal_set_config` 0x2a180 → `platform_set_config` 0x2a310: memset + fill `touch_platform` (0xa023c, 0x224 bytes), version must be 2 | 2 (required) |
| 0x3d314216 | `Utf_SetConfig` | 3 (required) |
| 0xd100 / 0xf100 / 0xe100 | `UtfAfe_SetConfig` → preClassifier / sensor / `tsc_set_config` (sensor geometry, `tsc_config`) | 4 / 5 / 6 |
| 0x43152511 | accepted, ignored | — |
| 0xc400, 0xc500, `CkSm` | "Unrecognized configuration data!" (warning only) | — |

The required mask is 0x8e: if bits are missing it only logs "Not all required sub-packets
present", and rc stays 0. So the raw `.dat` is fine as it is.

**Hardware open in Init** (`qtc_open` 0x18dbc-0x18f08). It calls
`touch_platform_open(2, 2, &touch_platform, 0x224)`, which does `qurt_qdi_open("TOUCH_DRIVER")`
and then QDI method 0x102. Then:

1. `touch_gpio_config` for the IRQ pin and the reset pin (values from `touch_platform`).
2. `touch_timer_open`.
3. `touch_npa_open` + `touch_npa_set(rail, 2)` for every named rail.
4. `touch_spi_open`, `touch_irq_open`, `touch_qdss_tracer_register`, `chip_disable_irq`.

Only the platform-open result is checked: −1 makes afe_hal_open, UtfAfe_Init and Init fail.
`touch_platform` is zero in the binary (dumped), so SetParams must come first.

**AFE detection at Start** (`qtc_init` 0x19190):

1. Configure the GPIOs, disable the IRQ.
2. `touch_npa_set(rail, 2)` ("failed to turn on power rail %s" on error).
3. `chip_reset_pin(0)`, busy-wait 20, `chip_reset_pin(1)`, busy-wait 20000 (20 ms).
4. Read product ID register 0x6000 over SPI, up to 20 tries ("Touch id invalid! Waiting
   for AFE to power up").
5. Result: "HW properly detected", or "AFE not detected!" and Start fails.

**QDI methods used by the skel** (`touch_driver_stub.c` stubs 0x75260-0x76100, device "TOUCH_DRIVER"):
0x101 PLATFORM_GET_VERSION, 0x102 PLATFORM_OPEN, 0x103 PLATFORM_CLOSE, 0x104-0x107 SPI
OPEN/CLOSE/XFER/SUSPEND, 0x108-0x10a GPIO CONFIG/SET/GET, 0x10b-0x10f IRQ
OPEN/CLOSE/ENABLE/DISABLE/WAIT, 0x110-0x112 NPA OPEN/CLOSE/SET, 0x113-0x115 QDSS, 0x116-0x11c
timers and time, 0x11e-0x120 uImage NPA/votes.

## 2. SLPI firmware: the TOUCH_DRIVER QDI driver

- **Registered at SLPI boot**, independent of the AP. The rcinit entry `improvetouch`
  (0xb0212c34, type 2 = init function) calls 0xb0178144, which runs
  `qurt_qdi_devname_register("TOUCH_DRIVER", …)` and logs "Successfully registered touch driver
  with QDI!". Hardware is touched only on PLATFORM_OPEN (first Init) and at Start.
- **Invoke handler** (around 0xb01771f0): method 2 = QDI open (allocates a 0x50-byte client
  object, "Failed to allocate psys!"), with no PD or caller check. 0x101-0x12d go through a jump
  table at 0xb0214e54 (`disasm/slpi-data-tables.txt`).
- **PLATFORM_GET_VERSION** (0xb0177310 → 0xb0179380) returns **2.3**.
- **PLATFORM_OPEN** (0xb01773e8, continues at 0xb0177d80 / 0xb0177fb0 / 0xb0178050):
  1. Allocates 4 KB read and write buffers and the SPI and timer mutexes.
  2. Copies the config (≤ 0x400 bytes) from the user PD ("Failed to copy hardware config
     from user").
  3. `touch_afe_cfg.c` open (0xb0179424): major version must be 2 and minor ≤ 3 (the skel
     sends 2.2). The expected size is 0x22c, while the skel sends 0x224, which only gives
     "Warning: Configuration size does not match".
  4. Allocates hw_cfg / ts, signals and the QMI mutex.
  5. `DAL_DeviceAttach(DALDEVICEID_TLMM 0x2000020)`.
  6. Prints "Summary of Touch AFE HW configuration".
  7. On failure: "Failed to open platform".
- **GPIO_CONFIG** (0xb017bb24): accepted only for pins listed in the submitted config, else
  "GPIO number %u incorrect". It programs **main TLMM** GPIO 125 / 89 itself through DAL TLMM.
- **SPI_OPEN** (0xb0179f84):
  - uses the SSC SPI driver ("Cannot find SPI Device" / "Cannot open SPI device");
  - sets the max clock from the config ("Configuring Max SPI bus clock %d Hz", 16 MHz);
  - allocates 4 KB Tx/Rx buffers;
  - configures the **SSC TLMM** pins ("Configuring SSC-SPI GPIO %u"). This confirms that
    pins 4-7 are SSC pads, powered by the px supply (LVS2).
- **IRQ_OPEN** (0xb017c038): `DAL_DeviceAttach(DALDEVICEID_GPIOINT 0x20000ab)` and an ISR on
  GPIO 125 ("UTF_DRIVER_ISR"). The SLPI routes the TLMM interrupt to itself.
- **NPA_OPEN/SET** (0xb017c380 / 0xb017c5e0): client "TouchScreen" on
  `/pmic/client/touch_screen` = node `/node/pmic/client/tscreen` (0xb0282700). It depends on
  **ldo6 and ldo28** only (LPM 0x400 / active 0x1000 pairs). So **the SLPI powers the AFE
  itself** with its own RPM votes; the AP's L6/L28 votes only add to that.
- uImage votes (0x11e-0x120) are optional; failures are only logged. The QMI "TouchSensor"
  path (accelerometer for HBTP) is only used by the sensor-data methods, not by Init/Start.

**What the touch path needs from the AP side:**

| Need | Status on mainline |
|---|---|
| SLPI running, dynamic user PD via FastRPC (`/dev/fastrpc-sdsp`) | done (notes/touch-fastrpc.md §7) |
| GPIO 89 / 125 not claimed by AP pinctrl or an AP IRQ | not referenced in the mata DTS: OK |
| LVS2 (SSC pads for the SPI) on | `regulator-always-on` on mata-touch (6af80eeb7bfd) |
| L6 / L28 | the SLPI votes them itself; AP always-on (4d281208c570) is harmless |
| SSC CX | the SLPI votes its own CX. Downstream additionally keeps the APSS proxy vote *enabled* at its floor (`qcom,keep-proxy-regs-on`: L27-level "rwsc" + LVS2, `disable_regulators()` only drops voltage and load). Mainline `qcom_pas_handover()` sets perf state 0 and drops the ssc_cx PD |
| A ready signal, a sensors client, HAP/NPA/clock votes from the AP | none found |
| Panel | not needed to read the product ID. Probably needed for frames (semi-incell), and the vendor only calls Start while the LCD is on |

**Which path gave rc=1 on the phone:** `FastRPC_Touch_UTF_Init` → `Utf_Init(NULL)` →
"Utf_Init() : UTF Handle is NULL" → 1 → "Utf_Init failed". SetParams and CloseSys failed the
same way. Nothing reached TOUCH_DRIVER: QDI open only happens inside a successful Init.

## 3. Vendor userspace before and around Init

- `TouchController::run()` (libhbtpfrmwk 0x178e4) first runs the INIT command
  synchronously. `ControlHandler::onExec` (0x1ac40, excerpt in
  `disasm/libhbtpfrmwk-ControlHandler-onExec.txt`) does, for INIT:
  1. `open(map)` = PA_Create + PA_Open (OpenSys), 0x1ace4;
  2. `setConfigParams(map)` = `setPAParam` → HBCFWriter → **PA_SetParams**, 0x1ae8c;
  3. `init()` = worker thread + **PA_DownloadFirmware** + **PA_Init**, 0x1aea4;
  4. on failure, `close()`.

  This corrects the order in notes/touch-skel-api.md §2.
- Then `EventMonitor::getDeviceStatus`. Only if the LCD is on: START →
  `DSPTouchProcessor::start` (libhbtpdsp 0xb110): gesture/hand processors, **PA_Start**, then
  a power-manager call (`[this+0xf8]` vtable +0x30). `InputDevice::wakeup` (0x14e1c) issues
  HBTP_SET_POWERSTATE (0x400454cb); that this slot is wakeup is likely but not decoded
  (Android packed relocations). Then `notifyDeviceStatus` → SetInputEvent (USB).
- Nothing else comes before Init. PA_* are thin wrappers (libhbtpdsp only imports
  `remote_handle64_open` from libadsprpc; the stub imports open/invoke/close). There is no
  HAP_power, `remote_handle_control`, SetTTW or SendCommand. The only hbtp ioctl before INIT
  is HBTP_SET_ABSPARAM (creates the input device). Power-sync mode is not used on mata.

## 4. What to do, ranked, each with a cheap test

Copy the fixed script first:

[host]
```
ssh root@172.16.42.1 'cat > /root/touch_test.py' < ~/mata/ref/hbtp/touch_test.py
```

Keep `dmesg -w` running in a second SSH session. The script takes `--until
opensys|setparams|fw|init|start|events` and `--hold N` (wait before teardown), and always
tears down by state.

1. **Harness fix (done): read the real handle.**

   [phone]
   ```
   ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp python3 /root/touch_test.py --until opensys
   ```
   Expect `utfHandle` ≠ 0 (an SLPI heap address) and `CloseSys rc=0`.

2. **Vendor order (done): SetParams before Init.**

   [phone]
   ```
   ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp python3 /root/touch_test.py --until setparams
   ```
   Expect `SetParams rc=0 errBitmap=0x0`. If bits are set, the script names the sub-packets;
   then try `--cfg-mode reser`. Never call Init with bit 2 set.

3. **Init: hardware open on the SLPI, and DSP heap growth.**

   [phone]
   ```
   ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp python3 /root/touch_test.py --until init --hold 20
   grep -E 'gpio(89|125) ' /sys/kernel/debug/gpio     # during the hold
   ```
   Expect `Init rc=0`, with GPIO 125 changing to input/pull-up and GPIO 89 to output/pull-up
   (configured by the SLPI).

   If Init returns 1, the likely cause is a failed `MM_malloc` in the user PD: Init allocates
   AFE buffers, algorithm memory and threads beyond the 280 KB context. Check dmesg for
   `fastrpc ... flag not supported 0x0` or `adding user allocated pages is not supported`
   (mainline `fastrpc_req_mmap`, drivers/misc/fastrpc.c:2163/2170), which come from the
   heap-growth and log-buffer reverse calls (apps_mem with rflags 0). Fix: accept those mmap
   requests on sid-0 sessions with pool pages (INIT_MMAP, method 4), as downstream did
   (notes/touch-fastrpc.md §6, item 2).
4. **Start: AFE detection.**

   [phone]
   ```
   ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp python3 /root/touch_test.py --until start --hold 10
   ```
   Do this with the panel on. Expect `Start rc=0`. rc=1 means "AFE not detected" (or the
   SPI/IRQ open failed silently in Init). In that case check during the hold:
   - L6/L28/LVS2 are enabled in `/sys/kernel/debug/regulator/regulator_summary`;
   - GPIO 89 is output-high after the reset pulse.

   Then try item 5.
5. **SSC CX proxy vote (low likelihood).** Test kernel hack: skip
   `qcom_pas_pds_disable()` in `qcom_pas_handover()` (drivers/remoteproc/qcom_q6v5_pas.c:401)
   for the SLPI, so ssc_cx stays voted as downstream keeps it. Retest item 4. A proper version
   would be a DT flag that keeps the proxy PDs on.
6. **Events.**

   [phone]
   ```
   ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp python3 /root/touch_test.py --seconds 15
   ```
   Touch the screen during the run. GetTouchEvent runs in a worker thread because it blocks
   on the DSP until an event arrives; Stop releases it. Read the x/y/id columns off the
   printed tuples.

Not needed (checked): HAP_power or DCVS requests from the AP, SetTTW/SendCommand before Init,
SetInputEvent before Init (optional, charger noise only), sysfs writes, hbtp power-sync ioctls,
a sensors client.

Diagnostics if a step fails without a clear reason: the skel logs through `HAP_debug_v2` and
the SLPI driver through its own message API. Both normally go to DIAG, not dmesg. With fastrpc
1.0.8, a runtime FARF mask file `<process>.farf` (here `python3.farf`, containing e.g. `0x1f`)
in `ADSP_LIBRARY_PATH` may route user-PD messages to the AP side. This is unverified for the
Fedora build.

## Files

- `ref/hbtp/touch_test.py`: fixed and reworked:
  - output buffers are shared with the caller;
  - vendor order, with Init refused unless the board config loaded;
  - `--until`, `--hold`;
  - threaded GetTouchEvent released by Stop;
  - teardown by state.
- `ref/hbtp/disasm/`:
  - helpers: `hexdis.py` (annotated skel disassembly, run in mata-build), `vstr.py`
    (string at vaddr), `mdt2elf.py` (rejoin .mdt/.bNN), `slpiview.py` (annotate a rizin
    listing of the SLPI), `slpi_tables.py` (rcinit/QDI/NPA tables);
  - excerpts: `skel-*.txt`, `slpi-*.txt`, `libhbtp*.txt`.

Regenerate the big listings:

[container]
```
cd /work/ref/hbtp/disasm
python3 mdt2elf.py /work/fw/modem_a/slpi_v2.mdt /tmp/slpi.elf
rizin -q -e scr.color=0 -e asm.bytes=false -e asm.lines=false -c 'pD 0x13b6a4 @ 0xb0141000' /tmp/slpi.elf > /tmp/slpi_b04.txt
python3 slpiview.py /tmp/slpi.elf /tmp/slpi_b04.txt b0177200 b01781e0
python3 hexdis.py ../rfsa/adsp/libFastRPC_UTF_Forward_skel.so Utf_Init qtc_open
```
