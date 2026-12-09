"""In-memory smart light simulator."""
from .base_device import VirtualDevice


from .capabilities import BrightnessControl


class VirtualLight(VirtualDevice, BrightnessControl):
    def __init__(self, device_id: str, name: str):
        super().__init__(device_id, name)
        self._brightness = 100

    def set_brightness(self, brightness: int) -> None:
        self._require_online()
        self._validate_percentage(brightness)
        self._brightness = brightness

    def status(self) -> dict:
        return {**super().status(), "brightness": self._brightness}
