"""Register and retrieve devices independently of their implementation."""
from src.devices.base_device import BaseDevice, VirtualDevice


class DeviceManager:
    def __init__(self, *, virtual_only=False):
        if type(virtual_only) is not bool:
            raise ValueError("Invalid registration policy")
        self._virtual_only = virtual_only
        self._devices: dict[str, BaseDevice] = {}

    def register(self, device: BaseDevice) -> None:
        if not isinstance(device, BaseDevice):
            raise TypeError("Expected a BaseDevice")
        if self._virtual_only and not isinstance(device, VirtualDevice):
            raise ValueError("Only virtual devices may be registered here")
        if device.device_id in self._devices:
            raise ValueError(f"Duplicate device ID: {device.device_id}")
        self._devices[device.device_id] = device

    def get(self, device_id: str) -> BaseDevice:
        if device_id not in self._devices:
            raise KeyError(f"Unknown device: {device_id}")
        return self._devices[device_id]

    def restore_virtual(self, device: VirtualDevice) -> None:
        """Replace one existing virtual instance with its reconstructed snapshot."""
        if not isinstance(device, VirtualDevice) or not isinstance(self.get(device.device_id), VirtualDevice):
            raise ValueError("Only an existing virtual device can be restored")
        self._devices[device.device_id] = device

    def list_devices(self) -> tuple[BaseDevice, ...]:
        return tuple(self._devices.values())
