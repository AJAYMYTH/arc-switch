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


if __name__ == "__main__":
    unittest.main()
