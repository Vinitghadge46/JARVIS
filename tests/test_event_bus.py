import unittest
from dataclasses import FrozenInstanceError
from src.core.event_bus import Event, EventBus


class EventBusTests(unittest.TestCase):
    def test_order_and_topic_filter(self):
        bus = EventBus()
        received = []
        bus.subscribe("command.completed", lambda e: received.append(1))
        bus.subscribe("device.changed", lambda e: received.append(2))
        bus.subscribe("command.completed", lambda e: received.append(3))
        self.assertEqual(bus.publish(Event("command.completed", "power", True)), 0)
        self.assertEqual(received, [1, 3])

    def test_duplicate_and_unsubscribe(self):
        bus = EventBus()
        received = []
        handler = received.append
        bus.subscribe("test", handler)
        bus.subscribe("test", handler)
        event = Event("test", "power", True)
        bus.publish(event)
        bus.unsubscribe("test", handler)
        bus.publish(event)
        self.assertEqual(received, [event])

    def test_failure_isolation(self):
        bus = EventBus()
        received = []
        def broken(event):
            raise ValueError("private detail")
        bus.subscribe("test", broken)
        bus.subscribe("test", received.append)
        event = Event("test", "power", True)
        self.assertEqual(bus.publish(event), 1)
        self.assertEqual(received, [event])

    def test_nested_publish_rejected(self):
        bus = EventBus()
        bus.subscribe("test", bus.publish)
        self.assertEqual(bus.publish(Event("test", "power", True)), 1)

    def test_immutable_event(self):
        event = Event("test", "power", True)
        with self.assertRaises(FrozenInstanceError):
            event.ok = False

    def test_subscription_snapshot(self):
        bus = EventBus()
        received = []
        def first(event):
            bus.unsubscribe("test", second)
        def second(event):
            received.append(event)
        bus.subscribe("test", first)
        bus.subscribe("test", second)
        event = Event("test", "power", True)
        bus.publish(event)
        bus.publish(event)
        self.assertEqual(received, [event])
