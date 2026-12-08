"""Synchronous Sony JSON-RPC envelope handling for trusted callers."""

import json
import math
import re

from .errors import InvalidResponse, RPCError
from .http_transport import HTTPResponse

_SERVICES = ("system", "audio")
_VERSIONS = ("1.0", "1.1", "1.2")
_MAX_BYTES = 1024 * 1024


def _unique_object(pairs):
    """Reject duplicate keys at every object nesting level."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    """Reject nonstandard JSON numeric constants."""
    raise ValueError("Nonstandard JSON number")


def _finite_float(value):
    """Reject numbers that overflow Python's finite float range."""
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Nonfinite JSON number")
    return number


def _validate_json_value(value, depth=0):
    """Require native JSON types, string keys and bounded nesting."""
    if depth > 64:
        raise ValueError("JSON nesting limit exceeded")
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for item in value:
            _validate_json_value(item, depth + 1)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("Invalid JSON object key")
            _validate_json_value(item, depth + 1)
        return
    raise ValueError("Invalid JSON value")


class SonyJsonRpcClient:
    """One synchronous RPC attempt per call; not an authorization boundary."""

    def __init__(self, transport):
        if not callable(getattr(transport, "post", None)):
            raise ValueError("Invalid RPC transport")
        self._transport = transport
        self._request_id = 0

    def _next_request_id(self):
        """Allocate a positive integer unique within this client."""
        self._request_id += 1
        return self._request_id

    @staticmethod
    def _build_request(service, method, params, version, request_id):
        """Validate request inputs and return UTF-8 JSON bytes."""
        if type(service) is not str or service not in _SERVICES:
            raise ValueError("Unsupported RPC service")
        if (type(method) is not str or len(method) > 64
                or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", method)):
            raise ValueError("Invalid RPC method")
        if type(version) is not str or version not in _VERSIONS:
            raise ValueError("Unsupported RPC version")
        if type(params) is not list:
            raise ValueError("RPC parameters must be a list")
        try:
            _validate_json_value(params)
            body = json.dumps(
                {"method": method, "params": params, "id": request_id,
                 "version": version}, allow_nan=False, ensure_ascii=False,
                separators=(",", ":")
            ).encode("utf-8")
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise ValueError("Invalid RPC parameters") from None
        if len(body) > _MAX_BYTES:
            raise ValueError("RPC request exceeds byte limit")
        return body

    @staticmethod
    def _validate_response_id(envelope, request_id):
        """Require an integer ID, excluding bool and numeric strings."""
        value = envelope.get("id")
        if type(value) is not int or value != request_id:
            raise InvalidResponse("RPC response ID mismatch")

    @classmethod
    def _parse_response(cls, response, request_id, method):
        """Validate the Sony envelope and return its result array."""
        if (not isinstance(response, HTTPResponse) or response.status != 200
                or type(response.body) is not bytes
                or len(response.body) > _MAX_BYTES):
            raise InvalidResponse("Invalid RPC HTTP response")
        try:
            envelope = json.loads(
                response.body.decode("utf-8"),
                object_pairs_hook=_unique_object,
                parse_constant=_reject_constant, parse_float=_finite_float
            )
            _validate_json_value(envelope)
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise InvalidResponse("Invalid RPC JSON response") from None
        if type(envelope) is not dict:
            raise InvalidResponse("Invalid RPC response envelope")
        cls._validate_response_id(envelope, request_id)
        fields = [key for key in ("result", "results", "error") if key in envelope]
        if len(fields) != 1 or set(envelope) != {"id", fields[0]}:
            raise InvalidResponse("Invalid RPC response envelope")
        field = fields[0]
        value = envelope[field]
        if field == "error":
            if (type(value) is not list or len(value) != 2
                    or type(value[0]) is not int or type(value[1]) is not str
                    or not -(2**31) <= value[0] < 2**31):
                raise InvalidResponse("Invalid RPC error envelope")
            raise RPCError(value[0])
        if field == "results" and method != "getMethodTypes":
            raise InvalidResponse("Unexpected plural RPC result")
        if type(value) is not list:
            raise InvalidResponse("Invalid RPC result array")
        return value

    def call(self, service: str, method: str, params: list | None = None,
             *, version: str = "1.0") -> list:
        """Send once and return a validated array, without interpreting state."""
        request_id = self._next_request_id()
        body = self._build_request(
            service, method, [] if params is None else params, version, request_id
        )
        response = self._transport.post(
            "/sony/" + service, body, content_type="application/json"
        )
        return self._parse_response(response, request_id, method)
