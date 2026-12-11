"""Validated metadata for a durable virtual operation, without raw commands."""
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid4

from src.core.audit import valid_id
from src.core.permissions import CommandOrigin, DEVICE_ACTIONS


@dataclass(frozen=True)
class OperationIntent:
    operation_id: str
    started_at: str
    device_id: str
    origin: str
    action: str
    correlation_id: str

    @classmethod
    def create(cls, mutation, origin, correlation_id):
        return cls(uuid4().hex, datetime.now(timezone.utc).isoformat(),
                   mutation.device_id, origin.value, mutation.action, correlation_id)

    @classmethod
    def restore(cls, operation_id, started_at, device_id, origin, action, status, finished_at, correlation_id):
        if not isinstance(operation_id, str) or UUID(operation_id).hex != operation_id:
            raise ValueError("Invalid operation ID")
        if not valid_id(correlation_id):
            raise ValueError("Invalid operation correlation")
        _check_utc(started_at)
        if (not isinstance(device_id, str) or not device_id.strip()
                or origin not in {item.value for item in CommandOrigin}
                or action not in DEVICE_ACTIONS | {"relative_volume"}
                or (action == "relative_volume" and origin != CommandOrigin.MANUAL.value)):
            raise ValueError("Invalid virtual operation scope")
        if status == "pending":
            if finished_at is not None:
                raise ValueError("Pending operation has a completion timestamp")
        elif status in ("verified", "failed", "recovered"):
            _check_utc(finished_at)
        else:
            raise ValueError("Invalid operation status")
        return cls(operation_id, started_at, device_id, origin, action, correlation_id)


def _check_utc(value):
    if not isinstance(value, str):
        raise ValueError("Invalid operation timestamp")
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is not timezone.utc or instant.isoformat() != value:
        raise ValueError("Invalid operation timestamp")
