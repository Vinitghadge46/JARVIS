"""Optional device operations, independent of manufacturer and transport."""
from abc import ABC, abstractmethod


class MuteControl(ABC):
    @abstractmethod
    def set_muted(self, muted: bool) -> None:
        """Request a boolean mute setting."""


class AbsoluteVolumeControl(ABC):
    @abstractmethod
    def set_volume(self, volume: int) -> None:
        """Request an absolute volume from 0 to 100."""


class RelativeVolumeControl(ABC):
    @abstractmethod
    def change_volume(self, direction: str) -> None:
        """Request one adjustment, up or down."""


class BrightnessControl(ABC):
    @abstractmethod
    def set_brightness(self, brightness: int) -> None:
        """Request brightness from 0 to 100."""


class PhysicalStateReader(ABC):
    @abstractmethod
    def refresh_status(self) -> dict:
        """Explicitly read reported hardware state without mutation."""
