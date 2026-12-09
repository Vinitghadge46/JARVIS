"""Unit tests for SOAP request and response validation."""

import unittest
from unittest.mock import Mock
from xml.etree import ElementTree

from src.communication.errors import InvalidResponse, TransportTimeout
from src.communication.http_transport import HTTPResponse
from src.communication.ircc import IRCCFault, SonyIRCCClient


SOAP = "{http://schemas.xmlsoap.org/soap/envelope/}"
IRCC = "{urn:schemas-sony-com:service:IRCC:1}"
START = (
    b'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
    b'xmlns:u="urn:schemas-sony-com:service:IRCC:1"><s:Body>'
)
END = b"</s:Body></s:Envelope>"
ACK = START + b"<u:X_SendIRCCResponse/>" + END


class IRCCTests(unittest.TestCase):
    def setUp(self):
        self.transport = Mock()
        self.client = SonyIRCCClient(self.transport)

    def test_constructs_exact_operation_and_accepts_acknowledgement(self):
        self.transport.post.return_value = HTTPResponse(200, ACK)
        self.assertIsNone(self.client.send("VolumeUp", "AAAA"))
        self.transport.post.assert_called_once()
        args, kwargs = self.transport.post.call_args
        self.assertEqual(args[0], "/sony/IRCC")
        self.assertEqual(kwargs, {
            "content_type": "text/xml; charset=UTF-8",
            "soap_action": '"urn:schemas-sony-com:service:IRCC:1#X_SendIRCC"',
        })
        root = ElementTree.fromstring(args[1])
        self.assertEqual(root.tag, SOAP + "Envelope")
        code = root.find(f"{SOAP}Body/{IRCC}X_SendIRCC/IRCCCode")
        self.assertEqual(code.text, "AAAA")

    def test_accepts_standard_encoding_style(self):
        body = ACK.replace(b"><s:Body>",
                           b' s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>')
        self.transport.post.return_value = HTTPResponse(200, body)
        self.client.send("VolumeDown", "AQ==")

    def test_rejects_unsupported_commands_and_bad_codes_before_post(self):
        for command, code in (("PowerOff", "AAAA"), ("VolumeUp", None),
                              ("VolumeUp", "AB=="), ("VolumeUp", "AAAA\n"),
                              ("VolumeUp", "<xml>"), ("VolumeUp", "A" * 68)):
            with self.assertRaises(ValueError):
                self.client.send(command, code)
        self.transport.post.assert_not_called()

    def test_malformed_or_unexpected_acknowledgements(self):
        replies = (
            b"", b"\xff", b"x" * 16385, b"<bad>", b"<!--extra-->" + ACK,
            b'<?xml version="1.0" encoding="ISO-8859-1"?>' + ACK,
            b"<?extra data?>" + ACK, b'<!DOCTYPE Envelope [<!ENTITY test "x">]>' + ACK,
            b"<!DOCTYPE Envelope SYSTEM 'file:///test'>" + ACK,
            START + b'<u:X_SendIRCCResponse extra="1"/>' + END,
            START + b"<X_SendIRCCResponse/>" + END,
            START + b"<u:X_SendIRCCResponse><extra/></u:X_SendIRCCResponse>" + END,
            START + b"<u:X_SendIRCCResponse>unexpected</u:X_SendIRCCResponse>" + END,
            START + b"<u:X_SendIRCCResponse/>after" + END,
            START + b"<u:X_SendIRCCResponse/><u:X_SendIRCCResponse/>" + END,
        )
        for index, reply in enumerate(replies):
            with self.subTest(case=index):
                self.transport.post.return_value = HTTPResponse(200, reply)
                with self.assertRaises(InvalidResponse):
                    self.client.send("VolumeUp", "AAAA")

    def test_sanitizes_valid_soap_fault(self):
        fault = (
            b"<s:Fault><faultcode>s:Client</faultcode>"
            b"<faultstring>fixture-secret</faultstring></s:Fault>"
        )
        self.transport.post.return_value = HTTPResponse(200, START + fault + END)
        with self.assertRaises(IRCCFault) as caught:
            self.client.send("VolumeUp", "AAAA")
        self.assertNotIn("fixture-secret", str(caught.exception))
        self.transport.post.assert_called_once()

    def test_invalid_fault_shape(self):
        fault = b"<s:Fault><faultstring>missing code</faultstring></s:Fault>"
        self.transport.post.return_value = HTTPResponse(200, START + fault + END)
        with self.assertRaises(InvalidResponse):
            self.client.send("VolumeUp", "AAAA")

    def test_timeout_propagates_without_retry(self):
        self.transport.post.side_effect = TransportTimeout("timeout")
        with self.assertRaises(TransportTimeout):
            self.client.send("VolumeUp", "AAAA")
        self.transport.post.assert_called_once()
