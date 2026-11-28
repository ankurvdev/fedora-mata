# Display: present the visible 1312 x 2560 area (branch mata-1312)

The NT35597 DDIC drives 1440 columns. The glass shows only columns 64..1375 (1312 px): a
full-width pattern loses exactly 64 px on each side. GNOME gets a 1440x2560 mode and draws its
top bar and window edges off-screen. Goal: userspace sees 1312x2560 (~60 x 129 mm) and the
image lands on DDIC columns 64..1375.

Kernel: branch `mata-1312` (worktree /work/linux-1312, on top of mata d1ba19e02243). It
build-tests clean, but it has not been run on the phone yet.

## Findings

1. Downstream DT is 1440 everywhere: ref/downstream.dts:19757-19758 (panel-width 0x5a0,
   height 0xa00), 19791-19792 (66 x 129 mm), config2 at 19835-19842 (2 DSC encoders, lm-split
   720/720, slices 720 x 32). The init sequence (19798) has no CASET/PASET and no resolution
   register.
2. How Android hid the edges: the LineageOS kernel has a mata hack in
   downstream/drivers/video/fbdev/msm/mdss_fb.c:381-386 (CONFIG_BOARD_MATA). It reports the fb
   xres as 1440 - 124 = 1316 whenever the cmdline contains "initramfs" (so also with
   "skip_initramfs"): ref/dmesg.txt:481 "FrameBuffer[0] 1316x2560". That only shrinks the
   reported size and moves nothing, so the 64 px offset was applied in userspace (HWC).
3. Downstream mdss already had a generic mechanism for this, which Essential did not use: panel
   properties qcom,mdss-dsi-h-left-border / -h-right-border (mdss_dsi_panel.c:2558-2561). The
   panel xres stays the visible width (mdss_panel.c:638-641, xres_pad), the mixers are sized
   xres + borders (mdss_mdp_ctl.c:3755) and every pipe's dst.x is moved by border_x_off
   (mdss_mdp_layer.c:1196, mdss_mdp_overlay.c:952). The "center" layout below ports this idea.
4. NT35597 DSC internals, from Qualcomm's Truly NT35597 DSC init
   (downstream/arch/arm/boot/dts/qcom/dsi-panel-nt35597-truly-dsc-wqxga-cmd.dtsi):
   - Page 0x10 register C0 selects the input compression: 0 = 2-port SDC, 1 = FBC, 2 = MTK,
     3 = 1-port VESA DSC (lines 179-182). The mata init also writes c0 03.
   - C1 (16 bytes) and C2 (2 bytes), lines 175-178 "VESA DSC PPS settings (1440x2560 slice
     16H)", are a DDIC-side copy of the DSC rate-control values. Decoded, they match
     drm_dsc_compute_rc_parameters() for 2 x 720 x 16 exactly:
     `09 | 20 init_scale | 0010 slice_h | 0200 xmit_delay | 0268 dec_delay 616 |
     01bb scale_inc 443 | 000a scale_dec 10 | 0667 nfl_bpg 1639 | 04c5 slice_bpg 1221`,
     C2 `10f0` final_offset 4336. They contain no slice width or picture width field.
   - Page 0x24 register 0x72 is "Resolution: 1440x2560" = 0x02 (line 144).
   - The mata init writes neither C1/C2 nor 0x72, so those values come from OTP or from the PPS
     packet. Since C1 has no width field, the decoder may derive its slice width from the
     resolution setting (1440 -> 2 x 720) instead of from the PPS. **That is the main risk of
     the "window" layout.** Step 0 below checks it without flashing.
5. A DSC picture narrower than the DDIC, written into a CASET/PASET window, is how Qualcomm
   does DSC partial update. It sends CASET/PASET = ROI (mdss_dsi_panel.c:557-610) and shrinks
   the PPS pic size to the ROI (mdss_panel.c:801-820). But no NT35597 DSC config ever enabled
   partial update. The only NT35597 partial-update settings are dual-DSI without DSC and
   full width (msm8998-mtp.dtsi:331-332, min width 1440). So there is no evidence that this
   DDIC supports it.
6. The mainline msm host side handles a 1312-wide DSC picture. pic_width = mode hdisplay
   (dsi_host.c:1041), and it must be a multiple of slice_width (dsi_host.c:2613). With 1312
   bytes/line, eol_byte_num = 1312 % 3 = 1 (dsi_host.c:958/975), 438 pclk/line (1078) and
   WC 1313 (1116). The last group size comes from dpu_hw_dsc.c:58 and the initial lines from
   dpu_encoder.c:1966-1988. Downstream computes the same values (mdss_panel.c:867-873). At
   8 bpp, 1312 bytes/line is never a multiple of 3, so the eol_byte_num != 0 path (unused so
   far on this phone) cannot be avoided at width 1312. Width 1320 (2 x 660) avoids it but
   hides 4 px on each side.
7. Center needs only small msm changes. Plane clipping uses crtc_state->mode
   (drm_atomic_helper.c:949), while DPU sizes the mixers from adjusted_mode
   (dpu_crtc.c:761-790) and splits planes against an adjusted_mode mixer rect
   (dpu_plane.c, dpu_plane_split). The DSI host programs adjusted_mode (dsi_manager.c:402). So
   if the DSI bridge widens adjusted_mode to 1440 and DPU moves the planes by
   (1440 - 1312) / 2, everything else stays as it is.

DSC parameters (drm helpers, 8 bpc, 8 bpp; checked with a script):

| picture / slices      | chunk | bytes/line | pclk/line | eol | scale_inc | nfl_bpg | slice_bpg | final_ofs | dec_delay | DPU initial lines |
|-----------------------|-------|------------|-----------|-----|-----------|---------|-----------|-----------|-----------|-------------------|
| 1440, 2 x 720 x 32 (today) | 720 | 1440 | 480 | 0 | 903 | 793 | 611 | 4336 | 616 | 2+1 |
| 1312, 2 x 656 x 32    | 656   | 1312       | 438       | 1   | 867       | 793     | 664       | 4320      | 585       | 2+1               |
| 1312, 2 x 656 x 16    | 656   | 1312       | 438       | 1   | 425       | 1639    | 1319      | 4304      | 585       | 2+1               |
| 1312, 4 x 328 x 32    | 328   | 1312       | 438       | 1   | 597       | 793     | 1313      | 4304      | 421       | 4+1               |
| 1320, 2 x 660 x 32    | 660   | 1320       | 440       | 0   | 869       | 793     | 666       | 4336      | 586       | 2+1               |

For C1/C2 readback (step 0), the 2 x 720 x 32 values are
`09 20 00 20 02 00 02 68 03 87 00 0a 03 19 02 63` / `10 f0`.

## Approaches, ranked by risk

1. **center** (the default on mata-1312). The link stays exactly as today (same PPS, 1440 px
   lines, 2 x 720 x 32 slices, same DSI clock). Userspace gets a 1312x2560 mode. The DSI
   bridge widens adjusted_mode to the panel's DSC slice grid (1440). DPU then moves every
   plane by +64 px and the mixers fill columns 0..63 / 1376..1439 with the black border color.
   This is the mainline equivalent of downstream's h-left/right-border (finding 3).
   - Panel risk: minimal. The DDIC gets the same stream format as now, only with black edge
     columns.
   - Kernel risk: low. Two small msm hunks, which do nothing unless a panel's mode is
     narrower than its own DSC grid.
   - Cost: 128 black columns are still transmitted (9 % of the link).
   - Not upstreamable as is: it infers the border from the DSC grid; upstream would want an
     explicit panel -> host interface.
2. **window** (cmdline). The panel sends CASET 64..1375 / PASET 0..2559 after the PPS and
   declares DSC 2 x 656 slices. DSI and DPU then run a 1312-wide picture end to end, with no
   msm changes needed.
   - Panel risk: unknown. It works only if the DDIC takes the slice geometry from the PPS
     and writes decoded pixels into the column window (finding 4 vs 5). Expect garbage or a
     sheared image otherwise.
   - Host risk: eol_byte_num = 1 is new on this hardware.
   - Variants: `slices=4` (4 x 328, two soft slices per DSC encoder), `width=1320` (2 x 660,
     eol 0, 4 px hidden per side), `slice_height=16`.
3. Not pursued:
   - Userspace insets: neither mutter nor phoc has per-output margins.
   - DDIC resolution register (page 0x24 / 0x72): values unknown, no 1312 option is known,
     and it could misprogram the source drivers.
   - DCS partial mode (0x30/0x31/0x12): blanks outside an area but moves nothing.

## Branch mata-1312 (commits on top of mata)

1. 2dd0b6f3fab6 `drm/msm/dpu: Center the planes in a wider adjusted mode`. In
   dpu_plane_split(), dst rects are moved by (adjusted - mode) / 2 before clipping to the
   mixer rect. This is a no-op when adjusted == mode.
2. 1ceb8d83279d `drm/msm/dsi: Center modes narrower than the panel's DSC slice grid`. New
   dsi_mgr_widen_mode(): with DSC on a single (not bonded) link, if slice_width x
   slice_count exceeds hdisplay by an even amount, it widens hdisplay, hsync and htotal and
   scales the clock (same porches, same refresh rate). It is used in a new .mode_fixup and in
   .mode_valid (byte clock and DSC divisibility are checked on the widened mode).
3. 1356cf9d6aa8 `drm/panel: essential-nt35597: Selectable layouts for the visible 1312
   columns`. The mode is built at probe from module parameters (all 0444, kernel cmdline
   only). Invalid values fall back to "full" with a warning. Probe logs one line, e.g.
   `layout center: 1312x2560 mode, DSC 2 x 720x32 slices, DDIC columns 0..1439`.
   prepare() warns if the DSC picture width the host computed differs from the slice grid.
   The "full" and "center" init sequences are byte-identical to mata.
4. e15559b3c4b3 `arm64: dts: qcom: msm8998-essential-mata: Show only the visible splash
   columns`. The simple-framebuffer (early console and simpledrm before msm binds) starts
   at +64 px with width 1312 and stride 1440*4. This commit is independent of the others
   and can be dropped.

Parameters (`panel_essential_nt35597.<name>=` on the cmdline; read back under
/sys/module/panel_essential_nt35597/parameters/):

| name         | default | meaning |
|--------------|---------|---------|
| layout       | center  | full (1440 mode, today's behaviour), center, window |
| width        | 1312    | visible width for center/window; even, 64..1440, centered in 1440 |
| slices       | 2       | window only: DSC slices per line; even, divides width |
| slice_height | 32      | any layout; divides 2560 |

## Building test images

One kernel build, then one image per cmdline:

```
[container]
KSRC=/work/linux-1312 MATA_ROOT=userdata OUT=mainline-1312.img bash /work/build.sh
cd /work/ref
for v in window "window width=1320" "window slices=4" "full slice_height=16"; do
  set -- $v; args="panel_essential_nt35597.layout=$1"; shift
  for a in "$@"; do args="$args panel_essential_nt35597.$a"; done
  name=mainline-1312-$(echo "$v" | tr ' =' '--').img
  mkbootimg --header_version 0 --base 0x0 --kernel_offset 0x8000 \
    --ramdisk_offset 0x01000000 --tags_offset 0x100 --pagesize 4096 \
    --kernel Image.gz-dtb --ramdisk initramfs.cpio.xz \
    --cmdline "console=tty0 loglevel=7 ignore_loglevel clk_ignore_unused pd_ignore_unused fbcon=font:TER16x32 printk.devkmsg=on mata.root=userdata $args" \
    -o "$name"; ls -l "$name"
done
```

The images go to the idle slot as usual (dd to boot_a from Fedora, sha256 check,
`qbootctl -s a`, reboot; `qbootctl -m` only after a good boot).

## On-phone test procedure

D=/sys/kernel/debug/dri/1/DSI-1/panel (debugfs of our panel driver, all as root).

### Step 0: probe the DDIC on the current kernel (no flash)

```
[phone]
D=/sys/kernel/debug/dri/1/DSI-1/panel
echo "c0 1" > $D/dcs_read; cat $D/dcs_read     # expect 03 (VESA DSC)
echo "c1 10" > $D/dcs_read; cat $D/dcs_read    # DDIC DSC registers, compare with the table
echo "c2 2" > $D/dcs_read; cat $D/dcs_read     # final_offset, expect 10 f0
echo "a2 10" > $D/dcs_read; cat $D/dcs_read    # DCS read_PPS_start (may be unsupported)
```

These are reads on page 0x10, which the init leaves selected. Do not switch pages (ff xx) while
frames are being sent.

Then the column window test, which decides whether "window" can work. Make the screen redraw
after each write: touch the screen in GNOME, or `echo hi > /dev/tty1` on fbcon.

```
[phone]
echo "2a 00 40 05 5f" > $D/dcs_write    # CASET 64..1375; now trigger a redraw and look
echo "2a 00 00 05 9f" > $D/dcs_write    # back to 0..1439; redraw again
echo "05 1" > $D/dcs_read; cat $D/dcs_read   # DSI error count
```

- Sheared / diagonally wrapped picture: the DDIC writes decoded pixels into the column
  window. "window" is likely to work, so test it in step 2.
- Picture unchanged: the DDIC ignores CASET with DSC, so "window" cannot work. Use "center".
- Noise or a frozen picture: "window" is unlikely to work. Restore CASET; if the picture
  stays bad, blank/unblank (GNOME screen off/on, or `echo 1 > /sys/class/graphics/fb0/blank;
  echo 0 > ...` on fbcon). The panel is then reset and re-initialised by prepare.

### Step 1: mainline-1312.img (layout center)

- dmesg: `layout center: 1312x2560 mode, DSC 2 x 720x32 slices`, `power mode after init: 0x9c`,
  no "DSC picture width" warning, no DPU underrun/"pp done" timeouts.
- `cat /sys/class/drm/card*-DSI-1/modes` shows 1312x2560. The DPU view is in
  `cat /sys/kernel/debug/dri/1/crtc-*/status`: crtc width 1440, two mixers of 720, plane dst
  1312 wide.
- GNOME: the top bar is fully visible including the clock / status icons at the right edge,
  window edges and rounded corners are visible. Touch alignment: tap small targets at the far
  left and far right (see Follow-ups for the fix if they are off).
- Edge stripes at 1312 width, on fbcon (`systemctl stop display-manager` first, start it
  again afterwards): a 1 px red
  line at x=0, a green line at x=1311 and white ticks every 8 px. Both lines must be visible
  at the glass edges, and the first tick (x=8) must be fully visible:

```
[phone]
echo 0 > /sys/class/graphics/fbcon/cursor_blink
python3 - <<'EOF'
W, H = map(int, open('/sys/class/graphics/fb0/virtual_size').read().split(','))
S = int(open('/sys/class/graphics/fb0/stride').read())
row = bytearray(S)
def px(x, r, g, b): row[4*x:4*x+4] = bytes((b, g, r, 255))
for x in range(8, 64, 8): px(x, 255, 255, 255); px(W - 1 - x, 255, 255, 255)
px(0, 255, 0, 0); px(W - 1, 0, 255, 0)
with open('/dev/fb0', 'wb') as f: f.write(bytes(row) * min(H, 2560))
print(W, H, S)
EOF
```

- DSI errors: `echo "05 1" > $D/dcs_read; cat $D/dcs_read` reads 00. Run a screen off/on
  cycle (re-runs prepare) and check the log line and the picture again. Skip suspend: Wi-Fi
  does not survive resume (CLAUDE.md).

### Step 2: window variants (only if step 0 sheared)

Flash the window images one at a time. Check the same points as step 1, plus that probe logs
`DDIC columns 64..1375`. A correct picture at the right position means the DDIC accepts it.
Otherwise go back to the center image. Order: window, then window width=1320 (if 1312 shows
a 1-px/byte artefact at line ends: eol path), then window slices=4. The `full slice_height=16`
image is a pure diagnostic: if it shows a clean picture, the DDIC follows our PPS packet
rather than fixed OTP settings, which is a good sign for "window".

## Recovery if the panel shows garbage

A wrong picture does not stop the boot: Fedora, SSH (USB 172.16.42.1, Wi-Fi) and the slot
logic are unaffected. Write the previous image (build/boot/mainline-userdata.img) back to the slot
with dd and reboot, or `qbootctl -s b` (the other slot holds the known-good kernel) and
reboot. Without SSH: Volume Down + Power -> fastboot -> `fastboot flash boot_a
mainline-userdata.img` (check the USB link speed first, see CLAUDE.md). Nothing in this
branch writes to the panel's OTP or to any partition. All DDIC state is volatile and is reset
by the reset GPIO at the next prepare.

## Follow-ups

- Pick the default after testing. If both work, "window" saves 9 % of link bandwidth, but
  "center" keeps the DDIC in its known-good mode.
- Touch (resolved 2026-10-10): the controller reports the visible glass, 0..1311 (a
  right-edge swipe tops out at 1311). mata-touchd adds (mode width - 1312)/2: 0 for the
  1312 mode, 64 for layout=full. It used to subtract 64, which shifted touches left.
- Upstreaming "center" needs an explicit way for a panel to declare its active area (border)
  to the host, plus a dt-binding for the panel.
