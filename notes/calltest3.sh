#!/bin/sh
# calltest3.sh <number> [seconds]: call with audio through the CS-Voice front end
# (voice session on SLIMBUS_0_RX earpiece / SLIMBUS_0_TX mics, no ADM streams).
num=$1; secs=${2:-40}; out=${3:-earpiece}; log=/root/calltest.log; : > $log
U=$(id -u ankur); E="XDG_RUNTIME_DIR=/run/user/$U DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$U/bus"
say() { sudo -u ankur env $E notify-send -u critical "Call test" "$1"; echo "$(date +%T) $1" >> $log; }
m() { amixer -q -c0 cset "name=$1" "$2" || echo "amixer failed: $1" >> $log; }
sudo -u ankur env $E systemctl --user stop pipewire.socket pipewire-pulse.socket pipewire pipewire-pulse wireplumber
# earpiece (WCD9335 RX0 -> EAR) and mics (DMIC2/DMIC4 on SLIM TX7/TX8)
m "SLIM RX0 MUX" AIF1_PB; m "RX INT0_1 MIX1 INP0" RX0; m "RX INT0 DEM MUX" CLSH_DSM_OUT
m "RX0 Digital Volume" 94; m "EAR PA Volume" 4
m "DMIC MUX7" DMIC2; m "ADC MUX7" DMIC; m "DMIC MUX8" DMIC4; m "ADC MUX8" DMIC
m "QUAT_MI2S_RX Audio Mixer MultiMedia1" 0; m "SLIMBUS_0_RX Audio Mixer MultiMedia1" 0
# voice routing
if [ "$out" = speaker ]; then
  m "Speaker Amp Input" Left; m "QUAT_MI2S_RX Voice Mixer CS-Voice" 1; m "CS-Voice EC Mixer QUAT_MI2S_TX" 1; RXM="QUAT_MI2S_RX Voice Mixer CS-Voice"
else
  m "SLIMBUS_0_RX Voice Mixer CS-Voice" 1; RXM="SLIMBUS_0_RX Voice Mixer CS-Voice"
fi
m "CS-Voice Capture Mixer SLIMBUS_0_TX" 1
C=$(mmcli -m any --voice-create-call="number=$num" | grep -o "Call/[0-9]*" | cut -d/ -f2)
mmcli -o $C --start >> $log 2>&1; say "Calling - answer on your other phone"
for i in $(seq 1 30); do mmcli -o $C | grep -q "state: active" && break; sleep 2; done
if mmcli -o $C | grep -q "state: active"; then
  aplay -q -D hw:0,4 -t raw -f S16_LE -r 8000 -c 1 /dev/zero 2>>$log & AP=$!
  arecord -q -D hw:0,4 -t raw -f S16_LE -r 8000 -c 1 /dev/null 2>>$log & AR=$!
  sleep 2; say "Voice path ON ($out) - talk both ways ($secs s)"
  sleep $secs
  kill $AP $AR 2>/dev/null
else say "call not answered"; fi
mmcli -o $C --hangup >> $log 2>&1
m "$RXM" 0; m "CS-Voice Capture Mixer SLIMBUS_0_TX" 0; m "CS-Voice EC Mixer QUAT_MI2S_TX" 0
sudo -u ankur env $E systemctl --user start pipewire.socket pipewire-pulse.socket pipewire pipewire-pulse wireplumber
say "Call test finished"
dmesg | grep -iE "q6mvm|q6cvs|q6cvp|q6afe|voice" | tail -8 >> $log
