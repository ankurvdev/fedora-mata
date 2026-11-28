# GNOME frame pacing (2026-10-08)

Measured with the overview animation, toggled over D-Bus as ankur:
`gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell --method
org.freedesktop.DBus.Properties.Set org.gnome.Shell OverviewActive "<true>"`, plus kernel
tracing (trace_clock mono, events dpu/dpu_enc_kickoff, dpu/dpu_enc_phys_cmd_pp_tx_done,
dpu/dpu_crtc_complete_flip, drm/drm_vblank_event, drm_msm_gpu/*, sched_switch filtered to
the gnome-shell pid). mutter's own view: CLUTTER_DEBUG=frame-clock in a gnome-shell drop-in
(`Dispatching frame N` / `Frame N ... presented`; its `[+N]` stamps wrap every second).

## Command mode flip timing (fixed)
- Per frame: kickoff, then the transfer starts at the next TE (rd_ptr IRQ = vblank),
  and pp_tx_done follows 11.35 ms later (1440x2560 DSC 8 bpp, 4 lanes at 653 Mbit/s;
  pclk 108.9 MHz, the same porches as downstream).
- The flip event used to be sent at pp_done (complete_commit), only ~5 ms before the
  next TE. mutter (double buffered) renders after the event, so it always missed that TE:
  every frame took 2 TEs, 30 fps (presented interval 32.7 ms, dispatch->presented 64.6 ms).
- Fix (mata 23a916603e24, drm/msm/dpu): command mode sends the event at the first TE
  after kickoff (the frame is on the panel from then; the old fb is idle). The next commit
  still waits for pp_done in msm_atomic_commit_tail. Result: presented interval median
  16.4 ms, dispatch->presented 32.3 ms; 51-68 % of animation frames at 60 fps.
- vblank timestamps: with trace_clock mono they are TE + ~0.9 ms (the helper's video mode
  porch maths: vsw + vbp = 156 lines). Small; not changed. (trace_clock local differs from
  CLOCK_MONOTONIC by ms, so compare in mono.)

## What is left
- The remaining 2-3-TE frames are CPU bound: gnome-shell's main thread runs 17-28 ms on
  silver (cpu0-3, ~1.55 GHz) on those frames (layout at animation start/end).
- GPU: jobs take a median of 8.4 ms; devfreq flaps between 257 and 414 MHz (137 changes in
  7 s), but pinning min_freq at 414 MHz gave no clear gain (56-68 % vs 51-63 % at 60 fps).
- The real fix is CPU DVFS: silver could run at 1.9 GHz, and gold (stuck near 0.3 GHz by the
  bootloader) at 2.45 GHz. That needs OSM + CPRh (large project, not started).
