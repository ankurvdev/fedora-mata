# USB-C: Type-C/PD (TCPM) and DisplayPort alt mode

Type-C/PD since 2026-10-12 (now part of mata-v7.3); DisplayPort works since 2026-10-29 on branch
mata-dp (config ref/config-mata-dp: TYPEC_TCPM, TYPEC_QCOM_PMIC, TYPEC_DP_ALTMODE=y,
DRM_AUX_HPD_BRIDGE, TYPEC_MUX_GPIO_SBU, DRM_DISPLAY_DP_AUX_CHARDEV).

## Type-C port (PMI8998)
- Driver: drivers/usb/typec/tcpm/qcom/qcom_pmic_typec_port_pmi8998.c, a port backend for
  qcom_pmic_typec (compatible qcom,pmi8998-typec, binding qcom,pmi8998-typec.yaml). The CC state
  machine is the SMB2 charger's USBIN Type-C block (0x1300): STATUS_1 0x0b (Rp seen as sink),
  STATUS_2 0x0c (what is attached as source), STATUS_4 0x0e (attached, orientation, VBUS),
  INTRPT_ENB 0x67, SOFTWARE_CTRL 0x68 (role: UFP_EN / DFP_EN / 0 = DRP; VCONN). One IRQ
  ("type-c-change"); CC changes are debounced 20 ms and re-reported to TCPM.
- PD PHY at 0x1700 is the PM8150B one; PMI8998 needs TRIM_3 (0xf3) = 0x02 after an unlock
  (SEC_ACCESS 0xd0 = 0xa5), as downstream does.
- Registers >= 0xa0 of a PMI8998 peripheral are write protected: write 0xa5 to <base>+0xd0
  right before each write (the PBS workaround register 0x16e9 needs it too).
- Connector: dual role (hardware Try.SNK in TYPE_C_CFG_3 keeps it a sink on chargers/laptops),
  source PDO 5 V 500 mA (the OTG boost tops out at 750 mA), sink PDO 5 V 3 A. TCPM switches
  VBUS (pmi8998_vbus) and the DWC3 role, so `mata-usb-host` is gone: plugging an OTG adapter,
  keyboard or unpowered hub should make the phone host and source 5 V by itself (untested).
  A powered dock (source) needs PD DR_SWAP for the phone to become host (untested).
- Verified: attach/detach, orientation, SNK_READY on the laptop, USB gadget unchanged.
- PD works with a Lenovo TB3 dock and an HP 727pk monitor (5 V 3 A contracts, DR_SWAP to
  host, VCONN, discovery, DP alt mode). Over the laptop's C-to-A cable there is no PD (PMIC
  STATUS_5 bit 3 "legacy cable"), so TX failures there are expected.
- set_cc(TYPEC_CC_OPEN) presents Rp (DFP_EN_CMD), not an open CC; TYPEC_DISABLE_CMD (BIT(0))
  would be a real open. TCPM's PORT_RESET at boot uses it (the connector is self-powered).

## DisplayPort
- PHY: phy-qcom-qmp-usbc, compatible qcom,msm8998-qmp-usb3-dp-phy. DP PHY at +0x1000, TX
  +0x1400/+0x1800, PLL +0x1c00 (QSERDES V3 COM). The DP PHY register map is OLDER than the
  V2/V3 one (no CFG_1: PD_CTL 0x14, MODE 0x18, AUX_CFG0 0x1c, VCO_DIV 0x64, STATUS 0xbc), so
  8998 has its own aux_init/configure/calibrate callbacks. Values: downstream
  drivers/clk/msm/mdss/mdss-dp-pll-8998-util.c. TCSR: VLS clamp 0xb244, DP mode 0xb248
  (tcsr_regs_2). USB3 and DP are exclusive on this PHY.
- DWC3 runs USB 2 only (phys = qusb2phy, qcom,select-utmi-as-pipe-clk on the wrapper: without
  it ep0 fails to enable). The board never used USB3 anyway.
- Controller: msm_dp, compatible qcom,msm8998-dp, 0xc990000; regions AHB 0x0, AUX 0x200,
  LINK 0x400 (0x600), P0 0xa00 (0x84). DPU INTF_0 -> port@3 of the MDP.
- AUX/SBU switch: gpio-sbu-mux, enable GPIO 77 (active low), select GPIO 78 (high = CC2).
- HPD: TCPM -> DP alt mode driver -> aux-hpd bridge on the connector (DP out endpoint goes to
  connector port@1, endpoint@1). GPIO 34 (edp_hot) and GPIO 38 (downstream "usbplug-cc",
  always driven low) are unused.
- Alt mode advertised: svid 0xff01, vdo 0x1446 (DFP_D, pin assignments C/E = 4 lanes).
- State: works (see "HP 727pk" below): AUX, PLL, 2- and 4-lane link training at RBR to HBR2
  through the monitor's LTTPR, flipped plug (lane map 0xe1). HBR3 is not supported by the PHY.

## First test with a partner: Lenovo ThinkPad Thunderbolt 3 dock (2026-10-29)
Dock: PD identity VID 0x17ef PID 0xa31e, TI TPS65983B PD controller, USB Billboard 0451:ace1
(the only USB device it exposes). Likely the first-generation 40AC (Alpine Ridge DSL6540),
which may not support video for non-Thunderbolt hosts at all (unconfirmed). Logs: ref/diag-dp-1/.
- PD works: 5 V 3 A contract (dock offers up to 20 V 3.25 A), the dock initiates DR_SWAP, so
  the phone becomes host; VCONN source; orientation REVERSE (CC2).
- Discovery works: SVIDs 0x8087 (TBT), 0xff01 (DP), 0x17ef. DP VDO 0x000c0046 = claims DFP_D
  (source!) with receptacle, but pin assignments only in the UFP_D/sink field (C, D).
- Fix 1 (mata-dp): the 7.3 dp_altmode_probe() VDO check rejected it (-ENODEV, silent).
- Fix 2: its DP Status 0x19 says "DFP_D connected" too, so the driver configured it as a DP
  source (Configure 0x405). Now a DFP_D-only port treats that as UFP_D: Configure 0x406
  (sink, DP1.3 signalling, pin C) or 0x806 (pin D) - both ACKed.
- Status stays 0x19: enabled, multi-function preferred, HPD LOW. No Attention ever arrives;
  re-entering the mode (echo no/yes > .../port0-partner.1/active) re-reads the same status.
  Billboard bmConfigured stays "Unspecified Error". Next: monitor replug / other dock port,
  or a different dock / USB-C to DP or HDMI adapter.
- SBU switch: gpio77 goes low (enabled) on configure, gpio78 high (CC2) - as downstream.

## HP 727pk USB-C monitor (2026-10-29)
- Works: 1920x1200@60 at first (HBR, 2 lanes), then up to 3840x2160@60 (HBR2, 4 lanes),
  next to the panel, monitor only, or panel only; keyboard and mouse on its USB hub.
- The monitor gives 2 lanes in its default multi-function mode (DP Status bit 4, DPCD
  MAX_LANE_COUNT 2): 3840x2160@30 or 2560x1440@60 at most. With its USB-C setting favouring
  resolution (USB 2 hub, nothing lost on this USB 2 phone) DPCD reports 4 lanes. It keeps
  setting the "multi-function preferred" status bit either way.
- 3840x2160@60 (533.25 MHz) needs the downstream MDP clock factor (105 %, qcom,mdss-clk-factor
  <105 100>; mainline had 200 % for msm8998, which caps modes at 412.5 MHz). Measured: 10 bpc,
  MDP clock 412.5 MHz, no underruns on either interface.
- A monitor that was left without a signal (e.g. after changing its USB-C setting) goes to
  standby and keeps HPD low after alt mode re-entry; a Type-C detach/re-attach wakes it.
- Test tools in notes/display-tests: dispcfg.js (gjs: `state`, or `apply '<logical monitors
  JSON>' 1|2` through org.gnome.Mutter.DisplayConfig; run as ankur with the session bus,
  copy to /tmp first), dptest.sh (switching sequence with error counters), appcycle.sh and
  load60.sh (open/close GTK apps, GPU fault and underrun check).

## Display controller issues found with DP (DPU 3.0)
- LM_0/LM_1 (DSPP_0/1, PINGPONG_0/1 with hard-wired DSC_0/1) and LM_2/LM_5 (PINGPONG_2/3, no
  DSPP/DSC). Legacy CTLs: CTL_0/2 split, CTL_1/3/4 not; first fit.
- Fixed on mata-dp: DSC allocation ignored the hard-wiring (panel on PP_2/3 with DSC_0/1 froze,
  "kickoff timeout pp:2"); the DP CRTC could take LM_0/1 and lock the panel out; GNOME's gamma
  LUT made the DP's reservation fail (no DSPP on LM_2/5: now best effort); colour-only commits
  re-reserved mixers/CTLs without a modeset (encoder kept the old CTL: stuck output, display
  SMMU faults on the freed framebuffer).
- Open: "vblank timeout: <flush>" from dpu_encoder_phys_vid_wait_for_commit_done when a DP
  modeset reuses a CTL that the panel or an SSPP left with a pending flush (seen: 40100900 =
  INTF_1+LM_5+DMA0+LM_2, 2000000 = DMA3 on CTL_3). Bits for blocks no longer in the CTL's
  path never clear, every commit waits 50 ms. A CTL reset at video encoder enable (uncommitted,
  in #110) does not cure it. DEBUG prints (uncommitted) name the CTL.

## msm_dp with external HPD
- drm_bridge_connector_detect() calls hpd_notify on every detect, and the alt mode driver
  repeats "connected" for IRQ_HPD. Treating a repeated "connected" as IRQ_HPD (kernel #108)
  started link maintenance on an unpowered link from a GETCONNECTOR ioctl: SError in
  msm_dp_ctrl_lane_mapping, panic, and the ABL fell back to slot A (ref/diag-dp-4). Now a
  repeated "connected" only plugs again when the last plug failed or found no sink.
- The sink is put into D3 whenever the stream is turned off (was: dongles without sink only)
  and woken before link training: the 727pk sent IRQ_HPD every ~340 ms after "panel only".
  Not yet verified that this stops it.
- Open: after a warm reboot with DP active the first DP Status is 0x19a (HPD + IRQ_HPD) and AUX
  times out for the whole boot. Alt mode exit/enter does not help; a Type-C detach does (echo
  sink, then dual > /sys/class/typec/port0/port_type). The boot-time TCPM PORT_RESET looks the
  same at CC/VBUS level. A boot after a cold start or after slot A was clean.

## Kernel (branch mata-dp on mata-v7.3-r2, 2026-10-30)
- usb: typec: altmodes/displayport: docks that misreport DFP_D, route the lanes before HPD
- drm/msm/dp: next bridge's HPD state when the HPD block is unused; flipped-plug lane remap
  (plus usb: typec: fwnode_typec_get_orientation())
- clk: qcom: mmcc-msm8998: DP pixel (M/N) and link clocks
- arm64: dts: downstream DP lane map <2 3 1 0>
- drm/msm: keep the VMAs of the shared GPU VM when a handle is closed (GPU faults on every
  client exit under GNOME)
- drm/msm/dpu: hard-wired DSC allocation; DSC PINGPONGs left to the DSC display (best-effort
  DSPP, wired DSPP per mixer); keep a CRTC's blocks on colour management changes; downstream
  MDP clock factor on MSM8998 (4K@60)
- drm/msm/dp: set up the sink once with external HPD; sink D3 when the stream is off
- DEBUG (typec DP Status/Configure VDOs) and TEST (MDSS_HDMI_DP_AHB_CLK on MDSS) last.
