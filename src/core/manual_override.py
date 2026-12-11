"""Persisted virtual property protection with monotonic in-process deadlines."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from src.core.conflict_resolver import ConflictDisposition


OVERRIDE_FIELDS = frozenset({"powered", "muted", "volume", "brightness"})
MAX_OVERRIDE_SECONDS = 3600


@dataclass(frozen=True)
class ManualOverride:
    device_id: str
    field: str
    started_at: datetime
    seconds: int

    @property
    def key(self):
        return self.device_id, self.field

    @property
    def expires_at(self):
        return self.started_at + timedelta(seconds=self.seconds)

    @classmethod
    def restore(cls, device_id, field, stamp, seconds):
        """Validate a stored UTC start and bounded duration before enabling automation."""
        if (not isinstance(device_id, str) or not device_id or field not in OVERRIDE_FIELDS
                or type(seconds) is not int or not 1 <= seconds <= MAX_OVERRIDE_SECONDS
                or not isinstance(stamp, str)):
            raise ValueError("Invalid stored override")
        started_at = datetime.fromisoformat(stamp)
        if started_at.tzinfo is not timezone.utc or started_at.isoformat() != stamp:
            raise ValueError("Invalid stored override timestamp")
        override = cls(device_id, field, started_at, seconds)
        try:
            override.expires_at
        except OverflowError as error:
            raise ValueError("Invalid stored override expiration") from error
        return override


@dataclass(frozen=True)
class OverrideEvent:
    override: ManualOverride
    kind: str
    timestamp: datetime


class ManualOverrides:
    def __init__(self, store, resolve_key, wall_clock, monotonic):
        self.store = store
        self.wall_clock = wall_clock
        self.monotonic = monotonic
        self._active = {}
        rows = store.load_overrides()
        if rows:
            now = self.utc_now()
            tick = monotonic()
            for row in rows:
                override = ManualOverride.restore(*row)
                if resolve_key(*override.key) != override.key:
                    raise ValueError("Invalid stored override scope")
                remaining = min(override.seconds, (override.expires_at - now).total_seconds())
                self._active[override.key] = override, tick + max(0, remaining)
            self.expire()

    def utc_now(self):
        value = self.wall_clock()
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError("Override clock requires a timezone-aware datetime")
        return value.astimezone(timezone.utc)

    def activation(self, mutation, seconds):
        tick = self.monotonic()
        now = self.utc_now()
        override = ManualOverride(*mutation.property_key, now, seconds)
        try:
            override.expires_at
        except OverflowError as error:
            raise ValueError("Clock cannot represent the override expiration") from error
        return OverrideEvent(override, "activated", now), tick + seconds

    def committed_activation(self, event, deadline):
        self._active[event.override.key] = event.override, deadline

    def cancellation(self, key):
        entry = self._active.get(key)
        if entry is not None:
            return OverrideEvent(entry[0], "cancelled", self.utc_now())
        return None

    def committed_cancellation(self, event):
        del self._active[event.override.key]

    def verify_storage(self):
        """Check that active protection still matches the committed rows."""
        expected = sorted((*override.key, override.started_at.isoformat(), override.seconds)
                          for override, _ in self._active.values())
        if self.store.load_overrides() != expected:
            raise ValueError("Current overrides do not match committed rows")

    def expire(self, correlation_id=None, origin="system"):
        tick = self.monotonic()
        expired = [override for override, deadline in self._active.values() if tick >= deadline]
        if expired:
            now = self.utc_now()
            events = [OverrideEvent(override, "expired", now) for override in expired]
            self.store.record_override_events(events, correlation_id, origin)
            for event in events:
                self.committed_cancellation(event)

    def check(self, mutation, current):
        if mutation.property_key in self._active:
            if (mutation.action != "relative_volume" and type(mutation.value) is type(current)
                    and mutation.value == current):
                return ConflictDisposition.COALESCED
            return ConflictDisposition.OVERRIDE_SUPPRESSED
        return None
