"""Immutable, process-local observations; never infer hardware state."""
from dataclasses import dataclass
from enum import Enum
from math import isfinite


class StateQuality(str, Enum):
    UNKNOWN = "unknown"
    OBSERVED = "observed"
    STALE = "stale"
    UNSUPPORTED = "unsupported"


def _time(value):
    if type(value) not in (int, float) or value < 0 or not isfinite(value):
        raise ValueError("Expected finite nonnegative monotonic time")
    return value


@dataclass(frozen=True)
class Observation:
    """One scalar observation and its process-local monotonic timestamp."""

    quality: StateQuality = StateQuality.UNKNOWN
    value: bool | int | str | None = None
    observed_at: float | None = None

    def __post_init__(self):
        if not isinstance(self.quality, StateQuality):
            raise ValueError("Invalid observation quality")
        if self.quality in (StateQuality.UNKNOWN, StateQuality.UNSUPPORTED):
            if self.value is not None or self.observed_at is not None:
                raise ValueError("Unobserved fields cannot carry a value or time")
        else:
            if type(self.value) not in (bool, int, str):
                raise ValueError("Expected an observed scalar value")
            _time(self.observed_at)

    @classmethod
    def observed(cls, value, now):
        return cls(StateQuality.OBSERVED, value, now)

    def invalidate(self):
        """Keep the last observation, but do not present it as current."""
        if self.quality is StateQuality.OBSERVED:
            return Observation(StateQuality.STALE, self.value, self.observed_at)
        return self

    def at(self, now, max_age):
        """Evaluate freshness without mutating the observation or reading hardware."""
        now, max_age = _time(now), _time(max_age)
        if self.observed_at is not None and now < self.observed_at:
            raise ValueError("Observation time is in the future")
        if self.quality is StateQuality.OBSERVED and now - self.observed_at >= max_age:
            return self.invalidate()
        return self

    def snapshot(self, now, max_age):
        """Return JSON-compatible state; stale values are explicitly last known."""
        observation = self.at(now, max_age)
        return {
            "quality": observation.quality.value,
            "value": observation.value if observation.quality is StateQuality.OBSERVED else None,
            "last_known": observation.value if observation.quality is StateQuality.STALE else None,
        }
