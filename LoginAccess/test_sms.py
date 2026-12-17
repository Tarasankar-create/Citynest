from unittest.mock import MagicMock, patch

import requests
from django.test import SimpleTestCase, override_settings

from LoginAccess.services import send_mobile_otp
from LoginAccess.sms import (
    FAST2SMS_DLT_URL,
    FAST2SMS_OTP_URL,
    normalize_indian_mobile,
    send_otp_sms,
)

FAST2SMS_OTP = dict(
    SMS_PROVIDER="fast2sms",
    FAST2SMS_API_KEY="test-key",
    FAST2SMS_ROUTE="otp",
    FAST2SMS_OTP_ID="otp-template-1",
    FAST2SMS_OTP_VARIABLES="",
    FAST2SMS_TIMEOUT=5,
)
FAST2SMS_DLT = dict(
    SMS_PROVIDER="fast2sms",
    FAST2SMS_API_KEY="test-key",
    FAST2SMS_ROUTE="dlt",
    FAST2SMS_SENDER_ID="CTYNST",
    FAST2SMS_DLT_MESSAGE_ID="123456",
    FAST2SMS_DLT_VARIABLES="{otp}|10",
    FAST2SMS_TIMEOUT=5,
)


def _response(status_code=200, payload=None):
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload if payload is not None else {}
    response.text = ""
    return response


class NormalizeIndianMobileTests(SimpleTestCase):
    def test_valid_formats_become_ten_digits(self):
        for raw in ("9876543210", "919876543210", "+91 98765-43210", "09876543210", " 98765 43210 "):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_indian_mobile(raw), "9876543210")

    def test_invalid_numbers_return_none(self):
        for raw in ("12345", "5876543210", "", None, "98765432101", "abcdefghij"):
            with self.subTest(raw=raw):
                self.assertIsNone(normalize_indian_mobile(raw))


@patch("LoginAccess.sms.requests.post")
class Fast2SmsOtpRouteTests(SimpleTestCase):
    @override_settings(**FAST2SMS_OTP)
    def test_sends_expected_request(self, mock_post):
        mock_post.return_value = _response(200, {"return": True, "request_id": "abc", "message": "OTP sent successfully"})

        self.assertTrue(send_otp_sms("+91 98765 43210", "482913"))

        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], FAST2SMS_OTP_URL)
        self.assertEqual(kwargs["headers"]["Authorization"], "test-key")
        self.assertEqual(kwargs["timeout"], 5)
        self.assertEqual(kwargs["json"], {
            "mobile": "9876543210",
            "otp_id": "otp-template-1",
            "otp": "482913",
            "otp_length": 6,
            "otp_expiry": 10,
        })

    @override_settings(**{**FAST2SMS_OTP, "FAST2SMS_OTP_VARIABLES": "{otp}"})
    def test_optional_variables_are_filled(self, mock_post):
        mock_post.return_value = _response(200, {"return": True})

        self.assertTrue(send_otp_sms("9876543210", "482913"))
        self.assertEqual(mock_post.call_args.kwargs["json"]["variables_values"], "482913")

    @override_settings(**{**FAST2SMS_OTP, "FAST2SMS_OTP_ID": ""})
    def test_missing_otp_id_does_not_call_api(self, mock_post):
        with self.assertLogs("LoginAccess.sms", level="ERROR") as logs:
            self.assertFalse(send_otp_sms("9876543210", "482913"))
        mock_post.assert_not_called()
        self.assertIn("FAST2SMS_OTP_ID", logs.output[0])


@patch("LoginAccess.sms.requests.post")
class Fast2SmsDltRouteTests(SimpleTestCase):
    @override_settings(**FAST2SMS_DLT)
    def test_sends_expected_request(self, mock_post):
        mock_post.return_value = _response(200, {"return": True, "request_id": "xyz", "message": ["Message sent successfully"]})

        self.assertTrue(send_otp_sms("919876543210", "482913"))

        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], FAST2SMS_DLT_URL)
        self.assertEqual(kwargs["headers"]["Authorization"], "test-key")
        self.assertEqual(kwargs["json"], {
            "route": "dlt",
            "sender_id": "CTYNST",
            "message": "123456",
            "variables_values": "482913|10",
            "numbers": "9876543210",
        })

    @override_settings(**{**FAST2SMS_DLT, "FAST2SMS_SENDER_ID": ""})
    def test_missing_sender_id_does_not_call_api(self, mock_post):
        with self.assertLogs("LoginAccess.sms", level="ERROR"):
            self.assertFalse(send_otp_sms("9876543210", "482913"))
        mock_post.assert_not_called()


@override_settings(**FAST2SMS_OTP)
@patch("LoginAccess.sms.requests.post")
class Fast2SmsFailureTests(SimpleTestCase):
    def test_low_balance_returns_false(self, mock_post):
        mock_post.return_value = _response(400, {"return": False, "status_code": 416, "message": "insufficient balance"})
        with self.assertLogs("LoginAccess.sms", level="ERROR") as logs:
            self.assertFalse(send_otp_sms("9876543210", "482913"))
        self.assertIn("416", logs.output[0])
        self.assertNotIn("482913", logs.output[0])
        self.assertNotIn("test-key", logs.output[0])

    def test_bad_api_key_returns_false(self, mock_post):
        mock_post.return_value = _response(401, {"return": False, "status_code": 401, "message": "Invalid Authorization key"})
        with self.assertLogs("LoginAccess.sms", level="ERROR"):
            self.assertFalse(send_otp_sms("9876543210", "482913"))

    def test_timeout_returns_false(self, mock_post):
        mock_post.side_effect = requests.Timeout("timed out")
        with self.assertLogs("LoginAccess.sms", level="ERROR"):
            self.assertFalse(send_otp_sms("9876543210", "482913"))

    def test_non_json_response_returns_false(self, mock_post):
        response = _response(502)
        response.json.side_effect = ValueError("no json")
        response.text = "Bad Gateway"
        mock_post.return_value = response
        with self.assertLogs("LoginAccess.sms", level="ERROR"):
            self.assertFalse(send_otp_sms("9876543210", "482913"))

    def test_invalid_number_does_not_call_api(self, mock_post):
        with self.assertLogs("LoginAccess.sms", level="WARNING"):
            self.assertFalse(send_otp_sms("12345", "482913"))
        mock_post.assert_not_called()


@patch("LoginAccess.sms.requests.post")
class ConsoleProviderTests(SimpleTestCase):
    @override_settings(SMS_PROVIDER="console", DEBUG=False)
    def test_console_makes_no_http_call_and_hides_otp(self, mock_post):
        with self.assertLogs("LoginAccess.sms", level="INFO") as logs:
            self.assertTrue(send_otp_sms("9876543210", "482913"))
        mock_post.assert_not_called()
        self.assertNotIn("482913", " ".join(logs.output))


@override_settings(**FAST2SMS_OTP)
@patch("LoginAccess.sms.requests.post")
class SendMobileOtpTests(SimpleTestCase):
    def test_delegates_to_fast2sms(self, mock_post):
        mock_post.return_value = _response(200, {"return": True})
        self.assertTrue(send_mobile_otp("9876543210", "482913"))
        mock_post.assert_called_once()

    def test_invalid_number_returns_false(self, mock_post):
        self.assertFalse(send_mobile_otp("123", "482913"))
        mock_post.assert_not_called()

    def test_never_raises(self, mock_post):
        with patch("LoginAccess.sms.send_otp_sms", side_effect=RuntimeError("boom")):
            self.assertFalse(send_mobile_otp("9876543210", "482913"))
