# Audio silence analysis (2026-10-07): TFA9891 speaker and WCD9335 earpiece

This is an offline analysis of the captures in `ref/diag-audio-1/`. They are compared with the
downstream (Android) kernel in `downstream/` and the vendor files taken from the phone. The kernel
work is on branch `mata-audio` (`~/mata/linux-audio`).

Hardware result (2026-10-07, audio.md section 9): with these commits the speaker and the earpiece
both play and scale with level. The speaker clips at 0 dBFS without the boost (follower mode).

## Commits (on mata-audio, after 5d861d549e38)

| Commit | Change | For |
|--------|--------|-----|
| 7520148ca2c1 | tfa989x: TFA9891 init sets BSSBY (bypasses the battery-protection clipper) | speaker |
| 3215cdc6e7a2 | apq8096: a SLIMbus back end gets one channel per codec port routed to the DAI (was always 2) | earpiece |
| 659ae8d6c81a | wcd9335: register maps are device managed, and non-UP SLIMbus status is ignored | diagnostics |
| 58fe747a336d | wcd-clsh-v2: write 0xA0 into the flyback VNEG buffer current field (the old write did nothing) | earpiece (and HPH) |
| 7b644af8dcaf | apq8096: pass only the 13 initialized RX channels (it passed 16: out-of-bounds write into `rx_chs[]`) | robustness |

Build results:
- Full `make Image.gz dtbs`: OK, no warnings.
- `W=1` on tfa989x.c, apq8096.c, wcd9335.c and wcd-clsh-v2.c: clean.
- checkpatch: only the Co-Authored-By form and the missing Signed-off-by, as on the rest of the
  branch.
- No DT changes, so the DTB is unchanged.
- `git format-patch 5d861d549e38..mata-audio` applies cleanly to mata-test, which already has the
  QMI fix as 1ad8a8c46c4c.

---

## A. Loudspeaker (TFA9891 on QUAT_MI2S_RX)

### A.1 Register map (the TFA9891 uses the TFA1 layout)

Sources:
- `downstream/sound/soc/codecs/tfa9891/inc/tfa9891_tfafieldnames.h` (NXP I2C list V13).
- `tfa9891_genregs.h` (list V11).

Bit-field codes have the form `0xRRPL`: register RR, LSB position P, length L+1.

| Field | Reg | Bits | Meaning (NXP text) |
|-------|-----|------|--------------------|
| I2SF | 0x04 | 2:0 | I2S format of data input 1. Neither driver writes it (POR value). |
| CHS12 | 0x04 | 4:3 | "ChannelSelection data1 input (In CoolFlux)": 1 = L, 2 = R, 3 = (L+R)/2 (`enum Tfa98xx_Channel`, tfa_service.h:218) |
| CHSA | 0x04 | 7:6 | "Input selection for amplifier": 0 = I2S left, 1 = I2S right, 2 = DSP (`enum Tfa98xx_AmpInputSel`, tfa_service.h:192) |
| I2SDOE | 0x04 | 11 | enables I2S data out (DATAO = the feedback line to SD1) |
| I2SSR | 0x04 | 15:12 | sample rate. 8 = 48 kHz, set by `tfa989x_hw_params()` |
| BSSCR/BSST/BSSRL/BSSRR/BSSHY | 0x05 | 12:0 | battery protection: attack time, threshold, maximum reduction, release, hysteresis |
| reset_min_vbat | 0x05 | 13 | "reset clipper". The TFA9887 list says: "to reset the clipper via I2C in case the CF is bypassed" (tfa9887_tfafieldnames.h:39) |
| BSSBY | 0x05 | 15 | "bypass clipper battery protection" |
| CFSM | 0x06 | 5 | "Soft mute in CoolFlux" |
| VOL | 0x06 | 15:8 | "volume control (in CoolFlux)". No effect while the DSP is bypassed. |
| PWDN/I2CR/CFE/AMPE/DCA/SBSL/AMPC/DCDIS | 0x09 | 0..7 | power down, I2C reset, CoolFlux enable, amp enable, boost enable, "CF configured", amp enabled by CF, DCDC not connected |
| DCCV | 0x09 | 10:9 | boost coil value |
| ISEL | 0x09 | 13 | I2S interface select (input 1 or 2). Android leaves it at 0. |
| DOLS/DORS | 0x0a | 2:0 / 5:3 | I2S output source: 2 = DSP AEC, 3 = amplifier (`enum Tfa98xx_OutputSel`) |
| SPKR/DCFG | 0x0a | 10:9 / 14:11 | speaker impedance, DCDC current compensation |

Reading of the status register captured during playback, 0xd85f:
- Set: VDDS, PLLS, OTDS, OVDS, UVDS, CLKS, ACS, SWS, AMPS, AREFS.
- Clear: OCDS, CLIPS, MTPB, DCCS, SPKS, WDS.
- ACS ("cold start") stays set because the CoolFlux never runs.
- DCCS (boost power OK) is clear, which fits DCA = 0.

Clocks, supplies and the switching stage are all fine. What reaches the PWM stage is zero or fully
attenuated.

### A.2 What the vendor container sets (decoded)

I parsed `ref/diag-audio-1/vendor-TFA9891.cnt` with the structures in
`tfa98xx_parameters.h:582-744` (device list and profile lists). The result matches the `.ini`:

- **Device "left"** (bus 0, address 0x34): **DCCV = 1, CHS12 = 3**. It then loads
  `TFA9891_N1A_11_1_31_NL3_HQ.patch`, `TFA9891N1A_Dec2015.config` and `TFA9891.speaker`.
- **music / ringtone:** I2SDOE = 0, DOLS = 3, CHSA = 2 (DSP), BSSBY = 0, plus vstep, drc and filters.
- **voice:** I2SDOE = 1, DOLS = 2, CHSA = 2, BSSBY = 0.
- **bypass: CHSA = 0, BSSBY = 1**, nothing else.

The `.patch` touches only CoolFlux memory:
- writes to register 0x70 (DSP reset/run) and to 0x71/0x72 (memory);
- its header checks revision 0x92 and the ROM at XMEM 0x20f0.

The `.config` and `.speaker` files are DSP parameter blobs. None of the three touch amplifier
registers, so they are irrelevant once the DSP is bypassed.

NXP's start-up sequence (downstream `tfa_dsp.c`):
1. `tfa98xx_init()` (:720) does the I2CR reset and DSP reset, then runs `tfa9891_specific()`
   (tfa9891_init.c:30-37: 0x09=0x025d, 0x10=0x0018, 0x22=0x0003, 0x25=0x0001, 0x46=0x0000,
   0x55=0x3ffb).
2. `tfaContWriteRegsDev()` (:2738) writes DCCV and CHS12.
3. `tfaContWriteRegsProf()` (:2742) writes the profile bit fields.
4. PWDN is set to 0 (:2751).
5. The CoolFlux load runs, and is skipped when CFE = 0 (:2511, :2544).
6. `tfa98xx_aec_output()` sets I2SDOE = 1 (:3003).
7. Unmute: CFSM = 0, AMPE = 1, **DCA = 1** (:1055).

### A.3 Mainline compared with the vendor "bypass" state

| Field | Vendor bypass profile | mainline before | after 7520148ca2c1 |
|-------|----------------------|-----------------|-------------------|
| CHSA | 0 (I2S left) | 0 | 0 |
| **BSSBY** | **1** | POR (0) | **1** |
| CHS12 | 3 ((L+R)/2 into the CoolFlux) | POR | POR (DSP input only) |
| DCCV | 1 | 1 (part of 0x025d) | 1 |
| CFE / AMPC / SBSL | 1 / 1 / 1 (DSP runs and controls the amp) | 0 / 0 / 0 | 0 / 0 / 0 |
| DCA | 1 after unmute (boost) | 0 (follower, Vbst = Vbat) | 0 |
| I2SDOE | 1 | POR | POR |
| SPKR / DCFG | POR | 8 ohm / 0 | 8 ohm / 0 |

Conclusion:
- **BSSBY = 1** is the only register write in NXP's own bypass configuration, on the amplifier path,
  that mainline did not do.
- The battery-protection clipper sits in the amplifier path, and the CoolFlux normally resets and
  manages it. Left enabled with no DSP, it can hold the gain at maximum reduction. That fits "clocks
  locked, amplifier switching, no sound".
- The other settings are not relevant to this:
  - CHS12 only selects the CoolFlux input.
  - DCCV is already set by the init write.
  - I2SDOE and DOLS only drive DATAO.
  - CFSM and VOL are CoolFlux functions. In bypass the only hardware mute is AMPE (the DAPM "AMPE"
    widget), and there is no hardware volume.

The fix is commit 7520148ca2c1 (`tfa9891_init()`, sound/soc/codecs/tfa989x.c:231-248). The TFA9890,
TFA9895 and TFA9897 sequences are unchanged.

Deliberately not changed:
- **DCA stays 0** (follower mode). NXP enables the boost at unmute, but with the DSP bypassed there is
  no excursion or thermal protection, and follower mode is what works on the TFA9890/95/97. If
  BSSBY alone does not give sound, DCA is the next thing to test (D.2).
- **CHS12 = 3** is a DSP input setting. Its POR value cannot silence the bypass path.

Confidence: **medium**. NXP's tested profile and NXP's own field description both point at the
clipper. TFA9891 register descriptions are not public, though: only the 24-page short data sheet is.

---

## B. Earpiece (WCD9335 EAR)

### B.0 The captured register dump is stale

`wcd9335-regs-playing.txt` does not show the playing state:

- `dmesg.txt` at 1207 s: `debugfs: '217:1a0:1:0' already exists in 'regmap'` (and the same for
  `217:1a0:0:0`), followed by `WCD9335 CODEC version is v2.0`. That is the codec being probed
  again after the SLIMbus controller rebind.
- `wcd9335_slim_status()` created both register maps with `regmap_init_slimbus()` and never freed
  them. The old maps, with their debugfs directories, outlived the rebind. So
  `/sys/kernel/debug/regmap/217:1a0:1:0/registers` showed the leaked map of the first instance.
- The dump itself agrees:
  - 65341 of its 65536 entries read `XX`.
  - The roughly 195 real values are stale cache, all at powered-down values. They contradict the
    DAPM capture taken at the same time:
    - `0x060a` ANA_EAR = 00, although DAPM shows "EAR PA: On - R1546(0x60a) mask 0x80".
    - `0x0b41` RX0_RX_PATH_CTL = 04 (clock bit 5 clear).
    - `0x0608` RX_SUPPLIES = 00.
    - `0x064a` SIDO_CCL_10 = 02.
- Only registers that are written at power-up and never undone carry information. One of them is
  `0x06c7` RX_BIAS_FLYB_BUFF = **0a**, which confirms B.2.

Commit 659ae8d6c81a fixes the leak:
- the codec map is device managed;
- a devm action frees the interface-device map, because that device has no driver of its own;
- SLIMbus "absent" events no longer re-run the whole bring-up on a bus that is down.

With 5d861d549e38, a clean boot needs no rebind, so a dump taken from a clean boot is valid even
without this commit.

### B.1 EAR path: mainline code compared with downstream tasha

These are line-for-line equivalent:
- EAR DAC and EAR PA events (ML 3552-71, 3878-3911 vs DS 4774-4811, 4373-4410);
- class-H EAR state (CL 742-776 vs DC 1164-1197);
- prim-interpolator and interpolator enable (ML 3140-3307 vs DS 4943-4983, 5466-5566);
- RX bias and flyback init (ML 3786-3830 vs DS 3698-3735);
- MCLK and master-bias sequencing, and the SIDO CCL vote (ML 4038-4152 vs DR 166-334, DS 1128-1205);
- the v2.0 bring-up writes (ML 5035-5061 vs DS 1023-1033);
- the DEM-mux look-ahead delay (ML 1529-1554 vs DS 8785-8815);
- the EAR-related init table entries (ML 424-482 vs DS 12486-12575: CLSH_K2, EAR_CMBUFF, RX0
  CFG0 and SEC0).

Abbreviations: ML = linux-audio `sound/soc/codecs/wcd9335.c`, CL = `wcd-clsh-v2.c`, DS = downstream
`sound/soc/codecs/wcd9335.c`, DC = `wcd9xxx-common-v2.c`, DR = `wcd9xxx-resmgr-v2.c`, DM =
`drivers/mfd/wcd9335-regmap.c`.

Expected register values while the earpiece plays, derived from the code. Mainline after
58fe747a336d is the same as downstream for all of them:

| Register | Addr | Expected | Notes |
|----------|------|----------|-------|
| ANA_RX_SUPPLIES | 0608 | c1 | b0 RX bias, b6 VNEG (flyback), b7 VPOS (buck), class-H regulator mode |
| ANA_EAR | 060a | 80 + gain | b7 PA enable. Gain field b6:4 = 4 - "EAR PA Volume" (Volume 4 = field 0 = +6 dB = Android G_6_DB) |
| RX_BIAS_FLYB_BUFF | 06c7 | **aa** | **mainline before the fix: 0a** |
| SIDO_CCL_10 | 064a | 6e | MCLK vote |
| ANA_CLK_TOP | 0602 | 84 | MCLK on |
| CDC_RX0_RX_PATH_CTL | 0b41 | 24 | b5 clock, rate 4 = 48 kHz, b4 PGA mute cleared after the PA is on |
| CDC_RX0_RX_PATH_CFG0 | 0b42 | 49 | b6 class-H, b3 look-ahead, b0 |
| CDC_RX0_RX_VOL_CTL | 0b45 | 00 | 0 dB (control 84). Control 64 gives ec (-20 dB). |
| CDC_RX0_RX_PATH_SEC0 | 0b49 | f5 | DEM = CLSH_DSM_OUT |
| CDC_CLSH_CRC | 0c01 | 01 | class-H clock |
| RX_INP_MUX_RX_INT0_CFG0 | 0d01 | 05 | INP0 = RX0 |
| CLK_RST_CTRL_MCLK_CONTROL / FS_CNT | 0d41 / 0d42 | 01 / 0d | |
| ifc RX_PORT_CFG(16) / MULTI_CHNL_0(16) | ifc 0040 / 0180 | 05 / 01 | Before 3215cdc6e7a2, with the old UCM: ports 16 and 17 with payload 03 |

### B.2 Differences from downstream, and which ones can silence EAR

1. **Flyback VNEG buffer bias = 0** (RX_BIAS_FLYB_BUFF[7:4]): **fixed in 58fe747a336d.**
   - `wcd_clsh_set_flyback_current()` (CL 360-370) wrote 0x0A under the VNEG mask 0xF0. That
     changes nothing.
   - `wcd9335_codec_init_flyback()` clears both fields at RX bias power-up (ML 3786-3800, same as
     DS 3698-3704). The VNEG buffer therefore runs with no bias current.
   - Downstream writes 0xA0 (DC 690-700). The reset value is 0xaa (DM 855).
   - The EAR PA runs class-H between VPOS (buck) and VNEG (flyback). A starved VNEG buffer could
     explain the "one faint/brief sound, then silence" from the first test.
   - Caveat: the HPH path on upstream boards (db820c) runs with the same bug. So it may cause
     distortion rather than total silence. This is the strongest codec-side candidate, but not proven.
2. **SLIMbus port and channel count**: **changed in 3215cdc6e7a2. The UCM change is in C.2.**
   - Android: handset = "SLIM RX0 MUX AIF_MIX1_PB" + "SLIM_0_RX Channels One"
     (vendor-mixer_paths_tasha.xml). The back end and AFE use 1 channel, payload 0x01 on port 16
     only (msm8998.c:323-324, 3213-3224, 4007-4050).
   - Mainline with the current UCM:
     - RX0 and RX1 are both in AIF1_PB, so the AFE uses 2 channels (144, 145), ports 16 and 17 are
       grouped (MULTI_CHNL payload 0x03), and BE = 2.
     - Nothing reads RX1, hence "overflow error on RX port 1" (RX port N = interrupt status bit N =
       slave port 16+N; source value 1 = overflow, 5 = overflow + port closed).
     - Whether an overflowing member of a multi-channel group disturbs RX0 is unknown.
   - With "SLIM RX1 MUX = ZERO" under the old fixup, the BE/ADM got 2 channels but the AFE got 1:
     a real mismatch.
   - Now the fixup uses the number of codec ports in the DAI, so RX0 alone gives 1 channel, the same
     as Android. Two-port paths (headphones, mics) are unchanged.
3. **No RX0 overflow or underflow after the controller rebind** (dmesg 1242 s onward, port 1 only).
   The RX0 FIFO is drained at the right rate, so INT0 is running. The remaining possibilities are
   the analog side (item 1) and the content of the data (item 4).
4. **Shared-path possibility.** The speaker is silent too, and both paths share ASM/ADM. If the
   ADSP sent zeros, every output would be silent. There is no DSP error in dmesg, and no SMMU
   fault. The headphone A/B test in D.3 tells the cases apart.
5. Low priority, not changed:
   - CODEC_RPM_CLK_MCLK_CFG bit 2: downstream sets it (DS 12514). On wcd934x it gates the MAD
     clock.
   - HPH_OCP_CTL is 0x5A in mainline and 0x7A downstream (HPH only).
   - Downstream treats ANA_CLK_TOP, RX_SUPPLIES, MCLK_CONTROL, FS_CNT and FLYBACK_EN as volatile;
     mainline caches them.
   - The SLIMbus stream core pairs ports in ascending order with channels in list order
     (slimbus/stream.c:249-254). If "SLIM RXn MUX" is set in descending order, left and right swap.
     This does not matter for the one-port earpiece.
   - After an ADSP restart (DOWN then UP) wcd9335 still re-runs its bring-up on UP (pre-existing).

### B.3 Channel count decision

The earpiece link should carry **one** channel: it uses only RX0/INT0, and Android does the same.
Rather than hard-coding the count per link, the BE fixup now asks the codec DAI for its channel
map (`apq8096_be_channels()`, apq8096.c:50-62). The UCM therefore decides the count through
"SLIM RXn MUX":
- earpiece: RX0 = 1 channel;
- headphones: RX2 + RX3 = 2;
- mics: TX7 + TX8 = 2.

MI2S and HDMI keep 2, because their codecs have no channel map. The ADM converts the front end
(mono or stereo) to the back end's 1 channel (FC).

---

## C. Mixer settings to use afterwards

### C.1 Speaker (hw:CARD,0), unchanged

```
cset "name='Speaker Amp Input' Left"
cset "name='QUAT_MI2S_RX Audio Mixer MultiMedia1' 1"
```
There is no hardware volume, so volume comes from software or PipeWire. Check that TFA register
0x05 has bit 15 set.

### C.2 Earpiece (hw:CARD,2): one SLIMbus port, as in Android "handset"

```
cset "name='SLIM RX0 MUX' AIF1_PB"
cset "name='SLIM RX1 MUX' ZERO"                 # was AIF1_PB: drop it
cset "name='RX INT0_1 MIX1 INP0' RX0"
cset "name='RX INT0 DEM MUX' CLSH_DSM_OUT"
cset "name='EAR PA Volume' 4"                   # +6 dB = Android G_6_DB (0 = 0 dB)
cset "name='RX0 Digital Volume' 84"             # 0 dB
cset "name='SLIMBUS_0_RX Audio Mixer MultiMedia3' 1"
```
In `notes/audio-overlay/.../HiFi.conf` (I did not edit it):
- remove `cset "name='SLIM RX1 MUX' AIF1_PB"` from the Earpiece EnableSequence, along with the
  matching ZERO line in its DisableSequence;
- add `cset "name='EAR PA Volume' 4"`;
- update the header comment: back ends now carry one channel per routed SLIMbus port.

`PlaybackChannels 1` stays.

### C.3 Headphones (hw:CARD,1), unchanged (two ports, two channels)

Keep the existing sequence: RX2/RX3 into AIF4_PB, INT1/INT2. Android uses the INT1_2/INT2_2 mix
inputs ("RX INT1_2 MUX RX2", "RX INT2_2 MUX RX3"). The main-path inputs used in our UCM work the
same way. HPH also benefits from 58fe747a336d.

---

## D. On-phone test procedure (lowest level first)

### D.0 Build and flash (boot_a)

```
[host]      git -C ~/mata/linux-test cherry-pick 7520148ca2c1 3215cdc6e7a2 659ae8d6c81a 58fe747a336d 7b644af8dcaf
[container] KSRC=/work/linux-test OUT=mainline-fedora-test.img MATA_ROOT=system_a bash /work/build.sh
[host]      cat /sys/bus/usb/devices/*/speed   # want 5000 for 2e17:c009 (see CLAUDE.md)
[host]      fastboot flash boot_a ~/mata/build/boot/mainline-fedora-test.img && fastboot --set-active=a && fastboot reboot
```

### D.1 Setup on the phone

```
[phone] mata-remoteproc start adsp            # or: systemctl start mata-adsp
[phone] C=$(awk '/Essential-PH-1/{print $1; exit}' /proc/asound/cards); echo card $C
[phone] dmesg | grep -iE 'already exists|WCD9335 CODEC|tfa' # expect no "already exists"
[phone] python3 - <<'EOF'
import math, struct, wave
for db in (-40, -30, -20):
    a = 32767 * 10 ** (db / 20)
    w = wave.open(f'/root/sine{db}.wav', 'wb'); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b''.join(struct.pack('<hh', *[int(a * math.sin(2 * math.pi * 440 * i / 48000))] * 2) for i in range(48000 * 10)))
    w.close()
EOF
```

The TFA register helper uses `/dev/i2c-0` (CONFIG_I2C_CHARDEV=y). It works while tfa989x is bound
and needs no i2c-tools. Check the bus with `ls /sys/bus/i2c/drivers/tfa989x/` (0-0034 means bus 0;
otherwise set `TFA_BUS`). Copy it over with
`ssh root@172.16.42.1 'cat > /root/tfa-reg.py' < tfa-reg.py`:

```python
#!/usr/bin/env python3
# TFA98xx register access over /dev/i2c-N (I2C_RDWR, works while tfa989x is bound).
# usage: tfa-reg.py dump | get REG | set REG VALUE | setbits REG MASK | clrbits REG MASK
import ctypes, fcntl, os, sys

BUS, ADDR, I2C_RDWR, I2C_M_RD = int(os.environ.get('TFA_BUS', '0')), 0x34, 0x0707, 0x0001

class Msg(ctypes.Structure):
    _fields_ = [('addr', ctypes.c_uint16), ('flags', ctypes.c_uint16),
                ('len', ctypes.c_uint16), ('buf', ctypes.POINTER(ctypes.c_uint8))]

class RdWr(ctypes.Structure):
    _fields_ = [('msgs', ctypes.POINTER(Msg)), ('nmsgs', ctypes.c_uint32)]

fd = os.open(f'/dev/i2c-{BUS}', os.O_RDWR)

def xfer(*msgs):
    arr = (Msg * len(msgs))(*msgs)
    fcntl.ioctl(fd, I2C_RDWR, RdWr(arr, len(msgs)))

def rd(reg):
    w, r = (ctypes.c_uint8 * 1)(reg), (ctypes.c_uint8 * 2)()
    xfer(Msg(ADDR, 0, 1, w), Msg(ADDR, I2C_M_RD, 2, r))
    return r[0] << 8 | r[1]          # registers are big endian

def wr(reg, val):
    w = (ctypes.c_uint8 * 3)(reg, val >> 8, val & 0xff)
    xfer(Msg(ADDR, 0, 3, w))

cmd, args = sys.argv[1], [int(a, 0) for a in sys.argv[2:]]
if cmd == 'dump':
    for reg in (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0a, 0x10, 0x11, 0x49):
        v = rd(reg)
        print(f'{reg:02x}: {v:04x}' + (f'  (VBAT {v & 0x3ff:d} = {(v & 0x3ff) * 5.5 / 1023:.2f} V)' if reg == 1 else ''))
elif cmd == 'get':
    print(f'{args[0]:02x}: {rd(args[0]):04x}')
elif cmd in ('set', 'setbits', 'clrbits'):
    old = rd(args[0])
    new = args[1] if cmd == 'set' else (old | args[1] if cmd == 'setbits' else old & ~args[1])
    wr(args[0], new)
    print(f'{args[0]:02x}: {old:04x} -> {rd(args[0]):04x}')
else:
    sys.exit('usage: dump | get REG | set REG VAL | setbits REG MASK | clrbits REG MASK')
```

### D.2 Speaker (phone on the table, not at the ear)

```
[phone] amixer -c $C cset name='Speaker Amp Input' Left
[phone] amixer -c $C cset name='QUAT_MI2S_RX Audio Mixer MultiMedia1' 1
[phone] aplay -D hw:$C,0 /root/sine-40.wav & sleep 2; python3 /root/tfa-reg.py dump; wait
```
Expected:
- an audible quiet 440 Hz tone;
- `05` with bit 15 set (0x8000 | POR);
- `09` = 0x0208 (AMPE, DCCV = 1, PWDN clear);
- `00` with AMPS/SWS/CLKS/PLLS set.

Only then try -30 dBFS, then -20 dBFS.

If it is still silent, run these experiments while the -40 dBFS tone plays (`aplay ... &`). The
register cache is not updated by them, and DAPM rewrites 0x09 at the next stream start:
1. Old kernel only: `python3 /root/tfa-reg.py setbits 0x05 0x8000`. This confirms BSSBY without
   reflashing.
2. Boost on: `python3 /root/tfa-reg.py setbits 0x09 0x0010` (DCA). This can be louder; stay at -40.
   Turn it off with `clrbits 0x09 0x0010`.
3. Clipper reset instead of bypass: `setbits 0x05 0x2000`, then `clrbits 0x05 0x2000`.
4. Check that `01` (VBAT) reads a plausible 3.6-4.4 V.
5. If none of these give sound, suspect that no data reaches the I2S pins:
   - the speaker path and the earpiece then fail the same way (D.3);
   - check the LPASS QUAT mode mux (0x1711d000 must read 0 = I2S; downstream writes it before
     every start). Reading it from Linux needs /dev/mem and could hang the bus, so do it last.
   - Better: add a QUAT_MI2S_TX (SD1) capture link and set I2SDOE=1, DOLS=3, so the TFA echoes its
     amplifier signal. That needs DT work and is not done yet.

### D.3 Earpiece (start at -30 dBFS with RX0 at -20 dB, phone near the ear but not on it)

```
[phone] amixer -c $C cset name='SLIM RX0 MUX' AIF1_PB
[phone] amixer -c $C cset name='SLIM RX1 MUX' ZERO
[phone] amixer -c $C cset name='RX INT0_1 MIX1 INP0' RX0
[phone] amixer -c $C cset name='RX INT0 DEM MUX' CLSH_DSM_OUT
[phone] amixer -c $C cset name='EAR PA Volume' 0          # 0 dB
[phone] amixer -c $C cset name='RX0 Digital Volume' 64    # -20 dB
[phone] amixer -c $C cset name='SLIMBUS_0_RX Audio Mixer MultiMedia3' 1
[phone] aplay -D hw:$C,2 /root/sine-30.wav &
[phone] sleep 2; R=/sys/kernel/debug/regmap/217:1a0:1:0/registers
[phone] for r in 0x0602 0x0608 0x060a 0x064a 0x06c7 0x0b41 0x0b42 0x0b45 0x0b49 0x0c01 0x0d01 0x0d41 0x0d42; do dd if=$R bs=9 skip=$((r)) count=1 2>/dev/null; done; wait
[phone] dmesg | grep -E 'wcd9335.*(overflow|underflow)'  # expect nothing
```
Each line of the debugfs file is 9 bytes, so `dd skip=<reg>` reads one register without dumping
all 65536.

Expected: `0602: 84`, `0608: c1`, `060a: c0` (PA on, gain field 4 = 0 dB), `064a: 6e`, `06c7: aa`,
`0b41: 24`, `0b42: 49`, `0b45: ec`, `0b49: f5`, `0c01: 01`, `0d01: 05`, `0d41: 01`, `0d42: 0d`.

Then raise the level: RX0 Digital Volume 84, then EAR PA Volume 4 (Android's level).

A/B tests if it is still silent:
- Same test with a stereo file and with `SLIM RX1 MUX AIF1_PB` re-added (old two-port setup).
- Headphones (hw:C,1, RX1/RX2 Digital Volume 64, headphones held away from the ears first):
  - if the headphones play and EAR does not, the problem is EAR-specific analog;
  - if neither does and the speaker does not either, suspect the shared ADSP path (ASM/ADM/AFE
    content).
- Capture `dmesg`, the register reads above, `amixer -c $C contents` and
  `grep -rh ': On' /sys/kernel/debug/asoc/*/*/dapm/`.

---

## E. Confidence

Confident (verified in code or captures):
- The WCD register dump came from a leaked, stale regmap instance (dmesg plus code), and
  659ae8d6c81a fixes that.
- The VNEG flyback field was never programmed on the WCD9335 (a mask bug), unlike downstream.
- Android drives the earpiece over one SLIMbus channel. The RX port 1 overflow is the unused RX1
  port, and the fixup now follows the routed ports.
- The TFA9891 bypass profile in the vendor container is exactly CHSA = 0 + BSSBY = 1, and BSSBY was
  the only one of the two that mainline did not write.
- The apq8096 out-of-bounds channel-map write is real. It was harmless in practice.

Needs hardware testing:
- Whether BSSBY makes the speaker audible, and whether follower mode (DCA = 0) is enough on the
  TFA9891.
- Whether the VNEG fix and/or the single-channel link bring back the earpiece. The db820c HPH
  running with the same VNEG bug weakens it as the sole cause.
- The possibility of a shared cause on the ADSP side (zero data) for both outputs.
