"""Transport tests use fake responses; no real device or internet access."""

import io
import unittest
import urllib.error
import urllib.request
from unittest.mock import MagicMock, patch

from src.communication.errors import (
    AuthenticationError, HTTPStatusError, NetworkError,
    ResponseTooLarge, TransportTimeout,
)
from src.communication.http_transport import HTTPTransport, validate_host


class HTTPTransportTests(unittest.TestCase):
    def setUp(self):
        self.transport = HTTPTransport("192.168.0.50", "sample-key",
                                       timeout=2, max_response_bytes=8)
        self.opener = MagicMock()
        self.transport._opener = self.opener

    def post(self, **kwargs):
        return self.transport.post("/sony/system", b"{}", content_type="application/json",
                                   **kwargs)

    def response(self, body=b"{}", status=200):
        response = self.opener.open.return_value.__enter__.return_value
        response.status = status
        response.headers.get_all.return_value = None
        response.read.side_effect = io.BytesIO(body).read
        return response

    def test_private_addresses(self):
        for host in ("10.0.0.1", "172.16.0.1", "192.168.0.1"):
            self.assertEqual(validate_host(host), host)

    def test_invalid_addresses(self):
        for host in ("8.8.8.8", "127.0.0.1", "169.254.1.1", "::1",
                     "localhost", "http://192.168.0.1", "192.168.0.1:80", None):
            with self.subTest(host=host), self.assertRaises(ValueError):
                validate_host(host)

    def test_invalid_configuration(self):
        for kwargs in ({"timeout": True}, {"timeout": float("nan")},
                       {"timeout": 31}, {"max_response_bytes": 0},
                       {"max_response_bytes": True}):
            with self.assertRaises(ValueError):
                HTTPTransport("10.0.0.1", "sample", **kwargs)
        for key in ("", "bad\r\nheader", "bad key"):
            with self.assertRaises(ValueError):
                HTTPTransport("10.0.0.1", key)

    def test_post_contract(self):
        response = self.response()
        result = self.post()
        self.assertEqual((result.status, result.body), (200, b"{}"))
        request = self.opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "http://192.168.0.50/sony/system")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.data, b"{}")
        self.assertEqual(request.get_header("X-auth-psk"), "sample-key")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(self.opener.open.call_args.kwargs["timeout"], 2)
        response.read.assert_called_once_with(9)
        self.opener.open.return_value.__exit__.assert_called_once()

    def test_soap_header(self):
        self.response()
        self.transport.post("/sony/IRCC", b"<xml/>",
                            content_type="text/xml; charset=UTF-8",
                            soap_action='"urn:example"')
        request = self.opener.open.call_args.args[0]
        self.assertEqual(request.get_header("Soapaction"), '"urn:example"')

    def test_invalid_request(self):
        for path in ("http://example.com", "//example.com", "/../x", "/x?y", "/x%2f"):
            with self.assertRaises(ValueError):
                self.transport.post(path, b"", content_type="application/json")
        with self.assertRaises(ValueError):
            self.transport.post("/x", "text", content_type="application/json")
        with self.assertRaises(ValueError):
            self.transport.post("/x", b"", content_type="bad")
        with self.assertRaises(ValueError):
            self.post(soap_action="bad\nheader")
        self.opener.open.assert_not_called()

    def test_response_limit(self):
        self.response(b"123456789")
        with self.assertRaises(ResponseTooLarge):
            self.post()

    def test_exact_response_limit(self):
        self.response(b"12345678")
        self.assertEqual(self.post().body, b"12345678")

    def test_http_errors(self):
        for status in (401, 403, 302, 500):
            body = io.BytesIO(b"private response")
            self.opener.open.side_effect = urllib.error.HTTPError(
                "http://example.invalid", status, "private message", {}, body)
            expected = AuthenticationError if status in (401, 403) else HTTPStatusError
            with self.assertRaises(expected) as caught:
                self.post()
            self.assertNotIn("private", str(caught.exception))
            self.assertTrue(body.closed)

    def test_non_200_response(self):
        self.response(status=204)
        with self.assertRaises(HTTPStatusError) as caught:
            self.post()
        self.assertEqual(caught.exception.status, 204)

    def test_network_failure_no_retry(self):
        self.opener.open.side_effect = urllib.error.URLError("private detail")
        with self.assertRaises(NetworkError) as caught:
            self.post()
        self.assertNotIn("private", str(caught.exception))
        self.opener.open.assert_called_once()

    def test_timeouts(self):
        for error in (TimeoutError("private"), urllib.error.URLError(TimeoutError())):
            self.opener.open.side_effect = error
            with self.assertRaises(TransportTimeout):
                self.post()

    def test_read_failure(self):
        response = self.response()
        response.read.side_effect = ConnectionResetError("private")
        with self.assertRaises(NetworkError):
            self.post()
        self.opener.open.assert_called_once()

    def test_no_proxy_or_redirect(self):
        with patch.dict("os.environ", {"http_proxy": "http://example.invalid:8080"}):
            transport = HTTPTransport("10.0.0.1", "sample")
        handlers = transport._opener.handlers
        self.assertFalse(any(isinstance(h, urllib.request.ProxyHandler)
                             and h.proxies for h in handlers))
        redirect = next(h for h in handlers
                        if isinstance(h, urllib.request.HTTPRedirectHandler))
        self.assertIsNone(redirect.redirect_request(None, None, 302, "", {},
                                                    "http://example.invalid"))

    def test_short_content_length(self):
        response = self.response(b"{}")
        response.headers.get_all.side_effect = lambda key: ["4"] if key == "Content-Length" else None
        with self.assertRaises(NetworkError):
            self.post()
        self.opener.open.assert_called_once()

    def test_conflicting_framing(self):
        response = self.response()
        response.headers.get_all.side_effect = lambda key: ["2"] if key == "Content-Length" else ["chunked"]
        with self.assertRaises(NetworkError):
            self.post()
        response.read.assert_not_called()
