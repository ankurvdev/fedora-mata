# Essential PH-1 audio on mainline (branch mata-audio)

Status: compile-tested only (kernel, DTB). Nothing has run on the phone yet.
Kernel tree: `~/mata/linux-audio` (git worktree, branch `mata-audio`, on top of `mata`).
Userspace: merged into `fedora/overlay/` on 2026-10-10 (was staged in notes/audio-overlay/).

## 1. Hardware and architecture

```
 PipeWire/ALSA PCM hw:CARD,0..3
        |  (q6asm-dai front ends MultiMedia1..4, APR "ASM" service)
   ADSP (QDSP6, remoteproc "adsp", firmware adsp.mdt from modem_a)
        |  q6routing / ADM matrix mixer  ->  AFE ports (APR "AFE" service)
        +-- QUAT_MI2S_RX (gpio58 SCK, 59 WS, 60 DATA0) --> TFA9891 @ i2c 0x34
        |                                              (blsp2_i2c3 = c1b7000, gpio51/52) --> loudspeaker
        +-- SLIMBUS_0_RX / SLIMBUS_6_RX / SLIMBUS_0_TX  (LPASS SLIMbus NGD 171c0000, BAM 17184000)
                 |
               WCD9335 "tasha" v2.0 (SLIMbus 217:1a0, reset gpio64, IRQ gpio54, MCLK 9.6 MHz
                                     = RPM DIV_CLK1 on PM8998 GPIO13, all supplies pm8998 S4 1.8 V)
                 +-- AIF1_PB  -> RX INT0 -> EAR  -> earpiece
                 +-- AIF4_PB  -> RX INT1/INT2 -> HPHL/HPHR -> 3.5 mm jack
                 +-- AIF1_CAP <- DMIC0..5 (digital mics) / AMIC2 (headset mic)
```

- DSP framework: **APR** (q6core/q6afe/q6asm/q6adm), not GPR. The ADSP image is
  `ADSP.HT.3.0-00385-CB8998-1` (QDSP6 "AVS" with APR over GLINK channel `apr_audio_svc`,
  edge `lpass`; downstream queues 20 RX intents of 512 bytes). AudioReach/GPR is SM8450+.
- Audio runs in the ADSP's `msm/adsp/audio_pd` protection domain (service `avs/audio`,
  `adspua.jsn` on modem_a). Downstream Android used PDR for it ("service PDR_ADSP is in use").
  Mainline APR services and the SLIMbus NGD controller both wait for that PD, so
  **pd-mapper must be running** (it already is for the modem).
- Speaker amplifier: **NXP TFA9891** (Android log: "TFA9891 detected", `revid:0x0092`,
  container `/vendor/firmware/TFA9891.cnt`, 4 profiles music/voice/ringtone/bypass, mono,
  vendor "FIH"). On `i2c@c1b7000` (Android i2c-9) at 0x34, no reset or IRQ GPIO, fed from
  quaternary MI2S: RX on SD0 (gpio60), its feedback/echo TX on SD1 (gpio61, unused here).
  Downstream ran QUAT_MI2S_RX at 48 kHz/16-bit/mono with a 1.536 MHz bit clock, DSP master.
- Mainline `tfa989x` only knew TFA9890/9895/9897. TFA9891 has the identical TFA1 register
  layout (checked against downstream `tfa9891_genregs.h`), so it is added with the
  downstream init writes. The driver runs the amplifier with the CoolFlux DSP **bypassed**:
  no firmware/container needed, no speaker protection, no hardware volume, DCDC boost off
  (follower mode), input = left I2S slot.
- Earpiece: WCD9335 EAR output (Android path `handset`: SLIM_0_RX, RX INT0, EAR PA). The
  separate HAC (hearing-aid coil) amplifier on LINEOUT1, enabled by gpio101, is not used.
- Microphones (Android mixer_paths_tasha.xml): `handset-mic` = DMIC2, `speaker-mic` = DMIC4,
  endfire/broadside pairs use DMIC1 and DMIC4/DMIC2, headset mic = AMIC2 (ADC2).
  Bias per the Essential DT: DMIC0/1 bias4, DMIC2/5 bias1, DMIC3 bias3, DMIC4 and AMIC2 bias2.
- Headphone jack detection: downstream used the WCD9335 MBHC. Mainline `wcd9335` has **no
  MBHC** (no set_jack), so jack insertion is not reported (see open items).

### Machine driver choice

Reused `sound/soc/qcom/apq8096.c` (Kconfig `SND_SOC_MSM8996`), the WCD9335/SLIMbus/APR
machine driver of MSM8996, with a new compatible `qcom,msm8998-sndcard` (card driver name
`msm8998`). Two gaps had to be fixed:
1. it never configured MI2S back ends: no bit clock, AFE port left as clock consumer.
   Now MI2S BEs get the IBIT clock (1.536 MHz) in startup (ref-counted per interface),
   DSP = clock provider, codec = I2S consumer, and S16_LE forced in the BE fixup.
   (The mainline OnePlus 3 speaker link has the same problem; it also lacks a `platform`
   node so it is not even a DPCM back end.)
2. no per-SoC driver name for UCM.
All back ends run at 48 kHz, 2 channels (existing fixup). SLIMbus paths therefore always
use two SLIMbus ports; mono front ends are mixed to both slots by the DSP.

`wcd9335.c` fix: DMIC0..5 widgets had no input, so DAPM never powered a digital mic.
Added `DMICn Pin` inputs (same as wcd934x).

## 2. Commits on mata-audio (on top of mata db64d08f733c)

`git -C ~/mata/linux-audio log --oneline db64d08f733c..mata-audio`:

1. 39e77f1f0ff0 ASoC: dt-bindings: nxp,tfa989x: Add TFA9891
2. 3a2978a426e4 ASoC: codecs: tfa989x: Add support for TFA9891
3. e14ba7004e70 ASoC: codecs: wcd9335: Add input pins for the digital microphones
4. c24b4500baf4 ASoC: qcom: apq8096: Set up MI2S bit clock and DAI format
5. 26cbef77d5bf ASoC: dt-bindings: qcom,sm8250: Add MSM8998 sound card
6. 2e9e5c548dcc ASoC: qcom: apq8096: Add MSM8998 support
7. 399a8e2d7477 arm64: dts: qcom: msm8998: Add SLIMbus and APR audio services
8. 0cbd6db4f040 arm64: dts: qcom: msm8998-essential-mata: Enable audio

Commits carry `Co-Authored-By` but no `Signed-off-by` (like the rest of the branch); add
your SoB before sending anything upstream.

Build/validation done (container):
- `make Image.gz dtbs` (full build from clean): OK, no warnings.
- `W=1` on apq8096.c, tfa989x.c, wcd9335.c: no warnings. `W=1` DTB build: only the two
  pre-existing warnings (pm8005 pmic@5, dsi@c996000).
- `CHECK_DTBS=y qcom/msm8998-essential-mata.dtb`: same 330 lines as the pre-audio DTB
  (all pre-existing: essential,hw-id, board compatible, mdss hdmi, ipa interconnects);
  diff is empty. A negative test confirmed the new nodes are validated. msm8998-mtp and
  fxtec-pro1 show no audio-related messages either.
- `dt_binding_check` for nxp,tfa989x.yaml and qcom,sm8250.yaml: clean.
- checkpatch: only the Co-Authored-By form and missing Signed-off-by.
- UCM parsed with alsa-lib 1.2.16 (host; `${CardId}` substituted): verb HiFi, 5 devices,
  PCMs/channels/priorities and Mic/Headset conflicts as intended.
- Schema tooling was installed in the container for this: `dnf install python3-pip
  python3-libfdt yamllint`, venv `/opt/dtschema-venv` with dtschema 2026.9 (`--no-deps`,
  Fedora's python3-libfdt instead of pylibfdt). Use `PATH=/opt/dtschema-venv/bin:$PATH`.

DT summary:
- msm8998.dtsi: `slimbam` (BAM v1.7.0, 0x17184000, 31 pipes, ee 1, remotely controlled),
  `slim` (`qcom,slim-ngd-v2.1.0`, 0x171c0000, SPI 163, BAM pipes 3/4), both disabled;
  APR (`qcom,apr-v2`, `apr_audio_svc`, intents 512x20) under the ADSP glink edge with
  q6core/q6afe(dais)/q6asm(dais, `iommus = <&lpass_q6_smmu 1>`)/q6adm(routing), each with
  `qcom,protection-domain = "avs/audio", "msm/adsp/audio_pd"`.
- mata DTS: enables `lpass_q6_smmu`, `slimbam`, `slim` with WCD9335 + IFD (`slim@1`),
  `div1_mclk` gpio-gate clock (RPM DIV_CLK1, PM8998 GPIO13 func2), TFA9891 on `blsp2_i2c3`
  (prefix "Speaker", VDDD = S4 1.8 V, a guess; downstream lists no supply), q6asm DAIs
  MM1-3 playback-only and MM4 capture-only, QUAT_MI2S_RX `qcom,sd-lines = <0>`, pinctrl
  (gpio58-61 qua_mi2s, gpio64 reset, gpio54 IRQ), and the sound card:

| PCM       | Front end   | Back end      | Codec            | Use        |
|-----------|-------------|---------------|------------------|------------|
| hw:C,0    | MultiMedia1 | QUAT_MI2S_RX  | TFA9891          | Speaker    |
| hw:C,1    | MultiMedia2 | SLIMBUS_6_RX  | WCD9335 AIF4_PB  | Headphones |
| hw:C,2    | MultiMedia3 | SLIMBUS_0_RX  | WCD9335 AIF1_PB  | Earpiece   |
| hw:C,3    | MultiMedia4 | SLIMBUS_0_TX  | WCD9335 AIF1_CAP | Mics       |

  Routing: `RX_BIAS`<-`MCLK`, `AIF1 CAP`<-`MCLK` (capture and mic bias need the codec
  MCLK/master bias), mic biases as above. Card name/model `Essential-PH-1`.

## 3. Kernel config (all =y; .config in the worktree already updated)

```
CONFIG_SOUND=y CONFIG_SND=y CONFIG_SND_SOC=y
CONFIG_SND_SOC_QCOM=y CONFIG_SND_SOC_MSM8996=y CONFIG_SND_SOC_QDSP6=y   (selects q6 core/afe/asm/adm/routing)
CONFIG_QCOM_APR=y CONFIG_QCOM_PDR_HELPERS=y
CONFIG_SLIMBUS=y CONFIG_SLIM_QCOM_NGD_CTRL=y CONFIG_REGMAP_SLIMBUS=y
CONFIG_SND_SOC_WCD9335=y CONFIG_SND_SOC_TFA989X=y
```
Already present: QCOM_BAM_DMA=y, QCOM_Q6V5_PAS=y, RPMSG_QCOM_GLINK_SMEM=y, QRTR=y,
ARM_SMMU_QCOM=y, COMMON_CLK (clk-gpio). `./scripts/diffconfig` vs the phone config shows
only m->y flips for the sound/APR/SLIMbus stack plus `SND_SOC_TFA989X n->y`.
(The pmaports config `config-postmarketos-qcom-msm8998.aarch64` needs the same flips.)

## 4. Userspace (now in fedora/overlay/; formerly staged in notes/audio-overlay/)

| Path | Purpose |
|------|---------|
| `etc/systemd/system/mata-adsp.service` | oneshot: starts remoteproc "adsp" after mata-firmware + pd-mapper. No ExecStop. |
| `usr/local/sbin/mata-remoteproc` | `start <name> [timeout]` / `status` helper (finds remoteproc by name, waits for "running"). |
| `etc/systemd/system-preset/11-mata-audio.preset` | keeps mata-adsp.service enabled after preset-all |
| `usr/share/alsa/ucm2/conf.d/msm8998/Essential-PH-1.conf` | UCM entry (driver "msm8998", long name "Essential-PH-1") |
| `usr/share/alsa/ucm2/Qualcomm/msm8998/Essential-PH-1/HiFi.conf` | HiFi verb: Speaker (hw:,0 mono), Headphones (hw:,1), Earpiece (hw:,2 mono), Mic (hw:,3 DMIC2+DMIC4), Headset (hw:,3 AMIC2) |

SLPI is not needed for audio and is not started.

Packages missing from the Fedora image (installed-packages.txt has only alsa-lib and
pulseaudio-libs): `alsa-utils alsa-ucm-conf pipewire pipewire-pulseaudio wireplumber
pipewire-alsa pipewire-utils` (and `python3` for the test scripts, already present).
Add them to `fedora/packages.txt` and the overlay files to `fedora/overlay/` for the next
image, then `systemctl enable mata-adsp.service` (preset does it on preset-all).

Vendor files to check on the phone (read-only, nothing is copied anywhere):
- `/mnt/vendor/firmware/TFA9891.cnt` (not used: DSP bypass; keep for a future CoolFlux driver)
- `/mnt/vendor/etc/mixer_paths_tasha.xml`, `/mnt/vendor/etc/audio_platform_info.xml`
  (compare with the LineageOS copies used here; differences in mic/earpiece paths matter)
- `/mnt/vendor/etc/acdbdata/` (calibration; mainline does not use ACDB)
- `/mnt/modem/image/adsp.mdt`, `adsp.b00..b11`, `adspr.jsn`, `adspua.jsn` (must be present;
  `ls /run/mata-fw/adsp* /run/mata-fw/*.jsn`)
- `/mnt/modem/image/cpe_9335.*` (WCD9335 CPE/voice-wakeup firmware, not used by mainline)

## 5. Sources used

- Android DT (decompiled): `ref/downstream.dts` - `slim@171c0000` + `tasha_codec` (l.2283),
  `qcom,msm-audio-apr` (17544), `qcom,msm-dai-q6-mi2s-quat` (17688, rx-lines 1, tx-lines 2),
  `i2c@c1b7000` + `nxp_tfa9891_amp@34` (20828), `sound-9335` (21392), `wcd9xxx-irq`
  (gpio54), `audio_ext_clk` (PM8998 GPIO13 + div_clk1), `msm_cdc_pinctrl@64` (reset),
  PM8998 `gpio@cc00` (GPIO13: output, func2, low drive).
- Downstream source: `downstream/arch/arm64/boot/dts/essential/msm8998-mata.dtsi`
  (Essential audio routing, TFA node, HAC GPIO101), `sound/soc/msm/msm8998.c` (QUAT MI2S
  link to `tfa98xx.9-0034`, mi2s config 48k/16/mono, bit clock = rate*2*16, muxsel writes),
  `sound/soc/codecs/tfa9891/` (TFA9891 init, register map), `drivers/soc/qcom/qdsp6v2/`
  (APR over GLINK, 20x512 intents), `drivers/slimbus/` (QMI ids).
- Android boot log `ref/dmesg.txt` (TFA9891 detection, WCD9335 v2.0, card registration,
  PDR_ADSP, ADSP firmware load).
- LineageOS device tree (github.com/LineageOS/android_device_essential_mata, lineage-22.2):
  `audio/mixer_paths_tasha.xml`, `audio/audio_platform_info.xml` (backends: speaker =
  QUAT_MI2S_RX, headphones = SLIMBUS_6_RX, handset = SLIMBUS_0_RX).
- Mainline prior art: `apq8096-db820c.dtsi` and `msm8996-oneplus-common.dtsi` (WCD9335 +
  TFA9890 on QUAT MI2S), `sdm845.dtsi` (APR over GLINK with PDR), `sdm630.dtsi`,
  `sdm845.c`/`sm8250.c` (MI2S clocking), `alsa-ucm-conf` Qualcomm/apq8096 and sdm845 UCMs.
- msm8998-mainline (gitlab.com/msm8998-mainline/linux, SoMainline, ~2021-2023, never
  upstreamed): `msm8998.dtsi` with slimbam/slim-ngd v2.1.0/APR+PDR/lpass_q6_smmu SID 1,
  Sony Yoshino WCD9335 sound card. Same addresses and SIDs as used here.

## 6. Open questions / risks (verify on hardware)

1. **LPASS SMMU** (`lpass_q6_smmu`, first time enabled on this phone). Mainline caps it at
   12 context banks for MSM8998 and keeps bootloader stream mappings in bypass. If boot
   hangs or the ADSP misbehaves after enabling it, disable it again (then q6asm buffers are
   not mapped and playback will fault instead).
2. **APR protection domain**: if pd-mapper does not serve `adspua.jsn`, APR services never
   appear (SLIMbus still comes up through the SSR notifier). Fallback: drop the four
   `qcom,protection-domain` properties from msm8998.dtsi.
3. **SLIMbus NGD version**: `qcom,slim-ngd-v2.1.0` (as msm8998-mainline); v1.5.0 and v2.1.0
   behave identically in the driver, the real IP version is unknown.
4. **MI2S mux select**: downstream writes 0 (I2S mode) to `lpaif_quat_mode_muxsel`
   (0x1711d000) before each start; mainline never does (also not on SDM845, where QUAT MI2S
   works). If the speaker gets no clocks, check this register.
5. **TFA9891 in DSP bypass**: untested on this chip (works on TFA9890/9895/9897). No volume
   control, no speaker protection: keep the level low. VDDD supply is a guess (S4, always on).
6. **ADM channel conversion**: speaker/earpiece front ends are opened mono (UCM
   PlaybackChannels 1) on stereo back ends; relies on the DSP upmixing. If mono playback is
   silent or noisy, set PlaybackChannels 2 (speaker then plays only the left channel).
7. **No jack detection** (WCD9335 MBHC not in mainline): headphones/headset mic must be
   selected manually. Porting MBHC (wcd-mbhc-v2, like wcd934x) is the next step.
8. Digital mic population/placement is inferred from Android paths; the DMIC sweep in the
   test plan identifies which DMIC inputs are live.
9. No TX decimator gain control in mainline wcd9335; mic level may be low.
10. WCD9335 `intr2` (gpio53) is wired per the reference design only; the driver ignores it.
11. WCD9335 bring-up: MCLK = RPM DIV_CLK1 out of PM8998 GPIO13 (func2), reset gpio64
    active-low (as db820c; downstream drives it high when running). If the codec never
    shows up on SLIMbus (no "WCD9335 CODEC version" line, card deferred on wcd9335), check
    `/sys/kernel/debug/clk/clk_summary` for div_clk1/divclk1, `gpioinfo`/debugfs pinctrl for
    gpio64 high, and PM8998 GPIO13 mode in `/sys/kernel/debug/pinctrl/*spmi*/pinconf-pins`.

## 7. Hardware test plan

Conventions: [host] laptop, [container] `podman exec mata-build bash -c '...'`,
[phone] `ssh root@172.16.42.1` (Fedora). Card name: `Essential-PH-1` -> ALSA id is
probably `EssentialPH1`; the commands below use the card index from step 3.
Do NOT put headphones on your ears and keep the phone speaker away from your ear until
the level is known. Flashing boot_a and installing packages write to the phone.

### 0. Build and flash

```
[container] cd /work/linux-audio && make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j$(nproc) Image.gz dtbs
[container] cat /work/linux-audio/arch/arm64/boot/Image.gz /work/linux-audio/arch/arm64/boot/dts/qcom/msm8998-essential-mata.dtb > /work/build/Image.gz-dtb-audio
[container] cd /work/ref && mkbootimg --header_version 0 --base 0x0 --kernel_offset 0x8000 \
              --ramdisk_offset 0x01000000 --tags_offset 0x100 --pagesize 4096 \
              --kernel Image.gz-dtb-audio --ramdisk initramfs.cpio.gz \
              --cmdline "console=tty0 loglevel=7 ignore_loglevel clk_ignore_unused pd_ignore_unused fbcon=font:TER16x32 printk.devkmsg=on log_buf_len=4M mata.root=system_a" \
              -o mainline-audio.img
[host]      fastboot flash boot_a ~/mata/build/boot/mainline-audio.img && fastboot --set-active=a && fastboot reboot
```

Userspace (writes system_a; or bake into the next Fedora image instead):
```
[phone] dnf install -y alsa-utils alsa-ucm-conf pipewire pipewire-pulseaudio wireplumber pipewire-alsa pipewire-utils
[host]  cd ~/mata/fedora/overlay && tar c . | ssh root@172.16.42.1 'tar x --no-overwrite-dir -C / && chmod 755 /usr/local/sbin/mata-remoteproc && systemctl daemon-reload'
```

### 1. Before the ADSP runs

```
[phone] dmesg | grep -iE '5100000|arm-smmu' | head      # LPASS SMMU probed, no faults
[phone] dmesg | grep -iE 'tfa989x|tfa'                  # no "invalid revision"/I2C errors
[phone] ls /sys/bus/i2c/drivers/tfa989x/                # one device, e.g. 9-0034 (bus number may differ)
[phone] mata-remoteproc status                          # adsp offline, modem/slpi as before
[phone] ls /run/mata-fw/adsp.mdt /run/mata-fw/adspua.jsn
```
Expected TFA probe: silent on success. If `failed to read revision number`, the I2C bus or
VDDD is wrong; capture `dmesg` and `ls /sys/bus/i2c/devices`.

### 2. Start the ADSP

```
[phone] systemctl start mata-adsp.service; systemctl status mata-adsp.service --no-pager
[phone] dmesg | grep -iE 'adsp|apr|q6|slim|wcd|pdr|snd|asoc|smmu|fault' | tail -60
[phone] qrtr-lookup                                     # new ADSP node: service 769 (SLIMbus QMI), 66 (servreg notifier)
[phone] ls /sys/bus/apr/devices/                        # 4 services (core, afe, asm, adm)
[phone] ls /sys/bus/slimbus/devices/                    # 217:1a0 IFD + codec entries
[phone] dmesg | grep -i 'WCD9335 CODEC version'         # "v2.0"
[phone] cat /sys/kernel/debug/devices_deferred          # sound card should NOT be listed
[phone] cat /proc/asound/cards; aplay -l; arecord -l     # Essential-PH-1, devices 0-2 playback, 3 capture
```
If the card is missing: `devices_deferred` tells which component is absent (q6asm-dais =>
APR/PD problem, wcd9335 => SLIMbus/MCLK/reset, tfa989x => I2C).

### 3. Mixer inventory (save for reference)

```
[phone] C=$(awk '/Essential-PH-1/{print $1; exit}' /proc/asound/cards); echo card $C
[phone] amixer -c $C controls > /root/audio-controls.txt; amixer -c $C contents > /root/audio-contents.txt
[phone] alsaucm -c hw:$C list _verbs; alsaucm -c hw:$C set _verb HiFi list _devices
```

Test tones (quiet, -30 dBFS; -20 dBFS for the earpiece):
```
[phone] python3 - <<'EOF'
import math, struct, wave
for db, ch, name in ((-30, 1, 'm30'), (-20, 1, 'm20'), (-30, 2, 's30')):
    a = 32767 * 10 ** (db / 20)
    w = wave.open(f'/root/sine-{name}.wav', 'wb'); w.setnchannels(ch); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b''.join(struct.pack('<' + 'h' * ch, *[int(a * math.sin(2 * math.pi * 440 * i / 48000))] * ch) for i in range(48000 * 3)))
    w.close()
EOF
```

### 4. Speaker (low level first)

```
[phone] systemctl --user -M ankur@ stop pipewire.socket pipewire.service wireplumber.service 2>/dev/null   # free the PCMs
[phone] alsaucm -c hw:$C set _verb HiFi set _enadev Speaker
[phone] aplay -D hw:$C,0 /root/sine-m30.wav                            # 3 s, quiet 440 Hz, mono front end
[phone] aplay -D hw:$C,0 /root/sine-m30.wav & sleep 1; head -12 /sys/kernel/debug/regmap/*-0034/registers; wait
[phone] aplay -D hw:$C,0 /root/sine-s30.wav                            # stereo front end (TFA plays left only)
[phone] alsaucm -c hw:$C set _verb HiFi set _disdev Speaker
```
TFA register 0x00 (status) during playback: bit1 PLLS and bit6 CLKS set = I2S clocks
arrive; bit14 AMPS = amplifier switching. 0x09 should read with bit0 (PWDN) clear and bit3
(AMPE) set while playing. No PLLS/CLKS => no MI2S clocks (check point 4 of section 6 and
`dmesg` for "failed to enable MI2S bit clock"/AFE errors).
Only raise the level (sine at -20/-12 dBFS, then music) once the quiet tone is clean.

### 5. Earpiece

```
[phone] alsaucm -c hw:$C set _verb HiFi set _enadev Earpiece
[phone] aplay -D hw:$C,2 /root/sine-m20.wav                            # hold near the ear
[phone] amixer -c $C sget 'EAR PA' ; amixer -c $C sget 'RX0 Digital'
[phone] alsaucm -c hw:$C set _verb HiFi set _disdev Earpiece
```

### 6. Headphones (headphones NOT on the ears for the first tone)

```
[phone] alsaucm -c hw:$C set _verb HiFi set _enadev Headphones
[phone] amixer -c $C cset name='RX1 Digital Volume' 64; amixer -c $C cset name='RX2 Digital Volume' 64   # -20 dB
[phone] aplay -D hw:$C,1 /root/sine-s30.wav
[phone] amixer -c $C cset name='RX1 Digital Volume' 84; amixer -c $C cset name='RX2 Digital Volume' 84   # 0 dB once safe
[phone] alsaucm -c hw:$C set _verb HiFi set _disdev Headphones
```

### 7. Microphones

```
[phone] alsaucm -c hw:$C set _verb HiFi set _enadev Mic
[phone] arecord -D hw:$C,3 -c 2 -r 48000 -f S16_LE -d 5 /root/mic.wav   # speak during capture
[phone] alsaucm -c hw:$C set _verb HiFi set _disdev Mic
[phone] python3 -c "
import wave,struct,math,sys
w=wave.open('/root/mic.wav');n=w.getnframes();d=struct.unpack('<%dh'%(n*2),w.readframes(n))
for c in (0,1): s=d[c::2]; print('ch',c,'rms dBFS %.1f'%(20*math.log10(max(1,math.sqrt(sum(x*x for x in s)/len(s)))/32768)))"
[phone] alsaucm -c hw:$C set _verb HiFi set _enadev Speaker; aplay -D hw:$C,0 /root/mic.wav; alsaucm -c hw:$C set _verb HiFi set _disdev Speaker
```
DMIC sweep (which inputs are populated): for each N in 0..5, route DMIC N to TX7 and record
3 s while talking; silence (< -80 dBFS) means no mic or no clock.
```
[phone] for n in 0 1 2 3 4 5; do
          amixer -qc $C cset name='DMIC MUX7' DMIC$n; amixer -qc $C cset name='ADC MUX7' DMIC
          amixer -qc $C cset name='SLIM TX7 MUX' DEC7; amixer -qc $C cset name='AIF1_CAP Mixer SLIM TX7' 1
          amixer -qc $C cset name='DMIC MUX8' DMIC$n; amixer -qc $C cset name='ADC MUX8' DMIC
          amixer -qc $C cset name='SLIM TX8 MUX' DEC8; amixer -qc $C cset name='AIF1_CAP Mixer SLIM TX8' 1
          amixer -qc $C cset name='MultiMedia4 Mixer SLIMBUS_0_TX' 1
          echo DMIC$n; arecord -q -D hw:$C,3 -c 2 -r 48000 -f S16_LE -d 3 /root/dmic$n.wav
        done
```
(then run the RMS one-liner on each file). Headset mic: plug a headset, enable `Headset`
instead of `Mic`, record the same way.

### 8. PipeWire / Phosh

```
[phone] systemctl --user -M ankur@ start pipewire.socket wireplumber.service
[phone] sudo -u ankur XDG_RUNTIME_DIR=/run/user/1000 wpctl status       # sinks Speaker/Headphones/Earpiece, sources Mic/Headset
[phone] sudo -u ankur XDG_RUNTIME_DIR=/run/user/1000 pw-play /root/sine-s30.wav
```
Then use the Phosh volume slider and Settings > Sound (output selection is manual: no jack
detection). Default sink should be Speaker (highest priority).

### 9. What to capture when something fails

```
[phone] dmesg > /root/audio-dmesg.txt          # boot with log_buf_len=4M (step 0)
[phone] mata-remoteproc status; qrtr-lookup
[phone] ls -l /sys/bus/apr/devices /sys/bus/slimbus/devices /sys/bus/i2c/drivers/tfa989x
[phone] cat /sys/kernel/debug/devices_deferred
[phone] cat /proc/asound/cards; aplay -l; amixer -c $C contents > /root/audio-contents-fail.txt
[phone] grep -rh ': On' /sys/kernel/debug/asoc/*/*/dapm/ 2>/dev/null     # powered DAPM widgets (run during playback/capture)
[phone] grep -iE 'div_clk1|divclk1' /sys/kernel/debug/clk/clk_summary     # WCD9335 MCLK enabled?
[phone] cat /sys/kernel/debug/regmap/*-0034/registers   # TFA9891
[phone] journalctl -b -u mata-adsp -u pd-mapper --no-pager
```
Crash/hang (e.g. at SMMU probe or ADSP start): warm reset (Volume Down + Power), boot the
same image, `mount -t pstore pstore /sys/fs/pstore` (or read /var/lib/systemd/pstore/) and
keep console-ramoops-0. Rescue: flash build/boot/mainline-fedora.img back to boot_a.

## 8. Hardware test results (2026-10-07, kernel mata-test incl. fixup c86684bfccdf)
- Fix needed: div1_mclk (gpio-gate-clock) must be a child of / (children of /clocks are not
  populated as platform devices); with it under /clocks the WCD9335 waited forever for its
  supplier. Fixed by fixup 94b56366a226 on mata-audio.
- Works: ADSP boots (mata-remoteproc start adsp), audio_pd PDR up, APR services 3/4/7/8,
  SLIMbus NGD registered (one "QMI wait timeout" warning, service 769 present), WCD9335 v2.0
  enumerated, card "Essential-PH-1" with MultiMedia1-3, TFA9891 at 0-0034 probes.
- Speaker (MultiMedia1 -> QUAT_MI2S_RX -> TFA9891): no sound, although TFA status reg 0 =
  0xd85f during playback (PLLS, CLKS, AMPS set: clocks arrive, amp switching). Suspect the
  TFA9891 bypass/input select differs from TFA9890/95 (CHSA=0 "left bypass"); needs the
  datasheet or the NXP tfa98xx driver's TFA9891 bypass sequence.
- Earpiece (MultiMedia3 -> SLIMBUS_0_RX -> WCD9335 RX0 -> EAR): one faint/brief sound, then
  silence; codec logs "wcd9335_slimbus_irq: overflow error on RX port 0/1". With RX1 MUX=ZERO
  still silent with overflow on port 0. SLIMbus channel/port/rate setup mismatch between q6afe
  and wcd9335; compare with downstream slimbus port config.
- Userspace notes: Fedora has no alsaucm binary in alsa-utils; the UCM csets were applied with
  amixer. Package is alsa-ucm (not alsa-ucm-conf).
- Side effect: starting the ADSP ~13 s after boot caused one modem crash ("DOG_HB detects
  starvation", recovered); check diag-router with LPASS DIAG channels.

## 9. Speaker and earpiece work (2026-10-07, mata-test a0568cafc65d, image sha256 650488cf...)
Fixes (analysis in audio-analysis.md; commits on mata-audio 5d861d549e38..7b644af8dcaf,
cherry-picked to mata-test): NGD QMI wait 10 s, TFA9891 BSSBY, SLIMbus BE channels = routed
codec ports, wcd9335 regmap leak on rebind, wcd-clsh-v2 VNEG field, apq8096 channel-map OOB.
- Speaker: audible at -40/-30/-20 dBFS and clearly louder at -12/-6/0 dBFS. TFA 05 = 0x9392
  (BSSBY set), 09 = 0x0208 while playing, VBAT 4.47 V. At 0 dBFS status = 0xd8df (CLIPS):
  without the boost (DCA = 0, follower mode) the output can only swing VBAT, so it is quieter
  than Android (CoolFlux + boost). Boost without the DSP has no speaker protection: try DCA
  only briefly and at <= -12 dBFS if more volume is wanted.
- Earpiece: RX0 only (1 channel), EAR PA Volume 4 (+6 dB), RX0 Digital Volume 84: louder at
  each step -20/-12/-6 dBFS; no overflow messages. Codec regs while playing match downstream
  (0602=84 0608=c1 060a=80/c0 064a=6e 06c7=aa 0b41=24 0b42=49 0b45=ec 0b49=f5 0c01=01
  0d01=05 0d41=01 0d42=0d).
- "QMI wait timeout" 10 s after the ADSP starts is harmless now: the audio_pd UP indication
  arrives twice, the first up-worker run enables the controller, the second finds the
  completion already consumed and only logs.
- WirePlumber opens the PCMs as soon as the card appears (before any routing): "AFE enable
  for port 0x4000 failed" (DSP error 9) x40 for SLIMBUS_0_RX; harmless. Restarting
  PipeWire/WirePlumber re-runs the UCM verb EnableSequence, which clears manual amixer routes.
- UCM (notes/audio-overlay HiFi.conf) updated: earpiece uses RX0 only + EAR PA Volume 4.
  The phone still has the old file and mata-adsp is not enabled.
- Not tested yet: headphones (no jack detection), microphones, PipeWire/Phosh playback.
- Installed on the phone (2026-10-07): this HiFi.conf + `systemctl enable mata-adsp`. Cold boot:
  ADSP up at 38.8 s (with the modem start), card registered, no modem crash, Wi-Fi up.
- PipeWire showed only "Dummy Output" at first: ACP probes every PCM right after selecting the
  verb, and our verb routed nothing, so each FE failed prepare ("no backend DAIs enabled",
  -EINVAL). Fixed like the upstream apq8096 (DB820c) UCM: the verb now connects all FE->BE
  mixers and the SLIMbus ports (RX0, RX2/RX3, TX7/TX8); devices only switch the analog paths.
  Result: sinks Speaker / Headphones / Earpiece (one sink per PCM) and source "Internal
  microphones" -- but PipeWire playback was silent (the user first mis-clicked "heard"), see
  the 24-bit item below, and callaudiod made the earpiece the default sink.
- Default sink: some client (callaudiod or Phosh's volume control; both expect one sink with
  Speaker + Earpiece ports) saved Earpiece as the configured default 3 s after PipeWire started.
  Set to Speaker with `wpctl set-default` (saved in ~ankur/.local/state/wireplumber/
  default-nodes); watch whether it flips back after a reboot.
- pipewire-utils (pw-cli, pw-dump) and pulseaudio-utils (pactl) are not installed; wpctl,
  aplay -D pipewire and canberra-gtk-play are.
- 24-bit is silent: PipeWire opened MultiMedia1 as S24_LE. Direct tests: mono S16 audible,
  stereo S24_LE silent. Mainline q6asm sends S24_LE (LSB-aligned in 32 bits) with media format
  MULTI_CHANNEL_PCM_V2, whose 24-bit samples this ADSP expects MSB-aligned (downstream
  apr_audio.h; downstream itself uses the V3/V4 blocks with sample_word_size 32), so the signal
  arrives ~48 dB down. Workaround: WirePlumber rule 51-mata-s16.conf (audio-overlay/etc/
  wireplumber) forces S16LE on this card's nodes. Kernel follow-up: use the V3+ format block
  (sample_word_size) in q6asm, or stop advertising S24_LE on msm8998.
- Default sink: callaudiod picks the card's first sink and calls set_default_sink on it
  (cad-pulse.c init_sink_info), so with one sink per output the earpiece became the default.
  UCM now uses MultiMedia1 (hw:0,0) for all three outputs; each device switches its BE mixer
  (QUAT_MI2S_RX / SLIMBUS_0_RX / SLIMBUS_6_RX Audio Mixer MultiMedia1). PipeWire (like
  PulseAudio >= 15) still makes one profile per output on a shared PCM: "HiFi (Mic, Speaker)"
  (default, prio 8500), "HiFi (Earpiece, Mic)", "HiFi (Headphones, Mic)" (+ Headset variants),
  each with a single sink, so callaudiod only ever sees the Speaker sink. ConflictingDevice
  entries removed (they changed nothing). Earpiece prio 200 > Headphones 100.
- Verified through PipeWire (aplay -D pipewire, user listening): Speaker audible; after
  `wpctl set-profile <card> <Earpiece profile>` the earpiece is audible. After a reboot the
  Speaker profile/sink, S16LE and the QUAT route come up by themselves.
- callaudiod call mode cannot select the earpiece (no VoiceCall verb, single-port sinks); there
  is no call audio path yet anyway.
- Once the earpiece SLIMbus port (AFE 0x4000) got stuck: every start returned DSP error 1
  (EFAILED), even from aplay with any routing, until a reboot. Trigger unknown (it appeared at a
  PipeWire restart after ~13 min with the old one-sink-per-PCM UCM). PipeWire's boot probe also
  logs DSP error 9 x20 for SLIMBUS_6_RX (headphones); harmless so far.
- wpexec (WirePlumber Lua) is on the phone and can list profiles/routes: see
  notes/wp-routes.lua.
