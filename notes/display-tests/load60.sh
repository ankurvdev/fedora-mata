E="XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus"
f0=$(dmesg | grep -cE 'gpu fault|hangcheck|vblank timeout|kickoff timeout')
for i in 1 2 3; do
  for a in "gnome-text-editor:gnome-text-edit" "nautilus --new-window:nautilus" "ptyxis --new-window:ptyxis"; do
    cmd=${a%%:*}; comm=${a##*:}
    sudo -u ankur env $E $cmd >/dev/null 2>&1 &
    sleep 4; pkill -x "$comm"; sleep 1
  done
done
echo "new errors: $(( $(dmesg | grep -cE 'gpu fault|hangcheck|vblank timeout|kickoff timeout') - f0 ))"
for e in /sys/kernel/debug/dri/1/encoder-*; do echo "$(basename $e): $(grep -oE 'intf:[0-9]+|underrun: *[0-9]+|vsync: *[0-9]+' $e/status | tr '\n' ' ')"; done
cat /sys/kernel/debug/dri/1/crtc-1/status | grep -i fps
ls /sys/class/devcoredump/ | grep -c devcd
