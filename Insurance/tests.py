from rest_framework import status
from rest_framework.test import APITestCase

from Insurance.models import InsuranceQuoteRequest


class InsuranceInstantCallbackValidationTests(APITestCase):
    def test_insurance_callback_rejects_blank_name_and_two_digit_mobile(self):
        res_blank_name = self.client.post(
            "/api/insurance/request-callback/",
            {"name": "", "phone": "9876543210"},
            format="json",
        )
        self.assertEqual(res_blank_name.status_code, status.HTTP_400_BAD_REQUEST)

        res_short_phone = self.client.post(
            "/api/insurance/request-callback/",
            {"name": "Ananya Das", "phone": "12"},
            format="json",
        )
        self.assertEqual(res_short_phone.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("client_mobile", res_short_phone.data)

        self.assertEqual(InsuranceQuoteRequest.objects.count(), 0)

    def test_insurance_callback_accepts_valid_details(self):
        res = self.client.post(
            "/api/insurance/request-callback/",
            {"name": "Ananya Das", "phone": "9876543210"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["callback"]["client_name"], "Ananya Das")
        self.assertEqual(res.data["callback"]["client_mobile"], "9876543210")
        self.assertEqual(res.data["callback"]["status"], "NEW")
