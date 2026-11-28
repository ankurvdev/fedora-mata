# Voice calls (2026-10-09)

## Status
- Outgoing CS calls via ModemManager (`mmcli -m any --voice-create-call=number=...`, `--start`)
  connect; Airtel LTE falls back to 2G for the call (CSFB, access tech gsm). Incoming calls
  ring; accepting right after ringing-in failed once with IncompatibleState (accept too early
  during CSFB?) -- retest.
- Call audio works both ways (earpiece + internal mics) with kernel branch mata-voice
  (612fcc9eb945, image build/boot/mainline-voice.img, kernel #43) and notes/calltest3.sh:
  PipeWire paused, codec routing (earpiece RX0 -> EAR, RX0 Digital Volume 94 = +10 dB;
  DMIC2/DMIC4 on SLIM TX7/TX8), voice mixers "SLIMBUS_0_RX Voice Mixer CS-Voice" and
  "CS-Voice Capture Mixer SLIMBUS_0_TX" on, then open hw:0,4 (CS-Voice) playback + capture
  (8 kHz mono, no data) while the call is active.
- One hard hang (no log, watchdog reset) a few seconds into a call; next call fine. Watch.

## How it works (kernel, mata-voice)
- q6voice: CVD client on the ADSP APR services MVM 0x09 / CVS 0x0a / CVP 0x0b (DT nodes in
  msm8998.dtsi). Base: LG V30 port (Lance), CS-VOICE front end after Stephan Gerhold's
  msm8916 q6voice-dai.
- Session (VOICEMMODE1 "11C05000", the VSID Android's HAL uses and the modem's GVA reports):
  MVM passive -> CVS passive -> dual control -> CVD version (2.3 here) -> CVP create V3 ->
  dev channels (Rx 1, Tx 2) + Rx/Tx port media format (48 kHz 16 bit; without it CVP
  ENABLE fails) + topology commit -> CVP enable -> MVM attach vocproc -> START_VOICE.
  ATTACH_STREAM must not be sent for passive sessions (modem already attached: EALREADY).
- Voice Rx stayed silent while the AFE port was started by an ADM stream (ADSP logs: "VPRx
  resync is detected" ~25/s, "VDS had nothing to deliver"); uplink worked. Fix: the
  CS-VOICE front-end DAI starts the SLIMbus back ends for voice alone (DPCM, no ADM).
  The PCM carries no data; an hrtimer advances its position so clients keep it open.
- Rx volume: no ACDB volume calibration, so VSS_IVOLUME_CMD_SET_STEP fails (harmless); use
  the codec RX0 Digital Volume instead.
- ADSP DIAG: plain-text 0x79 messages decode with notes/f3dec.py (SSID 8500 = VCP, 2 = MVM);
  full-mask capture during a call overloads the ADSP and breaks voice.

## Speakerphone: WORKS (kernel #50, image build/boot/mainline-voice.img)
- Root cause of the silence: wrong AFE port IDs (QUAT MI2S is 0x1006/0x1007, not the
  QUINARY 0x1016/0x1017). The external EC reference and mono QUAT link (as Android) stay.
- Rx on QUAT_MI2S_RX (TFA9891): the vocproc Rx device is mono only (dev channels 2 ->
  EBADPARAM), so the QUAT MI2S back end now runs mono on msm8998 (speaker tone verified).
- With internal EC mixing (Rx on MI2S, Tx on SLIMbus) the session ran but passed no audio
  either way. Android's voicemmode1-call speaker path sets "VOC_EXT_EC MUX" = QUAT_MI2S_TX:
  echo reference from the amplifier feedback (QUAT MI2S TX, SD1 per downstream dev-id 3).
  Now: "CS-Voice EC Mixer QUAT_MI2S_TX" pulls that back end (link "QUAT EC Capture", dummy
  codec, "Speaker Feedback" input widget) into the uplink; vocproc EC_EXT_MIXING with
  ec_ref_port 0x1017 + EC media format (48 kHz, 2 ch). Dry run: all three back ends on,
  session starts. `calltest3.sh <num> <secs> speaker` sets it.
- Ending a call now stops the session in FE hw_free (before the back ends stop).

## GNOME Calls (2026-10-09): works without scripts
- Packages: `calls` (GNOME Calls; enable `systemctl --user enable calls-daemon` for user
  ankur, the autostart entry is hidden under systemd), callaudiod (came with Phosh).
- UCM verb "Voice Call" (notes/audio-overlay/.../VoiceCall.conf) on the CS-Voice PCM: the
  verb itself enables the earpiece + mic voice routes (else the PCM cannot open, PipeWire's
  probe fails and it offers no Voice Call profile); Speaker device swaps the route to QUAT
  + echo reference and back.
- WirePlumber 52-mata-voice-call.conf: Voice Call nodes never suspend/pause (the PCM carries
  no data; opening it is what starts the voice path).
- Kernel: CS-Voice PCM never xruns (an xrun stopped the FE and DPCM stopped the back ends,
  silencing the call); route changes mid-call rebuild the vocproc.
- Speaker button: PipeWire >= 1.x (and PulseAudio >= 15) make one mapping per UCM device, so
  earpiece and speaker on one PCM are separate profiles ("Voice Call (Earpiece, Mic)",
  "Voice Call (Mic, Speaker)"); callaudiod only switched sink ports. Patched callaudiod
  (notes/callaudiod/0001-callaudiod-profile-switch.patch, upstream candidate) switches to
  the verb's profile that has the wanted output. Rebuilt on the phone as
  callaudiod-0.1.99-3.mata1.fc44 (/root/rpmbuild; replaced by any newer Fedora build).
  Fork: github.com/ankurvdev/callaudiod, branch pipewire-profile-switch (local clone
  ~/mata/callaudiod, remotes origin = fork, upstream = gitlab.com/mobian1/callaudiod).
- Verified: outgoing and incoming calls from GNOME Calls, earpiece both ways, speaker toggle.

## Next
- UCM "Voice Call" verb (earpiece/speaker/headset devices on the CS-Voice PCM) so
  callaudiod / GNOME Calls switch audio themselves; then drop the test script.
- Clean up q6voice: remove the experiment module parameters (use_cvs, dual_control,
  media_fmt, rx_extra), LG debugfs, failing Rx volume commands; speakerphone (QUAT_MI2S_RX
  needs 2-channel media format, dev channels Rx stays 1).
