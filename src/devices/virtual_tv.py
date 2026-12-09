"""In-memory television simulator."""
from .base_device import VirtualDevice


from .capabilities import AbsoluteVolumeControl, MuteControl


class VirtualTV(VirtualDevice, AbsoluteVolumeControl, MuteControl):
    def __init__(self, device_id: str, name: str):
        super().__init__(device_id, name)
        self._volume = 20
        self._muted = False

    def set_volume(self, volume: int) -> None:
        self._require_online()
        self._validate_percentage(volume)
        self._volume = volume

    def set_muted(self, muted: bool) -> None:
        self._require_online()
        if type(muted) is not bool:
            raise ValueError("Mute must be a boolean")
        self._muted = muted

    def status(self) -> dict:
        return {**super().status(), "volume": self._volume,
                "muted": self._muted}
