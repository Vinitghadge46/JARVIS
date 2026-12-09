"""Independent RPC tests; all transport calls are mocked."""

import json
import unittest
from unittest.mock import Mock

from src.communication.errors import (
    InvalidResponse, RPCError, NetworkError, TransportTimeout,
    AuthenticationError, ResponseTooLarge,
)
from src.communication.http_transport import HTTPResponse
from src.communication.json_rpc import SonyJsonRpcClient


class JsonRpcTests(unittest.TestCase):
    def setUp(self):
        self.transport = Mock()
        self.client = SonyJsonRpcClient(self.transport)

    def reply(self, body, status=200):
        self.transport.post.return_value = HTTPResponse(status, body)

    def call(self):
        return self.client.call("system", "getPowerStatus")

    def reject(self, body):
        self.reply(body)
        with self.assertRaises(InvalidResponse):
            self.call()

    def test_request_contract(self):
        self.reply(b'{"id":1,"result":[{"status":"active"}]}')
        self.assertEqual(self.call(), [{"status": "active"}])
        args, kwargs = self.transport.post.call_args
        self.assertEqual(args[0], "/sony/system")
        self.assertEqual(json.loads(args[1]), {
            "method": "getPowerStatus", "params": [], "id": 1, "version": "1.0"
        })
        self.assertEqual(kwargs, {"content_type": "application/json"})

    def test_audio_parameters_and_version(self):
        self.reply(b'{"id":1,"result":[0]}')
        self.assertEqual(self.client.call("audio", "setAudioMute",
                         [{"status": True}], version="1.1"), [0])
        args = self.transport.post.call_args.args
        self.assertEqual(args[0], "/sony/audio")
        self.assertEqual(json.loads(args[1])["params"], [{"status": True}])
        self.assertEqual(json.loads(args[1])["version"], "1.1")

    def test_utf8(self):
        self.reply(b'{"id":1,"result":[]}')
        self.client.call("system", "example", ["caf\u00e9"])
        self.assertIn("caf\u00e9".encode(), self.transport.post.call_args.args[1])

    def test_empty_result(self):
        self.reply(b'{"id":1,"result":[]}')
        self.assertEqual(self.call(), [])

    def test_plural_introspection(self):
        self.reply(b'{"id":1,"results":[["getPowerStatus",[],[],"1.0"]]}')
        self.assertEqual(self.client.call("system", "getMethodTypes", ["1.0"]),
                         [["getPowerStatus", [], [], "1.0"]])

    def test_unexpected_plural(self):
        self.reject(b'{"id":1,"results":[]}')

    def test_sequential_ids(self):
        for number in (1, 2, 3):
            self.reply(json.dumps({"id": number, "result": []}).encode())
            self.call()
            self.assertEqual(json.loads(self.transport.post.call_args.args[1])["id"],
                             number)

    def test_ids_not_reused_after_failure(self):
        self.transport.post.side_effect = NetworkError("failure")
        with self.assertRaises(NetworkError):
            self.call()
        self.transport.post.side_effect = None
        self.reply(b'{"id":2,"result":[]}')
        self.assertEqual(self.call(), [])

    def test_independent_clients(self):
        self.reply(b'{"id":1,"result":[]}')
        self.call()
        self.assertEqual(SonyJsonRpcClient(self.transport).call(
            "system", "getPowerStatus"), [])

    def test_invalid_transport(self):
        with self.assertRaises(ValueError):
            SonyJsonRpcClient(object())

    def test_invalid_services(self):
        for service in ("../audio", "http://example.invalid", "video", None):
            with self.assertRaises(ValueError):
                self.client.call(service, "getPowerStatus")
        self.transport.post.assert_not_called()

    def test_invalid_methods(self):
        for method in ("", "a/b", "a\n", "x"*65, None):
            with self.assertRaises(ValueError):
                self.client.call("system", method)
        self.transport.post.assert_not_called()

    def test_invalid_versions(self):
        for version in ("2.0", 1.0, None):
            with self.assertRaises(ValueError):
                self.client.call("system", "getPowerStatus", version=version)
        self.transport.post.assert_not_called()

    def test_invalid_parameters(self):
        for params in ({}, (), [object()], [{1: "value"}], [float("nan")],
                       [float("inf")], ["\ud800"]):
            with self.assertRaises(ValueError):
                self.client.call("system", "example", params)
        self.transport.post.assert_not_called()

    def test_cyclic_parameters(self):
        params = []
        params.append(params)
        with self.assertRaises(ValueError):
            self.client.call("system", "example", params)
        self.transport.post.assert_not_called()

    def test_oversized_request(self):
        with self.assertRaises(ValueError):
            self.client.call("system", "example", ["x" * (1024*1024)])
        self.transport.post.assert_not_called()

    def test_wrong_id(self):
        self.reject(b'{"id":2,"result":[]}')

    def test_boolean_id(self):
        self.reject(b'{"id":true,"result":[]}')

    def test_string_id(self):
        self.reject(b'{"id":"1","result":[]}')

    def test_missing_id(self):
        self.reject(b'{"result":[]}')

    def test_invalid_json(self):
        self.reject(b'{"result":')

    def test_invalid_utf8(self):
        self.reject(bytes([255]))

    def test_duplicate_keys(self):
        self.reject(b'{"id":1,"id":1,"result":[]}')

    def test_nested_duplicate_keys(self):
        self.reject(b'{"id":1,"result":[{"a":1,"a":2}]}')

    def test_nonfinite_numbers(self):
        for token in ("NaN", "Infinity", "-Infinity", "1e999"):
            self.client = SonyJsonRpcClient(self.transport)
            self.reject(('{"id":1,"result":[' + token + ']}').encode())

    def test_invalid_envelopes(self):
        for body in (b'[]', b'null', b'{"id":1}', b'{"id":1,"result":null}',
                     b'{"id":1,"result":[],"error":[1,"x"]}',
                     b'{"id":1,"result":[],"results":[]}',
                     b'{"id":1,"result":[],"extra":0}'):
            self.client = SonyJsonRpcClient(self.transport)
            self.reject(body)

    def test_rpc_error_sanitized(self):
        self.reply(b'{"id":1,"error":[40800,"private detail"]}')
        with self.assertRaises(RPCError) as caught:
            self.call()
        self.assertEqual(caught.exception.code, 40800)
        self.assertNotIn("private", str(caught.exception))
        self.transport.post.assert_called_once()

    def test_malformed_errors(self):
        for value in ([], [True, "x"], [1, 2], [1, "x", 3], [2**40, "x"]):
            self.client = SonyJsonRpcClient(self.transport)
            self.reject(json.dumps({"id": 1, "error": value}).encode())

    def test_transport_failures_no_retry(self):
        for error in (NetworkError("x"), TransportTimeout("x"),
                      AuthenticationError("x"), ResponseTooLarge("x")):
            self.transport.reset_mock()
            self.transport.post.side_effect = error
            with self.assertRaises(type(error)) as caught:
                self.call()
            self.assertIs(caught.exception, error)
            self.transport.post.assert_called_once()

    def test_invalid_http_response(self):
        self.reply(b'{"id":1,"result":[]}', 500)
        with self.assertRaises(InvalidResponse):
            self.call()

    def test_oversized_response(self):
        self.reject(b"x" * (1024*1024 + 1))

    def test_deep_response(self):
        self.reject(b'{"id":1,"result":' + b"["*70 + b"]"*70 + b"}")
