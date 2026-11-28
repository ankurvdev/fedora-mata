# Local patches to upstream tool clones (build/alpine-dev/root/*)

| Patch | Applies to | Base commit | What |
|---|---|---|---|
| qbootctl-local.patch | github.com/linux-msm/qbootctl | 39a6e6d | dtbo partition optional (the PH-1 has none); used as /root/qbootctl-patched on the phone |
| rmtfs-fsg-oem.patch | github.com/linux-msm/rmtfs | b30a3eb | also serve modem_fsg_oem_1/2 from fsg (ruled out as a fix, kept for reference) |
| evdi-gem-builtin-ttm.patch | DisplayLink evdi (displaylink/evdi) | 20acc2c | IS_ENABLED -> IS_BUILTIN(CONFIG_DRM_TTM_HELPER) |
| ../diag-router-fixes.patch | github.com/linux-msm/diag | 23c12c1 | diag-router fixes (packaged in fedora-mata) |
