import unittest
from src.core.device_manager import DeviceManager
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.manager = DeviceManager()
        self.tv = VirtualTV("tv", "TV")

    def test_register_and_get(self):
        self.manager.register(self.tv)
        self.assertIs(self.manager.get("tv"), self.tv)

    def test_duplicate(self):
        self.manager.register(self.tv)
        with self.assertRaises(ValueError):
            self.manager.register(VirtualLight("tv", "Light"))
        self.assertIs(self.manager.get("tv"), self.tv)

    def test_unknown(self):
        with self.assertRaises(KeyError):
            self.manager.get("missing")

    def test_invalid_type(self):
        with self.assertRaises(TypeError):
            self.manager.register(object())

    def test_list_and_polymorphism(self):
        self.assertEqual(self.manager.list_devices(), ())
        light = VirtualLight("light", "Light")
        self.manager.register(self.tv)
        self.manager.register(light)
        self.assertEqual(self.manager.list_devices(), (self.tv, light))
        for device in self.manager.list_devices():
            device.set_power(True)
            self.assertTrue(device.status()["powered"])
