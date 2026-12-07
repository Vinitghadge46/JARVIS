"""Deterministic, offline demonstration. Run with python -m src.main."""
import json
from src.core.device_manager import DeviceManager
from src.devices.base_device import DeviceOfflineError
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


def main() -> None:
    manager = DeviceManager()
    tv = VirtualTV("demo-tv", "Virtual TV")
    light = VirtualLight("demo-light", "Virtual Light")
    for device in (tv, light):
        manager.register(device)
        manager.get(device.device_id).set_power(True)
    tv.set_volume(35)
    tv.set_muted(True)
    light.set_brightness(60)
    for device in manager.list_devices():
        print(json.dumps(device.status(), sort_keys=True))
    tv.set_online(False)
    try:
        tv.set_power(False)
    except DeviceOfflineError as error:
        print(f"Handled failure: {error}")
    light.set_power(False)
    print(json.dumps(light.status(), sort_keys=True))


if __name__ == "__main__":
    main()
