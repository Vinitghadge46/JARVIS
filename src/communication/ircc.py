"""Sony SOAP 1.1 client for one relative volume command per request."""

import base64
import re
from xml.etree import ElementTree

from .errors import InvalidResponse, ProtocolError
from .http_transport import HTTPResponse


_SOAP = "{http://schemas.xmlsoap.org/soap/envelope/}"
_SOAP_ENCODING = {_SOAP + "encodingStyle": "http://schemas.xmlsoap.org/soap/encoding/"}
_IRCC = "{urn:schemas-sony-com:service:IRCC:1}"
_SOAP_ACTION = '"urn:schemas-sony-com:service:IRCC:1#X_SendIRCC"'
_MAX_XML_BYTES = 16 * 1024
_XML_ENCODING = re.compile(r"""^\ufeff?<\?xml\s+[^?]*?\bencoding\s*=\s*(['"])([^'"]+)\1""")
VOLUME_COMMANDS = ("VolumeDown", "VolumeUp")


class IRCCFault(ProtocolError):
    """The TV returned a valid SOAP fault. Fault text stays private."""


class _IRCCXMLBuilder(ElementTree.TreeBuilder):
    """Reject DTDs, comments and processing instructions in this SOAP profile."""

    def doctype(self, name, public_id, system_id):
        raise InvalidResponse("Unexpected declaration in IRCC response")

    def comment(self, text):
        raise InvalidResponse("Unexpected comment in IRCC response")

    def pi(self, target, text):
        raise InvalidResponse("Unexpected instruction in IRCC response")


def validate_ircc_code(code: str) -> str:
    """Return a short, nonempty canonical Base64 code or raise ValueError."""
    if type(code) is str and 4 <= len(code) <= 64:
        try:
            decoded = base64.b64decode(code, validate=True)
        except ValueError:
            decoded = b""
        if decoded and base64.b64encode(decoded).decode("ascii") == code:
            return code
    raise ValueError("Invalid IRCC command code")


def _build_request(code: str) -> bytes:
    """Serialize one validated code inside the Sony SOAP envelope."""
    envelope = ElementTree.Element(_SOAP + "Envelope", _SOAP_ENCODING)
    body = ElementTree.SubElement(envelope, _SOAP + "Body")
    command = ElementTree.SubElement(body, _IRCC + "X_SendIRCC")
    ElementTree.SubElement(command, "IRCCCode").text = code
    return ElementTree.tostring(envelope, encoding="utf-8", xml_declaration=True)


def _has_only_whitespace(text: str | None) -> bool:
    """Accept absent text and XML's four structural whitespace characters."""
    return text is None or not text.strip(" \t\r\n")


def _require_container(element, tag: str) -> None:
    """Require the expected tag and permit the SOAP encoding declaration on Envelope."""
    permitted_attributes = (not element.attrib or (
        tag == _SOAP + "Envelope" and element.attrib == _SOAP_ENCODING
    ))
    if (element.tag != tag or not permitted_attributes or not _has_only_whitespace(element.text)
            or not _has_only_whitespace(element.tail)):
        raise InvalidResponse("Invalid IRCC SOAP structure")


def _raise_fault(fault) -> None:
    """Recognize a SOAP 1.1 fault without returning device-supplied details."""
    _require_container(fault, _SOAP + "Fault")
    required = ("faultcode", "faultstring")
    child_tags = tuple(child.tag for child in fault)
    if child_tags not in (required, required + ("faultactor",),
                          required + ("detail",), required + ("faultactor", "detail")):
        raise InvalidResponse("Invalid IRCC SOAP fault")
    for child in fault:
        if (child.attrib or not _has_only_whitespace(child.tail)
                or (child.tag != "detail" and (len(child) or not child.text
                                               or not child.text.strip()))):
            raise InvalidResponse("Invalid IRCC SOAP fault")
    raise IRCCFault("Device rejected the IRCC command")


def _require_acknowledgement(response: HTTPResponse) -> None:
    """Accept exactly one empty X_SendIRCCResponse in an HTTP 200 SOAP body."""
    if (not isinstance(response, HTTPResponse) or response.status != 200
            or type(response.body) is not bytes
            or not 1 <= len(response.body) <= _MAX_XML_BYTES):
        raise InvalidResponse("Invalid IRCC HTTP response")
    try:
        decoded = response.body.decode("utf-8")
        encoding = _XML_ENCODING.match(decoded)
        if encoding and encoding.group(2).casefold() != "utf-8":
            raise InvalidResponse("Invalid IRCC XML encoding")
        parser = ElementTree.XMLParser(target=_IRCCXMLBuilder())
        envelope = ElementTree.fromstring(decoded, parser=parser)
    except (ValueError, ElementTree.ParseError):
        envelope = None
    if envelope is None:
        raise InvalidResponse("Invalid IRCC XML response")
    _require_container(envelope, _SOAP + "Envelope")
    if len(envelope) != 1:
        raise InvalidResponse("Invalid IRCC SOAP envelope")
    body = envelope[0]
    _require_container(body, _SOAP + "Body")
    if len(body) != 1:
        raise InvalidResponse("Invalid IRCC SOAP body")
    reply = body[0]
    if reply.tag == _SOAP + "Fault":
        _raise_fault(reply)
    _require_container(reply, _IRCC + "X_SendIRCCResponse")
    if len(reply):
        raise InvalidResponse("Invalid IRCC acknowledgement")


class SonyIRCCClient:
    """Send one allowlisted command with a code resolved by a trusted caller."""

    def __init__(self, transport):
        if not callable(getattr(transport, "post", None)):
            raise ValueError("Invalid IRCC transport")
        self._transport = transport

    def send(self, command: str, code: str) -> None:
        """Send once. Success confirms acknowledgement, not a volume change."""
        if type(command) is not str or command not in VOLUME_COMMANDS:
            raise ValueError("Unsupported IRCC command")
        body = _build_request(validate_ircc_code(code))
        response = self._transport.post(
            "/sony/IRCC", body, content_type="text/xml; charset=UTF-8",
            soap_action=_SOAP_ACTION,
        )
        _require_acknowledgement(response)
