E="XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus"
ls /run/user/1000/ | grep -E "^wayland" | tr '\n' ' '; echo
f0=$(dmesg | grep -cE "gpu fault|hangcheck|CP \|")
for i in 1 2 3 4 5; do
  for a in "gnome-text-editor:gnome-text-edit" "nautilus --new-window:nautilus" "gnome-control-center:gnome-control-c" "ptyxis --new-window:ptyxis"; do
    cmd=${a%%:*}; comm=${a##*:}
    sudo -u ankur env $E $cmd >/dev/null 2>&1 &
    sleep 5
    pgrep -x "$comm" >/dev/null && up=up || up=notup
    pkill -x "$comm"; sleep 3
    echo "round $i $comm $up faults=$(( $(dmesg | grep -cE 'gpu fault|hangcheck|CP \|') - f0 ))"
  done
done
