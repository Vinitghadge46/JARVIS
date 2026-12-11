"""Synchronous, single-threaded notifications for local JARVIS modules."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable


@dataclass(frozen=True)
class Event:
    topic: str
    action: str
    ok: bool
    device_id: str | None = None
    changes: tuple[tuple[str, bool | int, bool | int], ...] = ()
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    origin: str = "unknown"
    operation_id: str | None = None
    correlation_id: str | None = None


class EventBus:
    """Deliver events in subscription order; isolate ordinary handler failures."""

    def __init__(self):
        self._handlers: dict[str, list[Callable[[Event], None]]] = {}
        self._publishing = False

    def subscribe(self, topic: str, handler: Callable[[Event], None]) -> None:
        if not topic or not callable(handler):
            raise ValueError("Expected a topic and callable handler")
        handlers = self._handlers.setdefault(topic, [])
        if handler not in handlers:
            handlers.append(handler)

    def unsubscribe(self, topic: str, handler: Callable[[Event], None]) -> None:
        handlers = self._handlers.get(topic, [])
        if handler in handlers:
            handlers.remove(handler)

    def publish(self, event: Event) -> int:
        """Return failed handler count; nested publication is not supported."""
        if self._publishing:
            raise RuntimeError("Nested event publication is not supported")
        self._publishing = True
        failures = 0
        try:
            for handler in tuple(self._handlers.get(event.topic, ())):
                try:
                    handler(event)
                except Exception:
                    # Do not expose arbitrary subscriber exception text.
                    failures += 1
        finally:
            self._publishing = False
        return failures
