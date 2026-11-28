# Cellular modem: status and IPA data path (2026-10-08)

## What works
- Modem firmware exposes all QMI services over QRTR (UIM, NAS, WMS, voice, WDS, DMS, IPA ctl...).
- Fedora ModemManager 1.24.2 (+ libqmi-utils, libqrtr-glib) drives it through the qcom-soc
  plugin: ports qrtr0 (qmi) + rmnet_ipa0 (net). Without rmnet_ipa0 (IPA unbound) MM refuses
  the modem: "Failed to find a net port in the QMI modem".
- SIM: Airtel India (SPN "airtel", MCC 404 / MNC 10), USIM ready, PIN disabled; FDN enabled.
  `mmcli -m 0 -e` registers on LTE in ~10 s ("IND airtel", home, 80 %). APN airtelgprs.com.
- SMS works both ways through ModemManager (`mmcli -m 0 --messaging-create-sms=...`, then
  `mmcli -s N --send`; incoming land in ME storage, `mmcli -m 0 --messaging-list-sms`). CS+PS
  combined attach on LTE, so SMS goes over SGs. Senders using Google Messages may send RCS
  (the number may still be RCS-registered from LineageOS): those never arrive; send as SMS.
- qmicli: `qmicli -d qrtr://0 ...` (with MM stopped or alongside it); before MM enables the
  modem DMS reports operating mode "shutting-down" and the radio is off.

## IPA bring-up
- IPA probe at boot fails: ipa_fws.mdt lives on modem_a, mounted later. mata-firmware now
  binds 1e40000.ipa after setting the firmware path, before rmtfs starts the modem:
  "IPA driver setup completed successfully" (~44 ms), then modem starting/running events,
  QMI handshake completes and rmnet_ipa0 appears. CONFIG_RMNET=y (no modules on Fedora).
- No CONFIG_IP_MULTIPLE_TABLES in the kernel (ip rule/table: "Operation not supported").

## Data path: broken (uplink stalls, no downlink)
- `mmcli -m 0 --simple-connect="apn=airtelgprs.com,ip-type=ipv4v6"` connects: multiplexed
  bearer on qmapmux0.0@rmnet_ipa0 (rmnet flags INGRESS_DEAGGREGATION, INGRESS/EGRESS
  MAP_CKSUMV4), static IPv4 /27, MTU 1560 (mux max is 1496 with rmnet_ipa0 at 1500).
- No packet ever returns. GSI ring pointers (peek tool: build/alpine-dev/root/peek, reads
  /dev/mem with 32-bit loads; GSI base 0x1e04000, channel context 0x1e20000 + 0x80 * ch):
  - ch 5 (AP_MODEM_TX, ep 3): started; RP = base + 0x10, WP = base + 0x20, i.e. the first
    packet was taken, the second never.
  - ch 8 (AP_MODEM_RX, ep 16) and ch 7 (AP_LAN_RX, ep 15, exceptions/status): buffers
    posted, nothing received.
  - ch 6 (command TX): drained (setup commands work). ep 3 ENDP_INIT_CTRL = 0 (no delay).
- So the GSI fetches from DDR fine (bus clocks: rpmcc hands aggre2_noc etc. off at INT_MAX
  and msm8998 has no interconnect driver to lower them); IPA accepts one uplink packet and
  then backs up, as if the modem-side consumer never drains. ipa core clock runs at 16 MHz
  (mainline v3.1 data).
- Side effect: the next IPA runtime suspend hangs in gsi_channel_suspend (quiesce waits for
  the stuck TX transaction): power/runtime_status stays "suspending"; reboot to clear.

## Ideas for next time
- Compare with downstream (ref/downstream.dts qcom,ipa@01e00000: ipa-hw-ver 0x0b, SMMU S1
  bypass, qcom,modem-cfg-emb-pipe-flt, qcom,ipa-loaduC, msm-bus votes IPA->EBI/OCIMEM) and
  the Android dmesg; mainline's IPA v3.1 config data is barely tested.
- Check the QMI init-driver request contents (table/header offsets) and the modem's
  filter/route setup for the AP embedded pipe; IPA core clock rate; endpoint 3 sequencer
  (IPA_SEQ_2_PASS_SKIP_LAST_UC) and status endpoint.

## Data path WORKS (2026-10-08, kernel branch mata-ipa)
- Root causes, found with a debug print of IPA status packets on the AP LAN RX endpoint: the
  first uplink packet came back as SUSPENDED_PACKET for dst endpoint 18 (modem UL consumer):
  the modem never brought up its side. The LG V30 mainline port (same SoC,
  github.com/ShapeShifter499/linux-lg-v30-joan, author "Lance") had already solved it; their
  12 drivers/net/ipa patches are applied on branch mata-ipa (authorship kept):
  - acknowledge the modem's IPA_QMI_CONFIG and INSTALL_FILTER_RULE QMI requests (the modem
    blocks on them; mainline never answers) <- the stall
  - IPA v3.1 system header table (HDR_INIT_SYSTEM) + zeroed scratch at IOVA 0 (IPA reads IOVA
    0x38 on uplink; unmapped it SMMU-faults and kills the modem)
  - hold a runtime PM reference on msm8998 (runtime suspend wedges, see above), don't quiesce
    on a suspend GSI won't perform, non-zero GSI RR weight, channel stop/start fixes
- Ours on top (7cfff6bdbffb): keep the modem channels running across ifdown on v3.1 (RX
  channel stop never completes: "channel 8 bad state 4 before start", so every MM disconnect
  broke data until reboot).
- Tried and NOT needed (stashed in linux git stash): AP_MODEM_TX status endpoint -> AP_LAN_RX,
  downstream resource-group limits, status debug print.
- Result: ping 1.1.1.1 0 % loss ~55 ms, HTTPS OK, 10 MB at 1.87 MB/s, no SMMU faults.
  NetworkManager profile "Airtel" (type gsm, apn airtelgprs.com, route metric 700 so Wi-Fi
  stays preferred, autoconnect) brings it up at boot; GNOME's Mobile Network panel uses it.
- ModemManager 1.24.2 crashes (SEGV in netlink_messages_cb) on connect: use-after-free fixed
  upstream 9317cbc4 (2026-10-04), not yet in Fedora. Rebuilt on the phone from Fedora's SRPM
  with that patch as ModemManager-1.24.2-3.mata1.fc44 (/root/rpmbuild; replaced by any newer
  Fedora build).
- Airtel gives IPv4 only on airtelgprs.com (IPv6 call: multiple-connection-to-same-pdn-not-allowed).
- Never read GSI registers of other EEs (0x1e24000+): firewalled, froze the phone.

## Status after more testing (2026-10-08 evening): works but lossy
- First boot with the LG patches (manual mmcli): 0 % loss, 10 MB at 1.87 MB/s. Every boot since
  (with and without our ifdown patch, NM or manual): pings at 1 s ~0-10 % loss, at 0.3-0.5 s
  40-80 % loss; HTTPS/bulk downloads fail (TLS EOF). RSRP about -105 dBm, RSRQ -11 dB.
- tcpdump on rmnet_ipa0: each lost reply arrives as a 12-byte frame: QMAP header with mux 0
  and length 0 plus a checksum trailer (0001 0000 0004 ffff), i.e. IPA (DL aggregation/header
  path) truncates some downlink packets. Good replies: mux 1, len 0x54, trailer 0001 0000 0054.
- Modem still crashes once at boot on some boots ("fatal error without message", ~60 s, soon
  after NM's autoconnect); IPA crash recovery afterwards leaves data broken until reboot.
- Next: compare the DL endpoint (16) header/aggregation config with downstream rmnet_ipa
  (hdr_len, metadata offset, aggr byte/time limits, checksum trailer), and look for newer
  commits in the LG tree.

## Narrowed down (2026-10-08 late)
- Connecting early in boot (NM autoconnect) often coincides with the modem's "fatal error
  without message" at ~60 s; after that data is dead until reboot. Airtel autoconnect is now
  OFF; connecting ~2-3 min after boot never crashed (3/3).
- On a healthy link: downlink packets above ~130-230 bytes arrive as 12-byte zero-length QMAP
  frames (mux 0, len 0, trailer 0001 0000 0004 ffff), ~1 s after the request; uplink of large
  packets is fine (QMAP mux 1, correct length). Small packets (pings <= 100 B payload) work, so
  ping works but TLS/HTTP fails.
- NOT the cause: our ifdown patch, NetworkManager, patched vs stock ModemManager, DL
  aggregation on/off (tested .aggregation=false), status endpoint, resource limits, IPA runtime
  PM. Exact replay of the one good run (#20 kernel, stock MM, late manual ipv4v6 connect)
  fails the same way, so the first success depended on something not yet identified.
- No LAN RX exception statuses for the lost packets (debug print on ep15): IPA delivers the
  truncated frame to WAN RX itself. Modem WDA format: QMAPv4 DL, max 31 datagrams, max size 63
  (modem ignores set requests).
- Next ideas: downstream installs a QMAP header ("IPA_A7_QMAP_HDR") and a default WAN DL
  routing table (rmnet_ipa ipa3_setup_a7_qmap_hdr / ipa3_setup_dflt_wan_rt_tables) on the AP;
  mainline doesn't, and the LG patches zero the system header table. Large-packet truncation
  to "4 bytes" may come from a DL route rule whose header/processing context is missing.

## Round 3 (2026-10-08/09): LTE-only, modem emits empty packets
- On 2G (mmcli --set-allowed-modes=2g) large DL works (1187-byte DNS answers); on LTE (Airtel
  band 28) every DL IP packet > ~128 bytes is lost. IPA status on the WAN RX endpoint (debug:
  status_enable on AP_MODEM_RX) shows good packets as op PACKET, src ep 5, mask 0x39a (filter,
  route, IPv4, checksum), len 88; the lost ones as src ep 5, mask 0x710 (no filter/route, not
  IPv4), len 4, ~1 s after the request: the modem hands IPA an empty 4-byte packet.
- Ruled out (each tested on LTE): IPA uC/WLAN stream IDs (0x18e1/0x18e2) in the IPA domain;
  arm_smmu.disable_bypass=0; identity (bypass) IOMMU domain for IPA (hangs: IPA reads IOVA
  ~0x38 at bind); anoc2 SMMU global/context fault registers (all clean); downstream resource
  limits; no skip_uc_load in INIT_DRIVER; IPA core clock 75 MHz (200 MHz crash-loops the modem
  every ~42 s); DL aggregation off; modem WDA DL format (max size stays 63; max datagrams 1
  breaks the session); IPv6 (Airtel: IPv4 only); SRAM layout, route ranges and the QMI init
  request all match downstream.
- Modem DIAG works now: notes/diagcap.py (client on diag-router's abstract unix socket,
  per-SSID-range masks), qsrdec.py (QShrink4 0x99/0x98 decode with qdsp6m.qdb, zlib after a
  64-byte header), f3dec.py (0x79). diag-router needed two fixes
  (notes/diag-router-fixes.patch): set-all-masks NULL deref, and closed clients never removed
  (stalled all DIAG output). The modem only attaches to the router at modem boot, so restart
  the phone after replacing diag-router. Its IPA driver (ipa_dl.c, ipa_wan.c, ipa_hal.c, SSID
  4/8) logged nothing during the failures, even from modem start.
- Not yet tried: DIAG log packets (LTE PDCP DL / IPA stats, equip id 11), AP-side QMAP
  header + default WAN route tables as downstream rmnet_ipa installs them.

## Round 4 (2026-10-08 night): AP-side register/memory comparison exhausted
- Full v3.0/v3.1 register list, downstream vs mainline: the only registers downstream writes
  that mainline doesn't are MBIM-only (QCNCM, SINGLE_NDP_MODE), firmware load addresses
  (HPS/DPS_SEQUENCER_FIRST), SYS_PKT_PROC_CNTXT_BASE (unused: downstream keeps proc ctx local
  on v3.x) and RX_HPS_CLIENTS_*, which downstream also skips on this phone (Android dmesg:
  "skip configuring ipa_rx_hps_clients from HLOS"). LOCAL_PKT_PROC_CNTXT matches (0x1e8).
- Reserved memory matches downstream. ipa_fw_mem instead of ipa_fws_mem: no effect.
- Real bug found: ipa_hardware_config_qsb() dropped GEN_QMB_0_MAX_READS (mata-ipa d7a65766);
  no effect on LTE.
- NEVER read IPA 0x1e423c4..0x1e423d0 (RX_HPS_CLIENTS): hung the phone (ping only).
- LG V30 tree has no IPA work newer than the patches we carry (checked branches and PRs).
- Open: ModemManager sends WDA get/set without the endpoint-info TLV (only retried with it
  on MISSING_ARGUMENT), so "max size 63, set ignored" may describe the wrong binding. Next:
  notes/data-probe.sh (WDA with ep-type=embedded, Android netmgr_config.xml from vendor_a),
  then a full-SSID DIAG capture during a large ping on LTE.

## Round 5 (2026-10-08 late): the loss is on the radio link, not in IPA
- notes/data-probe.sh: WDA needs the endpoint TLV (plain query: InvalidArgument). With
  ep-type=embedded,ep-iface-number=1 MM's setting is visible: raw-ip, QMAPv4 UL+DL, 31
  datagrams, max size 63 (modem clamps; Android's netmgr_config.xml for msm8998 asks QMAPv4,
  10 datagrams / 8192 B, DPM on). Setting Android's values: no change.
- LTE DIAG log packets (diaglog.py equip 11): PDCP UL stats show the large ping requests sent
  on rb 6 (+9 PDUs, +3.5 KB); PDCP and RLC DL stats show only 13 PDUs over the whole session:
  large replies never reach RLC. MAC DL TB log (0xB063): only small TBs (37..177 B).
- Not band specific: band 28 and band 1 (mmcli --set-current-bands) behave the same. Loss grows
  gradually with size (48 B ~0-30 %, 112 B ~80 %, 128+ B ~100 %), not a hard cutoff; HTTP with
  MTU 128 and min_adv_mss lowered still fails. The 4-byte QMAP frames follow every good reply
  ~0.9 s later (not tied to the lost packets).
- LTE TX power reads 23 dBm (maximum) whenever in traffic (qmicli --nas-get-tx-rx-info=lte)
  at RSRP -104..-109 dBm; RX chain 1 is 13 dB below chain 0 on band 28 (3 dB on band 1). The
  uplink looks power-limited: lost HARQ/RLC feedback would explain DL loss too. LTE RX cal data
  loads (rflte_nv "Valid rx cal path - 3").
- Open question: did LTE data work on this phone + SIM at this location under Android?

## Round 6 (2026-10-08 night): it was the SIM/network. DATA WORKS.
- The SIM in the phone since round 3 was BSNL/CellOne (404-55), not Airtel; MM had kept the old
  Airtel attach APN. With the right APN (bsnlnet, set as initial EPS bearer) the loss stayed.
  USB cable in/out: no difference (lte-rounds.sh, on-screen prompts via notify-send).
- A fresh Airtel SIM (404-97, LTE band 40, RSRP -112, SNR -3 dB) on the same kernel (mata-ipa +
  QSB fix): pings 8/8 at 20..1000 B; 10 MB HTTPS 1.66 MB/s via mmcli, 1.07 MB/s via the NM
  "Airtel" profile with DNS; 3 MB upload ~65 KB/s.
- So the AP data path is fine. The BSNL failure is on its radio/network side (PHY needs
  several HARQ retransmissions even for MCS 6 QPSK TBs; large packets never complete).
- Manual bring-up without NM: mmcli --simple-connect, then set address/prefix/route on
  qmapmux0.0 from `mmcli -b N -K` (no DNS).
- Airtel profile autoconnect is still off. GNOME airplane mode only soft-blocks Wi-Fi (rfkill);
  the modem stays on.

## Cleanup (2026-10-09)
- ipa.lowmem=0 test: data works, no SMMU fault at IOVA 0x38 -> the IOVA 0 scratch is gone.
  The system header table (HDR_INIT_SYSTEM) was the real fix.
- mata now carries 9 IPA commits on top of the DPU flip commit (+195/-32 in drivers/net/ipa):
  GSI RR weight, quiesce order on v3.x suspend, NAPI disable on failed stop, close aggregation
  before RX stop, finish pending stop before start (Lance, LG V30 port); QMI acks (Lance,
  tidied); system header table; keep channels across ifdown on v3.1; QSB read limit fix.
  Image build/boot/mainline-mata.img (a11b4077) in boot_a, tested: data + 2 reconnect cycles.
  The previous history (runtime PM hold, xmit logging, scratch, tidy) is on branch mata-ipa.
