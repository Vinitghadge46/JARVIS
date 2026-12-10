"""Exercise the real settings and protocol clients without network access."""

import json
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from src.communication.device_config import load_tv_settings
from src.communication.errors import AuthenticationError, InvalidResponse, RPCError, TransportTimeout
from src.communication.ircc import SonyIRCCClient
from src.communication.json_rpc import SonyJsonRpcClient
from src.communication.sony_tv import SonyTVController


_ACK = (
    b'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
    b'<s:Body><u:X_SendIRCCResponse xmlns:u="urn:schemas-sony-com:service:IRCC:1"/>'
    b'</s:Body></s:Envelope>'
)


def _http_reply(body):
    """Create a mocked context-managed HTTP 200 response for the opener."""
    reply = MagicMock()
    response = reply.__enter__.return_value
    response.status = 200
    response.headers = Message()
    response.headers['Content-Length'] = str(len(body))
    response.read.return_value = body
    return reply


class CommunicationIntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        config = directory / "tv.json"
        config.write_text('{"host":"10.0.0.1","psk":"fixture-secret","timeout":2}',
                          encoding="utf-8")
        transport = load_tv_settings(config).create_transport()
        self.open = self.enterContext(patch.object(transport._opener, "open"))
        self.controller = SonyTVController(SonyJsonRpcClient(transport),
                                           SonyIRCCClient(transport))

    def test_rpc_capability_lookup_then_ircc_post(self):
        catalog = b'{"id":1,"result":[{},[{"name":"VolumeUp","value":"AQ=="}]]}'
        self.open.side_effect = [_http_reply(catalog), _http_reply(_ACK)]
        self.controller.change_volume("up")
        self.assertEqual(self.open.call_count, 2)
        first, second = self.open.call_args_list
        rpc_request, soap_request = first.args[0], second.args[0]
        self.assertEqual((rpc_request.selector, soap_request.selector),
                         ("/sony/system", "/sony/IRCC"))
        self.assertEqual(json.loads(rpc_request.data)["method"], "getRemoteControllerInfo")
        self.assertEqual(soap_request.get_header("X-auth-psk"), "fixture-secret")
        self.assertIn(b"<IRCCCode>AQ==</IRCCCode>", soap_request.data)
        self.assertEqual(first.kwargs, {"timeout": 2.0})
        self.assertEqual(second.kwargs, {"timeout": 2.0})

    def test_authentication_failure_does_not_retry_power_request(self):
        for code in (401, 403):
            with self.subTest(code=code):
                self.open.reset_mock()
                self.open.side_effect = urllib.error.HTTPError(
                    "http://10.0.0.1/sony/system", code, "fixture-secret", {}, None
                )
                with self.assertRaises(AuthenticationError) as caught:
                    self.controller.set_power(False)
                self.assertNotIn("fixture-secret", str(caught.exception))
                self.assertNotIn("10.0.0.1", str(caught.exception))
                self.open.assert_called_once()

    def test_timeouts_are_distinct_and_mutation_is_not_retried(self):
        self.open.side_effect = urllib.error.URLError(TimeoutError("fixture-secret"))
        with self.assertRaises(TransportTimeout) as caught:
            self.controller.set_muted(True)
        self.assertNotIn("fixture-secret", str(caught.exception))
        self.open.assert_called_once()

    def test_bad_rpc_and_device_error_are_distinct(self):
        self.open.side_effect = [
            _http_reply(b'{"id":9,"result":[0]}'),
            _http_reply(b'{"id":2,"error":[40800,"fixture-secret"]}'),
        ]
        with self.assertRaises(InvalidResponse):
            self.controller.set_muted(True)
        with self.assertRaises(RPCError) as caught:
            self.controller.set_muted(True)
        self.assertEqual(caught.exception.code, 40800)
        self.assertNotIn("fixture-secret", str(caught.exception))
        self.assertEqual(self.open.call_count, 2)

    def test_malformed_soap_never_retries_relative_volume(self):
        catalog = b'{"id":1,"result":[{},[{"name":"VolumeDown","value":"Ag=="}]]}'
        self.open.side_effect = [_http_reply(catalog), _http_reply(b"<malformed")]
        with self.assertRaises(InvalidResponse):
            self.controller.change_volume("down")
        self.assertEqual(self.open.call_count, 2)
