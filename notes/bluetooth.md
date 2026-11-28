# Bluetooth (2026-10-09, kernel branch mata-cpufreq)

- WCN3990 Bluetooth on blsp1_uart3 (hci_qca serdev), firmware from Fedora's linux-firmware
  (qca/crbtfw21.tlv.xz, qca/crnv21.bin.xz). Needs CONFIG_BT/BT_HCIUART/BT_QCA built in (they
  were modules, and this setup loads none).
- Supplies: keep the MTP/sdm845 mapping (vddio S4 1.8 V, vddxo L7 1.8 V, vddrf L17, vddch0 L25).
  The downstream-looking S3/S5 mapping powered up once but the chip never answered after a
  power cycle (power-pulse scheme needs these).
- Address: the controller is unconfigured until it has one. Factory address in
  /mnt/persist/bluetooth/.bt_nv.bin (01 01 06 + address LSB first, Essential OUI 10:CD:B6).
  mata-persist-mac (udev, 70-mata-persist-mac.rules) sets it with btmgmt public-addr, run via
  systemd-run (btmgmt blocks inside the udev worker for the device being processed).
- Verified: powered with the real address, scan finds devices, power off/on cycles work.
  Not yet: pairing/audio (A2DP/HFP), suspend.

## 2026-10-10: Bluetooth died ~20 s after boot (fixed, mata 6221ea0952e0)
- Every boot: setup OK at ~20 s, first command after ~20 s idle (Write Class of Device 0x0c24)
  timed out, hci_qca crashed the SoC for a memdump and re-setup then failed on HCI Reset
  (0x0c03 -110) for good. Earlier "works" checks were done inside the first 20 s.
- debugfs hci0/ibs: ibs_sent_wakes ~100, ibs_recv_wake_acks 1: the controller never answers the
  host's in-band sleep wake byte. Not the cause: RF_CLK2 (now voted anyway, like Sony Yoshino),
  ath10k (blacklisted: still fails), modem (fails before it starts), controller deep sleep.
- Fix: DT property qcom,no-inband-sleep (new, mata fd054b7ccd6f): NVM not patched for in-band /
  deep sleep, host sends without the IBS handshake, suspend skips it. Costs some idle power.
- Also fixed: qca_suspend() oopsed (NULL tty) when the port was closed but QCA_BT_OFF unset
  (Bluetooth set up but powered off) - hung the phone in suspend (5d1e01a2cb38).
- RFCOMM, BNEP, HIDP are now built in (bluetoothd: "RFCOMM ... Protocol not supported" before).
- Test: still powered after 2 min, scans find 7-8 devices, suspend/resume with BT on is fine.

## Audio (2026-10-10, Zone Wireless headset)
- A2DP (SBC) playback works (pactl/paplay to bluez_output.*; set as default sink).
- HFP/HSP (headset mic, call audio) does not work (option 1, SCO over HCI, tried 2026-10-10):
  - The NVM already looks like SCO-over-HCI: tag 44 byte 0 = 0x2f, byte 9 = 0x00, like the ROME
    USB NVMs (ROME UART boards route to PCM with 0x6f / byte 9 0x10, or I2S 0x58).
  - mSBC (Transparent air mode): the controller returns 240-byte packets every 7.5 ms = raw 16 kHz
    PCM (it transcodes on chip), while PipeWire sends 60-byte mSBC frames -> crackling.
  - CVSD: standard Enhanced Setup (linear PCM 16-bit, data path HCI) is accepted, packets flow both
    ways (120 B / 7.5 ms), RX carries varying samples, but the headset plays nothing we send
    (-20 dBFS tone inaudible), and a later recording was near silent. PipeWire logs "Failure in
    Bluetooth audio transport" when a stream stops and drops the card back to a2dp.
  - Correction: TX does reach the headset. With a 10 s -20 dBFS tone at full stream volume (paplay
    remembers low stream volumes; check the packets with btmon -w) the TX packets carry a clean
    sine (peak 3267) but the headset plays crackling: the controller does not treat host SCO data
    as the negotiated 16-bit linear PCM. The SCO link also takes up to ~4.5 s to come up.
  - Next: option 2, BTFM over SLIMbus to the ADSP as Android did (downstream btfm_slim*.c,
    LG V30 tree joan/btfm-fm-audio), or more NVM experiments (tag 44 / tag 17 bits).
