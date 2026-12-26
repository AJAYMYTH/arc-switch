import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import backend


class HardwareTests(unittest.TestCase):
    def make_card(self, root, index, address, vendor, ident, driver, boot):
        device = root / "pci" / address
        device.mkdir(parents=True)
        (device / "vendor").write_text(vendor)
        (device / "device").write_text(ident)
        (device / "boot_vga").write_text(str(boot))
        driver_path = root / "drivers" / driver
        driver_path.mkdir(parents=True, exist_ok=True)
        (device / "driver").symlink_to(driver_path)
        for node in (f"card{index}", f"renderD{128 + index}"):
            path = root / "drm" / node
            path.mkdir(parents=True)
            (path / "device").symlink_to(device)

    def test_intel_hybrid_order_and_sleep_support(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_card(root, 0, "0000:03:00.0", "0x8086", "0x5697", "i915", 0)
            self.make_card(root, 1, "0000:00:02.0", "0x8086", "0x468b", "i915", 1)
            gpus = backend.discover(root / "drm")
            self.assertEqual(gpus["uhd"].name, "Intel UHD Graphics")
            self.assertEqual(gpus["arc"].name, "Intel Arc A530M")
            self.assertTrue(backend.is_supported_arc(gpus["arc"]))
            self.assertIn("/dev/dri/renderD128", gpus["arc"].nodes)

    def test_amd_single_card_and_launch_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_card(root, 1, "0000:04:00.0", "0x1002", "0x73bf", "amdgpu", 1)
            gpus = backend.discover(root / "drm")
            self.assertEqual(set(gpus), {"uhd"})
            gpu = backend.select_gpu(gpus, "arc")
            self.assertFalse(backend.is_supported_arc(gpu))
            self.assertEqual(backend.launch_environment(gpu)["DRI_PRIME"], "pci-0000_04_00_0")

    def test_nvidia_and_flatpak_environment(self):
        gpu = backend.GPU(Path("/dev/null"), "0000:01:00.0", "arc", "NVIDIA", "nvidia", frozenset())
        env = backend.launch_environment(gpu)
        self.assertEqual(env["__NV_PRIME_RENDER_OFFLOAD"], "1")
        command = backend.route_command(["/usr/bin/flatpak", "run", "--file-forwarding", "example.Game"], env)
        self.assertIn("--env=__GLX_VENDOR_LIBRARY_NAME=nvidia", command)
        self.assertEqual(command[-2:], ["--file-forwarding", "example.Game"])

    def test_no_drm_devices(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(backend.discover(Path(directory)), {})


class ProfileTests(unittest.TestCase):
    def test_mode_overrides_saved_hybrid_preference(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_CONFIG_HOME": directory}):
            backend.write_atomic(backend.config_file(), '{"example.Game.desktop": "uhd"}')
            for mode, expected in [("hybrid", "uhd"), ("dedicated", "arc"), ("integrated", "uhd")]:
                backend.persist_mode(mode)
                self.assertEqual(backend.profile_role("example.Game.desktop", "arc"), expected)


class ArcPowerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.control = self.root / "control"
        self.rule = self.root / "90-arc-switch-runtime-pm.rules"
        for target, value in [("arc_power_control", self.control), ("ARC_POWER_FILE", self.rule)]:
            context = (patch.object(backend, target, return_value=value) if target == "arc_power_control"
                       else patch.object(backend, target, value))
            context.start()
            self.addCleanup(context.stop)
        context = patch.object(backend, "write_power_setting", side_effect=self.write)
        self.write_policy = context.start()
        self.addCleanup(context.stop)
        self.control.write_text("auto\n")

    def write(self, path, content, graphical=True):
        path.write_text(content)

    def test_reenable_can_be_reversed(self):
        backend.set_arc_power("on")
        self.assertEqual(self.control.read_text(), "on\n")
        backend.set_arc_power("on")
        self.write_policy.assert_called_once_with(self.control, "on\n", True)
        backend.set_arc_power("auto")
        self.assertEqual(self.control.read_text(), "auto\n")

    def test_updates_previous_sleep_rule(self):
        self.rule.write_text(backend.arc_rule_for("auto") + "\n")
        self.control.write_text("on\n")
        backend.save_arc_power_policy()
        self.assertEqual(backend.arc_boot_policy(), "on")
        self.assertIn('ATTR{power/control}="on"', self.rule.read_text())
        backend.set_arc_power("auto")
        backend.save_arc_power_policy()
        self.assertEqual(backend.arc_boot_policy(), "auto")

    def test_preserves_unrelated_rule(self):
        self.rule.write_text("# user-owned rule\n")
        with self.assertRaisesRegex(ValueError, "A different rule"):
            backend.save_arc_power_policy()
        self.write_policy.assert_not_called()

    def test_reports_failed_power_write(self):
        self.write_policy.side_effect = lambda *_: None
        with self.assertRaisesRegex(OSError, "did not retain"):
            backend.set_arc_power("on")


class CoolingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.profile = self.root / "profile"
        self.profile.write_text("custom")
        self.first = self.root / "fan1_target"
        self.second = self.root / "fan2_target"
        self.first.write_text("0")
        self.second.write_text("0")

    def cooling(self):
        return backend.Cooling(
            self.profile,
            self.profile.read_text().strip(),
            ("balanced", "custom"),
            (("fan1", 3500), ("fan2", 3700)),
            tuple(backend.FanTarget(path, int(path.read_text()), maximum)
                  for path, maximum in ((self.first, 5200), (self.second, 5500))),
        )

    def write(self, path, value, _graphical):
        path.write_text(value)

    def test_full_speed_uses_driver_maxima_and_auto_restores(self):
        with (patch.object(backend, "cooling_status", side_effect=self.cooling),
              patch.object(backend, "write_power_setting", side_effect=self.write)):
            backend.set_fans_full_speed(True)
            self.assertEqual(int(self.first.read_text()), 5200)
            self.assertEqual(int(self.second.read_text()), 5500)
            backend.set_fans_full_speed(False)
            self.assertEqual(int(self.first.read_text()), 0)
            self.assertEqual(int(self.second.read_text()), 0)

    def test_read_only_fans_cannot_be_overridden(self):
        cooling = backend.Cooling(speeds=(("fan1", 3600), ("fan2", 3900)))
        with (patch.object(backend, "cooling_status", return_value=cooling),
              patch.object(backend, "write_power_setting") as write):
            with self.assertRaisesRegex(ValueError, "does not expose writable"):
                backend.set_fans_full_speed(True)
            write.assert_not_called()

    def test_custom_is_required_for_full_speed(self):
        self.profile.write_text("balanced")
        with (patch.object(backend, "cooling_status", side_effect=self.cooling),
              patch.object(backend, "write_power_setting", side_effect=self.write) as write):
            with self.assertRaisesRegex(ValueError, "Apply the Lenovo Custom"):
                backend.set_fans_full_speed(True)
            write.assert_not_called()
            backend.set_cooling_profile("custom")
            self.assertEqual(self.profile.read_text().strip(), "custom")

    def test_partial_failure_rolls_back_completed_fan(self):
        def write_with_failure(path, value, graphical):
            if path == self.second:
                raise OSError("device write failed")
            self.write(path, value, graphical)

        with (patch.object(backend, "cooling_status", side_effect=self.cooling),
              patch.object(backend, "write_power_setting", side_effect=write_with_failure)):
            with self.assertRaisesRegex(OSError, "device write failed"):
                backend.set_fans_full_speed(True)
            self.assertEqual(int(self.first.read_text()), 0)


if __name__ == "__main__":
    unittest.main()
