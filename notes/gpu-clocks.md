# GPU above 342 MHz (branch mata-gpu, worktree ~/mata/linux-gpu)

Goal: a faster Adreno 540 (smoother GNOME) without GFX CPR, with one fixed VDD_GFX voltage.
Research done offline (no phone). Nothing on the branch has run on the phone yet.

## Summary
- Stage 1 (recommended first): VDD_GFX stays at 772 mV and 414 MHz is enabled (+21 % over
  342 MHz). The GFX mem-acc bit is set to 0 at boot by a small new driver. The margin at
  414 MHz is 52 mV over this unit's open-loop voltage (720 mV).
- Stage 2: 832 mV, up to 515 MHz (+51 %). The margin at 515 MHz is 28 mV (open-loop 804 mV).
- Stage 3 (experimental): 968 mV, up to 710 MHz (+108 %). The margin at 710 MHz is 12 mV
  (open-loop 956 mV), and VDD_MX is voted NOM or higher at every OPP. Costs a lot of power
  and heat.
- Common to all stages: the VDD_MX levels follow downstream, and the GPU thermal zones now
  throttle the GPU (passive at 90 C, critical at 110 C).
- DDR/bus: nothing to do. MSM8998 has no interconnect provider in mainline, and rpmcc hands
  BIMC off at INT_MAX, so DDR already runs at its maximum frequency.
- The voltages are specific to this unit (CPR fuse rev 2). A random PH-1 may need up to
  downstream's ceilings, listed in the corner table below.

## 1. Downstream facts (ref/downstream.dts = decompiled; readable source in
##    downstream/arch/arm/boot/dts/qcom/msm8998-v2.dtsi)

GFX CPR4 controller `cpr4-ctrl@5061000` (downstream.dts:5678; source msm8998-v2.dtsi:1006-1112).
- The controller's vdd-supply is pm8005_s1 (VDD_GFX, 516-1088 mV) and its mem-acc-supply is
  the GFX mem-acc regulator. It has 8 corners, 4 fuse corners (fmax map 1 3 5 8: 180, 342,
  515 and 710 MHz), and the other corners are interpolated.
- `qcom,cpr-scaled-open-loop-voltage-as-ceiling` makes each corner's ceiling
  min(table ceiling, open-loop voltage). The floor is max(table floor, ceiling - 40 mV), or
  - 50 mV at 670/710 MHz.
- Closed-loop CPR moves the voltage between floor and ceiling. On this unit it never goes
  above the open-loop voltage.
- Aging adjustment is off (`qcom,allow-aging-voltage-adjustment = <0>`).
- This unit (ref/dmesg.txt:230-238): fusing rev 2, limitation none. Fuse corners are
  586/658/802/954 mV, plus a +60 mV fuse adjustment on fuse corner 0. The kernel logs the OPP
  pairs 180 MHz = 648 mV and 710 MHz = 956 mV. Fuse combo = fusing rev = 2. Open-loop =
  v2 reference 516/628/752/924 mV + fuse x 10 mV (row 65 of QFPROM 0x784000).

| corner | MHz | ceiling rev0 | ceiling rev1-7 | floor | mem-acc bit | VDD_MX | this unit OL | this unit window |
|---|---|---|---|---|---|---|---|---|
| 1 | 180 | 716 | 724 | 516 | 1 | SVS | 648 | 608-648 |
| 2 | 257 | 716 | 724 | 516 | 1 | SVS | 652 | 612-652 |
| 3 | 342 | 772 | 772 | 532 | 1 | SVS | 660 | 620-660 |
| 4 | 414 | 880 | 832 | 584 | 0 | SVS | 720 | 680-720 |
| 5 | 515 | 908 | 916 | 632 | 0 | NOM | 804 | 764-804 |
| 6 | 596 | 948 | 968 | 672 | 0 | NOM | 868 | 828-868 |
| 7 | 670 | 1016 | 1024 | 712 | 0 | TURBO | 924 | 874-924 |
| 8 | 710 | 1088 | 1088 | 756 | 0 | TURBO | 956 | 906-956 |

(All voltages in mV. The table above is verified by recomputing the interpolation;
downstream rounds up to 4 mV steps.)

GFX mem-acc: `regulator@1fcf004` (downstream.dts:5740), driver
drivers/regulator/mem-acc-regulator.c.
- Register TCSR 0x01fcf004 bit 0 (acc-sel-l1). `qcom,corner-acc-map = <1 0>`, and the CPR node
  has `qcom,mem-acc-voltage = <1 1 1 2 2 2 2 2>`. So corners 1-3 (≤342 MHz) write 1 and
  corners 4-8 (≥414 MHz) write 0.
- Sequencing (cpr3-regulator.c, cpr3_regulator_scale_vdd_voltage): when the voltage goes up,
  VDD is raised first and mem-acc is set after it. When it goes down, mem-acc is set first.
  So 0 is the setting that needs the higher voltage.
- Clocks change before the voltage when scaling down, so downstream also runs ≤342 MHz with
  bit 0 for a while.
- msm-thermal raises the GFX floor to corner 5 below 5 C (downstream.dts:5017), which means
  bit 0 at any GPU clock.
- The driver keeps no state across suspend and does no restore. The initial corner is
  unknown, so the bootloader's value is unknown too.
- Conclusion: bit 0 is valid at any frequency once VDD_GFX is at least the 414 MHz floor
  (584 mV on every fuse row). All stages run ≥772 mV, so selecting 0 once is correct.

VDD_MX / VDD_CX:
- gfxcc (downstream.dts:2863-2871, msm8998-v2.dtsi:333-353) votes VDD_MX (pm8998_s9_level,
  "rwmx") per GPU clock: SVS for 180-414, NOM for 515/596, TURBO for 670/710.
- Mainline's msm8998.dtsi had LOW_SVS/MIN_SVS at 342/257, SVS_PLUS at 515 and NOM_PLUS at
  670, which is too low; fixed on the branch.
- KGSL's vddcx-supply is only the GPU CX GDSC. There is no CX level vote tied to GPU
  frequency.

KGSL (downstream.dts:10184-10340):
- Power levels are 710/670/596/515/414/342/257 MHz plus 27 MHz (off level). The initial
  level is 6 (257 MHz) and the idle timeout is 80 ms.
- Bus vote "grp3d" (master 26 -> EBI), ib in KB/s, per level as bus-freq / bus-min /
  bus-max. The index maps to 0, 800000, 1200000, 1600000, 2400000, 3296000, 4376000,
  5448000, 6144000, 8136000, 10368000, 12440000 and 14432000 KB/s.

  | MHz | bus-freq / bus-min / bus-max (index) |
  |---|---|
  | 710 | 12/12/12 |
  | 670 | 12/11/12 |
  | 596 | 11/9/12 |
  | 515 | 11/9/12 |
  | 414 | 9/8/11 |
  | 342 | 8/5/9 |
  | 257 | 5/3/8 |

  These become `opp-peak-kBps` if an MSM8998 interconnect driver ever lands.
- GPMU/LM settings: `qcom,gpmu-firmware = "a540_gpmu.fw2"`, `qcom,lm-limit = <6000>`,
  `qcom,max-power = <5448>`, `qcom,gpmu-tsens = <0xc000d>` (TSENS 12+13).
- On a540, KGSL writes GPMU_GPMU_VOLTAGE before (0x80000010|level) and after
  (0x80000000|level) every level change (adreno_a5xx.c:1594-1650). At init it also sends
  the full mV/MHz table to the GPMU.

Thermal:
- Downstream GPU sensors are TSENS 12 ("gpu_1") and 13 ("gpu"). msm-thermal resets at
  115 C, and the cold restriction applies at 5 C (hysteresis 10).
- The GPU frequency limits came from userspace thermal-engine. Its config is in the vendor
  partition, which is not available offline.

## 2. Mainline (7.3-rc5, drivers/gpu/drm/msm)

OPPs and VDD_MX:
- adreno_get_pwrlevels() loads the OPP table. fast_rate is the highest OPP, and the clock is
  "core" (gfx3d).
- devfreq uses simple_ondemand (msm_gpu_devfreq.c: polling 50 ms, upthreshold 50,
  downdifferential 10) plus msm's idle clamp and boost. It sets frequencies with
  dev_pm_opp_set_rate().
- opp-level goes to the single power domain (rpmpd VDDMX) through _set_opp_level. The OPP
  core sets the level before the clock when scaling up and after it when scaling down,
  matching downstream's order (drivers/opp/core.c _set_opp).

VDD_GFX:
- No per-OPP regulator. msm_gpu only enables the optional "vdd"/"vddcx" supplies
  (msm_gpu.c:959-967, dummies on this board) and never sets a voltage.
- adreno does not call dev_pm_opp_set_regulators, so opp-microvolt would only be
  informational.
- A real per-OPP voltage would need an adreno change (OPP regulators plus a
  config_regulators hook that also switches mem-acc), or a GFX CPR4 driver.

Bus:
- The GPU node has no interconnects. adreno_device.c calls dev_pm_opp_of_find_icc_paths,
  which finds none.
- No MSM8998 icc provider exists, and clk-smd-rpm hands off the msm8998 icc clocks (BIMC,
  SNOC, CNOC, ...) at INT_MAX in the active and sleep sets. DDR therefore already runs at
  its maximum: good for GPU speed, bad for idle power.

GPMU (a5xx_power.c:175-209):
- The a540 limits-management setup disables GPMU throttling and BCL.
- It sends one level: fast_rate MHz and _get_mvolts() = 0 mV, because there is no
  opp-microvolt.
- It writes GPMU_GPMU_VOLTAGE once (level 0) and never does the per-level handshake.
  257/342 MHz switching works like this today, so the handshake is not needed with LM off.
- Optional later step: add opp-microvolt (the fixed voltage) so the GPMU gets a real mV value.

Clocks:
- gfx3d = GPUPLL0 out_even / 2 (fabia, VCO 249.6-2000 MHz), so every OPP rate up to 710 MHz
  is reachable.

Thermal:
- msm registers the GPU as a devfreq cooling device (msm_gpu_devfreq.c:192).
- msm8998.dtsi had only an unused "hot" trip on the GPU zones. step_wise ignores hot and
  critical trips, so nothing throttled. Fixed on the branch.

CPU:
- There is no CPU DVFS on MSM8998 mainline (cpufreq-dt blocklist, no OSM driver). If GNOME
  stays choppy while the GPU idles at low clocks, the CPU or the compositor is the
  bottleneck, not the GPU.

## 3. Options with one fixed VDD_GFX

| option | VDD_GFX | max MHz | margin over this unit's OL | mem-acc | VDD_MX | dyn. power vs 342 MHz @ 772 mV |
|---|---|---|---|---|---|---|
| (a) stage 1 | 772 | 414 | +52 mV | 0 | SVS | 1.21x |
| (b) stage 2 | 832 | 515 | +28 mV | 0 | SVS, NOM at 515 | 1.75x |
| (c) stage 3 | 968 | 710 | +12 mV | 0 | ≥NOM, TURBO at 670/710 | 3.26x |

Details per option:
- (a) 772 mV stays within downstream's corner-3 and corner-4 envelope with VDD_MX at SVS.
- (b) 832 mV is downstream's 414 MHz ceiling, so up to 414 MHz it suits every rev 1-7 unit.
  It also covers the corner-5 cold restriction.
- (c) Downstream only runs VDD_GFX above 832 mV with VDD_MX at NOM or above. Every OPP pays
  968 mV.
- In every option the mem-acc bit is 0, written once at boot by the new driver.
- Bus bandwidth: none needed in any option (DDR is already at its maximum).
- Thermal: watch the TSENS 12/13 zones (types gpu-bottom-thermal and gpu-top-thermal; 11/12
  in sysfs here, check `type`).
- The fixed voltage costs power at low OPPs. The GPU rail only leaks while the GX GDSC is on
  (GPU active or within 250 ms of activity).

Recommendation: take stage 1, then stage 2. Stop at stage 2 unless GNOME is measurably
GPU-bound at 515 MHz.
- The proper next step after that is per-OPP voltages, not stage 3: adreno OPP regulators,
  with opp-microvolt from downstream's ceilings or from fuses, and a mem-acc switch in
  config_regulators. Alternatively, port GFX CPR4.

## 4. Patches (mata-gpu = mata + 8 commits; author Ankur Verma)

```
642d458b8325 dt-bindings: soc: qcom: Add MSM8998 GFX memory accelerator select
84e351432802 soc: qcom: Add MSM8998 GFX memory accelerator select driver
ad8dbc815c3d arm64: dts: qcom: msm8998: Vote downstream's VDD_MX levels for the GPU
6219d52629b6 arm64: dts: qcom: msm8998: Throttle the GPU when it runs hot
aac62e2edf72 arm64: dts: qcom: msm8998: Add the GFX memory accelerator select
138d4e621880 arm64: dts: qcom: msm8998-essential-mata: Allow the GPU 414 MHz        <- stage 1
70edc9c7b9c9 arm64: dts: qcom: msm8998-essential-mata: Pin VDD_GFX at 832 mV for 515 MHz  <- stage 2
c4e0c1ffeb81 arm64: dts: qcom: msm8998-essential-mata: Pin VDD_GFX at 968 mV for 710 MHz  <- stage 3
```

The driver commit and the SoC DTS commits:
- drivers/soc/qcom/gfx_mem_acc.c (CONFIG_QCOM_GFX_MEM_ACC, default ARCH_QCOM, select
  MFD_SYSCON).
- The driver binds `qcom,msm8998-gfx-mem-acc` with `qcom,tcsr = <&tcsr_regs_2 0xf004>`.
- It clears bit 0 at probe and logs `GFX mem-acc select <old> -> 0`, which shows what the
  boot chain left.
- On system resume it clears the bit again and logs if it had been reset.
- The node sits in msm8998.dtsi with status disabled. The mata board enables it in stage 1.
- The thermal commit is SoC-wide (same scheme as msm8996). The VDD_MX commit removes the
  board's old 257/342 MHz SVS overrides.

Config: the tree needs `CONFIG_QCOM_GFX_MEM_ACC=y`. It is set in linux-gpu/.config (a copy
of linux/.config plus this option).
- When merging into mata, add it to ref/config-mata and to the pmaports kernel config.
- Without it, the 414 MHz+ OPPs would run with whatever mem-acc value the bootloader left.
  Check with `zcat /proc/config.gz | grep GFX_MEM_ACC`.

Build-tested on 2026-10-08:
- The tip (stage 3) builds clean: Image.gz 15.7 MB, and the driver is also clean with W=1.
- The stage 1, 2 and 3 DTBs were compiled and decompiled. They show these OPPs, VDD_MX
  levels and pm8005_s1 voltages:
  - stage 1: 257/342/414 MHz, all SVS, 772 mV.
  - stage 2: adds 515 MHz at NOM, 832 mV.
  - stage 3: all 7 OPPs, NOM/NOM/NOM/NOM/NOM/TURBO/TURBO, 968 mV.
- In all three, gfx-mem-acc is okay and points at TCSR 0x1fc0000 + 0xf004.
- dtc W=1 shows no new warnings.

Build one stage (detach the worktree at the stage commit, build, return):

    [container] cd /work/linux-gpu && git checkout --detach 138d4e621880   # stage 1
    [container] KSRC=/work/linux-gpu MATA_ROOT=userdata OUT=mainline-gpu-s1.img bash /work/build.sh
    [container] cd /work/linux-gpu && git checkout mata-gpu

## 5. Test plan (each stage)

Install it like any kernel update via the idle slot (CLAUDE.md "Fedora"). Slot A is idle and
B is the known-good fallback.

    [host]  ssh root@172.16.42.1 'cat > /tmp/gpu.img' < ~/mata/build/boot/mainline-gpu-s1.img
    [phone] dd if=/tmp/gpu.img of=/dev/disk/by-partlabel/boot_a bs=4M conv=fsync
    [phone] sha256sum /tmp/gpu.img; head -c $(stat -c %s /tmp/gpu.img) /dev/disk/by-partlabel/boot_a | sha256sum
    [phone] qbootctl -s a && systemctl reboot
    (after a good test: qbootctl -m)

Checks right after boot (the GUI session already uses the GPU at the new clocks):

    [phone] dmesg | grep -i 'mem-acc'          # "GFX mem-acc select X -> 0": note X
    [phone] zcat /proc/config.gz | grep GFX_MEM_ACC
    [phone] grep -H . /sys/class/regulator/*/microvolts | grep -E '772000|832000|968000'
    [phone] cat /sys/class/devfreq/5000000.gpu/available_frequencies
    [phone] for z in /sys/class/thermal/thermal_zone*; do echo "$z $(cat $z/type) $(cat $z/temp)"; done | grep gpu
    [phone] grep . /sys/class/thermal/cooling_device*/type | grep -i gpu
    [phone] grep -i -A3 mx /sys/kernel/debug/pm_genpd/pm_genpd_summary   # VDD_MX vote

Controlled GPU tests: stop the session with `systemctl isolate multi-user.target`, then pin
the clock with min_freq and max_freq. Use the exact values from available_frequencies:
414000000 for stage 1, 515000097 for stage 2, 710000097 for stage 3. min_freq rounds down to
kHz, and devfreq then picks the next OPP up, so the odd values work.

    [phone] D=/sys/class/devfreq/5000000.gpu
    [phone] echo 342000000 > $D/max_freq; echo 342000000 > $D/min_freq   # mem-acc 0 at old clocks first
    [phone] sh /tmp/gputest/run-kmscube.sh 60
    [phone] echo 414000000 > $D/max_freq; echo 414000000 > $D/min_freq   # new top OPP of the stage
    [phone] sh /tmp/gputest/run-kmscube.sh 300
    [phone] glmark2-es2-drm --validate; glmark2-es2-drm    # dnf install glmark2 (correctness + load)
    [phone] echo 257000000 > $D/min_freq                   # back to DVFS
    [phone] cat $D/cur_freq $D/trans_stat

While the tests run, watch these in a second SSH session:

    [phone] dmesg -w | grep -iE 'msm|adreno|a5xx|gpmu|hang|fault|smmu|thermal|mem-acc'
    [phone] watch -n1 'cat /sys/class/thermal/thermal_zone{11,12}/temp /sys/class/devfreq/5000000.gpu/cur_freq'
    [phone] cat /sys/kernel/debug/dri/1/gpu      # fences advancing, rbbm-status idle afterwards

Pass criteria:
- No "hangcheck", "gpu fault", "SMMU context fault", GPMU or "*ERROR*" lines.
- glmark2 --validate reports Success for every scene.
- 10 min at the stage's top OPP without a fault.
- kmscube stays at 60 fps.
- Then 30 min of normal GNOME/Phosh use. trans_stat should show the new OPPs being used.

Temperature criteria:
- Stage 1 should stay well below 80 C.
- Stages 2/3 may reach the 90 C passive trip under sustained load. Then cur_freq must drop
  and the GPU cooling device's cur_state must rise. Note how fast it gets there.

Suspend once: GPU still works afterwards. Check whether the "reset to 1 in suspend" message
appeared; it tells whether TCSR keeps the bit.

Fluidity: compare GNOME scrolling and overview with stage 0. If cur_freq sits at the top OPP
during choppy moments, the GPU is the limit and the next stage helps. If it stays low, the
limit is the CPU (no CPU DVFS) or mutter.

Rollback:
- Immediate, no reboot: `echo 342000000 > /sys/class/devfreq/5000000.gpu/max_freq`.
- Persistent: `qbootctl -s b && systemctl reboot`. B holds the current mata kernel.
- If A no longer boots, the ABL falls back to B after the retries. Do a Volume Down + Power
  warm reset first if you want ramoops.
- A GPU hang does not stop SSH (Wi-Fi or USB), so the steps above still work.

## Open items / risks
- The mem-acc semantics are inferred from downstream's sequencing. No Qualcomm documentation
  was available offline.
- The bootloader's value of the bit is unknown; the first boot log shows it.
- The voltages are unit-specific. Before shipping in pmaports for other PH-1s, either use
  downstream's ceilings (832 mV at 414 MHz, 916 mV at 515 MHz on rev 1-7) or derive them
  from the QFPROM fuses (row 65, fusing rev at row 39 bits 48-50).
- No GPMU per-level handshake, and LM is off, both as before. The GPMU gets fast_rate with
  0 mV.
- Cold (below 5 C): downstream would raise VDD_GFX to 764-804 mV. Stage 1's 772 mV is at the
  low end of that range (342 MHz already ran there); stage 2 covers it.
- Stage 3 is experimental: power, heat, and only 12 mV of margin at 710 MHz.
