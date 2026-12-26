Name:           arc-switch
Version:        1.1.0
Release:        1%{?dist}
Summary:        GPU monitor and per-app graphics launcher
License:        MIT AND CC0-1.0
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  desktop-file-utils
BuildRequires:  appstream
BuildRequires:  python3-gobject
BuildRequires:  python3-cairo
Requires:       gtk4
Requires:       libadwaita
Requires:       python3-gobject
Requires:       python3-cairo
Requires:       hwdata
Requires:       polkit

%description
Monitor Linux DRM graphics adapters and choose the GPU for app launches.
Arc Switch supports Hybrid, Integrated and Dedicated launch profiles.

%prep
%autosetup

%build

%install
install -Dpm0755 packaging/arc-switch %{buildroot}%{_bindir}/arc-switch
for file in arc-switch.py backend.py hardware_scene.py; do
    install -Dpm0644 "$file" "%{buildroot}%{_libexecdir}/arc-switch/$file"
done
desktop-file-install --dir=%{buildroot}%{_datadir}/applications data/*.desktop
install -Dpm0644 data/*.metainfo.xml -t %{buildroot}%{_datadir}/metainfo
for size in 32 64 128 256; do
    source="io.github.arcswitch.ArcSwitch-$size.png"
    install -Dpm0644 "data/icons/$source" "%{buildroot}%{_libexecdir}/arc-switch/data/icons/$source"
    install -Dpm0644 "data/icons/$source" "%{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/io.github.arcswitch.ArcSwitch.png"
done

%check
desktop-file-validate data/*.desktop
appstreamcli validate --no-net --override=url-homepage-missing=info data/*.metainfo.xml
%{__python3} -B -m unittest discover -s tests -v

%files
%license LICENSE
%doc README.md CHANGELOG.md
%{_bindir}/arc-switch
%{_libexecdir}/arc-switch/
%{_datadir}/applications/io.github.arcswitch.ArcSwitch.desktop
%{_datadir}/metainfo/io.github.arcswitch.ArcSwitch.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/io.github.arcswitch.ArcSwitch.png

%changelog
* Sat Dec 26 2026 Arc Switch contributors - 1.1.0-1
- Add a responsive hardware overview with 3D GPU and fan animations.

* Sat Dec 26 2026 Arc Switch contributors - 1.0.2-1
- Add live Lenovo fan RPM and supported firmware cooling controls.

* Sat Dec 26 2026 Arc Switch contributors - 1.0.1-1
- Add a Re-enable Arc button and reversible boot-time power settings.

* Sat Dec 26 2026 Arc Switch contributors - 1.0.0-1
- Add Fedora RPM package, application icon and redesigned dashboard.
