# Wi-Fi boot delay under Fedora (~80 s vs ~25 s under the Alpine initramfs)

Observation: under Fedora the modem is "up" ~2 s after power-up, but its first logged
rmtfs/tqftpserv activity and WLFW (ath10k) only come ~40 s later. Under Alpine, ath10k
probes ~1.3 s after "now up".

Lead: the only rmtfs difference is our local patch (build/alpine-dev/root/rmtfs, upstream v1.3 +
3 lines in storage.c) that serves /boot/modem_fsg_oem_1/2 from the fsg partition. Fedora's
stock rmtfs 1.3 rejects them. Both rejection lines in the Fedora journal carry the identical
timestamp (stdout block-buffered under journald), so the rejection itself may happen right
after modem start, with the modem then waiting on a timeout.

Staged files (wifi-staging/): rmtfs (patched, built for Fedora aarch64/glibc via the fedora
buildroot), rmtfs-timing.conf (drop-in: line-buffered + verbose), capture-wifi-timeline.sh.

Test plan (phone on Wi-Fi or USB, each step = one reboot; Fedora's root fs is system_a):
1. Baseline timing: install rmtfs-timing.conf as
   /etc/systemd/system/rmtfs.service.d/zz-timing.conf, reboot, run capture-wifi-timeline.sh.
   Expect rejections of fsg_oem_1/2 right after modem start, then the ~40 s gap.
2. Patched rmtfs: copy rmtfs to /usr/local/bin/rmtfs, change the drop-in's ExecStart to
   /usr/local/bin/rmtfs, reboot, capture again. Expect WLFW within a few seconds.
3. If confirmed: make fedora/scripts/02-build-tools.sh build rmtfs from
   build/alpine-dev/root/rmtfs, point fedora/overlay/.../rmtfs.service.d/mata.conf at
   /usr/local/bin/rmtfs, and drop zz-timing.conf. For postmarketOS, upstream the
   fsg_oem mapping to linux-msm/rmtfs (Essential, like the OnePlus/OPPO OEM NV entries).

## Update (phone session, Fedora, kernel gdb64d08f733c)
- The delay is a modem crash, not a wait: "fatal error without message" ~41 s after the
  modem starts (crash #1 at 75 s), remoteproc recovery restarts it, then WLFW/Wi-Fi come up.
  The fsg_oem lead still fits (rejection -> crash), test 2 (patched rmtfs) decides.
- Separate bug: the WLAN firmware crashes (err_qdi.c:450:EX:wlan_process ... WLAN RT:207c /
  107b) when an associated connection is torn down: deauth "by local choice", then
  "failed to install key ... -110" (key removal) and the crash. Seen 3x (nmcli up racing
  autoconnect, MAC change, manual reconnect). Recovery works (~5 s). Not seen on beacon loss.

## Resolved (2026-10-07)
Merged journal timeline showed the first modem run made no requests at all (no rmtfs, TFTP or
DIAG traffic) until it crashed ~40 s later; after recovery it opened modem_fs1 within 14 ms.
All helpers and rmtfs -s started within ~0.2 s under systemd. Adding ExecStartPre=
mata-wait-qrtr (waits for QRTR services 64 and 4096) to rmtfs: modem up at 40.3 s, first rmtfs
request 14 ms later, ath10k at 41.5 s, wlan0 associated at 47.8 s, no crash, on two boots.
The wait returned immediately both times, so the effective change may be the small extra
delay; either way the race is gone. The patched rmtfs (fsg_oem) is not needed.
