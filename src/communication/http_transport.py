"""Bounded direct HTTP POST transport for trusted private IPv4 devices."""

import http.client
import ipaddress
import math
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from .errors import (
    AuthenticationError, HTTPStatusError, NetworkError,
    ResponseTooLarge, TransportTimeout,
)

_PRIVATE_NETWORKS = tuple(ipaddress.IPv4Network(network) for network in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
))
_MAX_BYTES = 1024 * 1024


def validate_host(host: str) -> str:
    """Accept only literal RFC 1918 IPv4 addresses, not URLs or names."""
    if not isinstance(host, str):
        raise ValueError("Invalid local device address")
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        raise ValueError("Invalid local device address") from None
    if not any(address in network for network in _PRIVATE_NETWORKS):
        raise ValueError("Device address must be private IPv4")
    return str(address)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward a request or its credentials to a redirect target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class HTTPResponse:
    """Successful HTTP status and raw body; protocol validation is separate."""

    status: int
    body: bytes


class HTTPTransport:
    """Send one POST per call; callers must treat failures as uncertain."""

    def __init__(self, host: str, psk: str, *, timeout: float = 5,
                 max_response_bytes: int = _MAX_BYTES):
        self._host = validate_host(host)
        if (not isinstance(psk, str) or not 1 <= len(psk) <= 128
                or any(not 33 <= ord(char) <= 126 for char in psk)):
            raise ValueError("Invalid device authentication key")
        if (type(timeout) not in (int, float) or not 0.1 <= timeout <= 30
                or not math.isfinite(timeout)):
            raise ValueError("Invalid network timeout")
        if (type(max_response_bytes) is not int
                or not 1 <= max_response_bytes <= _MAX_BYTES):
            raise ValueError("Invalid response byte limit")
        self._psk = psk
        self._timeout = timeout
        self._max_response_bytes = max_response_bytes
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        )

    def post(self, path: str, body: bytes, *, content_type: str,
             soap_action: str | None = None) -> HTTPResponse:
        """POST bytes to a simple absolute path on the configured host."""
        if (not isinstance(path, str) or len(path) > 128
                or not re.fullmatch(r"/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", path)):
            raise ValueError("Invalid device endpoint")
        if type(body) is not bytes or len(body) > _MAX_BYTES:
            raise ValueError("Invalid request body")
        if content_type not in ("application/json", "text/xml; charset=UTF-8"):
            raise ValueError("Unsupported content type")
        headers = {"Content-Type": content_type, "X-Auth-PSK": self._psk}
        if soap_action is not None:
            if (not isinstance(soap_action, str) or not 1 <= len(soap_action) <= 256
                    or any(not 33 <= ord(char) <= 126 for char in soap_action)):
                raise ValueError("Invalid SOAP action")
            headers["SOAPACTION"] = soap_action
        request = urllib.request.Request(
            f"http://{self._host}{path}", data=body, headers=headers, method="POST"
        )
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                status = response.status
                if status != 200:
                    self._reject_status(status)
                lengths = response.headers.get_all("Content-Length") or []
                encodings = response.headers.get_all("Transfer-Encoding") or []
                if lengths and encodings or len(lengths) > 1:
                    raise NetworkError("Invalid device response framing")
                if encodings and encodings != ["chunked"]:
                    raise NetworkError("Unsupported device response framing")
                expected = None
                if lengths:
                    if not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
                        raise NetworkError("Invalid device response length")
                    expected = int(lengths[0])
                    if expected > self._max_response_bytes:
                        raise ResponseTooLarge("Device response exceeds byte limit")
                data = response.read(self._max_response_bytes + 1)
                if len(data) > self._max_response_bytes:
                    raise ResponseTooLarge("Device response exceeds byte limit")
                if expected is not None and len(data) != expected:
                    raise NetworkError("Incomplete device response")
                return HTTPResponse(status, data)
        except urllib.error.HTTPError as error:
            status = error.code
            error.close()
            self._reject_status(status)
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise TransportTimeout("Device request timed out") from None
            raise NetworkError("Device communication failed") from None
        except TimeoutError:
            raise TransportTimeout("Device request timed out") from None
        except (OSError, http.client.HTTPException):
            raise NetworkError("Device communication failed") from None

    @staticmethod
    def _reject_status(status: int):
        """Map HTTP access rejection separately from other statuses."""
        if status in (401, 403):
            raise AuthenticationError("Device access rejected") from None
        raise HTTPStatusError(status) from None
