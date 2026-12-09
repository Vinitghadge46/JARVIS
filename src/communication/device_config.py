"""Load the local Sony TV settings without making network requests."""

import json
from dataclasses import dataclass, field
from pathlib import Path

from .http_transport import HTTPTransport, validate_host


DEFAULT_TV_CONFIG = Path(__file__).resolve().parents[2] / "config/local/tv.json"
_MAX_CONFIG_BYTES = 4096
_REQUIRED_FIELDS = {"host", "psk"}
_ALLOWED_FIELDS = _REQUIRED_FIELDS | {"timeout"}


class DeviceConfigError(ValueError):
    """Invalid, missing or unreadable local TV configuration."""


@dataclass(frozen=True)
class TVSettings:
    """Connection settings. Only the timeout appears in the representation."""

    host: str = field(repr=False)
    psk: str = field(repr=False)
    timeout: float = 5.0

    def create_transport(self) -> HTTPTransport:
        """Construct the existing direct LAN transport without sending a request."""
        return HTTPTransport(self.host, self.psk, timeout=self.timeout)


def _unique_object(pairs):
    """Reject duplicate fields even if they have the same value."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate configuration field")
        result[key] = value
    return result


def _read_config(path: Path) -> bytes:
    """Read at most one byte beyond the configuration size limit."""
    try:
        with path.open("rb") as stream:
            return stream.read(_MAX_CONFIG_BYTES + 1)
    except FileNotFoundError:
        message = "Local TV configuration is missing"
    except OSError:
        message = "Local TV configuration could not be read"
    raise DeviceConfigError(message)


def _parse_config(raw: bytes) -> dict:
    """Return a strictly shaped JSON object or a sanitized error."""
    if len(raw) > _MAX_CONFIG_BYTES:
        raise DeviceConfigError("Local TV configuration exceeds the size limit")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        document = None
    if (type(document) is not dict or not _REQUIRED_FIELDS <= document.keys()
            or not document.keys() <= _ALLOWED_FIELDS):
        raise DeviceConfigError("Invalid local TV configuration fields or JSON")
    return document


def load_tv_settings(path: Path = DEFAULT_TV_CONFIG) -> TVSettings:
    """Validate a private JSON file and return settings without opening a socket."""
    document = _parse_config(_read_config(path))
    try:
        host = validate_host(document["host"])
    except ValueError:
        host = None
    if host is None:
        raise DeviceConfigError("Invalid local TV address")
    psk = document["psk"]
    if (type(psk) is not str or not 1 <= len(psk) <= 128
            or psk == "REPLACE_WITH_TV_PSK"
            or any(not 33 <= ord(character) <= 126 for character in psk)):
        raise DeviceConfigError("Invalid local TV authentication key")
    timeout = document.get("timeout", 5)
    if type(timeout) not in (int, float) or not 0.1 <= timeout <= 30:
        raise DeviceConfigError("Invalid local TV network timeout")
    return TVSettings(host, psk, float(timeout))
