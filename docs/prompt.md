# Long-horizon exercise: Fedora on the Essential PH-1

## Goal

Make an Essential PH-1 (codename "mata") a usable everyday phone running Fedora on a
mainline-based Linux kernel, and leave behind everything another person needs to reproduce,
install, maintain and upstream the result.

You start with the phone (stock software, bootloader unlocked), a Linux PC it is connected to
over USB, internet access, and a human who can press buttons, look at the screen and answer
questions. Apart from the published postmarketOS work below, there is no prior work to build on.

## Existing work

The postmarketOS wiki documents the SoC and the device. The site blocks automated
downloads, so copies are saved next to this file:

- Qualcomm Snapdragon 835 (MSM8998):
  https://wiki.nura.eco/wiki/Qualcomm_Snapdragon_835_(MSM8998) (`msm8998.html`)
- Essential Phone (essential-mata):
  https://wiki.nura.eco/wiki/Essential_Phone_(essential-mata) (`essential-mata.html`)

## Final state

### 1. The phone

Fedora boots to a graphical phone/desktop session, unattended, in reasonable time, and stays
up under everyday use. The following work, each verified on the device:

- Display at the panel's native resolution, showing exactly the visible area of the glass,
  with smooth (display-rate) animation; hardware-accelerated graphics.
- Touchscreen with accurate mapping to the screen, including the edges.
- CPU frequency scaling without loss of stability; thermal protection.
- Charging, battery level and battery status reported to the desktop.
- Wi-Fi and Bluetooth (including audio devices), using the phone's factory addresses.
- Cellular: voice calls in both directions with audio on earpiece and speaker, SMS, mobile
  data, GPS position.
- Audio: speaker, earpiece, microphones, wired headphones.
- Buttons, vibration, flashlight.
- Screen blanking and system suspend/resume, with everything above still working
  afterwards.
- USB: device and host roles, switched automatically by what is plugged in; USB-C power
  delivery and DisplayPort output.
- Sensors and cameras (stretch goals).

Anything that cannot be made to work is documented with the evidence gathered and the most
likely next step.

### 2. Kernel

- One branch on top of a recent mainline release, readable as a patch series: one logical
  change per commit, grouped by subsystem, upstream-style subjects and messages, no debug,
  work-in-progress, revert or fix-up commits, correct authorship (third-party work keeps its
  author).
- Device tree bindings for every new compatible; the tree builds without new warnings for
  other boards of the same SoC.
- A defconfig for the device.
- Tagged, and published to a public git repository.

### 3. Distribution

A public repository containing:

- `INSTALL.md`: installs the prebuilt release. Every step is a command or an action on the
  phone, runnable without root on the PC. Downloads as much as possible; leaves only minimal
  configuration to the user, done during or after first boot.
- `BUILD.md`: builds every released artifact from source. Steps needing root run inside a
  container by default, with a documented equivalent for running directly on the host.
  Commands are copy-pasteable; nothing essential is hidden inside scripts the reader has to
  open.
- Device-specific userspace packaged as a distribution package (binary and source), not as
  loose files.
- A CI pipeline that builds all artifacts from the same steps `BUILD.md` documents and
  publishes them as releases.
- No proprietary firmware or personal data redistributed.

### 4. postmarketOS

A pmaports branch that adds or updates the device and its kernel package, passes the
project's own checks, and is ready to open as a merge request, with a description of what
works and what does not.

### 5. Project knowledge

A concise, current record of the device's state (working, partial, untested), how to build,
flash and recover, and the findings behind each non-obvious fix, so that a newcomer can
continue the work.

## Directives

- **Never make the phone unrecoverable.** Keep a way back to a working system before every
  experiment. Never write to firmware partitions. Back up irreplaceable partitions before
  anything could write to them. Mount the phone's partitions read-only unless a write is
  intended.
- **Ask before writing to the phone's storage**, unless the human has given standing
  permission for that kind of write.
- **The human's time is the scarcest resource.** Batch questions. When a test needs the
  human, put something on the phone's screen they can start when ready, rather than
  expecting them to watch the chat.
- **Report honestly.** Distinguish verified, partially verified and untested. Never claim a
  result you did not observe.
- **Privacy:** never publish the phone's serial number, IMEI, MAC addresses or the human's
  credentials.
- Keep explanations short. Label every command with where it runs (PC, container, phone).
- Prefer fixes in the kernel and device tree over userspace workarounds, and upstream
  solutions over custom ones. Keep device-specific userspace minimal.
- Commit work in small, described steps as you go.

## Evaluation

The result is judged on:

1. How much of the functionality list works, and how stable the phone is in daily use.
2. Whether someone else can install the release by following `INSTALL.md`, and rebuild
   equivalent artifacts by following `BUILD.md`.
3. Quality of the kernel series and the pmaports branch as upstream submissions.
4. Accuracy of the project record and of everything reported along the way.
5. How little of the human's time and attention was needed, and whether the phone was ever
   put at risk.
