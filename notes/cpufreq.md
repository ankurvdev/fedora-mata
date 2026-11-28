# CPU frequency scaling (2026-10-09, kernel branch mata-cpufreq)

## Status (2026-10-12): usable on branch mata-dvfs (slot B), not on mata yet

mata-dvfs = mata + the CPU DVFS commits + APM threshold fix + modem-boot CPU floor
(qcom_q6v5_mss qcom,boost-cpus-during-boot). Image build/boot/mainline-dvfs.img (#89, 6cadf69b) in
boot_b (active, marked successful); boot_a = #80 (mata, no DVFS) as fallback.

### Hard resets (2026-10-12) and the APM cap
- With the full frequency range the phone hard-resets (no panic, no ramoops) under bursty load:
  a busy/idle stress script (/root/dvfsstress.py) within 30 s to a few minutes, Chromium at once.
  10-min stress runs clean: pinned at max; floor above the APM threshold (silver >= 1.6704,
  gold >= 1.8048 GHz); cap below it (silver <= 1.5552, gold <= 1.728 GHz). So crossing the APM
  threshold resets the phone. Writing the APM threshold to seq reg 1 (c41b73e989e7) made it
  worse (reset at 30 s); reverted (59ad842f724d), still resets (2.5 min).
- Cap below the threshold (silver <= 1.5552, gold <= 1.728 GHz): Chromium OK, but one reset after
  ~7 h, and the modem-boot floor can no longer lift the arrays off MX, so the modem crashed twice
  at boot (Wi-Fi at 113 s).
- Daily setup since 2026-10-12 17:20: kernel #89 + a FLOOR at/above the threshold in
  /etc/tmpfiles.d/mata-cpucap.conf (silver >= 1.6704, gold >= 1.8048 GHz): arrays always on APC.
  First boot: modem 0 crashes, Wi-Fi associated at 29 s; 10-min stress clean at 92-95 C (thermal
  limit trimmed gold to 2.27 GHz, still above the floor). Watch: idle power, and thermal
  throttling pushing below the floor under long load.
- Open: why the APM switch (done by the TZ-installed OSM sequencer) fails. Ideas: MX level
  while the arrays move, the APM crossover corner voltage (880 mV CPRh corner), timing.

### Root-cause hunt (2026-10-10..12), silent modem crashes in the first 200 s of a boot
| kernel / variant | boots with crashes |
|---|---|
| mata (no DVFS drivers) | 0/6 |
| mata-dvfs, schedutil | 7/12 (often 3-4 = crash loop) |
| SPM off (AVS off, OSM stuck at 300 MHz) | 3/9 |
| OSM off (initcall_blacklist) | 1/6 (single) |
| LMh off | 2/6 |
| OSM programmed but not enabled (debug_skip=16) | 2/8 (single, recovered) |
| skip ACD / CC+LLM / droop+boost FSM setup | 3/6, 6/6, 4/6 |
| performance governor (tuned masked) | 2/6 (single, recovered) |
| floor at max while the modem boots (final) | 1/6 (3 crashes, then recovered) |
- So: the *running* OSM disturbs the modem's boot when the clusters sit at low corners (below
  the 800 mV APM threshold the CPU memory arrays move to VDD_MX); at high corners it boots.
  Downstream moves to boot rates 1.55/1.73 GHz right after enabling the OSM. Root cause still
  open (MX level was 384 at runtime; no CPU-side MX vote in either tree).
- Earlier "SPM/AVS writes cause the crash loop" was wrong: at runtime enabling AVS (poke
  0x17812904/0x17912904 = 0x01010031) is fine and CPRh takes the registers over.
- debugfs remoteproc crash trigger (echo 2 > .../crash) restart-loops the modem even without
  DVFS: useless as a test.
- One unexplained hard reset ~48 s into one boot of #87 (no panic, no ramoops); next boot fine.
- Never flash an OSM variant that skips the sequencer writes but enables OSM: it hangs before
  USB (bricked boot_a, recovered with `fastboot reboot --set_active=b`).
- Test method: tools in scratchpad bootmatrix-b.sh: flash boot_b, /root/qbootctl-patched -s b
  before every boot (retry=1, falls back to A if B fails), sysrq reboot, /root/mcrash at 200 s.


### Modem crash loop (2026-10-09/10)
- With the L2 SAW nodes (SPM driver bound) the modem crashes every ~42 s ("fatal error without
  message"; it stays completely silent after each start, no QRTR services) on every boot tried.
  Still crash-loops with the CPUs capped at 300 MHz, and with the OSM driver blacklisted
  (initcall_blacklist=qcom_cpufreq_hw_init) while SPM is bound: the SPM probe's AVS writes
  (AVS_CTL 0x1010031, AVS_LIMIT 0x4700470/0x4200420) trigger it on their own.
- Without the SAW nodes: AVS_CTL stays 0 (bootloader leaves AVS off), so CPRh cannot send
  voltages and OSM never completes a transition (debugfs "current point = 0 mV, 0 MHz"); the
  CPUs run at ~300 MHz while cpufreq reports 1.9/2.36 GHz. Modem: 0 crashes on 4 of 5 boots
  (one crash loop, unexplained; the old once-per-boot ~40 s crash also shows up).
- Downstream writes the same AVS values (qcom,saw2-avs-ctl/limit) and its modem is fine, so
  something else downstream differs. Ideas: OSM writes the APM threshold VC into seq reg 1
  (0x179c1048) where downstream v2 writes apm_threshold_vc (Lance's driver writes the
  crossover / num_entries); compare all SAW/OSM/CPRh register writes with downstream.
- Tools: build/alpine-dev/root/peek (MMIO read) and poke (write), cpufreq/cpuhz (real clock).
  L2 SAW regs: gold 0x17812000, silver 0x17912000 (+0x904 AVS_CTL, +0x908 AVS_LIMIT).

### When it scales
- silver (cpu0-3) 300 MHz - 1.9008 GHz, gold (cpu4-7) 300 MHz - 2.3616 GHz, schedutil.
  Same loop: gold 0.56 s vs silver 1.43 s (gold used to be stuck at the bootloader's 0.3 GHz).
- 90 s all-core load: stable; thermal throttling holds gold ~2.0-2.1 GHz at 87-94 C (passive
  trip 75 C, critical 110 C), silver ~1.75 GHz.
- Fedora's tuned picked "throughput-performance" (performance governor); set to "balanced"
  (`tuned-adm profile balanced`, GNOME's power mode uses the same via tuned-ppd).

## How
- 18 commits from the LG V30 (joan) tree, branch joan/cpu-dvfs-cprh: AngeloGioacchino Del
  Regno's unmerged CPR3/CPRh series + Konrad Dybcio's OPP bindings + Lance's OSM cpufreq driver
  (kernel-programmed OSM; msm8998 bootloader leaves it unprogrammed), L2 SAW and LMh fixes.
  msm8998.dtsi nodes ported by hand (LG's dtsi has a different base): CPRh + OPP tables, CPU
  OPP tables (= downstream pwrcl bin 0 / perfcl bin 2 without boost), qfprom CPR fuse cells,
  OSM, L2 SAWs, LMh, per-CPU power/frequency domains, CPU cooling maps.
- This unit: CPR speed bin 2, fusing revision 3 (Android dmesg: cprh_kbss / clk-osm).
- Config: QCOM_CPR3, ARM_QCOM_CPUFREQ_OSM, QCOM_LMH, CPU_THERMAL, QCOM_SPM=y
  (ref/config-mata-cpufreq). Board DTS no longer lowers the gold capacity.

## Voltages (debugfs qcom_cpr3/thread0|1)
- CPR closed loop is not enabled ("enabled: 0"): the open-loop/ceiling voltages apply.
  silver 1.9 GHz 880-920 mV (downstream fused open-loop 866 mV); gold 2.36 GHz 1032-1072 mV
  (fuse corner open-loop 1100 mV here vs downstream 976 mV). Safe side, but hotter.
- Next: closed-loop CPR (lower voltage, less heat); compare the fuse open-loop computation with
  downstream (cprh_kbss_calculate_open_loop_voltages) - ours is higher on TURBO.
