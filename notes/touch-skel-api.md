# Touch "skel" FastRPC API (FastRPC_Touch) — callable method layouts

Offline reverse-engineering (2026-10-07, no phone). Goal: everything needed to call the
vendor touch skel on the SLPI from our own Linux daemon. Sources, all under `ref/hbtp/`:

- `lib64/libfastrpc_utf_stub.so` — the IDL-generated FastRPC stub (interface `FastRPC_Touch`).
  **This is the authoritative source for the wire layout.** It embeds the QAIC "slim" IDL
  metadata object `FastRPC_Touch_slim`; decoding it gives every method's scalars value, the
  primary in/out block sizes, and each argument's type/offset/name. Cross-checked against the
  per-method stub disassembly (adrp/movk of the `sc` immediate, remote_arg setup).
- `lib64/libhbtpdsp.so` — `DSPTouchProcessor` / `PA_*` layer: the concrete call sequence and the
  values passed.
- `lib64/libhbtpfrmwk.so` — `ConfigManager` / `HBCFParser` / `HBCFWriter` / `InputDevice` /
  `EventMonitor` / `TouchController`: config parsing, the uinput-equivalent, display/charger
  handling.
- `rfsa/adsp/libFastRPC_UTF_Forward_skel.so` — the Hexagon skel itself (symbol names only used
  here, to confirm the methods exist and match).

What is **certain**: the per-method `sc` values, the number and direction of buffers, the packed
scalar block layout, and the sizes/offsets of every field (these come from the type descriptors,
not from guessed names). The HBCF container format is **proven** — all 10 data sub-packets of
`hbtpcfg_qtc800s.dat` match their own SHA1 checksums (`hbcf_extract.py --verify`). What is
**inferred**: the semantic field names inside the GetTouchEvent per-touch record (the IDL reuses
names), and that passing the raw `.dat` to SetParams is accepted by the skel (the vendor
re-serializes; the parser ignores the trailing CkSm). These need one on-device confirmation.

Phone serial is never referenced here.

---

## 0. Handle model (two opens, one used)

`PA_Create` (libhbtpdsp @0x15584) does **two** opens, storing into a 32-byte ctx:

| ctx off | field | how |
|---|---|---|
| +0  | targetMode | `strncmp(domain,"sdsp")` → 2; `"adsp"` → 1 |
| +8  | SDSP user-PD handle | `remote_handle64_open("\'\":;./\\attachuserpd&_dom=sdsp", &ctx[8])` |
| +16 | **skel/domain handle** | `FastRPC_Touch_open("file:///libFastRPC_UTF_Forward_skel.so?FastRPC_Touch_skel_handle_invoke&_modver=1.0&_dom=sdsp", &ctx[16])` |
| +24 | **utfHandle** (u32) | written by OpenSys (`ppDtf`), passed as 1st inarg to every later method |

`FastRPC_Touch_open` is just `b remote_handle64_open` (stub @0x24f4). All `FastRPC_Touch_UTF_*`
and `FastRPC_Touch_skel_handle_invoke` are `b remote_handle64_invoke` on the **skel handle
(ctx+16)**. In our proven test (notes/touch-fastrpc.md §7) quic/fastrpc 1.0.8's
`remote_handle64_open` of the `file:///…skel.so?…` URI succeeds and *implicitly creates the user
PD*, so **our daemon only needs that one open** — the `\attachuserpd` open is an internal detail
of the vendor libadsprpc. Then `remote_handle64_invoke(handle, sc, remote_arg*)`.

`remote_handle64_close(ctx+16)` and (for the SDSP PD) ctx+8 on teardown.

---

## 1. Method table (from `FastRPC_Touch_slim`)

`sc = REMOTE_SCALARS_MAKE(method, nIn, nOut)` = `(method<<24)|(nIn<<16)|(nOut<<8)`
(bits 7..0 are inHandles/outHandles, always 0 here). "primIn/primOut" = the leading packed
scalar buffer the IDL always emits for by-value args; "seq" args add their **own** buffer and
their byte length goes into the primIn block.

| # | name | sc | in | out | primIn | primOut | arguments (C prototype as the caller sees it) |
|--|--|--|--|--|--|--|--|
| 0 | open | 0x00020001 | 2 | 0 | — | — | (internal: `remote_handle64_open(uri,&h)`) |
| 1 | close | 0x00000010 | 0 | 0 | — | — | (internal: `remote_handle64_close(h)`) |
| 2 | UTF_OpenSys | 0x02000100 | 0 | 1 | 0 | 8 | `OpenSys(h, int32* pOpenParam_dummy, uint32* pUtfHandle)` |
| 3 | UTF_Init | 0x03010100 | 1 | 1 | 4 | 4 | `Init(h, uint32 utf, int32* pInitParam_dummy)` |
| 4 | UTF_DeInit | 0x04010000 | 1 | 0 | 4 | 0 | `DeInit(h, uint32 utf)` |
| 5 | UTF_Start | 0x05010000 | 1 | 0 | 4 | 0 | `Start(h, uint32 utf)` |
| 6 | UTF_Stop | 0x06010000 | 1 | 0 | 4 | 0 | `Stop(h, uint32 utf)` |
| 7 | UTF_GetLogBufSize | 0x07010100 | 1 | 1 | 4 | 4 | `GetLogBufSize(h, uint32 utf, int32* pSize)` |
| 8 | UTF_SetLogMask | 0x08010000 | 1 | 0 | 8 | 0 | `SetLogMask(h, uint32 utf, int32 mask)` |
| 9 | UTF_ToggleLogging | 0x09010000 | 1 | 0 | 5 | 0 | `ToggleLogging(h, uint32 utf, uint8 enable)` |
|10 | UTF_GetConfigProperty | 0x0a010200 | 1 | 2 | 8 | 4 | `GetConfigProperty(h, uint32 utf, {uint8* buf,int len}, enum* ret)` |
|11 | UTF_SetParams | 0x0b020100 | 2 | 1 | 8 | 4 | `SetParams(h, uint32 utf, {uint8* cfg,int len}, uint32* pSubPktErrBitmap)` |
|12 | UTF_GetTouchEvent | 0x0c010100 | 1 | 1 | 4 | 2440 | `GetTouchEvent(h, uint32 utf, void* pTouchEvent /*2420+16*/)` |
|13 | UTF_CloseSys | 0x0d010000 | 1 | 0 | 4 | 0 | `CloseSys(h, uint32 utf)` |
|14 | UTF_FlushLog | 0x0e010100 | 1 | 1 | 8 | 0 | `FlushLog(h, uint32 utf, {uint8* log,int len})` |
|15 | UTF_DownloadFirmware | 0x0f020000 | 2 | 0 | 8 | 0 | `DownloadFirmware(h, uint32 utf, {uint8* fw,int len})` |
|16 | UTF_SetTTW | 0x10010000 | 1 | 0 | 8 | 0 | `SetTTW(h, uint32 utf, uint32 ttwMask)` |
|17 | UTF_Debug_ReadAfeReg | 0x11010100 | 1 | 1 | 12 | 0 | `ReadAfeReg(h, uint32 utf, uint16 addr, uint16 n, {uint16* out,int n})` |
|18 | UTF_Debug_WriteAfeReg | 0x12020000 | 2 | 0 | 12 | 0 | `WriteAfeReg(h, uint32 utf, uint16 addr, uint16 n, {uint16* in,int n})` |
|19 | UTF_SendCommand | 0x13030200 | 3 | 2 | 17 | 8 | `SendCommand(h, uint32 utf, int32* result, {uint8* cmd,int}, {int32* args,int}, uint32* outUsed, {uint8* out,int}, uint8 accessLevel)` |
|20 | UTF_SetInputEvent | 0x14010000 | 1 | 0 | 16 | 0 | `SetInputEvent(h, uint32 utf, {int32 eventId,int32 usbState,int32 hdmiState})` |
|21+| AUE_* (gestures / hand biometrics) | — | — | — | — | — | not needed for basic touch; see §9 |

Note the `method` byte is the **high** byte of `sc` (method = sc >> 24), matching
`FastRPC_Touch_skel_handle_invoke` on the DSP side. The earlier "method 17/18 register, 19
command" numbering in notes/touch.md is correct.

### Exact marshalling (how the stub builds the remote_arg array)

The IDL stub puts by-value scalars into a packed **primary input buffer** `_in0`, any `seq<T>`
payload into its **own** input buffer (its length going into `_in0`), and by-value out-scalars
into a **primary output buffer**. For each method the remote_arg array is `[in0, in1…, out0, out1…]`
(inputs first, then outputs), `len(array) = nIn + nOut`.

Concretely (verified field-by-field against the disassembly):

- **OpenSys (2)** — `remote_arg[1] = {&out0, 8}`, out0 = `struct{ int32 dummy; uint32 utfHandle }`.
  No inputs. `utfHandle` (second word) is what every later call needs.
- **Init (3)** — `in0 = {&utf, 4}` (one u32); `out0 = {&dummy, 4}`.
- **Start/Stop/DeInit/CloseSys (5/6/4/13)** — `in0 = {&utf, 4}`. no output.
- **SetParams (11)** — `in0 = {_in0, 8}` where `_in0 = struct{ uint32 utf; int32 cfgLen }`;
  `in1 = {cfgptr, cfgLen}` (the config packet, see §3); `out0 = {&errBitmap, 4}`.
- **GetTouchEvent (12)** — `in0 = {&utf, 4}`; `out0 = {outbuf, 0x988=2440}`. The stub allocates
  2440, invokes, `memcpy`s the first 0x974 (2420) bytes to the caller's `pTouchEvent`, and copies
  the trailing 16 bytes to a separate `pLogInfo`. **So allocate 2440 and read 2420 as the struct
  (§4), 16 as pLogInfo.**
- **DownloadFirmware (15)** — `in0 = {_in0, 8}`, `_in0 = struct{ uint32 utf; int32 fwLen }`;
  `in1 = {fwptr, fwLen}`. no output.
- **Debug_ReadAfeReg (17)** — `_in0 = struct{ uint32 utf; uint16 addr; uint16 nRegs }` (12 bytes,
  the last 4 are the out-seq length `nRegs`); `out0 = {u16buf, nRegs*2}`.
- **SendCommand (19)** — `_in0` (17 bytes) = `{ uint32 utf; int32 result_placeholder; uint32
  cmdLen; uint32 argsLen; uint32 outCap; uint8 accessLevel }`; `in1 = cmd bytes`; `in2 = args
  int32[]`; `out0 = {&result,&outUsed} (8)`; `out1 = out bytes`. (grip/smoothing go through here.)

Python that builds these for the bring-up path is in `ref/hbtp/touch_test.py` (functions
`opensys/init/download_fw/set_params/start/stop/close_sys/get_touch_event`); the `sc` constants
there were checked to equal the stub's immediates (0x02000100, 0x03010100, 0x05010000,
0x0b020100, 0x0c010100, 0x0f020000, …).

---

## 2. Vendor call sequence and concrete values

From `DSPTouchProcessor` (libhbtpdsp) and `TouchController` (libhbtpfrmwk):

```
TouchController::init()                         # loads config (§3), opens /dev/hbtp_input (§6)
TouchController::run()  -> start(sync)          # if LCD on
 -> ControlHandler "INIT":
      DSPTouchProcessor::open(map)              # PA_Create (2 opens) -> PA_Open = OpenSys(2)
      DSPTouchProcessor::init()                 # spawns SCHED_FIFO touch thread, then:
        PA_DownloadFirmware(ctx, AFE_FIRMWARE_FILE)   # = DownloadFirmware(15), qtc800s_dsp.bin
        PA_Init(ctx)                            # = Init(3)            (NO config here)
 -> ControlHandler "START":
      DSPTouchProcessor::start()                # = PA_Start = Start(5)   (state 4->? gate)
   setConfigParams(map) -> setPAParam(map):     # = SetParams(11), config packet (§3)
      HBCFWriter writes the whole config map -> ImTc packet -> PA_SetParams
 touch thread: DSPTouchProcessor::processTouch():
   loop { PA_GetTouchEvent(ctx, &ev) = GetTouchEvent(12); InputDevice::injectTouch(&ev) }
```

- **OpenSys** takes no payload; returns `utfHandle`.
- **DownloadFirmware**: the file `qtc800s_dsp.bin` (20480 bytes) is read with `fopen(...,"r")`,
  ftell/rewind/fread, and passed **verbatim** (`PA_DownloadFirmware` @0x164f0, calls at
  `DSPTouchProcessor::init` @0xa434). No transform. Length = file size.
- **Init** gets only `utfHandle`. There is **no** config argument to Init (the slim `pInitParam`
  is a 4-byte output `dummy`). All configuration is SetParams.
- **SetParams**: `setPAParam` (@0xb9c4) builds an HBCFWriter packet from the current
  `SerializableMap` (the full parsed config) and passes `{ptr,len}` + `&errBitmap`. The map is
  what `ConfigManager::getConfigParameters` returned, i.e. the whole `hbtpcfg_qtc800s.dat`
  content (§3). `errBitmap != 0` means some sub-packets were rejected (logged, non-fatal).
- **Start**: only `utfHandle`. DSPTouchProcessor gates on an internal state (must be past
  Init/DownloadFirmware).
- **GetTouchEvent** (§4): blocking on the DSP side (it waits for the next AFE frame / timeout);
  only `utfHandle` in, 2440 out. The vendor runs it in a `SCHED_FIFO` thread
  (`DSPTouchProcessor::touchThreadLoop` sets SCHED_FIFO prio 1, `prctl(PR_SET_NAME,
  "DSPTouchProcessor")`). It calls `PA_GetTouchEvent` back-to-back with no sleep; a non-zero
  return of DTF code 3 ("UTF exit signal") ends the loop, 15 fingers logic, etc.
- **Display off → Stop(6)**, **display on → Start(5)** (`TouchController::onDeviceStatusChanged`
  LCD ON→`start`, LCD OFF→`stop`, @0x15400). On blank it also optionally sends gesture/TTW via
  `SetTTW(16)` with a bitmask (`enableWakeup`: doubleTap=mask|1, gesture=mask|2, hand=mask|4).
- **USB / charger state → SetInputEvent(20)**: `PA_SendDeviceEvent` (@0x16964) builds
  `struct{ int32 eventId; int32 usbState; int32 hdmiState }`. `eventId` 1 = USB, 2 = HDMI.
  usbState: 1 if connected else 0; the HBTP uses it for charger-noise mitigation. On our mainline
  daemon this is optional but recommended (forward `/sys/class/power_supply/usb/online`).
- **Shutdown**: Stop(6) → DeInit(4) → CloseSys(13) → close handle.

grip/smoothing (`hbtp_cmd.sh`) go through **SendCommand(19)** with a command name string
("enableGripRejection", "setSmoothing") and int args; optional, not needed to get touches.

---

## 3. Config blobs (what SetParams / DownloadFirmware get)

`hbtpcfg_qtc800s.dat` is an `ImTc` container (`hbcf_extract.py` decodes & verifies it):

```
header: 'ImTc', u32 pkt_id=0xa000, u32 0, u32 total_len
sub-packets (u32 sub_id, u32 len, body): each body is a flat entry list
  0x6174656d 'meta'   188762   parameter descriptions (names), not sent to the DSP as params
  0x43152511           1754    algorithm params group (ids 0x100..0x129, 0x200..0x20b)
  0x0000c100         264891    big AFE blob (c100)
  0x0000c400            131
  0x3d314216 '..1='     248
  0x0000c500            189
  0x44313c20 ' <1D'     986    BOARD config (pins/SPI/power rail; ids under 0x3c20) — see notes/touch.md
  0x0000d100            238
  0x0000f100          32793
  0x0000e100          22862
  0x6d536b43 'CkSm'     520    SHA1 checksums of every other sub-packet (NOT sent to the DSP)
```

Entry wire format (one entry): `u32 word` (top byte = type, low 24 bits = id) + `u32 len`
(incl. 8-byte header) + value. Types: 0 blob, 1 u32, 2 i32, 3 u16, 4 i16, 5 f32, 6 bool, 7 str,
8 set, 9 array, 10 u8, 11 i8 (from `HBCFParser::parseValueEntry`'s jump table and the matching
`SerializableValue` constructors). Arrays/sets nest. Checksum = `SHA1(salt(13B) || subpacket)`,
salt = `a013da84a49b6b1aa5020356cc` (`verifyWithChecksum` @0x26eb0). **All 10 verify.**

What SetParams actually receives: `setPAParam` serializes the **whole** parsed config map via
`HBCFWriter`. `HBCFWriter::writeConfig` → `writePacket` produces sub-packets keyed by the map's
top-level ids (the sub-packet ids above), **dropping CkSm** (the parser never put it in the data
map) and keeping meta. So two equivalent ways to produce the SetParams packet:

- **raw**: pass the original `.dat` bytes unchanged. The skel's `Utf_SetParams` parses `ImTc` and
  ignores the trailing CkSm; this is the simplest and the recommended first attempt.
- **reser**: `hbcf_extract.py --setparams-reser` emits the HBCFWriter-faithful packet (meta + 9
  data sub-packets, no CkSm; 324230 bytes). Use if raw is rejected.

`hbcf_extract.py` (added) does both plus `--verify` / `--dump`. The AFE firmware
`qtc800s_dsp.bin` needs **no** extraction — it is passed to DownloadFirmware as-is.

The `SystemProfile` values the vendor also sets (hardcoded in `ConfigManager::init` @0x1ccb8,
not from the .dat): UTF_SKEL_LIB=`libFastRPC_UTF_Forward_skel.so`,
AFE_FIRMWARE_FILE=`qtc800s_dsp.bin`, CONFIG_FILE=`hbtpcfg.dat` (overridden per panel/soc; for the
NT35597/Sharp mata it resolves to `hbtpcfg_qtc800s.dat` via `loader.cfg`), TARGET_DSP from the
`PLATFORM` group's id 0x40020 (=`"sdsp"` when value==1). These only pick which files to load; the
daemon just hardcodes the three mata files.

---

## 4. GetTouchEvent output struct (2420 bytes + 16-byte pLogInfo)

Offsets/sizes are exact (from the slim type descriptors). Field **names** inside the per-touch
record are the IDL's and are reused/ambiguous — confirm the x/y/id columns live (the test program
prints raw+decoded). Layout:

```
pTouchEvent (2420 bytes):
  0x000  u8    sLogInfoPresent
  0x004  u32   sSensorDataPresent
  0x008  i32   frameID
  0x00C  sTouchOutput[5]   (stride 0x174 = 372)      # up to 5 frames/events per poll
           +0x00 u8   numFrame
           +0x01 u8   frame
           +0x04 i32  isDropFrame
           +0x08 touch[10]  (stride 0x24 = 36)       # up to 10 fingers
                    9 x i32: (numTouch, pt, buttonStatus, id, x, y, bStylus, major, minor)
           +0x170 u8  orientation (+pad to 372)
  0x750  u8    hasOrientation
  0x754  area (544 bytes):
           +0x000 i16  ROI[144]          (288 bytes)   # capacitive ROI image
           +0x120 i16  accelBuffer[128]  (256 bytes)
pLogInfo (16 bytes, copied separately):
  0x00   u64   nLogBufferAppsAddr
  0x08   u32   nLogBufferSize
```

(`sSensorData`/`sTouchEvent` are the nested struct wrappers; `MAX 5 events` and `10 fingers` are
confirmed by `processTouch`'s "numOfEvents larger than MAX(5)" clamp and the 10-finger loop.)

How libhbtpfrmwk consumes it (`InputDevice::injectTouch`, @0x14c60, into `/dev/hbtp_input`
`HBTP_SET_TOUCHDATA` ioctl `0x429854ca`, struct `hbtp_input_mt`): per active touch it writes
`{active, tool, x, y, pressure=major? , major, minor, orientation}` into `hbtp_input_touch`,
clamping x to [pixelX_min,pixelX_max] and y to [pixelY_min,pixelY_max] from the PLATFORM group
(NUM_RX_PIXEL id 0x80001 = 0x0a00=2560? and NUM_TX_PIXEL id 0x80000 = 0x0520=1312, matching
notes/touch.md "2560/1312"). For our uinput daemon: read `frameID`, iterate the 5×10 touches,
take the ones with a live flag, map `id`→MT slot, `x`,`y`→ABS_MT_POSITION_X/Y, and
`major`/`minor`/`orientation`→ABS_MT_TOUCH_MAJOR/MINOR/ORIENTATION. The PLATFORM group gives the
pixel extents: `NUM_TX_PIXEL` (id 0x80000) = 2560, `NUM_RX_PIXEL` (id 0x80001) = 1312 (matches
the config group-8 "2560/1312"; the NT35597 panel is 1440x2560, so the AFE grid is scaled to the
panel in-skel). **Confirm the exact column for x,y,id and the axis scale on-device** (the test
program dumps them).

---

## 5. /dev/hbtp_input ioctls (reference; a uinput daemon replaces these)

From `InputDevice` (libhbtpfrmwk) + `downstream/.../uapi/linux/hbtp_input.h`:

| ioctl | value | struct | used by |
|---|---|---|---|
| HBTP_SET_ABSPARAM | 0x400854c9 | `hbtp_input_absinfo` | `init()` (builds the input device: X 0..maxX, Y 0..maxY, codes ABS_MT_*) |
| HBTP_SET_TOUCHDATA | 0x429854ca | `hbtp_input_mt` (0x298) | `injectTouch()` |
| HBTP_SET_POWERSTATE | 0x400454cb | enum (0 ON / 1 OFF) | `wakeup()`/`suspend()` → L28+L6 on/off |
| HBTP_SET_KEYDATA | 0x400854cc | `hbtp_input_key` | `injectButton()` |
| HBTP_SET_SYNCSIGNAL | 0x400454cd | enum | `signalResume()`/`signalSuspend()` (only in power-sync mode, unused on mata) |
| HBTP_SET_POWER_CTRL | 0x400454ce | enum | `init()` only if DISPLAY_SYNC (unused on mata) |
| HBTP_SET_SENSORDATA | 0x422054cf | `hbtp_sensor_data` | `injectSensor()` (ROI/accel to sysfs) |

Our plan uses uinput instead of porting `hbtp_input`, so these are only a cross-reference for the
field semantics.

---

## 6. Power / display / charger prerequisites the daemon must handle

- **Regulators**: the touch AFE rails are **vcc_ana = PM8998 L28 (3.008 V, 50 mA)** and
  **vcc_dig = PM8998 L6 (1.808 V, 15 mA)**. Downstream's `hbtp` node enables them on
  `HBTP_SET_POWERSTATE ON`. On mainline there is no hbtp driver, so enable L28+L6 ourselves
  (DT `regulator-output` nodes like the OTG VBUS, or `regulator-always-on`), **before**
  OpenSys/Init. The SLPI also votes NPA rail `/pmic/client/touch_screen` (board config, group
  0x3c20) but that does not substitute for the AP-side LDO enable on mainline. GPIO 89 (reset)
  and GPIO 125 (IRQ) are driven **by the SLPI** — do **not** request them from AP pinctrl/IRQ
  (an AP IRQ request would retarget GPIO 125 to APSS). See notes/touch.md §1/§6.
- **Panel**: the QTC800S is semi-incell — the NT35597 panel must be powered and scanning for the
  AFE to detect frames. Order relative to the DRM panel power-on needs on-device testing (the
  skel logs "AFE not detected!" / "Reading Product ID" / "Product ID = 0x%04x" if the AFE is up).
- **Display blank/unblank**: the daemon should call **Stop(6)** on panel blank and **Start(5)** on
  unblank (hook DRM DPMS / backlight `bl_power`). For tap-to-wake, `SetTTW(16)` with a mask before
  blank. Vendor logic: `TouchController::onDeviceStatusChanged` (LCD on→start, off→stop).
- **USB/charger "usbState"**: forward it with **SetInputEvent(20)**
  (`{eventId=1, usbState=online, hdmiState}`) to enable charger-noise mitigation; optional.
  Source it from `/sys/class/power_supply/usb/online`. (`EventMonitor` reads the same sysfs.)
- No ADSP involvement — target is the **SDSP (SLPI)** only.

---

## 7. Minimal test program

`ref/hbtp/touch_test.py` (Python 3, ctypes against `libsdsprpc.so.1`). Steps (a)–(g) with a
Stop/CloseSys teardown, each printing its return value and **stopping on the first error**;
GetTouchEvent is polled a bounded number of times (`--polls`, default 20) with a short delay —
**no infinite loops**. It performs **no device writes**, only FastRPC invokes on the
already-proven handle. Run on the phone (over Wi-Fi SSH) after L28/L6 are enabled and the SLPI is
up:

```
[phone] ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp \
        DSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp \
        python3 /root/touch_test.py \
          --skel-dir /mnt/vendor/lib/rfsa/adsp \
          --fw  /mnt/vendor/etc/hbtp/qtc800s_dsp.bin \
          --cfg /mnt/vendor/etc/hbtp/hbtpcfg_qtc800s.dat
```

Add `--no-start` to stop after SetParams, `--cfg-mode reser` to send the re-serialized packet,
`--polls N`/`--poll-delay S` to bound the event loop. Expected: each step `rc=0`; OpenSys prints a
non-zero `utfHandle`; with a finger on the screen, GetTouchEvent prints `touches=[(frame, idx,
id, x, y), …]` with x in ~0..1439 (or the config scale) and y in ~0..2559.

`hbcf_extract.py` (added) is imported by `--cfg-mode reser` and also usable standalone
(`--verify`, `--dump`, `--setparams-raw`, `--setparams-reser`).

---

## 8. Certain vs inferred — summary

Certain (from IDL metadata / disassembly / verified checksums):
- All method numbers, `sc` values, buffer counts/directions, packed-scalar layouts.
- GetTouchEvent struct **sizes and offsets** (2420 + 16), 5 frames × 10 touches, ROI/accel.
- Two-handle open model; utfHandle flow; OpenSys has no input and Init takes no config.
- DownloadFirmware gets `qtc800s_dsp.bin` verbatim; SetParams gets the ImTc config packet.
- HBCF container format (10/10 sub-packet SHA1s match).
- Power rails (L28/L6), ioctl numbers, blank/unblank + usbState handling.

Inferred (confirm on-device, one run):
- Semantic names of the 9 i32 per-touch columns (which is id/x/y/pressure). Sizes are exact; the
  test program dumps raw+decoded so the columns can be read off a real finger.
- That the skel accepts the **raw** `.dat` as the SetParams packet (vendor re-serializes; parser
  ignores CkSm). Fallback: `--cfg-mode reser`.
- Exact power-on ordering vs the NT35597 panel (semi-incell dependency).
