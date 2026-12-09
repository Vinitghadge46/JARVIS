"""Physical Sony adapter for supervised local control."""
from math import isfinite
from time import monotonic

from src.communication.errors import InvalidResponse, ProtocolError, TransportError
from src.communication.sony_tv import UnsupportedTVOperation, AudioInformation
from src.core.command_outcome import CommandOutcome
from src.core.hardware_recovery import RecoveryError, HardwareRecoveryStore
from .base_device import BaseDevice
from .capabilities import MuteControl, RelativeVolumeControl, PhysicalStateReader
from .device_state import Observation, StateQuality


class SonyTVDevice(BaseDevice, MuteControl, RelativeVolumeControl, PhysicalStateReader):
    """Cache TV-reported state; never infer external audio volume."""

    def __init__(self, device_id, name, controller, *, clock=monotonic, max_age=10, recovery_store=None):
        super().__init__(device_id, name)
        if (type(max_age) not in (int, float) or not 0 < max_age <= 3600
                or not isfinite(max_age) or not callable(clock)):
            raise ValueError("Invalid observation configuration")
        self._controller = controller
        self._clock = clock
        self._max_age = max_age
        self._fields = {key: Observation() for key in
                        ("online", "powered", "muted", "audio_output")}
        self._fields["volume"] = Observation(StateQuality.UNSUPPORTED)
        self._uncertain = False
        if recovery_store is not None and not isinstance(recovery_store, HardwareRecoveryStore):
            raise ValueError('Invalid hardware recovery store')
        self._recovery_store = recovery_store

    def status(self):
        now = self._clock()
        fields = {key: value.snapshot(now, self._max_age)
                  for key, value in self._fields.items()}
        return {"device_id": self.device_id, "name": self.name,
                "kind": "physical", "observations": fields,
                "mutation_blocked": self._uncertain or self._recovery_store is None or self._recovery_store.blocked(),
                **{key: field["value"] for key, field in fields.items()}}

    def _invalidate(self):
        self._fields = {key: value.invalidate()
                        for key, value in self._fields.items()}

    def _observe(self, key, value):
        self._fields[key] = Observation.observed(value, self._clock())

    def _read_power(self):
        state = self._controller.power_status()
        if type(state) is not str or state not in ("active", "standby"):
            raise InvalidResponse("Invalid reported power")
        self._observe("powered", state == "active")
        self._observe("online", True)
        return state == "active"

    def _read_audio(self):
        audio = self._controller.audio_information()
        if (not isinstance(audio, AudioInformation) or type(audio.output) is not str or audio.output not in
                ("external audio system", "TV speakers", "unrecognized output")
                or (audio.muted is not None and type(audio.muted) is not bool)):
            raise InvalidResponse("Invalid reported audio")
        self._observe("audio_output", audio.output)
        if audio.muted is None:
            self._fields["muted"] = self._fields["muted"].invalidate()
        else:
            self._observe("muted", audio.muted)
        self._observe("online", True)
        return audio.muted

    def refresh_status(self):
        """Explicit read only; failed refresh never claims current state."""
        self._invalidate()
        try:
            self._read_power()
            self._read_audio()
        except (TransportError, ProtocolError):
            self._invalidate()
            raise
        return self.status()

    def _mutate(self, operation, value, readback=None):
        store = self._recovery_store
        if store is None:
            return CommandOutcome.REJECTED
        attempted = False
        try:
            with store.guard():
                if self._uncertain or store.blocked():
                    return CommandOutcome.REJECTED
                store.mark_pending()
                attempted = True
                outcome = self._perform_mutation(operation, value, readback)
                if not self._uncertain and outcome is not CommandOutcome.UNKNOWN:
                    store.clear()
                return outcome
        except KeyboardInterrupt:
            if attempted:
                self._uncertain = True
            raise
        except RecoveryError:
            self._uncertain = True
            return CommandOutcome.UNKNOWN if attempted else CommandOutcome.REJECTED

    def recover(self, confirm):
        """Refresh and require operator inspection; never replay an operation."""
        store = self._recovery_store
        if store is None:
            return False
        try:
            with store.guard():
                if not self._uncertain and not store.blocked():
                    return False
                snapshot = self.refresh_status()
                if (snapshot['online'] is not True or type(snapshot['powered']) is not bool
                        or type(snapshot['muted']) is not bool
                        or snapshot['audio_output'] not in ('external audio system', 'TV speakers')):
                    return False
                if not callable(confirm) or confirm(snapshot) is not True:
                    return False
                current = self.status()
                if any(current[key] is None or current[key] != snapshot[key]
                       for key in ('online', 'powered', 'muted', 'audio_output')):
                    return False
                store.clear()
                self._uncertain = False
                return True
        except (RecoveryError, TransportError, ProtocolError):
            return False

    def _perform_mutation(self, operation, value, readback=None):
        if self._uncertain:
            return CommandOutcome.REJECTED
        self._invalidate()
        try:
            operation(value)
        except UnsupportedTVOperation:
            return CommandOutcome.REJECTED
        except KeyboardInterrupt:
            self._uncertain = True
            raise
        except Exception:
            self._uncertain = True
            return CommandOutcome.UNKNOWN
        if readback is None:
            return CommandOutcome.ACKNOWLEDGED
        try:
            observed = readback()
        except KeyboardInterrupt:
            self._invalidate()
            self._uncertain = True
            raise
        except Exception:
            self._invalidate()
            self._uncertain = True
            return CommandOutcome.ACKNOWLEDGED
        if observed is value:
            return CommandOutcome.VERIFIED
        self._uncertain = True
        return CommandOutcome.ACKNOWLEDGED

    def set_power(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Power must be a boolean")
        return self._mutate(self._controller.set_power, enabled, self._read_power)

    def set_muted(self, muted):
        if type(muted) is not bool:
            raise ValueError("Mute must be a boolean")
        return self._mutate(self._controller.set_muted, muted, self._read_audio)

    def change_volume(self, direction):
        if type(direction) is not str or direction not in ("up", "down"):
            raise ValueError("Expected up or down")
        return self._mutate(self._controller.change_volume, direction)
