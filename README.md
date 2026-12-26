# Arc Switch

Arc Switch is a native Fedora GPU monitor and app launcher. It shows live GPU engine activity, runtime power states and open GPU clients. Hybrid, Integrated and Dedicated profiles route new application launches.

## Install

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

Install `rpm-build`, `desktop-file-utils`, `appstream` and `python3-gobject` for a local build. Run `./packaging/build-rpm.sh`. The resulting RPM is written to `dist/`. Build on the Fedora release you intend to target. The GitHub Actions workflow builds and tests Fedora 44 and 45 containers when pushed.

## Publish the source

Create an empty GitHub repository, then run these commands from an extracted copy of the source archive. Replace the remote URL with your own.

```sh
git init -b main
git add .
git commit -m "Release Arc Switch 1.1.0"
git remote add origin <your-GitHub-repository-URL>
git push -u origin main
```

The source uses the MIT license. The AppStream metadata uses CC0-1.0.
