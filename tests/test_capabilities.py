"""Verify capability membership and abstract method enforcement."""
import unittest

from src.devices.capabilities import (
    AbsoluteVolumeControl, BrightnessControl, MuteControl, RelativeVolumeControl,
)
from src.devices.base_device import BaseDevice, DeviceOfflineError
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


class CapabilityTests(unittest.TestCase):
    def test_tv_capabilities(self):
        tv = VirtualTV("tv", "TV")
        for capability in (BaseDevice, AbsoluteVolumeControl, MuteControl):
            self.assertIsInstance(tv, capability)
        for capability in (BrightnessControl, RelativeVolumeControl):
            self.assertNotIsInstance(tv, capability)

    def test_light_capabilities(self):
        light = VirtualLight("light", "Light")
        self.assertIsInstance(light, BaseDevice)
        self.assertIsInstance(light, BrightnessControl)
        for capability in (AbsoluteVolumeControl, RelativeVolumeControl, MuteControl):
            self.assertNotIsInstance(light, capability)

    def test_incomplete_capabilities_cannot_be_instantiated(self):
        for capability in (AbsoluteVolumeControl, RelativeVolumeControl,
                           MuteControl, BrightnessControl):
            with self.subTest(capability=capability):
                with self.assertRaises(TypeError):
                    capability()

    def test_existing_mutations_preserved(self):
        tv = VirtualTV("tv", "TV")
        light = VirtualLight("light", "Light")
        tv.set_volume(35)
        tv.set_muted(True)
        light.set_brightness(60)
        self.assertEqual(tv.status()["volume"], 35)
        self.assertIs(tv.status()["muted"], True)
        self.assertEqual(light.status()["brightness"], 60)

    def test_offline_behavior_preserved(self):
        tv = VirtualTV("tv", "TV")
        tv.set_online(False)
        with self.assertRaises(DeviceOfflineError):
            tv.set_volume(35)
        self.assertEqual(tv.status()["volume"], 20)


if __name__ == "__main__":
    unittest.main()
