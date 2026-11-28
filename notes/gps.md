# GPS (2026-10-10)

The GNSS receiver is part of the modem; ModemManager drives it over QMI LOC (QRTR service 16,
node 0). Capabilities: gps-raw, gps-nmea, agps-msa, agps-msb.

- The engine comes up locked (`qmicli -d qrtr://0 --loc-get-engine-lock` -> all), which
  blocks every session (NMEA stays empty). Android unlocks it at boot; the unlock cannot
  persist here because rmtfs serves the modem storage read-only. mata-gps-unlock (started from
  the rmtfs drop-in via systemd-run) waits for service 16 and sets the lock to none.
  A modem crash/restart may lock it again (not checked).
- Manual test:
  ```
  [phone]
  mmcli -m any --location-enable-gps-raw --location-enable-gps-nmea
  mmcli -m any --location-set-gps-refresh-rate=5
  mmcli -m any --location-get
  ```
  Indoors (2026-10-10): NMEA every second, satellites 8 and 9 at 15-35 dB-Hz, no fix in
  30 min (cold start, no time, no assistance data). A fix outdoors is still untested.
- GNOME uses geoclue, whose modem-gps source only uses a modem in state >= enabled; without
  a SIM, ModemManager leaves the modem "failed" (sim-missing), so GPS reaches GNOME only with
  a SIM inserted. qmicli LOC clients do not survive between qmicli calls over QRTR, so
  start + follow must happen in one process (or use mmcli).
