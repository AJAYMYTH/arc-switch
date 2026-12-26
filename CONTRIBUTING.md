# Contributing to Arc Switch

Arc Switch welcomes bug reports, hardware compatibility reports, documentation improvements, and pull requests. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report vulnerabilities through the [security policy](SECURITY.md).

## Run Arc Switch locally

On Fedora, install GTK 4, libadwaita, and the Python bindings:

```bash
sudo dnf install gtk4 libadwaita python3-gobject python3-cairo hwdata polkit
./arc-switch.py
```

Run the test suite before opening a pull request:

```bash
/usr/bin/python3 -B -m unittest discover -s tests -v
```

For an RPM build, also install `rpm-build`, `desktop-file-utils`, and `appstream`, then run `./packaging/build-rpm.sh`. GitHub Actions builds and tests against Fedora 44 and 45.

## Report a bug or hardware difference

Use the [bug report template](https://github.com/AJAYMYTH/arc-switch/issues/new?template=bug_report.md). Include your Arc Switch version, Fedora release, kernel, laptop model, GPU and driver, and the steps that reproduce the issue. The `./arc-switch.py probe` output can help diagnose GPU selection and telemetry. Review it before sharing because it may include the names of running applications.

For issues with power or fan controls, include the firmware profile and the hardware capabilities Linux reports. A visible sensor reading alone does not establish that the driver supports writes.

## Send a pull request

- Explain the change and how you verified it.
- For UI changes, include a screenshot with private data removed.
- For hardware-specific changes, distinguish live hardware checks from fixture tests.
- Use documented kernel interfaces for privileged hardware operations and preserve the controls the device driver does not expose.

Source contributions are licensed under the [MIT License](LICENSE). AppStream metadata retains its CC0-1.0 license.
