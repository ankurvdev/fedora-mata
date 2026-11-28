# PMI8998 fuel gauge (battery %, voltage, current, temperature)

Kernel worktree: `/home/ankurv/mata/linux-fg`, branch `mata-fg` (on top of `mata`, db64d08f733c).
Not yet tested on hardware.

## Commits (branch mata-fg)

| Commit | Subject |
|---|---|
| 09c378adbee3 | dt-bindings: power: supply: Add Qualcomm PMI8998 fuel gauge |
| 53bade44448b | power: supply: Add read-only driver for the Qualcomm PMI8998 fuel gauge |
| 7d7120bb8335 | arm64: dts: qcom: pmi8998: Add fuel gauge |
| 1a4d5bf27b41 | arm64: dts: qcom: msm8998-essential-mata: Enable the fuel gauge |

Files: `drivers/power/supply/pmi8998_fg.c` (new), `drivers/power/supply/{Kconfig,Makefile}`,
`Documentation/devicetree/bindings/power/supply/qcom,pmi8998-fg.yaml` (new),
`Documentation/devicetree/bindings/mfd/qcom,spmi-pmic.yaml` (`fuel-gauge@` child pattern),
`arch/arm64/boot/dts/qcom/pmi8998.dtsi`, `arch/arm64/boot/dts/qcom/msm8998-essential-mata.dts`.

## Where it comes from

- Prior art: the `pmi8998_fg` driver carried by sdm845-mainline / postmarketOS for years and
  posted upstream as "[PATCH RFC 0/8] Qualcomm 3rd gen fuel gauge support" by David Heidelberg
  (24 Nov 2025; not merged). Driver authors: Joel Selvaraj, Casey (Caleb) Connolly,
  Barnabás Czémán, Yassine Oudjana; binding by Yassine Oudjana; pmi8998.dtsi node by Casey
  Connolly. Source used: https://gitlab.com/sdm845/sdm845-next/-/commits/b4%2Fpmi8998_fuel_gauge
  (commit 1fd7259a8d91 for the driver). Cover letter: https://lkml.iu.edu/2511.3/01492.html
  (also https://lwn.net/Articles/1048226). The ported file keeps the RFC's
  "Copyright (c) 2020, The Linux Foundation" header and MODULE_AUTHOR lines.
- Review of that RFC (Konrad Dybcio, https://lkml.iu.edu/2511.3/06145.html and
  https://lkml.iu.edu/hypermail/linux/kernel/2512.2/10350.html): one `reg` entry per FG
  peripheral (BATT_SOC 0x4000, BATT_INFO 0x4100, MEM_IF 0x4400), retry the SOC/shadow pair
  like downstream, take the charging status from the charger. All three are done here.
- Register map, units and scaling were checked line by line against downstream
  `/home/ankurv/mata/downstream/drivers/power/supply/qcom/qpnp-fg-gen3.c` and `fg-reg.h`
  (fg_get_msoc_raw/fg_get_msoc, fg_get_battery_voltage/current/temp, fg_get_jeita_threshold,
  is_batt_empty, fg_charge_full_update, peripheral subtype check in fg_parse_dt).

What changed relative to the RFC driver:
- Removed every write. The RFC wrote FG_MEM_IF registers at probe (IMA_CFG 0x4452 bit 3
  IACS_INTR_SRC_SLCT, the IACS error-clear sequence on 0x4452 bit 2 / ADDR_MSB 0x4462 /
  WR_DATA3 0x4466, DMA_CTL 0x4471 clear-log bit) left over from an older SRAM-reading version;
  none of the values it reports need them.
- No interrupts (the RFC requested msoc-delta): requesting a PMIC interrupt makes spmi-pmic-arb
  write the peripheral's INT_SET_TYPE / INT_POLARITY / INT_LATCHED_CLR / INT_EN_SET registers
  (0x4011-0x4015). Changes are found by polling instead.
- Three `reg` entries instead of a base address; peripheral subtype checked at probe.
- SOC read retries the 0x4009/0x400a pair up to 5 times like downstream (RFC: no retry).
- Empty handling and "hold SOC while full" from downstream (see below).
- Status via `power-supplies` + power_supply_get_property_from_supplier() and
  external_power_changed (RFC: global notifier, with broken code in the posted branch).
- Constant battery data (charge_full_design, voltage_{min,max}_design, technology, ...) comes
  from the simple-battery node through the power supply core instead of the driver.
- Temperature with 0.1 degC resolution (downstream rounds to 1 degC).

## Register map used (all reads; PMI8998 SID 2)

| Address | Name | Use |
|---|---|---|
| 0x4005 | BATT_SOC PERPH_SUBTYPE | probe check, must read 0x10 |
| 0x4105 | BATT_INFO PERPH_SUBTYPE | probe check, must read 0x11 |
| 0x4009, 0x400a | BATT_SOC_FG_MONOTONIC_SOC + shadow copy | capacity (raw 0..255) |
| 0x4010 bit 5 | BATT_SOC_INT_RT_STS MSOC_EMPTY | empty detection |
| 0x4110 bit 3 | BATT_INFO_INT_RT_STS BT_MISS | present |
| 0x4150/0x4151 | BATT_INFO_BATT_TEMP LSB/MSB (11 bits) | temp, 0.25 K/LSB |
| 0x4162..0x4165 | BATT_INFO_JEITA_TOO_COLD/COLD/HOT/TOO_HOT | temp_min/alert_min/alert_max/temp_max, 0.5 degC/LSB from -30 degC |
| 0x41a0/0x41a1 | BATT_INFO_VBATT LSB/MSB | voltage_now, 122.070 uV/LSB |
| 0x41a2/0x41a3 | BATT_INFO_IBATT LSB/MSB (s16) | current_now, 488.281 uA/LSB, FG positive = discharging, sign inverted for the ABI |

INT_RT_STS registers are live status bits; they don't depend on the interrupt being enabled
(downstream reads them the same way).

**Registers written by the driver: none.** There is no regmap write/update call in the file
(check: `grep -nE 'regmap_(write|update|bulk_write|raw_write|multi_reg)' drivers/power/supply/pmi8998_fg.c`
prints nothing). FG SRAM / FG_MEM_IF (0x4400) is never accessed; the third `reg` entry only
describes the hardware.

## Behaviour

Power supply `qcom-battery` (type Battery). Properties: status, present, capacity, voltage_now,
current_now, temp, temp_min, temp_max, temp_alert_min, temp_alert_max, plus from the battery
node: technology (Li-ion), charge_full_design (3040000), voltage_min_design (3400000),
voltage_max_design (4400000), constant_charge_current_max (2500000). The core also creates a
hwmon device (POWER_SUPPLY_HWMON=y) and a thermal zone for it.

- capacity: downstream scaling: raw 0 -> 0 %, raw 255 -> 100 %, raw 1..254 -> 1..99 %.
  Reported as 0 % when MSOC_EMPTY is set and voltage < voltage-min-design (3.4 V; same as
  downstream qcom,fg-cutoff-voltage = 3400 mV). Reported as 100 % while the charger says Full
  and round(raw*100/255) >= 99 (downstream qcom,hold-soc-while-full; downstream additionally
  writes a full SOC into FG SRAM, which we don't).
- status: from pmi8998-charger (Charging / Discharging when unplugged / Full on termination or
  inhibit / Not charging). If the charger can't tell (Unknown), fallback: raw SOC 255 -> Full,
  else sign of the battery current.
- Updates: a 30 s poll (freezable, power-efficient workqueue) compares capacity/status/present
  and sends a uevent on change; also re-polled immediately on charger changes and on resume.
  sysfs reads are always live register reads.

## Config

- `CONFIG_BATTERY_PMI8998_FG=y` (depends on MFD_SPMI_PMIC). Already set in
  `/home/ankurv/mata/linux-fg/.config`.
- Needed and already on: CONFIG_CHARGER_QCOM_SMB2=y, CONFIG_QCOM_SPMI_RRADC=y,
  CONFIG_POWER_SUPPLY_HWMON=y (optional, for `sensors`).
- To bring it into the main tree later: merge/cherry-pick the 4 commits into /work/linux and run
  `./scripts/config -e BATTERY_PMI8998_FG && make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig`.

## Build results (container)

- `make ... Image.gz dtbs`: OK, no warnings.
- `make ... W=1 drivers/power/supply/pmi8998_fg.o`: no warnings.
- `scripts/checkpatch.pl --strict -f drivers/power/supply/pmi8998_fg.c`: clean (commit-level
  checkpatch only flags the missing Signed-off-by / Co-authored-by spelling / MAINTAINERS,
  per this repo's commit convention).
- `dt_binding_check` for qcom,pmi8998-fg.yaml and mfd/qcom,spmi-pmic.yaml: OK.
- `CHECK_DTBS=y qcom/msm8998-essential-mata.dtb`: no warnings for the fuel gauge, charger or
  battery nodes (the pre-existing warnings are unrelated). A negative test confirmed the schema
  is applied to fuel-gauge@4000.
- dtschema lives in a throwaway venv in the container: `/tmp/dtvenv` (dtschema 2026.9, uses the
  Fedora `python3-libfdt` package installed with dnf; pip could not build pylibfdt). Use with
  `PATH=/tmp/dtvenv/bin:$PATH make ... dt_binding_check` / `CHECK_DTBS=y`.

## Test plan

### Build and flash

[container] (build.sh is hard-wired to /work/linux; this builds the same image from linux-fg)
```
sed 's#^pushd /work/linux$#pushd /work/linux-fg#' /work/build.sh > /tmp/build-fg.sh
MATA_ROOT=system_a bash /tmp/build-fg.sh     # Fedora; drop MATA_ROOT for the Alpine initramfs
```
[host]
```
fastboot flash boot_a /home/ankurv/mata/build/boot/mainline-test.img && fastboot --set-active=a && fastboot reboot
```

Optional baseline first (best capacity cross-check): boot LineageOS, note
`adb shell cat /sys/class/power_supply/battery/capacity /sys/class/power_supply/bms/voltage_now /sys/class/power_supply/bms/current_now`,
then reboot to fastboot and flash. Expect mainline within about 2 % of the Android value.

### 1. Probe

[phone]
```
dmesg | grep -iE 'pmi8998-fg|qcom-battery|fuel'     # expect nothing (no errors)
ls /sys/class/power_supply/                        # pmi8998-charger  qcom-battery
cat /sys/kernel/debug/devices_deferred             # fuel gauge must not be listed
```
"Unexpected subtype ... at 0x4000/0x4100" means the register windows are wrong: stop and report.
If the fuel gauge is deferred, the charger (its power-supplies) did not register.

### 2. Values

[phone]
```
cat /sys/class/power_supply/qcom-battery/uevent
```
Expected:
- PRESENT=1, TECHNOLOGY=Li-ion, CHARGE_FULL_DESIGN=3040000, VOLTAGE_MIN_DESIGN=3400000,
  VOLTAGE_MAX_DESIGN=4400000
- CAPACITY 0..100, close to what Android showed
- VOLTAGE_NOW 3400000..4400000 (uV); at rest roughly: 3.70 V ~ 30-40 %, 3.82 V ~ 53 %
  (Android probe on this phone: 53 %, 3823964 uV, 26.0 degC), 4.0 V ~ 75 %, 4.2 V ~ 90 %
- CURRENT_NOW (uA): negative unplugged (screen on idle about -200000..-800000), positive while
  charging (up to about +1000000 with the 1 A fast-charge setting; less on a 500 mA SDP port)
- TEMP (0.1 degC): room temperature 200..350
- TEMP_MIN / TEMP_ALERT_MIN / TEMP_ALERT_MAX / TEMP_MAX: 0 / 200 / 450 / 580 if the values
  downstream programs (qcom,fg-jeita-thresholds 0/20/45/58 degC) are still in the PMIC;
  other values = PMIC/bootloader defaults (informational only)
- STATUS: Discharging unplugged, Charging plugged in, Full at termination

Sign check: unplug -> CURRENT_NOW negative and STATUS Discharging within a few seconds;
plug in -> positive and Charging.
```
udevadm monitor --kernel --subsystem-match=power_supply     # plug/unplug: events for both supplies
```

### 3. Cross-checks

- Temperature vs RRADC battery thermistor (read-only path in the rradc driver):
  [phone]
  ```
  for d in /sys/bus/iio/devices/iio:device*; do echo "$d $(cat $d/name) $(cat $d/in_temp0_label 2>/dev/null)"; done
  cat /sys/bus/iio/devices/iio:deviceN/in_temp0_raw     # the device whose in_temp0_label is "batt"
  ```
  degC = raw / 4 - 273.15; should match TEMP/10 within about 1 degC. (Do not read
  `in_resistance0_raw` (batt_id): that conversion writes RRADC registers.)
- Voltage vs charger float: during the taper phase / at Full, VOLTAGE_NOW should sit at about
  4.35-4.40 V (float voltage 4.395 V). Voltage must never read above about 4.42 V.
- Voltage vs Android: same state, minutes apart, within about 30 mV at similar load.
- Current vs charger input: plugged into a 500 mA SDP with the screen off,
  `cat /sys/class/power_supply/pmi8998-charger/current_now` (USB input) times 5 V times ~0.9,
  minus system load, divided by VOLTAGE_NOW, roughly matches CURRENT_NOW (positive).
- hwmon: `sensors` (lm_sensors) lists qcom_battery with in0/curr1/temp1 matching sysfs.

### 4. Is the capacity plausible?

[phone] log every minute for an hour:
```
B=/sys/class/power_supply/qcom-battery
while true; do echo "$(date +%s) $(cat $B/capacity) $(cat $B/voltage_now) $(cat $B/current_now) $(cat $B/temp) $(cat $B/status)"; sleep 60; done > /tmp/fg-log.txt &
```
- Discharging: capacity never goes up, falls smoothly (no jumps of more than 1-2 %).
- Coulomb check: sum(current * 60 s) / 3600 = mAh drawn; delta capacity should be about
  mAh / 3040 * 100 (e.g. -500 mA for 30 min = 250 mAh = about 8 %). Within about 30 % of that
  is plausible for an hour-long test.
- Charging to full: capacity rises, STATUS ends at Full with CAPACITY 100 (or 99 if the FG
  stops short; see limitations), VOLTAGE_NOW about 4.39 V, CURRENT_NOW tapering towards 0.
- Rest (screen off, no USB, a few minutes): VOLTAGE_NOW vs capacity roughly follows the OCV
  points in section 2.

### 5. Prove the driver writes nothing to the fuel gauge

[phone] (Fedora has tracefs mounted; on Alpine first `mount -t tracefs nodev /sys/kernel/tracing`)
```
cd /sys/kernel/tracing
for e in regmap_reg_write regmap_bulk_write regmap_hw_write_start; do
  echo 'reg >= 0x4000 && reg < 0x4500' > events/regmap/$e/filter
  echo 1 > events/regmap/$e/enable
done
echo > trace
# wait 2 minutes, plug/unplug USB, cat the uevent a few times
grep -E 'regmap_(reg_write|bulk_write|hw_write_start)' trace     # expect no output
for e in regmap_reg_write regmap_bulk_write regmap_hw_write_start; do echo 0 > events/regmap/$e/enable; echo 0 > events/regmap/$e/filter; done
```
(Optionally enable `regmap_hw_read_start` / `regmap_reg_read` with the same filter to see the
30 s poll reading 0x4009, 0x4010, 0x41xx.)

### 6. Fedora / Phosh

[phone]
```
upower -e                                   # .../battery_qcom_battery and .../line_power_pmi8998_charger
upower -i /org/freedesktop/UPower/devices/battery_qcom_battery
upower --monitor-detail                     # plug/unplug: state changes
```
Expect percentage, state (charging / discharging / fully-charged), voltage, temperature,
technology lithium-ion; the Phosh top bar shows the battery level. Check
`/etc/UPower/UPower.conf` (CriticalPowerAction, PercentageAction) before letting the battery
run low.

## Known limitations and risks

- Accuracy depends on the battery profile and algorithm state in FG SRAM. LineageOS's driver
  loaded the mata_3040mah profile there; it persists while the PMIC stays powered (battery
  connected), and mainline never touches it. If the PMIC loses power (battery fully drained /
  disconnected), the FG runs on its default profile until LineageOS boots once and reloads it.
- None of downstream's runtime tuning happens on mainline (ESR timers, capacity learning,
  ki coefficients, slope limiter, recharge SOC, delta-SOC thresholds, the full-SOC SRAM write at
  termination). The FG algorithm itself runs in the PMIC, so SOC still tracks, but it may drift
  more than on Android and may stop at 98-99 % at termination (100 % is shown only when the
  charger says Full and SOC >= 99 %).
- Not available without FG SRAM reads: learned capacity (charge_full), charge_now/counter,
  cycle count, ESR, time to full/empty from the FG. upower shows percentage and state; its time
  estimates may be missing or rough.
- No interrupts: capacity/status uevents can lag by up to 30 s (sysfs reads are live).
- Reports 0 % when the FG flags empty and VBAT < 3.4 V: upower's critical action will trigger.
  That is intended (as on Android) but untested.
- PMI8998 v1.x stored VBATT/IBATT byte-swapped (downstream PMI8998_V1_REV_WA); not handled.
  This phone is v2.1 ("PMIC@SID2: PMI8998 v2.1" in ref/dmesg.txt).
- JEITA thresholds are reported as programmed; after a cold boot without Android they may be
  PMIC defaults rather than downstream's 0/20/45/58 degC.
- The binding differs from the (unmerged) RFC binding: 3 reg entries and no interrupts.
- Status depends on qcom_smbx: if it reports Unknown, the driver falls back to the current sign,
  which can flicker near 0 mA.

## Possible follow-ups (need explicit approval: they involve PMIC/SRAM writes)

- Interrupt-driven updates (msoc-delta, msoc-empty, batt-missing): enabling them writes the FG
  peripherals' interrupt configuration registers.
- charge_full / cycle count / ESR from FG SRAM: needs the FG_MEM_IF access handshake
  (MEM_INTF_CFG 0x4450 request bit, IMA_CTL 0x4451, address and byte-enable registers), i.e.
  writes to the memory interface, even for read-only SRAM access.
