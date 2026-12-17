from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Admin, UserRoles


class OtpInResponseTests(APITestCase):
    """OTP_IN_RESPONSE adds "debug_otp" to OTP responses (testing only); off means no OTP in responses."""

    def setUp(self):
        cache.clear()  # OTP throttle and cooldown use the cache
        self.user = Admin.objects.create_user(
            name="Debug OTP User",
            mobile_number="9811777001",
            email="debug_otp@example.com",
            role=UserRoles.BUYER,
            is_active=True,
            is_verified=True,
        )
        patchers = [patch("LoginAccess.views.send_email_otp"), patch("LoginAccess.views.send_mobile_otp")]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)

    def _otp_responses(self):
        """Call every endpoint that generates an OTP; return [(name, response, expected_otp)]."""
        results = []

        res = self.client.post(reverse("login_request_otp"), {"identifier": self.user.mobile_number}, format="json")
        self.user.refresh_from_db()
        results.append(("login_request_otp", res, self.user.otp))

        cache.clear()
        res = self.client.post(reverse("login"), {"mobile_number": self.user.mobile_number}, format="json")
        self.user.refresh_from_db()
        results.append(("login", res, self.user.otp))

        cache.clear()
        res = self.client.post(reverse("resend_otp"), {"mobile_number": self.user.mobile_number}, format="json")
        self.user.refresh_from_db()
        results.append(("resend_otp", res, self.user.otp))

        cache.clear()
        res = self.client.post(
            reverse("register"),
            {
                "full_name": "Debug Register",
                "mobile_number": "9811777002",
                "email": "debug_register@example.com",
                "role": UserRoles.BUYER,
                "terms_accepted": True,
            },
            format="json",
        )
        new_user = Admin.objects.filter(mobile_number="9811777002").first()
        results.append(("register", res, getattr(new_user, "email_otp", None) or getattr(new_user, "otp", None)))
        return results

    @override_settings(OTP_IN_RESPONSE=True)
    def test_flag_on_returns_generated_otp(self):
        for name, res, expected in self._otp_responses():
            with self.subTest(endpoint=name):
                self.assertIn(res.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED), res.data)
                self.assertIsNotNone(expected)
                self.assertEqual(res.data.get("debug_otp"), expected)

    @override_settings(OTP_IN_RESPONSE=False)
    def test_flag_off_never_returns_otp(self):
        for name, res, _expected in self._otp_responses():
            with self.subTest(endpoint=name):
                self.assertIn(res.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED), res.data)
                self.assertNotIn("debug_otp", res.data)
