#!/bin/sh
# Drive mutter display configurations and check kernel state after each
E="XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus"
cfg() { sudo -u ankur env $E gjs /tmp/dispcfg.js "$@" 2>&1 | grep -v '^$'; }
ERR='Unhandled context fault|kickoff timeout|dpu error|gpu fault|hangcheck|underrun|timed out|frame_done|DSC allocation|failed to reserve'
check() {
  sleep "$2"
  st=$(cat /sys/kernel/debug/dri/1/state)
  dsi=$(echo "$st" | awk '/connector\[36\]/{getline; print $1}')
  dp=$(echo "$st" | awk '/connector\[38\]/{getline; print $1}')
  modes=$(echo "$st" | awk '/^crtc\[/{c=$2} /active=1/{a[c]=1} /mode:/{if(a[c]) printf "%s%s ", c, $2}')
  k=$(dmesg | awk -F'[][]' -v t=$T '$2+0>t' | grep -cE "$ERR")
  j=$(journalctl -b 0 --no-pager -o cat --since "@$W" 2>/dev/null | grep -cE "Page flip failed|Failed to post KMS|KMS update failed")
  echo "== $1: DSI-1 $dsi | DP-1 $dp | active: $modes| kernel errors: $k | shell KMS failures: $j"
  [ "$k" != 0 ] && dmesg | awk -F'[][]' -v t=$T '$2+0>t' | grep -E "$ERR" | head -3 | cut -c1-130
  cfg state | grep -E '^logical'
}
step() { T=$(cut -d' ' -f1 /proc/uptime); W=$(date +%s); echo; echo ">> $1"; cfg apply "$2" "$3"; check "$1" "$4"; }
DSI='["DSI-1","1312x2560@60.000"]'
cfg state
step "monitor only, 4K30"      '[[0,0,1.5,0,true,[["DP-1","3840x2160@30.000"]]]]' 1 6
step "both, 4K30"              "[[0,0,2.6666667461395264,0,true,[$DSI]],[492,0,1.5,0,false,[[\"DP-1\",\"3840x2160@30.000\"]]]]" 1 6
step "monitor only, 1440p60"   '[[0,0,1,0,true,[["DP-1","2560x1440@59.951"]]]]' 1 6
step "both, 1440p60"           "[[0,0,2.6666667461395264,0,true,[$DSI]],[492,0,1,0,false,[[\"DP-1\",\"2560x1440@59.951\"]]]]" 1 6
step "phone only"              "[[0,0,2.6666667461395264,0,true,[$DSI]]]" 1 6
step "both, 4K30 again"        "[[0,0,2.6666667461395264,0,true,[$DSI]],[492,0,1.5,0,false,[[\"DP-1\",\"3840x2160@30.000\"]]]]" 1 6
step "monitor only, persistent (unconfirmed)" '[[0,0,1.5,0,true,[["DP-1","3840x2160@30.000"]]]]' 2 6
T2=$T; W2=$W
echo ".. waiting for GNOME's 20 s auto-revert"
T=$T2; W=$W2; check "after auto-revert" 22
