import json
import unittest
from dataclasses import FrozenInstanceError

from src.devices.device_state import Observation, StateQuality
from src.core.command_outcome import CommandOutcome
from src.core.command_dispatcher import CommandResult


class ObservationTests(unittest.TestCase):
    def test_unknown_and_unsupported(self):
        for quality in (StateQuality.UNKNOWN, StateQuality.UNSUPPORTED):
            state = Observation(quality)
            self.assertEqual(state.snapshot(10, 5),
                             {"quality": quality.value, "value": None, "last_known": None})

    def test_observed_false_and_zero(self):
        for value in (False, 0, "active"):
            state = Observation.observed(value, 10)
            self.assertIs(state.snapshot(11, 5)["value"], value)

    def test_freshness_boundary(self):
        state = Observation.observed(True, 10)
        self.assertIs(state.at(14.99, 5).quality, StateQuality.OBSERVED)
        self.assertIs(state.at(15, 5).quality, StateQuality.STALE)
        self.assertIs(state.quality, StateQuality.OBSERVED)

    def test_invalidation_and_last_known(self):
        state = Observation.observed(False, 10).invalidate()
        self.assertEqual(state.snapshot(11, 5),
                         {"quality": "stale", "value": None, "last_known": False})
        self.assertIs(state.invalidate(), state)
        self.assertIs(state.at(11, 100), state)

    def test_unobserved_invalidation(self):
        for quality in (StateQuality.UNKNOWN, StateQuality.UNSUPPORTED):
            state = Observation(quality)
            self.assertIs(state.invalidate(), state)

    def test_invalid_observations(self):
        for args in (("observed", True, 1), (StateQuality.UNKNOWN, False, None),
                     (StateQuality.UNSUPPORTED, None, 1),
                     (StateQuality.OBSERVED, None, 1),
                     (StateQuality.OBSERVED, [], 1),
                     (StateQuality.STALE, True, None)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                Observation(*args)

    def test_invalid_time(self):
        for value in (True, -1, float("nan"), float("inf"), None, "10"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Observation.observed(True, value)
        state = Observation.observed(True, 10)
        for now, age in ((9, 5), (10, -1), (10, float("nan"))):
            with self.assertRaises(ValueError):
                state.at(now, age)

    def test_immutable_and_json_compatible(self):
        state = Observation.observed(0, 10)
        with self.assertRaises(FrozenInstanceError):
            state.value = 1
        self.assertEqual(json.loads(json.dumps(state.snapshot(11, 5)))["value"], 0)


class OutcomeTests(unittest.TestCase):
    def test_legacy_results(self):
        self.assertIs(CommandResult(True, "ok").outcome, CommandOutcome.VERIFIED)
        self.assertIs(CommandResult(False, "error").outcome, CommandOutcome.REJECTED)
        self.assertTrue(CommandResult(True, "exit", True).should_exit)

    def test_explicit_outcomes(self):
        for outcome in CommandOutcome:
            ok = outcome in (CommandOutcome.VERIFIED, CommandOutcome.ACKNOWLEDGED)
            self.assertIs(CommandResult(ok, "message", outcome=outcome).outcome, outcome)
            with self.assertRaises(ValueError):
                CommandResult(not ok, "message", outcome=outcome)

    def test_invalid_result_flags_and_outcome(self):
        for args in ((1, "message"), (True, "message", 1),
                     (True, "message", False, "verified")):
            with self.assertRaises(ValueError):
                CommandResult(*args)
