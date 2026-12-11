import unittest
from unittest.mock import patch

import cv2
import numpy as np

from bd2_device import Device, GameDisplay, LANDSCAPE_SIZE


class DeviceGeometryTests(unittest.TestCase):
    def test_reference_frame_and_coordinates_are_preserved(self):
        width, height = 2400, 1080
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        display = GameDisplay(width, height)
        self.assertIs(display.normalize(frame), frame)
        self.assertEqual(display.to_device((2219, 88)), (2219, 88))

    def test_touch_and_swipe_use_the_latest_screen_size(self):
        device = Device("adb", "test-device")
        frame = np.zeros((720, 1600, 3), dtype=np.uint8)
        _, screenshot = cv2.imencode(".png", frame)
        with patch.object(device, "adb", return_value=screenshot.tobytes()) as adb,              patch.object(device, "game_has_focus", return_value=True):
            self.assertEqual(device.screenshot().shape[:2], LANDSCAPE_SIZE)
            device.tap((300, 150))
            adb.assert_called_with("shell", "input", "touchscreen", "swipe", "200", "100", "200", "100", "120")
            device.swipe((300, 150), (1200, 540), 500)
            adb.assert_called_with("shell", "input", "touchscreen", "swipe", "200", "100", "800", "360", "500")

    def test_wrong_aspect_ratio_invalidates_previous_touch_mapping(self):
        device = Device("adb", "test-device")
        images = [np.zeros((720, width, 3), np.uint8) for width in (1600, 1280)]
        responses = [cv2.imencode(".png", image)[1].tobytes() for image in images]
        with patch.object(device, "adb", side_effect=responses) as adb,              patch.object(device, "game_has_focus", return_value=True):
            device.screenshot()
            with self.assertRaisesRegex(RuntimeError, "1280 × 720"):
                device.screenshot()
            with self.assertRaises(RuntimeError):
                device.tap((300, 150))
            self.assertEqual(adb.call_count, 2)
