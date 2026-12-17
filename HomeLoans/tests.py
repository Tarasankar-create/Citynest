from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from LoginAccess.models import Admin, UserRoles
from HomeLoans.models import BankListing


class AdminBankListingTests(APITestCase):
    def setUp(self):
        self.admin_user = Admin.objects.create_superuser(
            name="Admin User",
            mobile_number="9999990001",
            email="admin_hl@citynest.com",
            password="AdminPassword123!",
        )
        self.buyer_user = Admin.objects.create_user(
            name="Buyer User",
            mobile_number="9999990002",
            email="buyer_hl@citynest.com",
            password="BuyerPassword123!",
            role=UserRoles.BUYER,
        )
        self.listing = BankListing.objects.create(
            bank_name="HDFC Bank",
            loan_type="Home Loan",
            sub_loan_type="Flat",
            interest_rate=8.50,
            mobile_number="9876543210",
            email="home@hdfc.com",
            contact_person="Mr. Rajesh Kumar",
            eligibility="Min ₹25,000 monthly income",
            document_checklist=[{"id": "1", "name": "Identity Proof"}],
        )

    def test_unauthenticated_cannot_list(self):
        response = self.client.get(reverse("admin-bank-listing-list-create"))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_authenticated_user_can_list_empty(self):
        BankListing.objects.all().delete()
        self.client.force_authenticate(user=self.buyer_user)
        response = self.client.get(reverse("admin-bank-listing-list-create") + "?is_active=true")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])

    def test_authenticated_user_can_list_bank_listings(self):
        self.client.force_authenticate(user=self.buyer_user)
        response = self.client.get(reverse("admin-bank-listing-list-create") + "?is_active=true")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["bankName"], "HDFC Bank")
        self.assertEqual(response.data[0]["subLoanType"], "Flat")

    def test_authenticated_user_can_retrieve_single_listing(self):
        self.client.force_authenticate(user=self.buyer_user)
        url = reverse("admin-bank-listing-detail", kwargs={"pk": self.listing.id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["bankName"], "HDFC Bank")

    def test_admin_create_bank_listing(self):
        self.client.force_authenticate(user=self.admin_user)
        payload = {
            "bankName": "Axis Bank",
            "loanType": "Home Loan",
            "subLoanType": "Land",
            "interestRate": "8.75",
            "contactPerson": "Mr. Vikram Rao",
            "mobileNumber": "9876543299",
            "email": "loans@axis.com",
            "documentChecklist": [{"id": "1", "name": "PAN"}],
        }
        response = self.client.post(reverse("admin-bank-listing-list-create"), payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["bankName"], "Axis Bank")
        self.assertEqual(response.data["subLoanType"], "Land")
        self.assertTrue(BankListing.objects.filter(bank_name="Axis Bank").exists())

    def test_admin_patch_bank_listing(self):
        self.client.force_authenticate(user=self.admin_user)
        url = reverse("admin-bank-listing-detail", kwargs={"pk": self.listing.id})
        response = self.client.patch(url, {"interestRate": "8.40"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.listing.refresh_from_db()
        self.assertEqual(float(self.listing.interest_rate), 8.40)

    def test_admin_delete_bank_listing(self):
        self.client.force_authenticate(user=self.admin_user)
        url = reverse("admin-bank-listing-detail", kwargs={"pk": self.listing.id})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(BankListing.objects.filter(id=self.listing.id).exists())

    def test_non_admin_cannot_create(self):
        self.client.force_authenticate(user=self.buyer_user)
        payload = {"bankName": "Bank of Baroda", "subLoanType": "Flat", "interestRate": "8.60"}
        response = self.client.post(reverse("admin-bank-listing-list-create"), payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_non_admin_cannot_patch_or_delete(self):
        self.client.force_authenticate(user=self.buyer_user)
        url = reverse("admin-bank-listing-detail", kwargs={"pk": self.listing.id})
        res_patch = self.client.patch(url, {"interestRate": "8.40"}, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_403_FORBIDDEN)
        res_del = self.client.delete(url)
        self.assertEqual(res_del.status_code, status.HTTP_403_FORBIDDEN)


class InstantCallbackTests(APITestCase):
    def setUp(self):
        self.admin_user = Admin.objects.create_superuser(
            name="Admin User",
            mobile_number="9999990001",
            email="admin_cb@citynest.com",
            password="AdminPassword123!",
        )
        self.buyer_user = Admin.objects.create_user(
            name="Rohan Sharma",
            mobile_number="9876543210",
            email="rohan@example.com",
            password="BuyerPassword123!",
            role=UserRoles.BUYER,
        )
        self.other_buyer = Admin.objects.create_user(
            name="Other Buyer",
            mobile_number="9876543211",
            email="other@example.com",
            password="OtherPassword123!",
            role=UserRoles.BUYER,
        )

    def test_unauthenticated_cannot_get_or_patch(self):
        url = reverse("home-loan-instant-callback")
        res_get = self.client.get(url)
        self.assertEqual(res_get.status_code, status.HTTP_401_UNAUTHORIZED)

        res_patch = self.client.patch(url, {"id": 1, "status": "in_progress"}, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_callback_lifecycle_and_status_tracking(self):
        # 1. User submits a callback request
        self.client.force_authenticate(user=self.buyer_user)
        post_url = reverse("home-loan-instant-callback")
        post_payload = {
            "name": "Rohan Sharma",
            "phone": "9876543210",
            "email": "rohan@example.com",
            "reason": "Home Loan Flat Purchase",
            "preferredDate": "2026-10-05",
            "preferredTime": "11:00 AM",
            "message": "Interested in 50L loan",
        }
        post_res = self.client.post(post_url, post_payload, format="json")
        self.assertEqual(post_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(post_res.data["success"])
        callback_id = post_res.data["enquiry_id"]
        app_id = post_res.data["application_id"]
        self.assertEqual(post_res.data["data"]["status"], "pending")
        self.assertEqual(post_res.data["data"]["status_display"], "Pending")

        # 2. User retrieves their callback requests via GET
        get_res = self.client.get(post_url)
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(get_res.data["count"], 1)
        self.assertEqual(get_res.data["results"][0]["id"], callback_id)
        self.assertEqual(get_res.data["results"][0]["status"], "pending")
        self.assertEqual(get_res.data["results"][0]["application_id"], app_id)

        # 3. Another user cannot see this user's callback request
        self.client.force_authenticate(user=self.other_buyer)
        other_get_res = self.client.get(post_url)
        self.assertEqual(other_get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(other_get_res.data["count"], 0)

        # 4. Another user cannot PATCH this callback request
        detail_url = reverse("home-loan-instant-callback-detail", kwargs={"pk": callback_id})
        other_patch_res = self.client.patch(detail_url, {"status": "cancelled"}, format="json")
        self.assertEqual(other_patch_res.status_code, status.HTTP_403_FORBIDDEN)

        # 5. Admin updates status to "in_progress" with admin notes
        self.client.force_authenticate(user=self.admin_user)
        admin_patch_res = self.client.patch(detail_url, {
            "status": "in_progress",
            "admin_notes": "Loan advisor assigned and called customer.",
        }, format="json")
        self.assertEqual(admin_patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_patch_res.data["data"]["status"], "in_progress")
        self.assertEqual(admin_patch_res.data["data"]["status_display"], "In Progress")
        self.assertEqual(admin_patch_res.data["data"]["admin_notes"], "Loan advisor assigned and called customer.")

        # 6. User verifies updated status "in_progress" via GET
        self.client.force_authenticate(user=self.buyer_user)
        user_detail_res = self.client.get(detail_url)
        self.assertEqual(user_detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(user_detail_res.data["status"], "in_progress")

        # 7. Admin updates status to "complete"
        self.client.force_authenticate(user=self.admin_user)
        complete_res = self.client.patch(detail_url, {"status": "complete"}, format="json")
        self.assertEqual(complete_res.status_code, status.HTTP_200_OK)
        self.assertEqual(complete_res.data["data"]["status"], "completed")

        # 8. User can cancel their own callback request
        self.client.force_authenticate(user=self.buyer_user)
        cancel_res = self.client.patch(detail_url, {"status": "cancelled"}, format="json")
        self.assertEqual(cancel_res.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_res.data["data"]["status"], "cancelled")

    def test_callback_rejects_blank_name_and_short_mobile(self):
        """Instant callback must reject blank/whitespace name and 2-digit mobile numbers."""
        from Enquiry.models import Enquiry, EnquiryType
        from HomeLoans.models import HomeLoanApplication

        for url in (
            reverse("home-loan-instant-callback"),
            reverse("root-request-callback"),
        ):
            # Blank name + 2-digit mobile
            res = self.client.post(url, {"name": "", "phone": "12"}, format="json")
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("name", res.data)
            self.assertIn("phone", res.data)

            # Whitespace name + valid phone
            res_ws = self.client.post(url, {"name": "   ", "phone": "9876543210"}, format="json")
            self.assertEqual(res_ws.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("name", res_ws.data)

            # Valid name + 2-digit mobile
            res_short = self.client.post(url, {"name": "Rohan Sharma", "phone": "12"}, format="json")
            self.assertEqual(res_short.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("phone", res_short.data)

        self.assertEqual(Enquiry.objects.filter(enquiry_type=EnquiryType.CALL).count(), 0)
        self.assertEqual(HomeLoanApplication.objects.count(), 0)

    def test_callback_accepts_formatted_valid_mobile_and_displays_status(self):
        """Formatted 10-15 digit phone with valid name is saved normalized and visible via GET."""
        self.client.force_authenticate(user=self.buyer_user)
        url = reverse("root-request-callback")
        res = self.client.post(
            url,
            {"name": "  Rohan Sharma  ", "phone": "+91 98765-43210"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["data"]["name"], "Rohan Sharma")
        self.assertEqual(res.data["data"]["phone"], "919876543210")
        self.assertEqual(res.data["data"]["status"], "pending")

        list_res = self.client.get(url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(list_res.data["count"], 1)
        self.assertEqual(list_res.data["results"][0]["name"], "Rohan Sharma")
        self.assertEqual(list_res.data["results"][0]["phone"], "919876543210")
        self.assertEqual(list_res.data["results"][0]["status"], "pending")


class HomeLoanDeleteAPITests(APITestCase):
    def setUp(self):
        self.admin_user = Admin.objects.create_superuser(
            name="HL Admin",
            mobile_number="9999990011",
            email="admin_hl_del@citynest.com",
            password="AdminPassword123!",
        )
        self.owner_user = Admin.objects.create_user(
            name="HL Owner",
            mobile_number="9999990012",
            email="owner_hl_del@citynest.com",
            password="OwnerPassword123!",
            role=UserRoles.BUYER,
        )
        self.agent_user = Admin.objects.create_user(
            name="HL Agent",
            mobile_number="9999990013",
            email="agent_hl_del@citynest.com",
            password="AgentPassword123!",
            role=UserRoles.CITY_NEST_AGENT,
        )

    def test_admin_can_delete_home_loan_application(self):
        from HomeLoans.models import HomeLoanApplication
        app = HomeLoanApplication.objects.create(
            user=self.owner_user,
            applicant_name="Loan Applicant",
            mobile="9999990012",
            loan_amount_required=2500000,
            loan_tenure_years=20,
            monthly_income=80000,
        )
        self.client.force_authenticate(user=self.admin_user)
        res = self.client.delete(reverse("loan-application-detail", kwargs={"application_id": app.application_id}))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(HomeLoanApplication.objects.filter(pk=app.pk).exists())

    def test_agent_cannot_delete_home_loan_application(self):
        from HomeLoans.models import HomeLoanApplication
        app = HomeLoanApplication.objects.create(
            user=self.owner_user,
            applicant_name="Loan Applicant",
            mobile="9999990012",
            loan_amount_required=2500000,
            loan_tenure_years=20,
            monthly_income=80000,
        )
        self.client.force_authenticate(user=self.agent_user)
        res = self.client.delete(reverse("loan-application-detail", kwargs={"application_id": app.application_id}))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(HomeLoanApplication.objects.filter(pk=app.pk).exists())

    def test_admin_can_delete_home_loan_callback(self):
        from Enquiry.models import Enquiry, EnquiryType
        enq = Enquiry.objects.create(
            name="Callback User",
            mobile="9999990012",
            email="owner_hl_del@citynest.com",
            message="Topic: Home Loan",
            enquiry_type=EnquiryType.CALL,
            contact_type="call",
            buyer=self.owner_user,
        )
        self.client.force_authenticate(user=self.admin_user)
        res = self.client.delete(reverse("home-loan-instant-callback-detail", kwargs={"pk": enq.pk}))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(Enquiry.objects.filter(pk=enq.pk).exists())

    def test_agent_cannot_delete_home_loan_callback(self):
        from Enquiry.models import Enquiry, EnquiryType
        enq = Enquiry.objects.create(
            name="Callback User",
            mobile="9999990012",
            email="owner_hl_del@citynest.com",
            message="Topic: Home Loan",
            enquiry_type=EnquiryType.CALL,
            contact_type="call",
            buyer=self.owner_user,
        )
        self.client.force_authenticate(user=self.agent_user)
        res = self.client.delete(reverse("home-loan-instant-callback-detail", kwargs={"pk": enq.pk}))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Enquiry.objects.filter(pk=enq.pk).exists())


class PublicLoanAndTransferGuestAccessTests(APITestCase):
    def setUp(self):
        self.active_listing = BankListing.objects.create(
            bank_name="SBI Home Loans",
            loan_type="Home Loan",
            sub_loan_type="Loan Transfer",
            interest_rate=8.35,
            is_active=True,
        )
        self.inactive_listing = BankListing.objects.create(
            bank_name="Hidden Bank",
            loan_type="Home Loan",
            sub_loan_type="Flat",
            interest_rate=9.50,
            is_active=False,
        )

    def test_guest_can_view_public_bank_listings_only_active(self):
        for url in (
            "/api/bank-listing/",
            "/api/bank-listings/",
            "/api/home-loans/bank-listings/",
            "/api/loans/bank-listings/",
        ):
            res = self.client.get(url)
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            names = [row["bankName"] for row in res.data]
            self.assertIn("SBI Home Loans", names)
            self.assertNotIn("Hidden Bank", names)

        res_detail = self.client.get(f"/api/bank-listing/{self.active_listing.id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(res_detail.data["bankName"], "SBI Home Loans")

        res_inactive = self.client.get(f"/api/bank-listing/{self.inactive_listing.id}/")
        self.assertEqual(res_inactive.status_code, status.HTTP_404_NOT_FOUND)

    def test_guest_loan_transfer_and_applications_get_and_post(self):
        # Guest GET returns empty list (no 401 redirect, no leaked PII)
        for url in (
            "/api/loan-transfer/",
            "/api/home-loans/loan-transfer/",
            "/api/loan-against-property/",
            "/api/home-loans/applications/",
        ):
            res = self.client.get(url)
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data, [])

        # Guest POST loan transfer works
        res_post = self.client.post(
            "/api/loan-transfer/",
            {
                "name": "Guest Buyer",
                "phone": "9876501234",
                "loanAmount": 3500000,
                "currentLender": "Old Bank",
                "currentInterestRate": "9.25%",
            },
            format="json",
        )
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res_post.data["success"])

        # Subsequent guest GET still returns [] (guest cannot see submitted leads)
        res_after = self.client.get("/api/loan-transfer/")
        self.assertEqual(res_after.status_code, status.HTTP_200_OK)
        self.assertEqual(res_after.data, [])
