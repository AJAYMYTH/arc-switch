import unittest

import cairo

import hardware_scene


def pixels(render, *args):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 154)
    render(cairo.Context(surface), 320, 154, *args)
    surface.flush()
    return bytes(surface.get_data())


class HardwareSceneTests(unittest.TestCase):
    def test_idle_and_suspended_gpu_have_no_motion(self):
        self.assertEqual(hardware_scene.gpu_rate(0, True), 0)
        self.assertEqual(hardware_scene.gpu_rate(50, False), 0)
        first = pixels(hardware_scene.draw_gpu, 50, 0, False)
        second = pixels(hardware_scene.draw_gpu, 50, 1.3, False)
        self.assertEqual(first, second)

    def test_active_gpu_pose_changes_with_phase(self):
        self.assertGreater(hardware_scene.gpu_rate(63, True), 0)
        first = pixels(hardware_scene.draw_gpu, 63, 0, True)
        second = pixels(hardware_scene.draw_gpu, 63, 1.3, True)
        self.assertNotEqual(first, second)

    def test_fans_follow_rpm_with_a_bounded_render_rate(self):
        self.assertEqual(hardware_scene.fan_rate(None), 0)
        self.assertEqual(hardware_scene.fan_rate(0), 0)
        self.assertLess(hardware_scene.fan_rate(2000), hardware_scene.fan_rate(4000))
        self.assertEqual(hardware_scene.fan_rate(6500), hardware_scene.fan_rate(9000))
        self.assertNotEqual(pixels(hardware_scene.draw_fan, 3600, 0),
                            pixels(hardware_scene.draw_fan, 3600, 1.3))


if __name__ == "__main__":
    unittest.main()
