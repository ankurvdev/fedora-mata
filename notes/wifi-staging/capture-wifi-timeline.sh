#!/bin/sh
# Run on the phone (root) after a fresh boot, once wlan0 is connected or after ~2 minutes.
# Prints one merged timeline (seconds since boot) of the modem / Wi-Fi bring-up.
journalctl -b -o short-monotonic --no-pager \
  -u mata-firmware -u diag-router -u pd-mapper -u tqftpserv -u rmtfs -u NetworkManager -k |
  grep -E 'mata-firmware|diag-router|pd-mapper|tqftpserv|rmtfs|remoteproc0|q6v5|ath10k|wlan0: (associated|authenticated)|NetworkManager.*wlan0.*(activated|state change: .* -> activated)' |
  grep -vE 'Starting|Started|Finished' | sed -E 's/ mata / /' | cut -c1-170
