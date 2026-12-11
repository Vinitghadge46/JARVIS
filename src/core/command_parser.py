"""Translate a small, explicit text grammar into immutable commands."""
from dataclasses import dataclass
import re

from src.core.manual_override import MAX_OVERRIDE_SECONDS, OVERRIDE_FIELDS
from src.core.permissions import DEVICE_ACTIONS


class CommandSyntaxError(ValueError):
    """Input does not match the supported command grammar."""


@dataclass(frozen=True)
class Command:
    action: str
    target: str | None = None
    value: bool | int | str | None = None


@dataclass(frozen=True)
class OverrideActivation:
    command: Command
    seconds: int


@dataclass(frozen=True)
class OverrideCancellation:
    target: str
    field: str


def parse_persistent_command(text):
    """Parse virtual persistent commands, including explicit override controls."""
    if not isinstance(text, str) or len(text) > 256:
        return parse_command(text)
    words = text.lower().split()
    if words[:1] == ["override"]:
        if (len(words) < 3 or not re.fullmatch(r"[1-9][0-9]{0,3}", words[1])
                or not 1 <= int(words[1]) <= MAX_OVERRIDE_SECONDS):
            raise CommandSyntaxError("Override duration must be 1 to 3600 whole seconds")
        command = parse_command(" ".join(words[2:]))
        if command.action not in DEVICE_ACTIONS:
            raise CommandSyntaxError("Override requires an absolute device write")
        return OverrideActivation(command, int(words[1]))
    if words[:2] == ["cancel", "override"]:
        if len(words) != 4 or words[3] not in OVERRIDE_FIELDS:
            raise CommandSyntaxError("Use cancel override <device> <powered|muted|volume|brightness>")
        return OverrideCancellation(words[2], words[3])
    if len(words) == 3 and words[:2] == ["recover", "virtual"]:
        return Command("recover_virtual", words[2])
    return parse_command(text)


def parse_command(text: str) -> Command:
    """Parse one command without accessing or changing any device."""
    if not isinstance(text, str) or len(text) > 256:
        raise CommandSyntaxError("Expected a command of at most 256 characters")
    words = text.lower().split()
    if len(words) == 1 and words[0] in ("help", "list", "exit"):
        return Command(words[0])
    if len(words) == 2:
        action, target = words
        if action in ("status", "recover"):
            return Command(action, target)
        if action in ("mute", "unmute"):
            return Command("mute", target, action == "mute")
    if len(words) == 3 and words[0] == "turn" and words[1] in ("on", "off"):
        return Command("power", words[2], words[1] == "on")
    if len(words) == 3 and words[0] == "volume" and words[1] in ("up", "down"):
        return Command("relative_volume", words[2], words[1])
    if len(words) == 4 and words[0] == "set":
        _, target, action, raw = words
        if action in ("volume", "brightness"):
            if not re.fullmatch(r"[+-]?[0-9]+", raw):
                raise CommandSyntaxError("Expected an integer from 0 to 100")
            value = int(raw)
            if not 0 <= value <= 100:
                raise CommandSyntaxError("Expected an integer from 0 to 100")
            return Command(action, target, value)
    raise CommandSyntaxError("Unsupported command; type help")
