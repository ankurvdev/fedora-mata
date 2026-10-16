%global pdmapper_commit 5ecd2fe926aca7abfe40724177f63b942cff3947
%global diag_commit     23c12c167e93215853af4e59c021551767f6fec8

Name:           mata
Version:        1
Release:        1%{?dist}
Summary:        Essential PH-1 (mata) device support for Fedora
License:        GPL-2.0-only AND BSD-3-Clause
URL:            https://github.com/ankurvdev/fedora-mata
ExclusiveArch:  aarch64

Source0:        https://github.com/linux-msm/pd-mapper/archive/%{pdmapper_commit}/pd-mapper-%{pdmapper_commit}.tar.gz
Source1:        https://github.com/linux-msm/diag/archive/%{diag_commit}/diag-%{diag_commit}.tar.gz
Source2:        diag-router-fixes.patch
Source10:       pd-mapper.service
Source11:       diag-router.service
Source12:       rmtfs-mata.conf
Source13:       mata-ipa.service
Source14:       mata-adsp.service
Source15:       mata-touchd.service
Source16:       mata-gps-unlock.service
Source17:       80-mata.preset
Source20:       mata-remoteproc
Source21:       mata-wait-qrtr
Source22:       mata-persist-mac
Source23:       mata-gps-unlock
Source24:       mata-touchd
Source30:       60-mata-ufs.rules
Source31:       70-mata-persist-mac.rules
Source32:       mata-cpufreq.conf
Source33:       90-mata.conf
Source34:       gnome-shell-timeout.conf
Source35:       51-mata-s16.conf
Source36:       52-mata-voice-call.conf
Source37:       53-mata-speaker-limit.conf
Source40:       ucm-Essential-PH-1.conf
Source41:       ucm-HiFi.conf
Source42:       ucm-VoiceCall.conf

BuildRequires:  gcc
BuildRequires:  make
BuildRequires:  qrtr-devel
BuildRequires:  systemd-devel
BuildRequires:  systemd-rpm-macros
BuildRequires:  xz-devel

Requires:       alsa-ucm
Requires:       atheros-firmware
Requires:       bluez
Requires:       fastrpc
Requires:       libqmi-utils
Requires:       ModemManager
Requires:       NetworkManager-wifi
Requires:       NetworkManager-wwan
Requires:       python3
Requires:       qcom-firmware
Requires:       qrtr
Requires:       rmtfs
Requires:       tqftpserv
Requires:       wireplumber

%description
Services, udev rules and configuration for the Essential PH-1 running the
mainline-based mata kernel: the Qualcomm modem helpers (pd-mapper,
diag-router), modem/IPA/ADSP start-up, the SLPI touchscreen daemon, factory
MAC addresses, audio routing (ALSA UCM, WirePlumber) and the CPU frequency
floor. Firmware is used from the phone's own read-only partitions.

%prep
%setup -q -c -T -a 0 -a 1
patch -d diag-%{diag_commit} -p1 < %{SOURCE2}

%build
%make_build -C pd-mapper-%{pdmapper_commit} CFLAGS="%{optflags}" LDFLAGS="%{build_ldflags} -lqrtr -llzma"
%make_build -C diag-%{diag_commit} diag-router

%install
install -Dm755 pd-mapper-%{pdmapper_commit}/pd-mapper %{buildroot}%{_bindir}/pd-mapper
install -Dm755 diag-%{diag_commit}/diag-router %{buildroot}%{_bindir}/diag-router

install -Dm644 -t %{buildroot}%{_unitdir} \
    %{SOURCE10} %{SOURCE11} %{SOURCE13} %{SOURCE14} %{SOURCE15} %{SOURCE16}
install -Dm644 %{SOURCE12} %{buildroot}%{_unitdir}/rmtfs.service.d/mata.conf
install -Dm644 %{SOURCE17} %{buildroot}%{_presetdir}/80-mata.preset

install -Dm755 -t %{buildroot}%{_libexecdir}/mata \
    %{SOURCE20} %{SOURCE21} %{SOURCE22} %{SOURCE23} %{SOURCE24}

install -Dm644 -t %{buildroot}%{_udevrulesdir} %{SOURCE30} %{SOURCE31}
install -Dm644 %{SOURCE32} %{buildroot}%{_tmpfilesdir}/mata-cpufreq.conf
install -Dm644 %{SOURCE33} %{buildroot}%{_prefix}/lib/NetworkManager/conf.d/90-mata.conf
install -Dm644 %{SOURCE34} %{buildroot}%{_userunitdir}/org.gnome.Shell@.service.d/mata.conf
install -Dm644 -t %{buildroot}%{_datadir}/wireplumber/wireplumber.conf.d \
    %{SOURCE35} %{SOURCE36} %{SOURCE37}
install -Dm644 %{SOURCE40} %{buildroot}%{_datadir}/alsa/ucm2/conf.d/msm8998/Essential-PH-1.conf
install -Dm644 %{SOURCE41} %{buildroot}%{_datadir}/alsa/ucm2/Qualcomm/msm8998/Essential-PH-1/HiFi.conf
install -Dm644 %{SOURCE42} %{buildroot}%{_datadir}/alsa/ucm2/Qualcomm/msm8998/Essential-PH-1/VoiceCall.conf

# Adreno 540 GPMU microcode is not in linux-firmware: use the phone's copy.
install -d %{buildroot}%{_prefix}/lib/firmware/qcom
ln -s /mnt/vendor/firmware/a540_gpmu.fw2 %{buildroot}%{_prefix}/lib/firmware/qcom/a540_gpmu.fw2

install -d %{buildroot}/mnt/modem %{buildroot}/mnt/vendor %{buildroot}/mnt/persist

%post
%systemd_post pd-mapper.service diag-router.service mata-ipa.service mata-adsp.service mata-touchd.service mata-gps-unlock.service
if [ $1 -eq 1 ]; then
    systemctl --no-reload preset rmtfs.service tqftpserv.service >/dev/null 2>&1 || :
fi

%preun
%systemd_preun pd-mapper.service diag-router.service mata-ipa.service mata-adsp.service mata-touchd.service mata-gps-unlock.service

%postun
%systemd_postun pd-mapper.service diag-router.service mata-ipa.service mata-adsp.service mata-touchd.service mata-gps-unlock.service

%files
%{_bindir}/pd-mapper
%{_bindir}/diag-router
%{_unitdir}/pd-mapper.service
%{_unitdir}/diag-router.service
%{_unitdir}/mata-ipa.service
%{_unitdir}/mata-adsp.service
%{_unitdir}/mata-touchd.service
%{_unitdir}/mata-gps-unlock.service
%{_unitdir}/rmtfs.service.d/mata.conf
%{_presetdir}/80-mata.preset
%{_libexecdir}/mata/
%{_udevrulesdir}/60-mata-ufs.rules
%{_udevrulesdir}/70-mata-persist-mac.rules
%{_tmpfilesdir}/mata-cpufreq.conf
%{_prefix}/lib/NetworkManager/conf.d/90-mata.conf
%{_userunitdir}/org.gnome.Shell@.service.d/mata.conf
%{_datadir}/wireplumber/wireplumber.conf.d/5*-mata-*.conf
%{_datadir}/alsa/ucm2/conf.d/msm8998/
%{_datadir}/alsa/ucm2/Qualcomm/msm8998/Essential-PH-1/
%{_prefix}/lib/firmware/qcom/a540_gpmu.fw2
%dir /mnt/modem
%dir /mnt/vendor
%dir /mnt/persist

%changelog
* Thu Oct 15 2026 Ankur Verma <ankur.verma@outlook.com> - 1-1
- Initial package
