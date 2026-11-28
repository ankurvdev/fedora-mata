# Touch: why the SLPI dies on the first FastRPC open, and what changes

Offline analysis (2026-10-07), no phone access. Sources: vendor `ref/hbtp/lib64/libadsprpc.so`
(sha256 a6ad3325...8f1c, disassembled with aarch64 objdump; addresses below are file vaddrs),
`libhbtpdsp.so`, downstream `drivers/char/adsprpc.c`, quic/fastrpc v1.0.8 (the Fedora
`libadsprpc.so.1` used in the test), mainline `drivers/misc/fastrpc.c` on mata-touch.

The failing runs: `touch_open.py` (quic/fastrpc 1.0.8) opened
`file:///libFastRPC_UTF_Forward_skel.so?FastRPC_Touch_skel_handle_invoke&_modver=1.0&_dom=sdsp`
on linux-test (mata-test + the two touch commits, `CONFIG_DMABUF_HEAPS_SYSTEM=y`). Log: three times
"dsp information is incorrect err: -1", then ~2.5 s later an SLPI watchdog bite.

## Result

Ranked root-cause hypotheses:

1. **Most likely: the SLPI was handed memory it cannot (or must not) access.** The SDSP context
   bank has no SMMU (sid 0), so the DSP gets raw physical addresses, and downstream gives it only
   physically contiguous ION memory from `adsp_region` that is hyp-assigned to HLOS + VMID 38.
   Mainline only did that for invoke buffers and the remote heap. In the test:
   - before 62510a3, the 2 MiB user-PD init memory came from the context-bank device (default CMA,
     not assigned to the SLPI);
   - in both runs, libadsprpc 1.0.8's listener passes its rpcmem buffers by dma-buf fd, and
     rpcmem takes them from `/dev/dma_heap/system` (scattered pages, about half of RAM above
     4 GiB). Mainline maps such a dma-buf through the IOMMU-less context bank and tells the DSP
     only the first segment's address plus the full length. The SLPI then reads or writes pages
     that are not part of the buffer and are not assigned to it. That also fits the AP side
     degrading afterwards (SSH stopped working).
   The timing fits too. In 1.0.8 the 2nd and 3rd capability query run only after INIT_CREATE
   succeeded (`domain_init()`, fastrpc_apps_user.c:3920-3970), so the user PD was created. The
   crash came ~2.5 s later, while the listener was serving the skel load.
2. Legacy-protocol gaps on the 2017 SLPI firmware. These cause errors, not the watchdog seen:
   - heap growth: downstream maps an rpcmem fd with INIT_MMAP (method 4); mainline rejects
     user pages, and 1.0.8 falls back to MEM_MAP (method 10), which this firmware probably lacks;
   - the capability query invokes handle 2, which the firmware answers with -1.
3. Wrong VMID: unlikely. 38 is what this phone's own kernel uses for the SDSP channel, and the
   Android log shows HBTP using that channel (section 3).
4. Skel or touch-hardware side effects (rails off, AFE): unlikely at the open stage. The touch
   QDI driver only works after OpenSys/Init, which the test never reached.

Done on mata-touch (build-tested: `drivers/misc/fastrpc.o` with W=1 and no warnings, dtbs,
checkpatch clean):

- `852b1dcf22e6` misc: fastrpc: Keep DSP memory in the shared region without SMMU (supersedes
  the init-memory special case of 62510a3)
- `ec0fdb6642b7` arm64: dts: qcom: msm8998-essential-mata: Allow more SLPI FastRPC sessions
- new tool `ref/hbtp/fastrpc-sdsp-probe.c` (step-by-step probe, no libadsprpc, no dma-bufs;
  compiles cleanly for x86 glibc and aarch64 musl)

Not changed: mata-test/linux-test (cherry-pick the two commits there), notes/test-config-delta.txt
(recommend dropping `CONFIG_DMABUF_HEAPS_SYSTEM=y`, see section 6).

## 1. "attachuserpd" on the SDSP: vendor vs quic/fastrpc vs mainline

**Vendor libadsprpc.so** (Android, 2017 era, `/dev/[a|s|m|c]dsprpc-smd` ABI):

| What | Where | Value |
|---|---|---|
| URI prefixes | `remote_handle_open` @0x4940-0x4ab0 | `attachguestos` -> hlist[d].mode (+0x60) = 0; `createstaticpd` -> 1 (+0x68 = name); `attachuserpd` -> -1 |
| Default mode per domain | .rodata @0x17040 = {-1, -1, 0, -1}; init @0x5dd4-0x5e98 | adsp/mdsp/cdsp = user PD, **sdsp = 0 = attach to the guest OS (root PD)** |
| HBTP override | libhbtpdsp `PA_Create` @0x156ac-0x15708 | logs "target domain is SDSP", opens `"\attachuserpd&_dom=sdsp"`, then "SDSP UserPD is opened" |
| Device | @0x3ce0-0x3d4c | opens `/dev/sdsprpc-smd`, on ENOENT `/dev/adsprpc-smd`; `FASTRPC_IOCTL_GETINFO` (0xc0045208) with the domain; info bit 0 = "session has SMMU", stored at +0x84 |
| mode 0 | @0x3d9c | `FASTRPC_IOCTL_INIT` (0xc0285206) flags = INIT_ATTACH (0); ENOTTY tolerated |
| mode 1 | @0x3ffc-0x4090 | INIT flags = CREATE_STATIC (2), file = name, memlen = 2 MiB |
| mode -1 (attachuserpd) | @0x3ef0 `cmp domain-1, #2; b.cc` | for mdsp/sdsp **no shell file is opened** (adsp/cdsp load `fastrpc_shell_N`) |
| | @0x41e8-0x4270 | attrs from `fastrpc.process.attrs` / `ADSP_PROCESS_ATTRS`, default 0 |
| | @0x4380-0x43b4 | flags = INIT_CREATE (1), file = NULL, filelen = 0, filefd = -1, memlen = max(4*filelen, 2 MiB) rounded to 1 MiB = **2 MiB** |
| | @0x43b8-0x43cc | mem = `rpcmem_alloc(0, RPCMEM_HEAP_DEFAULT, 2 MiB)`, memfd = `rpcmem_to_fd(mem)` |
| | @0x44f8 / @0x452c | attrs == 0: `FASTRPC_IOCTL_INIT`; else `FASTRPC_IOCTL_INIT_ATTRS` (0xc030520a) |
| rpcmem default heap | @0xda6c-0xdab4, helper @0x316c | session without SMMU (sdsp): ION heap mask 1<<22 = ION_ADSP_HEAP_ID, a DMA (CMA) heap on `adsp_region` (downstream.dts:6203-6207, 22101-22108); else system heap 1<<25 |

So HBTP creates a **dynamic user PD** on the SLPI (INIT_CREATE, no shell, the SLPI uses its
built-in `fastrpc_shell_2`, 2 MiB init memory from a physically contiguous ION ADSP-heap buffer).
It is neither an attach nor the sensors PD. Neither this downstream kernel nor this library has
any "attach sensors" mode.

**quic/fastrpc 1.0.8:** `attachuserpd` sets `hlist[domain].dsppd = USERPD`
(src/fastrpc_apps_user.c:1704-1708), which is the default for SDSP anyway (`attach_guestos()`,
:3069). `remote_init()` USERPD branch (:3680-3740): `open_shell()` (a missing shell is fine for
SDSP, :3440), then `ioctl_init(FASTRPC_INIT_CREATE, file NULL, filelen 0, filefd -1, attrs)`
-> src/fastrpc_ioctl.c:33-40 -> **`FASTRPC_IOCTL_INIT_CREATE`** (memlen is not passed).

**Mainline:** `fastrpc_init_create_process()` sends FASTRPC_RMID_INIT_CREATE (method 6, 4 in
args) with the same `{id, namelen, filelen, pageslen, attrs, siglen}` header, `current->comm`, no
file, and one page `{addr, 2 MiB}`. That is the same message as downstream (adsprpc.c:1771-1848,
`REMOTE_SCALARS_MAKE(6, 4, 0)`) and the same 2 MiB. INIT_ATTACH = vendor mode 0;
INIT_ATTACH_SNS (pd 2) and INIT_CREATE_STATIC are not used by the vendor stack for sdsp.

## 2. Downstream SDSP handling vs mainline

| | downstream adsprpc.c | mainline before 852b1dc |
|---|---|---|
| channel | `gcinfo[2]` "sdsprpc-smd", glink edge "dsps", `.vmid = VMID_SSC_Q6` = 38 (:60, :349-356); non-secure (:1623-1624) | label sdsp, `qcom,non-secure-domain`, `qcom,vmids = <HLOS 38>` |
| session | no compute-cb for sdsp, so `session[0].smmu.dev = me->dev`, the `qcom,msm-adsprpc-mem-region` device (adsp_region, 8 MiB CMA) (:2274-2298, :3443-3444); GETINFO reports "no SMMU" (:3006) | compute-cb@0 without iommus (sid 0), one session |
| invoke buffers | `fastrpc_buf_alloc`: `dma_alloc_coherent(me->dev)`, then `hyp_assign_phys` HLOS -> {HLOS, 38} RWX per buffer (:762-822), back to HLOS on free (:379-404) | rpdev pool (`fastrpc_mem`, 16 MiB), assigned once at probe: OK |
| user-PD init memory | userspace ION ADSP-heap buffer via memfd; `fastrpc_mmap_create` requires one sg entry (:724) and assigns {HLOS, 38} (:735-747) | context-bank device memory, not assigned (fixed by 62510a3) |
| fd arguments / maps | same as the init memory: contiguous ION, assigned | dma-buf attached to the cb device; first segment's physical address, no assignment, no contiguity check |
| heap growth (apps_mem) | rpcmem (ADSP heap) + `FASTRPC_IOCTL_MMAP(fd)` -> INIT_MMAP method 4 with the fd's pages (:1973-2045, :2217) | only ADSP_MMAP_ADD_PAGES (cb-device memory) and REMOTE_HEAP; "adding user allocated pages is not supported" (fastrpc.c:2170) |
| process id | `current->tgid` (:1517, :1783) | `client_id` = session index + 1 (fastrpc.c:1776); opaque key, consistent in all messages |
| capability query | none | `GET_DSP_INFO` invokes handle 2 (`fastrpc_get_info_from_dsp`); this firmware answers -1, which gives "dsp information is incorrect err: -1" (fastrpc.c:2014). The SLPI answered all three, so the query itself is harmless |
| release on close | INIT_RELEASE with tgid (:1945-1971) | same with client_id |

Where the bad addresses came from in the test (quic/fastrpc 1.0.8):

- rpcmem prefers `/dev/dma_heap/system` (src/rpcmem_linux.c:71, :88-101, :141-185). The test
  config enables it (`CONFIG_DMABUF_HEAPS_SYSTEM=y` in notes/test-config-delta.txt).
- Registered rpcmem buffers are passed as fds (fastrpc_apps_user.c:1316-1325).
- The listener's in/out buffers are rpcmem (src/listener_android.c:200-290), so every reverse
  call during the skel load (apps_std fopen/fread) puts a system-heap fd in front of the SLPI.
- Mainline `fastrpc_map_attach()` then uses `sg_dma_address(sgl)` as the base for the whole
  length. On this phone RAM goes up to 0x17e4bffff and the cb device has a 32-bit mask, so pages
  above 4 GiB even go through swiotlb bounce slots.

The SLPI image confirms that user-PD pages are mapped by physical address with the SMMU stream
in bits 63:32: `fastrpc_loader_check_load_sid(asid, page.addr>>32)` and
`fastrpc_mem_map(mem, R|W, &page, 1)` (slpi_v2.b04 strings).

## 3. VMID 38 vs 5

- Downstream: `#define VMID_SSC_Q6 38` (adsprpc.c:60), used only for the sdsp channel (:355).
  The SSC has no entry in `include/soc/qcom/secure_buffer.h`, and no DT `vmid` property mentions
  it (downstream.dts:5366-5370 `qcom,msm-ssc-sensors` has none).
- The Android log shows HBTP on that channel: dmesg.txt:3119 `'opened /dev/sdsprpc-smd c 227 2'`
  is printed by adsprpc.c:2879 when channel cid 2 opens, 300 ms after `vendor.hbtp` starts
  (:3001-3002). Touch works there, so `hyp_assign_phys(..., 38)` works on this TZ/hyp.
- msm-4.4 VMID numbers differ from the SDM845-era ones in mainline:
  `VMID_CP_ADSP_SHARED` / `AC_VM_ADSP_HEAP_SHARED` = 33 (include/linux/msm_audio_ion.h:25,
  adsprpc.c:62) vs mainline `QCOM_SCM_VMID_CP_ADSP_SHARED` 0x33; `QCOM_SCM_VMID_SSC_Q6` = 5 is
  the SDM845 value (dt-bindings qcom,scm.h:13; sdm845.dtsi:3516-3517). No mainline msm8998,
  sdm630 or sdm660 board describes SLPI FastRPC (sdm630.dtsi:2457 is the ADSP).
- Keep 38. The SCM call at probe succeeded. If step 2 below still faults, try `<HLOS 38 5>`;
  if the hypervisor rejects 5, the probe fails visibly and the SLPI is not touched.

## 4. Other candidates checked

- **Listener/daemon prerequisite**: none. Android runs no sdsprpcd (init.mata.rc has only
  `vendor.adsprpcd`, :596), and sensors.qcom talks QMI, not FastRPC. HBTP is the only SDSP
  FastRPC client and brings its own in-process listener.
- **Capability query (handle 2)**: returned -1 three times without harm; the second and third
  came after a successful INIT_CREATE. Our own probe never sends it.
- **Sensors PD attach**: `FASTRPC_IOCTL_INIT_ATTACH_SNS` sends pd 2, which the 8998 stack never
  uses. Avoid it.
- **DMA coherency**: pool buffers are `dma_alloc_coherent` on a non-coherent device (uncached).
  Cache effects on system-heap dma-bufs only give stale data, not crashes.
- **client_id instead of tgid**: an opaque key, the same in INIT_CREATE, invokes and release.
  Low risk. If PD creation misbehaves, a one-line test is `inbuf.client_id = current->tgid`.
- **One session**: with `compute-cb@0` and no `qcom,nsessions`, only one fd at a time can be
  open (EBUSY otherwise). Downstream has no such limit. Fixed by ec0fdb6.
- **Recovery after an SLPI crash**: the fastrpc re-probe assigns the pool from HLOS again while
  it is still owned by {HLOS, 38}, which most likely fails. 852b1dc gives the region back on
  rpmsg remove.
- **Upstream bug seen in passing** (not fixed): in `fastrpc_map_attach()`, the `len > map->size`
  error path detaches with `map->table` already set, so `fastrpc_free_map()` unmaps a freed
  attachment. Not triggered by our use.

## 5. What 852b1dc changes (drivers/misc/fastrpc.c)

For sessions without SMMU (sid 0):

- `fastrpc_buf_alloc()` takes every buffer from the shared pool: invoke buffers, init memory,
  `FASTRPC_IOCTL_ALLOC_DMA_BUFF`, ADSP_MMAP_ADD_PAGES. This replaces 62510a3's special case.
- `fastrpc_remote_heap_alloc()` fails with -ENOMEM if the DMA API placed the buffer outside
  the pool. When the CMA pool is exhausted, dma-direct silently falls back to other pages.
- `fastrpc_map_attach()` refuses dma-bufs that are not physically contiguous inside the pool
  (SECUREMAP buffers only need to be contiguous). dmesg then says "dma-buf fd N is not
  contiguous memory shared with the DSP" and userspace gets -EINVAL, instead of the SLPI
  getting a wild address.
- The pool range is recorded at probe (sdsp branch) and given back to HLOS in
  `fastrpc_rpmsg_remove()`.

## 6. Next experiments (lowest risk first)

Prepare:

- Cherry-pick 852b1dc and ec0fdb6 onto mata-test.
- Drop `CONFIG_DMABUF_HEAPS_SYSTEM=y` from the linux-touch delta. With the patch, system-heap
  buffers are refused rather than crashing the SLPI, but 1.0.8 would still pick them.
- Build and flash boot_a as usual.
- Keep `dmesg -w` running in a second SSH session for every step.
- After any SLPI crash: don't restart remoteprocs by hand. Use `reboot -f`, or a warm reset
  for pstore.

```
[host]  podman exec mata-build bash -c 'cd /work/linux-test && git cherry-pick 852b1dcf22e6 ec0fdb6642b7'
[phone] gcc -O2 -Wall -pthread -o /root/fastrpc-sdsp-probe /root/fastrpc-sdsp-probe.c
[phone] mata-remoteproc start slpi        # name as shown by "mata-remoteproc status"
[phone] dmesg | grep -i -e fastrpc -e 'CMA memory pool'   # pool placed, no assign error
```

After each step, wait 60 s and check `cat /sys/class/remoteproc/*/state` (slpi still running).

| Step | Command | Exercises | Expected |
|---|---|---|---|
| 1 | `fastrpc-sdsp-probe open` | only INIT_RELEASE on close (1.0.8 already did this 3x without harm) | no dmesg errors |
| 2 | `fastrpc-sdsp-probe attach 30` | INIT_ATTACH to the root PD (the vendor default for sdsp). First time the SLPI reads an argument from the pool: validates VMID 38 + pool | `INIT_ATTACH: 0` |
| 3 | `fastrpc-sdsp-probe create 30` | INIT_CREATE user PD (2 MiB init memory from the pool, like vendor); listener refuses and logs reverse calls | `INIT_CREATE: 0`, `listener init2: 0`, maybe a few refused reverse calls |
| 4 | `fastrpc-sdsp-probe module adsp_current_process 30` | remotectl open of a built-in module in the user PD, `getASID`, close | handle != 0, asid > 0 |
| 5 | `fastrpc-sdsp-probe module 'file:///libFastRPC_UTF_Forward_skel.so?FastRPC_Touch_skel_handle_invoke&_modver=1.0&_dom=sdsp' 30` | the skel load path, but every file access refused | open fails with a dlerror. The log lists the reverse calls the load needs (apps_remotectl open "apps_std", fopen_with_env, apps_mem) |
| 6 | 1.0.8 with the shim below + `touch_open.py` | real skel load through 1.0.8's listener, rpcmem from the pool | `remote_handle64_open: 0x0`; no "not contiguous memory" in dmesg |

Notes on the steps:

- Step 2 crashes: the pool/VMID is wrong (section 3).
- Step 3 crashes: the user-PD spawn is the problem. Compare client_id vs tgid.
- `listener init2` fails: the firmware wants the old next_invoke protocol (the vendor library
  falls back to `adsp_listener_init` + `next_invoke`, listener_android.c:399-403).
- Step 6 failures that are errors, not crashes:
  - `mmap`/`MEM_MAP` errors in dmesg or the FARF log during the load point at heap growth (item 2
    of the ranking). Fix: let `fastrpc_req_mmap()` accept flags 0 on sid-0 sessions (pool pages,
    INIT_MMAP method 4), as downstream did with the fd.
  - "No session available" means more fds than `qcom,nsessions`.

Shim for step 6. It keeps rpcmem off `/dev/dma_heap/system`, and sends 1.0.8's default-domain
node (cdsp, absent on 8998) to the sdsp node so that rpcmem uses `FASTRPC_IOCTL_ALLOC_DMA_BUFF`
(pool memory after 852b1dc). Untested:

```c
// gcc -O2 -Wall -shared -fPIC -o fastrpc-sdsp-shim.so fastrpc-sdsp-shim.c -ldl
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <string.h>

static const char *fix(const char *p)
{
	if (!strcmp(p, "/dev/dma_heap/system"))
		return NULL;
	if (!strncmp(p, "/dev/fastrpc-cdsp", 17))	/* also -secure */
		return "/dev/fastrpc-sdsp";
	return p;
}

#define WRAP(name)							\
int name(const char *path, int flags, ...)				\
{									\
	static int (*real)(const char *, int, ...);			\
	mode_t mode = 0;						\
	if (flags & (O_CREAT | O_TMPFILE)) {				\
		va_list ap;						\
		va_start(ap, flags);					\
		mode = va_arg(ap, mode_t);				\
		va_end(ap);						\
	}								\
	if (!real)							\
		real = dlsym(RTLD_NEXT, #name);				\
	if (!(path = fix(path))) {					\
		errno = ENOENT;						\
		return -1;						\
	}								\
	return real(path, flags, mode);					\
}
WRAP(open)
WRAP(open64)
int __open_2(const char *p, int f) { return open(p, f); }
int __open64_2(const char *p, int f) { return open64(p, f); }
```

```
[phone] LD_PRELOAD=/root/fastrpc-sdsp-shim.so DSP_LIBRARY_PATH=<skel dir> python3 touch_open.py
```

Longer term the touch daemon should not depend on 1.0.8 internals. A small client in the style
of fastrpc-sdsp-probe (INIT_CREATE, a listener that serves apps_std from a fixed directory with
inline buffers, remotectl open, FastRPC_Touch methods with inline args) needs no dma-bufs at
all. The 264 KB config packet and the 20 KB AFE firmware fit inline (the invoke buffer comes
from the 16 MiB pool).

## 7. Hardware results (2026-10-07, mata-test kernel #6 on slot A, SLPI recovery disabled)

Kernel: mata-test incl. 08b67a47 (DSP memory only from the shared pool) and 173a5930
(nsessions 4), no CONFIG_DMABUF_HEAPS_SYSTEM. VMID 38 + pool assignment accepted.

| Step | Result |
|---|---|
| 1 open | ok, no dmesg errors |
| 2 attach 30 (root PD) | INIT_ATTACH 0, SLPI running after 90 s |
| 3 create 30 (user PD) | INIT_CREATE 0, listener init2 0, SLPI running (crashed before 852b1dc) |
| 4 module adsp_current_process | open handle, getASID 0 -> asid 8, close 0 |
| 5 module <touch skel>, reverse calls refused | clean dlerror; the load asks for apps_std, then fopen_with_env("ADSP_LIBRARY_PATH", "libFastRPC_UTF_Forward_skel.so") |
| 6 Fedora fastrpc 1.0.8 via **libsdsprpc.so.1** (default domain = sdsp, so rpcmem falls back to FASTRPC_IOCTL_ALLOC_DMA_BUFF on /dev/fastrpc-sdsp = pool memory; no shim), ADSP_LIBRARY_PATH=/mnt/vendor/lib/rfsa/adsp | `remote_handle64_open: Successfully opened handle ... for file:///libFastRPC_UTF_Forward_skel.so?FastRPC_Touch_skel_handle_invoke&_modver=1.0&_dom=sdsp`, close ok, SLPI running |

Harmless 1.0.8 warnings on this firmware: capability query "dsp information is incorrect"
(x3), "remotectl1 domains not supported", listener exits with fastrpc_session_get error 107 at
teardown. Next: the skel's methods (OpenSys, DownloadFirmware, Init, SetParams, Start,
GetTouchEvent) with arguments decoded from libfastrpc_utf_stub.so / libhbtpdsp.so.

## 8. Skel calls (2026-10-07, ref/hbtp/touch_test.py, decoded API in notes/touch-skel-api.md)

open skel 0; OpenSys rc=0 but dummy=0 and utfHandle=0 (expected non-zero); DownloadFirmware
(qtc800s_dsp.bin, 20480 B) rc=0; **Init rc=1**; SetParams rc=1 (before or after Init);
CloseSys rc=1. SLPI stays up. Unchanged with the touch supplies L28/L6 always on (mata-touch
4d281208c570) and with the SLPI px supply LVS2 always on (6af80eeb7bfd; downstream keeps the
SLPI proxy regulators on: qcom,keep-proxy-regs-on, mainline drops px and ssc_cx at handover).
DSP log forwarding (python3.farf -> adspmsgd) crashes this SLPI firmware (adspmsgd_adsp1_init3
error 20, then "fatal error ... /frpc/..."): don't use it. Next: Hexagon RE of the skel and
the SLPI touch driver (notes/touch-init.md).

## 9. Touch works (2026-10-08)

The rc=1 failures were a test-script bug (outputs copied, so utfHandle read back as 0; see
notes/touch-init.md); the vendor order is OpenSys -> SetParams -> DownloadFirmware -> Init ->
Start. With that, Init/Start succeed and GetTouchEvent reports touches at ~61 frames/s in screen
pixels (1440 x 2560, portrait), multi-finger capable; full-height drags are tracked.
Kernel pieces (now on mata): FastRPC SDSP node + reusable CMA pool (VMID 38), pool-only DSP
memory for sid-0 sessions, INIT_MMAP fallback for this firmware's missing INIT_MEM_MAP,
nsessions 4, L6/L28 and LVS2 always on. Pool variants that do NOT work: no-map (FastRPC dma-buf
cache maintenance oopses in dcache_clean_poc_nosync) and a mapped non-reusable pool (memremap WC
of System RAM is refused on arm64). A force-killed daemon leaks its DSP memory: the next 2 MiB
CMA allocation fails (-EBUSY) until reboot, so the daemon must stop cleanly (Stop releases the
blocked GetTouchEvent). Userspace: fedora/overlay/usr/local/sbin/mata-touchd (Python, Fedora's
fastrpc libsdsprpc + uinput MT protocol B, SCHED_FIFO 1) and mata-touchd.service (starts the
SLPI first). Storage stress (4.5 GB) with touch running: clean.
Open: display blank/unblank -> Stop/Start (power), usbState via SetInputEvent, grip rejection,
the unmap error at teardown (INIT_MUNMAP), touch under Phosh.
