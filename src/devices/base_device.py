"""Shared device contract and simulated availability."""
from abc import ABC, abstractmethod


class DeviceOfflineError(RuntimeError):
    """A command cannot execute while a device is offline."""


class BaseDevice(ABC):
    """Common interface; subclasses implement device-specific capabilities."""

    def __init__(self, device_id: str, name: str):
        if not isinstance(device_id, str) or not device_id.strip():
            raise ValueError("Device ID must be a nonempty string")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Name must be a nonempty string")
        self._device_id = device_id
        self._name = name

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def name(self) -> str:
        return self._name

    @abstractmethod
    def set_power(self, enabled: bool) -> None:
        """Set device power or raise an error."""

    @abstractmethod
    def status(self) -> dict:
        """Return a snapshot of known device state."""


class VirtualDevice(BaseDevice):
    """Shared in-memory behavior for simulated devices only."""

    def __init__(self, device_id: str, name: str):
        super().__init__(device_id, name)
        self._online = True
        self._powered = False

    def set_online(self, online: bool) -> None:
        if type(online) is not bool:
            raise ValueError("Online must be a boolean")
        self._online = online

    def _require_online(self) -> None:
        if not self._online:
            raise DeviceOfflineError(f"{self.device_id} is offline")

    def set_power(self, enabled: bool) -> None:
        self._require_online()
        if type(enabled) is not bool:
            raise ValueError("Power must be a boolean")
        self._powered = enabled

    def status(self) -> dict:
        return {"device_id": self.device_id, "name": self.name,
                "online": self._online, "powered": self._powered}

    @staticmethod
    def _validate_percentage(value: int) -> None:
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError("Expected an integer from 0 to 100")
