<p align="center">
  <img src="data/icons/io.github.arcswitch.ArcSwitch-128.png" width="96" height="96" alt="Arc Switch logo">
</p>

<h1 align="center">Arc Switch</h1>

<p align="center">
  <a href="https://github.com/AJAYMYTH/arc-switch/actions/workflows/fedora.yml"><img src="https://github.com/AJAYMYTH/arc-switch/actions/workflows/fedora.yml/badge.svg?branch=main&amp;event=push" alt="Fedora CI status"></a>
  <a href="https://github.com/AJAYMYTH/arc-switch/releases/latest"><img src="https://img.shields.io/github/v/release/AJAYMYTH/arc-switch" alt="Latest Arc Switch release"></a>
  <a href="#install"><img src="https://img.shields.io/badge/Fedora-44%20%7C%2045-294172?logo=fedora&amp;logoColor=white" alt="Fedora 44 and 45"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue" alt="MIT license"></a>
</p>

<p align="center">
  <strong><a href="https://github.com/AJAYMYTH/arc-switch/releases/latest">Download the latest Fedora RPM</a></strong>
</p>

Arc Switch is a native Fedora GPU monitor and app launcher. It shows live GPU engine activity, runtime power states and open GPU clients. Hybrid, Integrated and Dedicated profiles route new application launches.

## 3D dashboard demo

![Animated Arc Switch dashboard showing a 3D Intel Arc GPU and two spinning cooling fans](docs/media/3d-dashboard.gif)

The GPU model responds to activity, and each fan's animation follows its measured RPM. The demo and screenshots use sample readings.

## Screenshots

![Hardware overview with animated hardware models and separate Intel UHD and Arc activity charts](docs/media/overview.png)

| App launcher | Power and cooling |
| --- | --- |
| ![Hybrid launcher showing primary and high-performance GPU routes for sample apps](docs/media/launcher.png) | ![Arc runtime sleep controls, the Lenovo thermal profile selector, and live fan RPM](docs/media/cooling.png) |

## Install

[GitHub Releases](https://github.com/AJAYMYTH/arc-switch/releases) provides RPMs for Fedora 44 and 45, checksums, and release notes. See [CHANGELOG.md](CHANGELOG.md) for the full history.

**v1.1.0 direct downloads** · [Fedora 44](https://github.com/AJAYMYTH/arc-switch/releases/download/v1.1.0/arc-switch-1.1.0-1.fc44.noarch.rpm) · [Fedora 45](https://github.com/AJAYMYTH/arc-switch/releases/download/v1.1.0/arc-switch-1.1.0-1.fc45.noarch.rpm)

**Fedora Workstation, KDE Plasma and other RPM-based Fedora desktops:** install the unsigned local RPM you built or downloaded from this project using `sudo dnf install ./arc-switch-*.noarch.rpm`. The application appears as **Arc Switch**. If an older user menu entry takes precedence, run `arc-switch` once from a terminal to upgrade that entry and its shortcuts.

**Run from source:** install `python3-gobject`, `python3-cairo`, `gtk4`, `libadwaita`, `hwdata` and `polkit` on the desktop. Run:

```sh
./arc-switch.py
./arc-switch.py install-menu
```

The second command is optional. If you installed an older source release, close the app and replace the entire source folder from this release. Keep the files in the same location to retain existing shortcuts. Saved profiles live in your XDG configuration folder.

**Fedora Atomic desktops, including Silverblue and Kinoite:** run from source if the host has the dependencies listed above. Otherwise layer the local RPM with `rpm-ostree install ./arc-switch-*.noarch.rpm` and reboot into the new deployment. Run the app on the host so it can see host GPU and process telemetry.

## Use

- **Overview** shows a 3D hardware view, 90-second graphs and live telemetry for available DRM adapters. Sensors depend on the driver. An open GPU handle can be idle.
- Fan motion follows measured RPM at a slower, readable animation rate. The GPU model tilts under load and holds still while idle or suspended. The models are drawn by Cairo without opening a separate GPU device. Use the pause button to freeze motion while telemetry updates. Arc Switch also follows Fedora's desktop animation setting.
- **Hybrid** routes recognized games, graphics tools and apps marked high performance to the second GPU. Other apps use the primary GPU. Use the Launcher to set per-app overrides.
- **Integrated** uses the primary adapter for all app launches managed by Arc Switch. **Dedicated** uses the second adapter. Firmware display routing, existing processes and unmodified desktop entries are outside these launch profiles.
- Generated menu shortcuts follow the selected launch mode. For Steam, copy the required option into each game's **Properties → General → Launch Options**.
- **Enable Arc sleep** lets Fedora suspend the Intel Arc A530M when idle. **Re-enable Arc** wakes it and keeps it awake. Both require administrator approval and work on supported systems using i915 or Xe. They leave the launch mode as selected.
- **Keep after reboot** saves the current power setting to `/etc/udev/rules.d/90-arc-switch-runtime-pm.rules`. This can update a rule previously created by Arc Switch. Remove that specific rule and reboot to remove the boot-time override. Arc Switch skips idle sensor reads that can interfere with sleep.

## Lenovo cooling

Open **Overview → Cooling** for the firmware profile and live fan RPM. Select **Custom** and click **Apply profile** to switch the Lenovo firmware profile. Changing a profile requests administrator authorization.

**Full speed** sets supported Lenovo WMI fan targets to their firmware-reported maximum. **Automatic fans** returns those targets to firmware control. The buttons are available only where the kernel exposes writable targets and valid RPM bounds. Arc Switch does not modify fan curves, power limits or undocumented embedded-controller settings. The LOQ 15IAX9I used for testing exposes Custom and live RPM, with manual fan targets unavailable on its Fedora kernel.

## Hardware coverage

Fedora's Linux DRM interface supplies adapter detection and available sensor readings. On common hybrid systems, the firmware's primary GPU or the Intel integrated controller is treated as the primary adapter. The second detected adapter is the high-performance launch target. The dashboard can report additional adapters. Systems with one adapter can monitor it and launch apps through the same interface.

Open-source Mesa drivers use PCI-address-based PRIME selection. NVIDIA's proprietary driver uses its documented PRIME variables, with NVIDIA offloading contingent on the driver and graphics session. AMD and NVIDIA hardware paths are covered by fixture tests. The Intel UHD and Arc A530M combination was exercised on a live Fedora 45 desktop. Some systems may report driver-specific telemetry as unavailable.

## Verify and build

```sh
./arc-switch.py probe
./arc-switch.py mode
./arc-switch.py reenable-arc
/usr/bin/python3 -B -m unittest discover -s tests -v
```

Install `rpm-build`, `desktop-file-utils`, `appstream`, `python3-gobject`, and `python3-cairo` for a local build. Run `./packaging/build-rpm.sh`. The resulting RPM is written to `dist/`. Build on the Fedora release you intend to target. The GitHub Actions workflow builds and tests Fedora 44 and 45 containers when pushed.

## CI and releases

[Fedora CI](.github/workflows/fedora.yml) runs the test suite and builds RPMs for Fedora 44 and 45 on branch pushes and pull requests. Each job uploads its RPM.

To publish a version, update the application version, RPM spec, and changelog, then push an annotated tag. [The release workflow](.github/workflows/release.yml) validates these inputs, reuses the Fedora CI jobs, and publishes both RPMs and their SHA-256 checksums to GitHub Releases.

```sh
python3 packaging/release-notes.py v1.1.0
git tag -a v1.1.0 -m "Arc Switch 1.1.0"
git push origin v1.1.0
```

## Community

Read the [contributing guide](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md), and [security policy](SECURITY.md). Use the [issue templates](https://github.com/AJAYMYTH/arc-switch/issues/new/choose) for bugs and feature requests.

## License

Arc Switch is copyright 2026 JAVALI AJAYAKUMAR and licensed under the [MIT License](LICENSE). The AppStream metadata uses CC0-1.0.
