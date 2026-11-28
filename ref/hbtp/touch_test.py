#!/usr/bin/env python3
"""touch_test.py - drive the Essential PH-1 touch "skel" FastRPC methods by hand.

Bring-up probe for the QTC800S / HBTP touch stack on the SLPI. Runs ON THE PHONE
against Qualcomm's open-source libsdsprpc.so.1 (Fedora fastrpc 1.0.8), which
already opened the vendor skel successfully (notes/touch-fastrpc.md section 7).

Call order = the vendor's (libhbtpfrmwk TouchController::ControlHandler::onExec
INIT case: open -> setConfigParams -> init; see notes/touch-init.md):
  (a) open          remote_handle64_open(file:///libFastRPC_UTF_Forward_skel.so?...)
  (b) OpenSys   2   -> utfHandle (a DSP heap pointer, never 0 on success)
  (c) SetParams 11  hbtpcfg_qtc800s.dat; fills the board config (pins, SPI, rail)
                    and the sensor geometry. MUST come before Init: Init sends the
                    board config to the SLPI's TOUCH_DRIVER, and without SetParams
                    that config is all zeros (GPIO 0, no rail, SPI device 0).
  (d) DownloadFirmware 15  qtc800s_dsp.bin (20480 bytes, verbatim)
  (e) Init      3   opens TOUCH_DRIVER: board config, GPIO 89/125, NPA rail, SPI, IRQ
  (f) Start     5   powers + resets the AFE and reads its product ID ("AFE not detected!")
  (g) GetTouchEvent 12 in a worker thread for --seconds; it blocks on the DSP until a
                    touch event arrives, so the main thread calls Stop to release it
  teardown by state: Stop 6 -> DeInit 4 -> CloseSys 13 -> close

Defensive by design:
  - every step prints its return value and the script stops on the first error
  - never continues with utfHandle 0, never calls Init unless SetParams loaded the
    board config (errBitmap bit 2) and the other required sub-packets
  - --until stops after a given step (opensys, setparams, fw, init, start)
  - no device writes; only FastRPC invokes

Run (Fedora, Wi-Fi SSH, SLPI running, /dev/fastrpc-sdsp present):
  ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp python3 touch_test.py --until init
  ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp python3 touch_test.py --seconds 15

The 2026-10-07 run returned utfHandle 0 because buf() wrapped output bytearrays
with from_buffer_copy(), so the DSP wrote its outputs into a temporary copy. Every
later call then got utf=0 and the skel answered "UTF Handle is NULL" (rc 1).
"""
import argparse
import ctypes as C
import struct
import sys
import threading
import time


class remote_buf(C.Structure):
    _fields_ = [("pv", C.c_void_p), ("len", C.c_size_t)]


def REMOTE_SCALARS_MAKE(method, nin, nout):
    # bits 31..24 method, 23..16 nIn, 15..8 nOut, 7..4 nInH, 3..0 nOutH
    return ((method & 0xff) << 24) | ((nin & 0xff) << 16) | ((nout & 0xff) << 8)


class Skel:
    def __init__(self, lib="libsdsprpc.so.1"):
        self.lib = C.CDLL(lib)
        self.lib.remote_handle64_open.argtypes = [C.c_char_p, C.POINTER(C.c_uint64)]
        self.lib.remote_handle64_open.restype = C.c_int
        self.lib.remote_handle64_invoke.argtypes = [C.c_uint64, C.c_uint32, C.POINTER(remote_buf)]
        self.lib.remote_handle64_invoke.restype = C.c_int
        self.lib.remote_handle64_close.argtypes = [C.c_uint64]
        self.lib.remote_handle64_close.restype = C.c_int
        self.h = C.c_uint64(0)

    def open(self, uri):
        r = self.lib.remote_handle64_open(uri.encode(), C.byref(self.h))
        print("  open rc=%d handle=%#x" % (r, self.h.value))
        return r

    def invoke(self, sc, bufs):
        arr = (remote_buf * len(bufs))(*bufs)
        return self.lib.remote_handle64_invoke(self.h, sc, arr)

    def close(self):
        if self.h.value:
            print("  close rc=%d" % self.lib.remote_handle64_close(self.h))
            self.h.value = 0


def buf(b):
    """Wrap a buffer as a remote_buf (keeps a reference alive).

    bytes (inputs) are copied; a bytearray (outputs) is shared, so whatever the DSP
    writes lands in the caller's bytearray."""
    if isinstance(b, bytearray):
        b = (C.c_char * len(b)).from_buffer(b)
    elif isinstance(b, bytes):
        b = (C.c_char * len(b)).from_buffer_copy(b)
    rb = remote_buf(C.cast(b, C.c_void_p), C.sizeof(b))
    rb._keep = b
    return rb


# ---------------------------------------------------------------------------
# Method wrappers. Marshalling matches libfastrpc_utf_stub.so and the skel's
# FastRPC_Touch_skel_handle_invoke:
#
#  2 OpenSys        sc MAKE(2,0,1)  : out [i32 dummy, u32 utfHandle]   (handle at +4)
#  3 Init           sc MAKE(3,1,1)  : in  [u32 utf]          out [i32 dummy]
#  4 DeInit         sc MAKE(4,1,0)  : in  [u32 utf]
#  5 Start          sc MAKE(5,1,0)  : in  [u32 utf]
#  6 Stop           sc MAKE(6,1,0)  : in  [u32 utf]
# 11 SetParams      sc MAKE(11,2,1) : in  [u32 utf,u32 len] + [cfg]   out [u32 errBitmap]
# 12 GetTouchEvent  sc MAKE(12,1,1) : in  [u32 utf]          out [2440-byte block]
# 13 CloseSys       sc MAKE(13,1,0) : in  [u32 utf]
# 15 DownloadFw     sc MAKE(15,2,0) : in  [u32 utf,u32 len] + [fw]
#
# Return codes from the skel's Utf_* layer: 0 ok, 1 failure (incl. "UTF Handle is
# NULL"), 3 wrong state. UTF states: 1 opened, 2 initialized, 3 started, 4 stopped.
# ---------------------------------------------------------------------------
GTE_OUT = 0x988   # 2440: pTouchEvent(2420) + pLogInfo(16) + 4 pad, exactly as the stub

# Utf_SetParams failure bitmap bits and the sub-packets behind them
SUBPKT_BITS = {
    1: "0xc100 algorithm (UtfAlgo_SetConfig)",
    2: "0x44313c20 board/platform (pins, SPI, power rail)",
    3: "0x3d314216 framework (Utf_SetConfig)",
    4: "0xd100 pre-classifier",
    5: "0xf100 sensor",
    6: "0xe100 TSC (sensor geometry)",
    7: "'meta' (Meta_SetConfig)",
}
REQUIRED_MASK = 0x8e   # bits 1,2,3,7: Utf_SetParams' "required sub-packets" mask


def opensys(s):
    out = bytearray(8)
    r = s.invoke(REMOTE_SCALARS_MAKE(2, 0, 1), [buf(out)])
    dummy, utf = struct.unpack_from("<iI", out)
    print("  OpenSys rc=%d dummy=%#x utfHandle=%#x" % (r, dummy & 0xffffffff, utf))
    return r, utf


def set_params(s, utf, cfg):
    scal = struct.pack("<Ii", utf, len(cfg))
    out = bytearray(4)
    r = s.invoke(REMOTE_SCALARS_MAKE(11, 2, 1), [buf(scal), buf(cfg), buf(out)])
    bm = struct.unpack("<I", out)[0]
    print("  SetParams rc=%d errBitmap=%#x (cfg=%d bytes)" % (r, bm, len(cfg)))
    for bit, name in SUBPKT_BITS.items():
        if bm & (1 << bit):
            print("    rejected: bit %d %s" % (bit, name))
    return r, bm


def download_fw(s, utf, fw):
    scal = struct.pack("<Ii", utf, len(fw))
    r = s.invoke(REMOTE_SCALARS_MAKE(15, 2, 0), [buf(scal), buf(fw)])
    print("  DownloadFirmware rc=%d (len=%d)" % (r, len(fw)))
    return r


def init(s, utf):
    out = bytearray(4)
    r = s.invoke(REMOTE_SCALARS_MAKE(3, 1, 1), [buf(struct.pack("<I", utf)), buf(out)])
    print("  Init rc=%d initParam=%d" % (r, struct.unpack("<i", out)[0]))
    return r


def simple(s, utf, method, name):
    r = s.invoke(REMOTE_SCALARS_MAKE(method, 1, 0), [buf(struct.pack("<I", utf))])
    print("  %s rc=%d" % (name, r))
    return r


def decode_touch(out):
    """Decode the 2420-byte pTouchEvent block (offsets from stub IDL metadata)."""
    sLogInfoPresent = out[0]
    sSensorDataPresent = struct.unpack_from("<I", out, 4)[0]
    frameID = struct.unpack_from("<i", out, 8)[0]
    frames = []
    for f in range(5):                              # sTouchOutput[5], stride 372
        base = 12 + f * 372
        numFrame = out[base]
        isDrop = struct.unpack_from("<i", out, base + 4)[0]
        touches = []
        for t in range(10):                         # touch[10], stride 36
            tb = base + 8 + t * 36
            touches.append(struct.unpack_from("<9i", out, tb))
        frames.append((numFrame, isDrop, touches))
    return sLogInfoPresent, sSensorDataPresent, frameID, frames


T0 = time.monotonic()


def event_loop(s, utf, stop_evt, max_events):
    """GetTouchEvent blocks on the DSP until a touch event (or Stop) arrives."""
    for i in range(max_events):
        out = bytearray(GTE_OUT)
        r = s.invoke(REMOTE_SCALARS_MAKE(12, 1, 1), [buf(struct.pack("<I", utf)), buf(out)])
        if r != 0:
            print("  GetTouchEvent rc=%d (3 = exit signal)" % r)
            return
        _, sdp, frameID, frames = decode_touch(bytes(out[:2420]))
        active = []
        for fi, (nf, drop, touches) in enumerate(frames):
            for ti, v in enumerate(touches):
                if any(v):
                    active.append((fi, ti) + tuple(v))
        print("  t=%6.2fs GetTouchEvent #%d frameID=%d sensorData=%d touches=%s"
              % (time.monotonic() - T0, i, frameID, sdp, active[:4] if active else "none"),
              flush=True)
        if stop_evt.is_set():
            return


SKEL_URI = ("file:///libFastRPC_UTF_Forward_skel.so"
            "?FastRPC_Touch_skel_handle_invoke&_modver=1.0&_dom=sdsp")
STEPS = ["opensys", "setparams", "fw", "init", "start", "events"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lib", default="libsdsprpc.so.1")
    ap.add_argument("--fw", default="/mnt/vendor/etc/hbtp/qtc800s_dsp.bin")
    ap.add_argument("--cfg", default="/mnt/vendor/etc/hbtp/hbtpcfg_qtc800s.dat")
    ap.add_argument("--cfg-mode", choices=["raw", "reser"], default="raw",
                    help="raw = pass the .dat file as-is; reser = HBCFWriter re-serialize")
    ap.add_argument("--until", choices=STEPS, default="events",
                    help="stop after this step (then tear down cleanly)")
    ap.add_argument("--seconds", type=float, default=10.0,
                    help="how long to collect touch events before Stop")
    ap.add_argument("--max-events", type=int, default=200)
    ap.add_argument("--hold", type=float, default=0.0,
                    help="with --until: wait this many seconds before teardown "
                         "(inspect /sys/kernel/debug/gpio, regulators, dmesg)")
    ap.add_argument("--force-init", action="store_true",
                    help="call Init even if SetParams reported errors (never with bit 2)")
    ap.add_argument("--params-first", action="store_true", help=argparse.SUPPRESS)  # now default
    args = ap.parse_args()

    fw = open(args.fw, "rb").read()
    cfg = open(args.cfg, "rb").read()
    if args.cfg_mode == "reser":
        import hbcf_extract
        cfg = hbcf_extract.reserialize(cfg)
    last = STEPS.index(args.until)

    s = Skel(args.lib)
    state = 0    # mirrors the skel's UTF state: 1 opened, 2 initialized, 3 started

    def teardown():
        if args.hold > 0:
            print("  holding %.0f s before teardown" % args.hold)
            time.sleep(args.hold)
            args.hold = 0
        if state >= 3:
            simple(s, utf, 6, "Stop")
        if state >= 2:
            simple(s, utf, 4, "DeInit")
        if state >= 1:
            simple(s, utf, 13, "CloseSys")
        s.close()

    print("[a] open skel")
    if s.open(SKEL_URI) != 0:
        sys.exit("open failed")

    print("[b] OpenSys")
    r, utf = opensys(s)
    if r != 0 or utf == 0:
        s.close()
        sys.exit("OpenSys failed (rc=%d, utfHandle=%#x)" % (r, utf))
    state = 1
    if last == STEPS.index("opensys"):
        teardown(); print("done (--until opensys)"); return

    print("[c] SetParams")
    r, bm = set_params(s, utf, cfg)
    if r != 0 or bm & (1 << 2) or (bm & REQUIRED_MASK and not args.force_init):
        teardown(); sys.exit("SetParams failed: not calling Init (rc=%d errBitmap=%#x)" % (r, bm))
    if last == STEPS.index("setparams"):
        teardown(); print("done (--until setparams)"); return

    print("[d] DownloadFirmware")
    if download_fw(s, utf, fw) != 0:
        teardown(); sys.exit("DownloadFirmware failed")
    if last == STEPS.index("fw"):
        teardown(); print("done (--until fw)"); return

    print("[e] Init")
    if init(s, utf) != 0:
        teardown(); sys.exit("Init failed")
    state = 2
    if last == STEPS.index("init"):
        teardown(); print("done (--until init)"); return

    print("[f] Start")
    if simple(s, utf, 5, "Start") != 0:
        teardown(); sys.exit("Start failed (AFE not detected?)")
    state = 3
    if last == STEPS.index("start"):
        teardown(); print("done (--until start)"); return

    print("[g] GetTouchEvent for %.0f s (touch the screen)" % args.seconds)
    stop_evt = threading.Event()
    t = threading.Thread(target=event_loop, args=(s, utf, stop_evt, args.max_events), daemon=True)
    t.start()
    t.join(args.seconds)
    stop_evt.set()

    print("[stop] Stop (releases a blocked GetTouchEvent) + DeInit + CloseSys")
    simple(s, utf, 6, "Stop")
    state = 2
    t.join(3.0)
    if t.is_alive():
        print("  warning: GetTouchEvent still blocked after Stop")
    teardown()
    print("done")


if __name__ == "__main__":
    main()
