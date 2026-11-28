# Fedora for the Essential PH-1 (mata)

Fedora (latest release, GNOME) on the Essential PH-1 with a mainline-based kernel
([ankurvdev/linux](https://github.com/ankurvdev/linux), branch `mata-v7.3.y`).

- [INSTALL.md](INSTALL.md): flash the prebuilt release.
- [BUILD.md](BUILD.md): build the kernel, the `mata` device package and the root filesystem.

Repository layout:

| Path | |
|---|---|
| `rpm/mata.spec`, `rpm/sources/` | `mata` package: modem helpers, touchscreen daemon, audio routing, udev rules |
| `.github/workflows/build.yml` | runs BUILD.md and publishes the release assets |
| `notes/` | bring-up notes per subsystem (display, GPU, modem, audio, touch, USB-C, ...) |
| `ref/` | reference data: downstream device tree, Android and mainline boot logs, kernel configs, diagnostic logs (serial number and addresses redacted) |
| `CLAUDE.md` | workspace notes for the bring-up (hardware facts, flashing, recovery, status) |
| `tools/build.sh` | builds a test boot image with the Alpine initramfs (the development flow, not the release images) |
| `tools/` | small device tools used during bring-up (`peek`, `memdump`, `keyheld`, ...), the old initramfs `init`, display and GPU test scripts |
| `docs/` | `prompt.md` (the bring-up as an exercise spec) and saved postmarketOS wiki pages (CC BY-SA 4.0, © postmarketOS wiki contributors) |
| `legacy/fedora-phosh/` | the earlier Fedora + Phosh image recipe this repository replaced |

Firmware is never redistributed: the phone's own partitions are mounted read-only.
