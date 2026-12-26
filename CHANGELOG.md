# Changelog

This file records user-facing changes by version. GitHub Releases use the matching section as release notes.

## [1.1.0] - 2026-12-26

### Added

- A redesigned Hardware overview with 3D models for the graphics adapter and two cooling fans.
- The GPU model responds to live utilization and holds still while the adapter is idle or suspended. Each fan model follows its own RPM reading at a reduced display speed. Its label shows the measured RPM.
- A pause control for hardware motion. The dashboard respects Fedora's desktop animation setting and stops the animations when you switch to the Launcher.
- GitHub Actions builds and tests Fedora 44 and 45 RPMs on branch pushes and pull requests. Version tags publish the matching changelog section, both RPMs, and their SHA-256 checksums.

### Compatibility and validation

- The 3D models use Cairo and share the existing monitoring samples. Telemetry, GPU routing, and fan control depend on the running driver.
- The native dashboard was tested on Fedora 45. A GTK smoke test covered RPM-driven motion, pause and resume, hidden-tab behavior, and reduced motion.
- The Lenovo LOQ 15IAX9I (83FQ) exposes live fan RPM and a Custom profile. Its Fedora driver exposes no writable fan targets, so Full speed is disabled on that machine.

### Installation

Download the RPM for Fedora 44 or 45 and install it with DNF. Existing Arc Switch launch preferences and generated shortcuts carry over.

## [1.0.2] - 2026-12-26

### Added

- The Cooling panel shows live Lenovo fan RPM and the current firmware thermal profile. You can apply supported profiles, including Custom, through Fedora's administrator prompt.
- Full speed and Automatic fans use the documented Lenovo WMI controls when the driver provides writable targets and valid RPM limits.
- The app restores already-changed fan targets if a later write fails. Tests cover maximum RPM targets, automatic mode, read-only hardware, and rollback.

### Fixed

- The dashboard discards stale monitoring samples after a power or cooling change. Button states refresh from a new reading.

## [1.0.1] - 2026-12-26

### Added

- Re-enable Arc wakes the A530M and keeps it awake. Enable Arc sleep returns idle-suspend decisions to Fedora. Neither action changes the selected launch profile.
- Keep after reboot saves the current Arc runtime policy. Arc Switch can update its own rule in either direction and preserves unrelated rules.
- The reenable-arc command supports the same behavior and can also apply the setting at boot.

## [1.0.0] - 2026-12-26

### Added

- A native GTK 4 and libadwaita desktop app with a custom icon, live GPU engine readings, runtime power states, visible GPU clients, and 90-second activity graphs.
- Hybrid, Integrated, and Dedicated launch profiles, per-app preferences, menu shortcuts, and Steam launch options.
- Linux DRM adapter detection, Mesa PRIME selection, and support for proprietary NVIDIA PRIME launch options.
- Intel Arc A530M autosuspend, an optional boot-time rule, and sleep-aware monitoring.
- Fedora RPM packaging, desktop integration, and AppStream metadata. Live Fedora 45 tests covered Intel UHD and Arc A530M switching with OpenGL and Vulkan. Hardware fixtures cover AMD and NVIDIA paths.
