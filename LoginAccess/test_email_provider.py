import json
from unittest.mock import patch

import requests
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.test import SimpleTestCase, TestCase, override_settings

from LoginAccess.models import Admin, UserRoles
from LoginAccess.notifications.service import dispatch_notifications, send_notification_email
from LoginAccess.services import email_delivery_configured

RESEND = dict(
    EMAIL_PROVIDER="resend",
    EMAIL_BACKEND="anymail.backends.resend.EmailBackend",
    RESEND_API_KEY="re_test_key",
    ANYMAIL={"RESEND_API_KEY": "re_test_key"},
    DEFAULT_FROM_EMAIL="CityNest <noreply@city-nest.in>",
    EMAIL_HOST_USER="",
)


def _resend_ok(email_id="49a3999c-0ce1-4ea6-ab68-afcd6dc2e794"):
    response = requests.Response()
    response.status_code = 200
    response._content = json.dumps({"id": email_id}).encode()
    response.headers["Content-Type"] = "application/json"
    response.encoding = "utf-8"
    return response


class ResendBackendTests(SimpleTestCase):
    @override_settings(**RESEND)
    @patch("requests.Session.request")
    def test_email_is_posted_to_resend_api(self, mock_request):
        mock_request.return_value = _resend_ok()

        msg = EmailMultiAlternatives(
            "Your CityNest Login OTP", "Your OTP is 482913", None, ["user@example.com"]
        )
        msg.attach_alternative("<p>Your OTP is <b>482913</b></p>", "text/html")
        self.assertEqual(msg.send(), 1)

        mock_request.assert_called_once()
        args, kwargs = mock_request.call_args
        method = kwargs.get("method", args[0] if args else None)
        url = kwargs.get("url", args[1] if len(args) > 1 else None)
        self.assertEqual(method.upper(), "POST")
        self.assertEqual(url, "https://api.resend.com/emails")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer re_test_key")
        body = json.loads(kwargs["data"])
        self.assertEqual(body["from"], "CityNest <noreply@city-nest.in>")
        self.assertEqual(body["to"], ["user@example.com"])
        self.assertEqual(body["subject"], "Your CityNest Login OTP")
        self.assertEqual(body["text"], "Your OTP is 482913")
        self.assertEqual(body["html"], "<p>Your OTP is <b>482913</b></p>")
        self.assertEqual(msg.anymail_status.message_id, "49a3999c-0ce1-4ea6-ab68-afcd6dc2e794")


class EmailDeliveryConfiguredTests(SimpleTestCase):
    def test_resend_needs_api_key(self):
        with override_settings(**RESEND):
            self.assertTrue(email_delivery_configured())
        with override_settings(**{**RESEND, "RESEND_API_KEY": ""}):
            self.assertFalse(email_delivery_configured())

    def test_smtp_needs_host_user(self):
        smtp = dict(EMAIL_PROVIDER="smtp", EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
        with override_settings(**smtp, EMAIL_HOST_USER="me@gmail.com"):
            self.assertTrue(email_delivery_configured())
        with override_settings(**smtp, EMAIL_HOST_USER=""):
            self.assertFalse(email_delivery_configured())

    def test_console_and_locmem_always_deliver(self):
        for backend in ("django.core.mail.backends.console.EmailBackend", "django.core.mail.backends.locmem.EmailBackend"):
            with self.subTest(backend=backend), override_settings(EMAIL_PROVIDER="smtp", EMAIL_BACKEND=backend, EMAIL_HOST_USER=""):
                self.assertTrue(email_delivery_configured())


class NotificationEmailWithResendTests(TestCase):
    @override_settings(**RESEND)
    @patch("requests.Session.request")
    def test_notification_email_sends_without_smtp_user(self, mock_request):
        """Previously skipped whenever EMAIL_HOST_USER was empty, which is always the case with Resend."""
        mock_request.return_value = _resend_ok()

        sent = send_notification_email(
            recipient_email="user@example.com",
            subject="CityNest: Listing approved",
            title="Listing approved",
            message="Your listing is live.",
            async_send=False,
        )

        self.assertTrue(sent)
        mock_request.assert_called_once()
        self.assertEqual(json.loads(mock_request.call_args.kwargs["data"])["to"], ["user@example.com"])

    @override_settings(EMAIL_PROVIDER="smtp", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                       ADMIN_NOTIFICATION_EMAIL="admin-alerts@city-nest.in", EMAIL_HOST_USER="")
    @patch("LoginAccess.notifications.service.post_webhook")
    @patch("LoginAccess.notifications.service.send_fcm_notification")
    @patch("LoginAccess.notifications.service.send_notification_email")
    def test_admin_new_user_alert_goes_to_admin_notification_email(self, mock_send, _fcm, _webhook):
        user = Admin.objects.create_user(
            name="Alert User", mobile_number="9811666001", email="new_user@example.com",
            role=UserRoles.BUYER, is_active=True,
        )

        mock_send.reset_mock()  # creating the user already dispatched its own welcome notifications

        dispatch_notifications(user.pk, ["admin_new_user"])

        recipients = [c.kwargs.get("recipient_email") for c in mock_send.call_args_list]
        self.assertEqual(recipients, ["admin-alerts@city-nest.in"])
        self.assertEqual(len(mail.outbox), 0)  # send_notification_email is mocked
