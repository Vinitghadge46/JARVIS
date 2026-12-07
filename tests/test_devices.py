import unittest
from src.devices.base_device import BaseDevice, DeviceOfflineError
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.tv = VirtualTV("tv", "TV")
        self.light = VirtualLight("light", "Light")

    def test_base_is_abstract(self):
        with self.assertRaises(TypeError):
            BaseDevice("x", "X")

    def test_invalid_identity(self):
        for device_id, name in [("", "TV"), ("tv", " "), (1, "TV")]:
            with self.subTest(device_id=device_id, name=name):
                with self.assertRaises(ValueError):
                    VirtualTV(device_id, name)

    def test_power(self):
        for device in (self.tv, self.light):
            self.assertFalse(device.status()["powered"])
            device.set_power(True)
            self.assertTrue(device.status()["powered"])
            device.set_power(False)
            self.assertFalse(device.status()["powered"])
            with self.assertRaises(ValueError):
                device.set_power(1)

    def test_tv_controls(self):
        self.tv.set_volume(35)
        self.tv.set_muted(True)
        self.assertEqual(self.tv.status()["volume"], 35)
        self.assertTrue(self.tv.status()["muted"])
        self.tv.set_muted(False)
        self.assertFalse(self.tv.status()["muted"])
        with self.assertRaises(ValueError):
            self.tv.set_muted("yes")

    def test_percentage_validation(self):
        for setter, device, key in [
            (self.tv.set_volume, self.tv, "volume"),
            (self.light.set_brightness, self.light, "brightness"),
        ]:
            for valid in (0, 100):
                setter(valid)
                self.assertEqual(device.status()[key], valid)
            for invalid in (-1, 101, True, 1.5, "50"):
                with self.subTest(value=invalid, key=key):
                    with self.assertRaises(ValueError):
                        setter(invalid)
                    self.assertEqual(device.status()[key], 100)

    def test_offline_and_recovery(self):
        for device, commands in [
            (self.tv, [lambda: self.tv.set_power(True),
                       lambda: self.tv.set_volume(50),
                       lambda: self.tv.set_muted(True)]),
            (self.light, [lambda: self.light.set_power(True),
                          lambda: self.light.set_brightness(50)]),
        ]:
            device.set_online(False)
            before = device.status()
            for command in commands:
                with self.assertRaises(DeviceOfflineError):
                    command()
                self.assertEqual(device.status(), before)
            device.set_online(True)
            device.set_power(True)
            self.assertTrue(device.status()["powered"])

    def test_status_is_snapshot(self):
        snapshot = self.tv.status()
        snapshot["volume"] = 99
        self.assertEqual(self.tv.status()["volume"], 20)

    def test_invalid_availability(self):
        with self.assertRaises(ValueError):
            self.tv.set_online(1)
        self.assertTrue(self.tv.status()["online"])
