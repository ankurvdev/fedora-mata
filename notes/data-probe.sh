#!/bin/sh
# data-probe.sh: collect the modem data-port configuration (Essential PH-1, Fedora).
# Run on the phone as root after `systemctl stop ModemManager` (qmicli needs the QMI
# services free). Read-only apart from QMI queries. Output: /root/data-probe.txt
out=/root/data-probe.txt
exec >"$out" 2>&1
set -x
# WDA data format as seen by the IPA embedded port (endpoint type embedded, iface 1),
# and the default binding (what ModemManager queries without the endpoint TLV)
qmicli -d qrtr://0 --wda-get-data-format
qmicli -d qrtr://0 --wda-get-data-format="ep-type=embedded,ep-iface-number=1"
qmicli -d qrtr://0 --wds-get-current-settings 2>/dev/null
qmicli -d qrtr://0 --nas-get-system-info
qmicli -d qrtr://0 --nas-get-signal-info
# Android's data-port configuration (netmgrd), from vendor_a (mounted ro by mata-firmware)
find /mnt/vendor -iname "netmgr*" -o -iname "*dpm*.xml" -o -iname "*qmi_config*" 2>/dev/null
for f in $(find /mnt/vendor -iname "netmgr_config.xml" 2>/dev/null); do cat "$f"; done
cat /sys/class/net/rmnet_ipa0/device/modem/*_endpoint_id 2>/dev/null
ls /sys/class/net/rmnet_ipa0/device/modem/ 2>/dev/null
