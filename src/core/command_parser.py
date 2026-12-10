"""Translate a small, explicit text grammar into immutable commands."""
from dataclasses import dataclass
import re


class CommandSyntaxError(ValueError):
    """Input does not match the supported command grammar."""


@dataclass(frozen=True)
class Command:
    action: str
    target: str | None = None
    value: bool | int | str | None = None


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
