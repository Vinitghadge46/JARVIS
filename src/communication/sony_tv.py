"""Explicit Sony TV operations expressed in the documented device protocols."""

from dataclasses import dataclass

from .errors import InvalidResponse
from .ircc import SonyIRCCClient, VOLUME_COMMANDS, validate_ircc_code
from .json_rpc import SonyJsonRpcClient


_KNOWN_MODEL = "KDL-50W800D"
_AUDIO_OUTPUTS = {"audioSystem": "external audio system", "speaker": "TV speakers"}


class UnsupportedTVOperation(ValueError):
    """A requested operation is absent from the TV's advertised capabilities."""


@dataclass(frozen=True)
class AudioInformation:
    """Reported output and mute indicator. No external volume is inferred."""

    output: str
    muted: bool | None


def _single_record(result: list) -> dict:
    """Return the sole object from a single-record Sony RPC result."""
    if len(result) != 1 or type(result[0]) is not dict:
        raise InvalidResponse("Invalid TV information response")
    return result[0]


def _record_array(result: list) -> list[dict]:
    """Return the Sony one-element result array's nested record list."""
    if (len(result) != 1 or type(result[0]) is not list
            or any(type(record) is not dict for record in result[0])):
        raise InvalidResponse("Invalid TV audio response")
    return result[0]


class SonyTVController:
    """Compose RPC reads and explicit manual actions without state or retries."""

    def __init__(self, rpc: SonyJsonRpcClient, ircc: SonyIRCCClient):
        self._rpc = rpc
        self._ircc = ircc

    def system_information(self) -> str:
        """Return a recognized model label without exposing raw identifiers."""
        result = self._rpc.call("system", "getSystemInformation")
        model = _single_record(result).get("model")
        if type(model) is not str or not model.strip():
            raise InvalidResponse("Invalid TV model field")
        return _KNOWN_MODEL if model == _KNOWN_MODEL else "unrecognized model"

    def power_status(self) -> str:
        """Read the TV's reported power state."""
        result = self._rpc.call("system", "getPowerStatus")
        state = _single_record(result).get("status")
        if type(state) is not str or state not in ("active", "standby"):
            raise InvalidResponse("Invalid TV power status")
        return state

    def audio_information(self) -> AudioInformation:
        """Read output mode and reconcile the TV's speaker/headphone mute flags."""
        settings = self._rpc.call(
            "audio", "getSoundSettings", [{"target": "outputTerminal"}], version="1.1"
        )
        output_records = [
            record for record in _record_array(settings)
            if record.get("target") == "outputTerminal"
        ]
        if len(output_records) != 1:
            raise InvalidResponse("Invalid TV audio output response")
        output = output_records[0].get("currentValue")
        if type(output) is not str or not output:
            raise InvalidResponse("Invalid TV audio output field")

        flags = {}
        for record in _record_array(self._rpc.call("audio", "getVolumeInformation")):
            target = record.get("target")
            if target in ("speaker", "headphone"):
                muted = record.get("mute")
                if target in flags or type(muted) is not bool:
                    raise InvalidResponse("Invalid TV mute indicator")
                flags[target] = muted
        mute_values = set(flags.values())
        muted = next(iter(mute_values)) if len(mute_values) == 1 else None
        return AudioInformation(_AUDIO_OUTPUTS.get(output, "unrecognized output"), muted)

    def _volume_codes(self) -> dict[str, str]:
        """Resolve only the two supported commands from Sony's remote catalog."""
        result = self._rpc.call("system", "getRemoteControllerInfo")
        if len(result) != 2 or type(result[0]) is not dict or type(result[1]) is not list:
            raise InvalidResponse("Invalid TV remote capability response")
        codes = {}
        for record in result[1]:
            if type(record) is not dict or type(record.get("name")) is not str:
                raise InvalidResponse("Invalid TV remote capability record")
            name = record["name"]
            if name in VOLUME_COMMANDS:
                if name in codes:
                    raise InvalidResponse("Duplicate TV remote capability")
                try:
                    codes[name] = validate_ircc_code(record.get("value"))
                except ValueError:
                    raise InvalidResponse("Invalid TV volume command code") from None
        if len(codes) == 2 and codes["VolumeDown"] == codes["VolumeUp"]:
            raise InvalidResponse("Ambiguous TV volume command codes")
        return codes

    def remote_capabilities(self) -> tuple[str, ...]:
        """Return the advertised supported names without exposing their codes."""
        codes = self._volume_codes()
        return tuple(command for command in VOLUME_COMMANDS if command in codes)

    def set_power(self, enabled: bool) -> None:
        """Send a power request once and validate Sony's empty acknowledgement."""
        if type(enabled) is not bool:
            raise ValueError("Invalid TV power setting")
        result = self._rpc.call("system", "setPowerStatus", [{"status": enabled}])
        if result:
            raise InvalidResponse("Invalid TV power acknowledgement")

    def set_muted(self, muted: bool) -> None:
        """Send a mute request once and validate Sony's numeric acknowledgement."""
        if type(muted) is not bool:
            raise ValueError("Invalid TV mute setting")
        result = self._rpc.call("audio", "setAudioMute", [{"status": muted}])
        if len(result) != 1 or type(result[0]) is not int or result[0] != 0:
            raise InvalidResponse("Invalid TV mute acknowledgement")

    def change_volume(self, direction: str) -> None:
        """Send a single relative adjustment after validating remote discovery."""
        if type(direction) is not str or direction not in ("down", "up"):
            raise ValueError("Unsupported TV volume direction")
        command = {"down": "VolumeDown", "up": "VolumeUp"}[direction]
        codes = self._volume_codes()
        if command not in codes:
            raise UnsupportedTVOperation("TV does not advertise this volume command")
        self._ircc.send(command, codes[command])
