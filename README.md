# Fedora for the Essential PH-1 (mata)

Fedora 44 (GNOME) on the Essential PH-1 with a mainline-based kernel
([ankurvdev/linux](https://github.com/ankurvdev/linux), branch `mata-v7.3`).

- [INSTALL.md](INSTALL.md): flash the prebuilt release.
- [BUILD.md](BUILD.md): build the kernel, the `mata` device package and the root filesystem.

Repository layout:

| Path | |
|---|---|
| `rpm/mata.spec`, `rpm/sources/` | `mata` package: modem helpers, touchscreen daemon, audio routing, udev rules |
| `.github/workflows/build.yml` | runs BUILD.md and publishes the release assets |

Firmware is never redistributed: the phone's own partitions are mounted read-only.
