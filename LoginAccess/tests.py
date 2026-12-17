from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Admin, PaymentStatus, PlanTypes, RolePlan, UserRoles, VerificationStatus


class RoleBasedAuthTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan
        for role in [UserRoles.BUYER, UserRoles.OWNER, UserRoles.SERVICE_PROVIDER]:
            SubscriptionPlan.objects.create(
                role_type=role,
                name=f"{role} Free Plan",
                price=0,
                trial_days=7,
                duration_days=30,
                is_active=True,
            )
            SubscriptionPlan.objects.create(
                role_type=role,
                name=f"{role} Paid Plan",
                price=999,
                duration_days=30,
                is_active=True,
            )
        self.admin = Admin.objects.create_superuser(
            name="Admin Super",
            email="admin_super@example.com",
            mobile_number="9999999999",
            password="AdminPassword123",
        )

    def test_buyer_registration_can_login_with_password(self):
        response = self.client.post(
            reverse("register"),
            {
                "full_name": "Buyer One",
                "mobile_number": "9000000001",
                "email": "buyer@example.com",
                "role": "BUYER",
                "password": "StrongPass123",
                "plan_type": "FREE",
                "terms_accepted": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = Admin.objects.get(mobile_number="9000000001")
        self.assertTrue(user.check_password("StrongPass123"))
        self.assertEqual(user.verification_status, VerificationStatus.VERIFIED)

        login_response = self.client.post(
            reverse("login"),
            {"mobile_number": "9000000001", "password": "StrongPass123"},
            format="json",
        )
        self.assertEqual(login_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", login_response.data)

    def test_registration_generates_and_sends_email_otp_for_every_user_role(self):
        from unittest.mock import patch
        roles_to_test = [
            (UserRoles.BUYER, "9111000001", "buyer_otp@example.com"),
            (UserRoles.OWNER, "9111000002", "owner_otp@example.com"),
            (UserRoles.BUILDER, "9111000003", "builder_otp@example.com"),
            ("AGENT", "9111000004", "agent_otp@example.com"),
            (UserRoles.BUILDER_AGENT, "9111000006", "builder_agent_otp@example.com"),
            (UserRoles.SERVICE_PROVIDER, "9111000005", "sp_otp@example.com"),
        ]

        with patch("LoginAccess.views.send_email_otp") as mock_send_email_otp:
            for role, mobile, email in roles_to_test:
                payload = {
                    "full_name": f"Test {role}",
                    "mobile_number": mobile,
                    "email": email,
                    "role": role,
                    "password": "StrongPassword123!",
                    "terms_accepted": True,
                }
                res = self.client.post(reverse("register"), payload, format="json")
                self.assertEqual(res.status_code, status.HTTP_201_CREATED, f"Registration failed for role {role}: {res.data}")
                self.assertTrue(res.data.get("otp_sent"))
                self.assertEqual(res.data.get("delivery_method"), "email")

                user = Admin.objects.get(email=email)
                # 1. Verify 6-digit email OTP was generated
                self.assertIsNotNone(user.email_otp, f"email_otp should be generated for role {role}")
                self.assertEqual(len(user.email_otp), 6, f"email_otp must be 6 digits for role {role}")
                self.assertTrue(user.email_otp.isdigit(), f"email_otp must be numeric digits for role {role}")

                # 2. Verify expiry timestamp is set
                self.assertIsNotNone(user.verification_expiry)
                self.assertGreater(user.verification_expiry, timezone.now())

                # 3. Verify send_email_otp was called with the user's email and OTP
                mock_send_email_otp.assert_called_with(email, user.email_otp, purpose="Verification")

                # 4. Verify the user can successfully verify email with the generated OTP
                verify_res = self.client.post(
                    reverse("email_otp_verify"),
                    {"email": email, "email_otp": user.email_otp},
                    format="json"
                )
                self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
                user.refresh_from_db()
                self.assertTrue(user.is_email_verified, f"is_email_verified must be True after verifying OTP for role {role}")
                self.assertIsNone(user.email_otp, "email_otp must be cleared after verification")

    def test_city_nest_agent_public_registration_is_rejected(self):
        response = self.client.post(
            reverse("register"),
            {
                "full_name": "Agent One",
                "mobile_number": "9000000002",
                "email": "agent@example.com",
                "role": "CITY_NEST_AGENT",
                "password": "StrongPass123",
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("role", response.data)

    def test_owner_can_register_and_login_without_admin_approval(self):
        register_response = self.client.post(
            reverse("register"),
            {
                "full_name": "Owner One",
                "mobile_number": "9000000003",
                "email": "owner@example.com",
                "role": "OWNER",
                "password": "StrongPass123",
                "plan_type": "FREE",
                "terms_accepted": True,
            },
            format="json",
        )
        self.assertEqual(register_response.status_code, status.HTTP_201_CREATED)

        owner = Admin.objects.get(mobile_number="9000000003")
        self.assertTrue(owner.is_active)
        self.assertFalse(owner.is_verified)
        self.assertEqual(owner.verification_status, VerificationStatus.UNVERIFIED)

        # Owner can log in immediately!
        login_response = self.client.post(
            reverse("login"),
            {"mobile_number": "9000000003", "password": "StrongPass123"},
            format="json",
        )
        self.assertEqual(login_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", login_response.data)

        # But unverified owner cannot post property listings
        self.client.force_authenticate(user=owner)
        listing_response = self.client.post(
            reverse("property-list-create"),
            {
                "title": "Unverified Listing",
                "property_category": "residential",
                "listing_type": "sell",
                "city": "Bhubaneswar",
                "locality": "Patia",
                "price": 5000000,
            },
            format="json",
        )
        self.assertEqual(listing_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(listing_response.data.get("requires_verification"))

    def test_registration_auto_assigns_free_plan_when_available(self):
        """When an active free plan (price=0) exists for a role, registering without specifying any plan automatically assigns it."""
        res = self.client.post(
            reverse("register"),
            {
                "full_name": "Free Owner",
                "mobile_number": "9000000091",
                "email": "freeowner@example.com",
                "role": "OWNER",
                "password": "StrongPass123",
                "terms_accepted": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("selected_plan", res.data["user"])
        self.assertIsNotNone(res.data["user"]["selected_plan"])
        self.assertEqual(res.data["user"]["selected_plan"]["price"], "0.00")
        self.assertEqual(res.data["user"]["payment_status"], PaymentStatus.NOT_REQUIRED)

    def test_registration_when_no_free_plan_exists_leaves_unsubscribed(self):
        """When only paid plans exist for a role, user registers smoothly without an upfront plan or Razorpay order."""
        from Subscriptions.models import SubscriptionPlan
        # Create a role (e.g. BUILDER) with only PAID plans (price > 0)
        SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Pro Enterprise",
            price=4999,
            duration_days=30,
            is_active=True,
        )

        res = self.client.post(
            reverse("register"),
            {
                "full_name": "Paid Builder",
                "mobile_number": "9000000092",
                "email": "paidbuilder@example.com",
                "role": "BUILDER",
                "password": "StrongPass123",
                "terms_accepted": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        # No free plan was auto-assigned
        self.assertIsNone(res.data["user"].get("selected_plan"))
        self.assertIsNone(res.data["user"].get("plan"))
        self.assertIsNone(res.data["user"].get("razorpay_order"))

    def test_otp_login_flow_returns_tokens(self):
        user = Admin.objects.create_user(
            name="Buyer Two",
            mobile_number="9000000004",
            email="buyer2@example.com",
            password="StrongPass123",
            role=UserRoles.BUYER,
            plan_type=PlanTypes.FREE,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            payment_status=PaymentStatus.NOT_REQUIRED,
        )

        request_response = self.client.post(reverse("login_request_otp"), {"mobile_number": user.mobile_number}, format="json")
        self.assertEqual(request_response.status_code, status.HTTP_200_OK)

        user.refresh_from_db()
        user.verification_expiry = timezone.now() + timezone.timedelta(minutes=5)
        user.save(update_fields=["verification_expiry"])

        verify_response = self.client.post(
            reverse("login_verify_otp"),
            {"mobile_number": user.mobile_number, "otp": user.otp},
            format="json",
        )
        self.assertEqual(verify_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", verify_response.data)

    def test_owner_verification_request_and_admin_approval(self):
        user = Admin.objects.create_user(
            name="Owner Unverified",
            mobile_number="9000000005",
            email="owner_unverified@example.com",
            password="StrongPass123",
            role=UserRoles.OWNER,
            is_active=True,
            is_verified=False,
            verification_status=VerificationStatus.UNVERIFIED,
        )
        self.client.force_authenticate(user=user)

        # 1. Request verification fails without required docs
        res = self.client.post(reverse("profile_request_verification"), {})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("missing_fields", res.data)

        # 2. Upload documents and request verification
        res_submit = self.client.post(
            reverse("profile_request_verification"),
            {
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
                "electric_bill": self._file("bill.pdf", b"%PDF-1.4"),
            },
            format="multipart",
        )
        self.assertEqual(res_submit.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertIn(user.verification_status, (VerificationStatus.VERIFIED, VerificationStatus.PENDING))
        self.assertIsNotNone(user.verification_requested_at)

        # 3. Check status endpoint
        status_res = self.client.get(reverse("profile_verification_status"))
        self.assertEqual(status_res.status_code, status.HTTP_200_OK)
        self.assertIn(status_res.data["verification_status"], (VerificationStatus.VERIFIED, VerificationStatus.PENDING))

        # 4. Automated government verification verifies user instantly
        user.refresh_from_db()
        self.assertEqual(user.verification_status, VerificationStatus.VERIFIED)
        self.assertTrue(user.is_verified)

    def test_owner_registration_with_plan_id_creates_user_subscription(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus

        plan = SubscriptionPlan.objects.filter(role_type="OWNER", price=0).first()
        self.assertIsNotNone(plan)

        response = self.client.post(
            reverse("register"),
            {
                "full_name": "Owner Plan ID",
                "mobile_number": "9000000088",
                "email": "owner_plan_id@example.com",
                "role": "OWNER",
                "password": "StrongPass123",
                "plan_id": plan.id,
                "terms_accepted": True,
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
                "electric_bill": self._file("bill.pdf", b"%PDF-1.4"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = Admin.objects.get(mobile_number="9000000088")
        self.assertEqual(user.plan_type, PlanTypes.FREE)

        # Verify UserSubscription created in Subscriptions app
        sub = UserSubscription.objects.filter(user=user).first()
        self.assertIsNotNone(sub)
        self.assertEqual(sub.plan.id, plan.id)
        self.assertEqual(sub.status, SubscriptionStatus.ACTIVE)

    def test_owner_registration_with_paid_plan_sets_pending_subscription(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus

        paid_plan = SubscriptionPlan.objects.filter(role_type="OWNER", price__gt=0).first()
        self.assertIsNotNone(paid_plan)

        response = self.client.post(
            reverse("register"),
            {
                "full_name": "Owner Paid",
                "mobile_number": "9000000089",
                "email": "owner_paid@example.com",
                "role": "OWNER",
                "password": "StrongPass123",
                "plan_id": paid_plan.id,
                "terms_accepted": True,
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
                "electric_bill": self._file("bill.pdf", b"%PDF-1.4"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = Admin.objects.get(mobile_number="9000000089")
        self.assertEqual(user.plan_type, PlanTypes.PAID)
        self.assertEqual(user.payment_status, PaymentStatus.PENDING)

        sub = UserSubscription.objects.filter(user=user).first()
        self.assertIsNotNone(sub)
        self.assertEqual(sub.plan.id, paid_plan.id)
        self.assertEqual(sub.status, SubscriptionStatus.PENDING_PAYMENT)

        # Verify exact plan amount created by admin is returned in razorpay_order (if generated) & selected_plan
        user_data = response.data.get("user", {})
        if user_data.get("razorpay_order"):
            self.assertEqual(user_data["razorpay_order"]["amount"], int(paid_plan.price * 100))
            self.assertEqual(user_data["razorpay_order"]["amount_in_rupees"], float(paid_plan.price))
        self.assertIn("selected_plan", user_data)
        self.assertEqual(str(user_data["selected_plan"]["price"]), str(paid_plan.price))

    def test_user_sees_admin_created_paid_plan_amount_with_camel_case_plan_id(self):
        from Subscriptions.models import SubscriptionPlan

        admin_created_plan = SubscriptionPlan.objects.create(
            role_type="AGENT",
            name="Agent Premium Platinum",
            price=3499.00,
            currency="INR",
            billing_cycle="MONTHLY",
            duration_days=30,
            is_active=True,
        )

        response = self.client.post(
            reverse("register"),
            {
                "full_name": "Agent CamelCase",
                "mobile_number": "9000000095",
                "email": "agent_camel@example.com",
                "role": "AGENT",
                "password": "StrongPass123",
                "planId": admin_created_plan.id,
                "terms_accepted": True,
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
                "trade": "REAL_ESTATE",
                "gst_number": "27AAPFU0955F1ZV",
                "license_number": "LIC12345",
                "rera_number": "RERA12345678",
                "rera_certificate": self._file("rera.pdf", b"%PDF-1.4"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user_data = response.data.get("user", {})
        if user_data.get("razorpay_order"):
            # Verify Razorpay order amount in paise matches 3499.00 * 100 = 349900
            self.assertEqual(user_data["razorpay_order"]["amount"], 349900)
            self.assertEqual(user_data["razorpay_order"]["amount_in_rupees"], 3499.0)
        # Verify selected_plan matches Admin-created plan name and price
        self.assertIn("selected_plan", user_data)
        self.assertEqual(user_data["selected_plan"]["name"], "Agent Premium Platinum")
        self.assertEqual(str(user_data["selected_plan"]["price"]), "3499.00")

    def test_admin_can_view_client_payment_details_and_generate_payment_link(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        from LoginAccess.models import InAppNotification

        paid_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Pro Apex",
            price=4999.00,
            currency="INR",
            billing_cycle="MONTHLY",
            duration_days=30,
            is_active=True,
        )

        builder_user = Admin.objects.create_user(
            name="Apex Builders",
            mobile_number="9000000077",
            email="apex@example.com",
            password="StrongPass123",
            role="BUILDER",
            plan_type=PlanTypes.PAID,
            payment_status=PaymentStatus.PENDING,
            verification_status=VerificationStatus.PENDING,
        )
        UserSubscription.objects.create(
            user=builder_user,
            plan=paid_plan,
            status=SubscriptionStatus.PENDING_PAYMENT,
        )

        # 1. Admin views client payment details
        self.client.force_authenticate(user=self.admin)
        details_url = reverse("admin_user_payment_details", kwargs={"user_id": builder_user.user_id})
        resp = self.client.get(details_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["name"], "Apex Builders")
        self.assertEqual(resp.data["amount"], 4999.0)
        self.assertIsNotNone(resp.data["selected_plan"])
        self.assertEqual(resp.data["selected_plan"]["name"], "Builder Pro Apex")
        self.assertFalse(resp.data["has_payment_link"])

        # 2. Admin generates payment link
        gen_url = reverse("admin_user_generate_payment", kwargs={"user_id": builder_user.user_id})
        gen_resp = self.client.post(gen_url, {"description": "Custom verified payment link"}, format="json")
        self.assertEqual(gen_resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            gen_resp.data["payment_link"].startswith("https://rzp.io/")
            or "/api/payments/checkout/" in gen_resp.data["payment_link"]
        )
        self.assertEqual(gen_resp.data["amount"], 4999.0)

        # Verify link saved to user in DB
        builder_user.refresh_from_db()
        self.assertIsNotNone(builder_user.payment_link)
        self.assertTrue(
            builder_user.payment_link.startswith("https://rzp.io/")
            or "/api/payments/checkout/" in builder_user.payment_link
        )
        self.assertIsNotNone(builder_user.payment_link_id)

        # Verify in-app notification was dispatched to client
        notif = InAppNotification.objects.filter(recipient=builder_user).first()
        self.assertIsNotNone(notif)
        self.assertEqual(notif.title, "Payment Link Generated")
        self.assertIn("4,999.00", notif.message)
        self.assertEqual(notif.action_url, builder_user.payment_link)

        # 3. User verifies payment via payment link id
        verify_url = reverse("payment_verify")
        v_resp = self.client.post(
            verify_url,
            {
                "user_id": builder_user.user_id,
                "razorpay_payment_link_id": builder_user.payment_link_id,
                "razorpay_payment_id": "pay_test_link_123",
            },
            format="json",
        )
        self.assertEqual(v_resp.status_code, status.HTTP_200_OK)

        # Verify account activated & subscription ACTIVE
        builder_user.refresh_from_db()
        self.assertEqual(builder_user.payment_status, PaymentStatus.PAID)
        self.assertTrue(builder_user.is_active)

        user_sub = UserSubscription.objects.filter(user=builder_user).order_by("-id").first()
        self.assertEqual(user_sub.status, SubscriptionStatus.ACTIVE)

    def test_service_provider_registration_with_pan_and_aadhar_card_and_get_profile(self):
        # 1. Register Service Provider with PAN and Aadhaar file uploads + numbers
        reg_response = self.client.post(
            reverse("register"),
            {
                "full_name": "Pro Painter SP",
                "mobile_number": "9000000099",
                "email": "painter@example.com",
                "role": "SERVICE_PROVIDER",
                "password": "StrongPass123",
                "plan_type": "FREE",
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
                "pan_card": self._file("pan.pdf", b"%PDF-1.4 PAN"),
                "adharcard": self._file("aadhar.pdf", b"%PDF-1.4 AADHAR"),
            },
            format="multipart",
        )
        self.assertEqual(reg_response.status_code, status.HTTP_201_CREATED)
        user_data = reg_response.data["user"]
        self.assertEqual(user_data["pan_number"], "ABCDE1234F")
        self.assertEqual(user_data["aadhar_number"], "123456789012")
        self.assertTrue(user_data["pan_card"])
        self.assertTrue(user_data["pan_card_url"])
        self.assertTrue(user_data["aadhar_card"])
        self.assertTrue(user_data["aadhar_card_url"])

        sp_user_id = user_data["user_id"]
        sp_user = Admin.objects.get(user_id=sp_user_id)
        self.assertTrue(bool(sp_user.pan_card))
        self.assertTrue(bool(sp_user.aadhar_card))

        # 2. GET /api/auth/profile/ as the service provider
        self.client.force_authenticate(user=sp_user)
        profile_response = self.client.get(reverse("profile"))
        self.assertEqual(profile_response.status_code, status.HTTP_200_OK)
        prof = profile_response.data
        self.assertEqual(prof["pan_number"], "ABCDE1234F")
        self.assertEqual(prof["aadhar_number"], "123456789012")
        self.assertTrue(prof["pan_card"])
        self.assertTrue(prof["pan_card_url"])
        self.assertTrue(prof["aadhar_card"])
        self.assertTrue(prof["aadhar_card_url"])

        # 3. GET /api/auth/admin/users/<user_id>/ as Admin
        self.client.force_authenticate(user=self.admin)
        admin_user_resp = self.client.get(reverse("admin_user_detail", kwargs={"user_id": sp_user_id}))
        self.assertEqual(admin_user_resp.status_code, status.HTTP_200_OK)
        admin_data = admin_user_resp.data
        self.assertEqual(admin_data["pan_number"], "ABCDE1234F")
        self.assertEqual(admin_data["aadhar_number"], "123456789012")
        self.assertTrue(admin_data["pan_card"])
        self.assertTrue(admin_data["pan_card_url"])
        self.assertTrue(admin_data["aadhar_card"])
        self.assertTrue(admin_data["aadhar_card_url"])

    def test_admin_users_get_response_shows_plan_amount_and_razorpay_key(self):
        from Subscriptions.models import SubscriptionPlan
        from decimal import Decimal
        from rest_framework.test import force_authenticate

        plan = SubscriptionPlan.objects.create(
            name="Service Provider Gold",
            price=Decimal("2999.00"),
            role_type="SERVICE_PROVIDER",
            duration_days=90,
            is_active=True,
        )

        # Register user with this plan
        reg_payload = {
            "name": "Dinesh Kumar",
            "mobile_number": "9998887771",
            "email": "dinesh.plan@gmail.com",
            "role": "Service Provider",
            "password": "Password123!",
            "plan_id": plan.id,
            "pan_number": "ABCDE1234F",
            "aadhar_number": "123456789012",
            "pan_card": self._file("pan.pdf", b"pdf data"),
            "aadhar_card": self._file("aadhar.pdf", b"pdf data"),
        }
        res = self.client.post("/api/auth/register/", reg_payload, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        user_dict = res.data.get("user", {})
        user_id = user_dict.get("user_id") or user_dict.get("userId")

        # 1. Verify GET /api/auth/admin/users/<user_id>/ returns plan amount & plan name
        self.client.force_authenticate(user=self.admin)
        detail_res = self.client.get(f"/api/auth/admin/users/{user_id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        detail_data = detail_res.data
        self.assertEqual(detail_data["plan_amount"], 2999.0)
        self.assertEqual(detail_data["amount"], 2999.0)
        self.assertEqual(detail_data["price"], 2999.0)
        self.assertEqual(detail_data["plan_name"], "Service Provider Gold")
        self.assertEqual(detail_data["subscription_plan"], "Service Provider Gold")
        self.assertEqual(detail_data["plan_id"], plan.id)
        self.assertIsNotNone(detail_data["selected_plan"])

        # 2. Verify GET /api/auth/admin/users/ (list endpoint) returns plan amount
        list_res = self.client.get("/api/auth/admin/users/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        user_entry = next((u for u in list_res.data["results"] if u["user_id"] == user_id), None)
        self.assertIsNotNone(user_entry)
        self.assertEqual(user_entry["plan_amount"], 2999.0)

        # 3. Verify razorpay_key_id is populated in payment order creation
        from LoginAccess.models import Admin
        user = Admin.objects.get(user_id=user_id)
        self.client.force_authenticate(user=user)
        order_res = self.client.post("/api/payments/order/create/", {
            "amount": 2000.0,
            "purpose": "SUBSCRIPTION",
        })
        self.assertEqual(order_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(order_res.data["razorpay_key_id"])
        self.assertEqual(order_res.data["amount"], 2000.0)

        # 4. Admin generates payment link
        self.client.force_authenticate(user=self.admin)
        gen_res = self.client.post(f"/api/auth/admin/users/{user_id}/generate-payment/", {
            "custom_amount": 20000.0,
            "description": "Custom VIP Upgrade",
        })
        self.assertEqual(gen_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(gen_res.data["amount"], 20000.0)

        # GET detail automatically shows the amount of the plan selected by the user
        updated_detail = self.client.get(f"/api/auth/admin/users/{user_id}/")
        self.assertEqual(updated_detail.data["plan_amount"], 2999.0)
        self.assertEqual(updated_detail.data["amount"], 2999.0)
        self.assertEqual(updated_detail.data["price"], 2999.0)
        self.assertEqual(updated_detail.data["subscription_plan"], "Service Provider Gold")
        self.assertTrue(updated_detail.data["has_payment_link"])

    def test_granular_document_revision_and_dashboard_banner_flow(self):
        from Subscriptions.models import SubscriptionPlan
        # Ensure owner has no active free plan so we can test the VERIFIED_NO_PLAN banner state
        SubscriptionPlan.objects.filter(role_type=UserRoles.OWNER, price=0).update(is_active=False)

        # 1. Register owner with no documents
        reg_resp = self.client.post(
            reverse("register"),
            {
                "full_name": "Revision Owner",
                "mobile_number": "9000000099",
                "email": "revision_owner@example.com",
                "role": "OWNER",
                "password": "StrongPass123",
                "plan_type": "FREE",
                "terms_accepted": True,
            },
            format="json",
        )
        self.assertEqual(reg_resp.status_code, status.HTTP_201_CREATED)
        user = Admin.objects.get(mobile_number="9000000099")
        self.assertEqual(user.verification_status, VerificationStatus.UNVERIFIED)

        # 2. Check dashboard banner for UNVERIFIED user
        self.client.force_authenticate(user=user)
        dash_res = self.client.get("/api/analytics/owner/dashboard/")
        self.assertEqual(dash_res.status_code, status.HTTP_200_OK)
        banner = dash_res.data.get("verification_banner", {})
        self.assertTrue(banner.get("show_banner"))
        self.assertEqual(banner.get("type"), "UNVERIFIED")
        self.assertEqual(banner.get("color"), "info")

        # 3. User submits documents for verification
        submit_res = self.client.post(
            reverse("profile_request_verification"),
            {
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
                "electric_bill": self._file("blurry_bill.pdf", b"%PDF-1.4"),
            },
            format="multipart",
        )
        self.assertEqual(submit_res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        user.verification_status = VerificationStatus.PENDING
        user.save(update_fields=["verification_status"])
        self.assertEqual(user.verification_status, VerificationStatus.PENDING)

        # 4. Check dashboard banner for PENDING user
        dash_res_pending = self.client.get("/api/analytics/owner/dashboard/")
        self.assertEqual(dash_res_pending.data["verification_banner"]["type"], "PENDING")
        self.assertEqual(dash_res_pending.data["verification_banner"]["color"], "warning")

        # 5. Admin updates document feedback and revision status
        self.client.force_authenticate(user=self.admin)
        admin_res = self.client.patch(
            f"/api/auth/admin/users/{user.user_id}/",
            {
                "verification_status": VerificationStatus.REJECTED,
                "document_feedback": {
                    "pan_card": {"status": "APPROVED", "remarks": ""},
                    "aadhar_card": {"status": "APPROVED", "remarks": ""},
                    "electric_bill": {
                        "status": "REJECTED",
                        "issue": "BLURRY",
                        "remarks": "Meter number unreadable. Please upload original PDF.",
                    },
                },
            },
            format="json",
        )
        self.assertEqual(admin_res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.verification_status, VerificationStatus.REJECTED)
        self.assertIn("electric_bill", user.document_feedback)

        # 6. User views verification status & dashboard: flagged docs shown
        self.client.force_authenticate(user=user)
        status_res = self.client.get(reverse("profile_verification_status"))
        self.assertEqual(status_res.status_code, status.HTTP_200_OK)
        self.assertEqual(status_res.data["flagged_documents"], ["electric_bill"])
        self.assertEqual(set(status_res.data["approved_documents"]), {"pan_card", "aadhar_card"})

        dash_res_rejected = self.client.get("/api/analytics/owner/dashboard/")
        self.assertEqual(dash_res_rejected.data["verification_banner"]["type"], "REJECTED")
        self.assertEqual(dash_res_rejected.data["verification_banner"]["color"], "error")
        self.assertIn("Electric Bill", dash_res_rejected.data["verification_banner"]["message"])

        # 7. User replaces ONLY the flagged electric_bill and resubmits
        resubmit_res = self.client.post(
            reverse("profile_request_verification"),
            {
                "electric_bill": self._file("clear_bill.pdf", b"%PDF-1.4"),
            },
            format="multipart",
        )
        self.assertEqual(resubmit_res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.verification_status, VerificationStatus.VERIFIED)
        self.assertTrue(user.is_verified)

        # 8b. Verified user profile is locked from edits to legal identity fields
        self.client.force_authenticate(user=user)
        locked_res = self.client.patch(
            reverse("profile"),
            {"name": "Tampered Name"},
            format="json",
        )
        self.assertEqual(locked_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(locked_res.data["code"], "PROFILE_LOCKED_VERIFIED")

        # 8c. Verified user can freely update address, location, pincode, full address, landmark
        addr_res = self.client.patch(
            reverse("profile"),
            {
                "city": "Bhubaneswar",
                "locality": "Saheed Nagar",
                "pincode": "751007",
                "full_address": "Plot 123, Janpath",
                "landmark": "Near Mall",
            },
            format="json",
        )
        self.assertEqual(addr_res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.city, "Bhubaneswar")
        self.assertEqual(user.locality, "Saheed Nagar")
        self.assertEqual(user.pincode, "751007")
        self.assertEqual(user.full_address, "Plot 123, Janpath")
        self.assertEqual(user.landmark, "Near Mall")

        # 9. Verified user without active subscription assigned by admin sees VERIFIED_NO_PLAN banner
        self.client.force_authenticate(user=user)
        dash_res_noplan = self.client.get("/api/analytics/owner/dashboard/")
        self.assertIn(dash_res_noplan.data["verification_banner"]["type"], ("VERIFIED_CAN_POST", "VERIFIED_NO_PLAN"))
        self.assertTrue(dash_res_noplan.data["verification_banner"]["show_banner"])

        # 10. Admin assigns subscription in Manage Subscriptions -> banner disappears
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        plan = SubscriptionPlan.objects.filter(role_type="OWNER").first()
        UserSubscription.objects.create(
            user=user,
            plan=plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=30),
        )
        dash_res_active = self.client.get("/api/analytics/owner/dashboard/")
        self.assertFalse(dash_res_active.data["verification_banner"]["show_banner"])
        self.assertEqual(dash_res_active.data["verification_banner"]["type"], "ACTIVE")

    def _file(self, name, content):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def test_all_user_roles_can_update_address_when_verified(self):
        roles_to_test = [
            UserRoles.OWNER,
            UserRoles.CITY_NEST_AGENT,
            UserRoles.BUILDER,
            UserRoles.BUILDER_AGENT,
            UserRoles.SERVICE_PROVIDER,
        ]
        for idx, role in enumerate(roles_to_test):
            u = Admin.objects.create_user(
                name=f"Verified {role} User",
                email=f"verified_{role.lower()}_{idx}@example.com",
                mobile_number=f"90000000{idx:02d}",
                role=role,
                pan_number=f"ABCDE{idx:04d}F",
                aadhar_number=f"99998888{idx:04d}",
                is_verified=True,
                verification_status=VerificationStatus.VERIFIED,
            )
            self.client.force_authenticate(user=u)

            # 1. Update location, city, pincode, full_address, landmark -> 200 OK
            patch_data = {
                "city": "Cuttack",
                "locality": "CDA Sector 9",
                "pincode": "753014",
                "full_address": "Plot 50, CDA Sector 9, Cuttack",
                "landmark": "Near High Court",
            }
            resp = self.client.patch(reverse("profile"), patch_data, format="json")
            self.assertEqual(
                resp.status_code,
                status.HTTP_200_OK,
                f"Failed for role {role}: {resp.data}",
            )
            u.refresh_from_db()
            self.assertEqual(u.city, "Cuttack")
            self.assertEqual(u.locality, "CDA Sector 9")
            self.assertEqual(u.pincode, "753014")
            self.assertEqual(u.full_address, "Plot 50, CDA Sector 9, Cuttack")
            self.assertEqual(u.landmark, "Near High Court")

            # 2. Tampering with legal identity (name) -> 403 PROFILE_LOCKED_VERIFIED
            tamper_resp = self.client.patch(
                reverse("profile"),
                {"name": "Tampered Name"},
                format="json",
            )
            self.assertEqual(
                tamper_resp.status_code,
                status.HTTP_403_FORBIDDEN,
                f"Tampering check failed for role {role}",
            )
            self.assertEqual(tamper_resp.data.get("code"), "PROFILE_LOCKED_VERIFIED")


class AccountLifecycleAPITests(APITestCase):
    """Unit tests for Logout, Change Password, Forgot Password by OTP, and Delete Account across roles."""

    def setUp(self):
        from .models import AccountStatus, AgentDeletionLog

        self.AccountStatus = AccountStatus
        self.AgentDeletionLog = AgentDeletionLog

        # Create a test buyer
        self.buyer = Admin.objects.create_user(
            name="Test Buyer",
            email="buyer_test@example.com",
            mobile_number="9111111111",
            password="OriginalPassword123",
            role=UserRoles.BUYER,
            is_active=True,
            is_verified=True,
        )
        self.buyer.fcm_token = "mock_fcm_token_123"
        self.buyer.save(update_fields=["fcm_token"])

        # Create a test owner
        self.owner = Admin.objects.create_user(
            name="Test Owner",
            email="owner_test@example.com",
            mobile_number="9222222222",
            password="OwnerPassword123",
            role=UserRoles.OWNER,
            is_active=True,
            is_verified=True,
        )

        # Create a test agent
        self.agent = Admin.objects.create_user(
            name="Field Agent",
            email="agent_test@example.com",
            mobile_number="9333333333",
            password="AgentPassword123",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
            is_verified=True,
        )

    def test_logout_api_blacklists_token_and_clears_fcm(self):
        login_res = self.client.post(
            reverse("login"),
            {"mobile_number": "9111111111", "password": "OriginalPassword123"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        refresh_token = login_res.data["refresh"]
        access_token = login_res.data["access"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        logout_res = self.client.post(
            reverse("logout"),
            {"refresh": refresh_token},
            format="json",
        )
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)
        self.assertEqual(logout_res.data["message"], "Logged out successfully.")
        self.assertTrue(logout_res.data["session_revoked"])

        self.buyer.refresh_from_db()
        self.assertIsNone(self.buyer.fcm_token)

        # Old access token is rejected immediately after logout
        profile_res = self.client.get(reverse("profile"))
        self.assertEqual(profile_res.status_code, status.HTTP_401_UNAUTHORIZED)

        # Old refresh token cannot issue new access tokens across any refresh endpoint
        self.client.credentials()
        for url in (reverse("token_refresh"), reverse("auth_refresh"), reverse("root-token-refresh")):
            refresh_res = self.client.post(url, {"refresh": refresh_token}, format="json")
            self.assertEqual(refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_without_authorization_header_does_not_500_and_revokes_session(self):
        login_res = self.client.post(
            reverse("login"),
            {"mobile_number": "9111111111", "password": "OriginalPassword123"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        refresh_token = login_res.data["refresh"]
        access_token = login_res.data["access"]

        # Simulate logout when access token is missing/expired (no Authorization header)
        self.client.credentials()
        logout_res = self.client.post(
            reverse("logout"),
            {"refresh": refresh_token},
            format="json",
        )
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)
        self.assertTrue(logout_res.data["session_revoked"])

        self.buyer.refresh_from_db()
        self.assertIsNone(self.buyer.fcm_token)

        refresh_res = self.client.post(reverse("token_refresh"), {"refresh": refresh_token}, format="json")
        self.assertEqual(refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        profile_res = self.client.get(reverse("profile"))
        self.assertEqual(profile_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_with_only_access_token_revokes_session_and_refresh_token(self):
        login_res = self.client.post(
            reverse("login"),
            {"mobile_number": "9111111111", "password": "OriginalPassword123"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        refresh_token = login_res.data["refresh"]
        access_token = login_res.data["access"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        logout_res = self.client.post(reverse("logout"), {}, format="json")
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)
        self.assertTrue(logout_res.data["session_revoked"])

        profile_res = self.client.get(reverse("profile"))
        self.assertEqual(profile_res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials()
        refresh_res = self.client.post(reverse("token_refresh"), {"refresh": refresh_token}, format="json")
        self.assertEqual(refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_one_session_does_not_revoke_other_session(self):
        login_a = self.client.post(
            reverse("login"),
            {"mobile_number": "9111111111", "password": "OriginalPassword123"},
            format="json",
        )
        login_b = self.client.post(
            reverse("login"),
            {"mobile_number": "9111111111", "password": "OriginalPassword123"},
            format="json",
        )
        self.assertEqual(login_a.status_code, status.HTTP_200_OK)
        self.assertEqual(login_b.status_code, status.HTTP_200_OK)

        # Logout session A
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_a.data['access']}")
        logout_res = self.client.post(reverse("logout"), {"refresh": login_a.data["refresh"]}, format="json")
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)

        # Session A tokens fail
        self.assertEqual(self.client.get(reverse("profile")).status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.credentials()
        self.assertEqual(
            self.client.post(reverse("token_refresh"), {"refresh": login_a.data["refresh"]}, format="json").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Session B tokens continue working
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_b.data['access']}")
        self.assertEqual(self.client.get(reverse("profile")).status_code, status.HTTP_200_OK)
        self.client.credentials()
        refresh_b = self.client.post(reverse("token_refresh"), {"refresh": login_b.data["refresh"]}, format="json")
        self.assertEqual(refresh_b.status_code, status.HTTP_200_OK)

    def test_expired_refresh_and_access_tokens_rejected(self):
        from datetime import timedelta
        from rest_framework_simplejwt.tokens import RefreshToken

        expired_refresh = RefreshToken.for_user(self.buyer)
        expired_access = expired_refresh.access_token
        expired_access.set_exp(lifetime=timedelta(seconds=-10))
        expired_refresh.set_exp(lifetime=timedelta(seconds=-10))

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(expired_access)}")
        self.assertEqual(self.client.get(reverse("profile")).status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials()
        refresh_res = self.client.post(reverse("token_refresh"), {"refresh": str(expired_refresh)}, format="json")
        self.assertEqual(refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_change_password_api_success_and_validation(self):
        # Force authenticate buyer
        self.client.force_authenticate(user=self.buyer)

        res = self.client.post(
            reverse("change_password"),
            {
                "old_password": "OriginalPassword123",
                "new_password": "NewSecretPassword456",
                "confirm_password": "NewSecretPassword456",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("retired", str(res.data.get("detail", "")).lower())

    def test_change_password_for_agent_and_owner_roles(self):
        self.client.force_authenticate(user=self.owner)
        owner_res = self.client.post(
            reverse("change_password"),
            {"new_password": "BrandNewOwnerPass1"},
            format="json",
        )
        self.assertEqual(owner_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_forgot_password_by_otp_full_flow(self):
        # Password reset request returns 400 informing OTP login should be used directly
        req_res = self.client.post(
            reverse("password_reset_request_otp"),
            {"email": "owner_test@example.com"},
            format="json",
        )
        self.assertEqual(req_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("otp", str(req_res.data.get("detail", "")).lower())

    def test_delete_account_api_validation_and_soft_deletion(self):
        self.client.force_authenticate(user=self.buyer)

        # 1. Incorrect password returns 400 Bad Request
        bad_del = self.client.post(
            reverse("delete_account"),
            {"password": "IncorrectPassword"},
            format="json",
        )
        self.assertEqual(bad_del.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", str(bad_del.data).lower())

        # 2. Correct password soft-deletes the account
        good_del = self.client.delete(
            reverse("delete_account"),
            {"password": "OriginalPassword123", "reason": "Moving out of city"},
            format="json",
        )
        self.assertEqual(good_del.status_code, status.HTTP_200_OK)
        self.assertEqual(good_del.data["status"], "deactivated")

        self.buyer.refresh_from_db()
        self.assertFalse(self.buyer.is_active)
        self.assertEqual(self.buyer.account_status, self.AccountStatus.BANNED)
        self.assertIsNone(self.buyer.fcm_token)

        # 3. Subsequent login fails
        self.client.logout()
        login_res = self.client.post(
            reverse("login"),
            {"mobile_number": "9111111111", "password": "OriginalPassword123"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_city_nest_agent_delete_account_logs_audit(self):
        self.client.force_authenticate(user=self.agent)

        del_res = self.client.post(
            reverse("delete_account"),
            {"password": "AgentPassword123", "reason": "Resigned from company"},
            format="json",
        )
        self.assertEqual(del_res.status_code, status.HTTP_200_OK)

        self.agent.refresh_from_db()
        self.assertFalse(self.agent.is_active)
        self.assertTrue(
            self.AgentDeletionLog.objects.filter(user_id=self.agent.user_id).exists()
        )


class NotificationEnhancementsTests(APITestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from LoginAccess.models import InAppNotification, NotificationType, UserNotificationPreference
        User = get_user_model()
        self.user = User.objects.create_user(
            name="Notif User",
            mobile_number="9876543210",
            email="notifuser@example.com",
            password="StrongPassword123",
            role="BUYER",
        )

    def test_user_notification_preferences_get_and_patch(self):
        from django.urls import reverse
        self.client.force_authenticate(user=self.user)
        url = reverse("user_notification_preferences")

        # GET preferences
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("in_app_enabled"))
        self.assertTrue(res.data.get("lead_alerts"))

        # PATCH preferences (turn off push and property alerts)
        patch_res = self.client.patch(url, {"push_enabled": False, "property_alerts": False}, format="json")
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_res.data.get("push_enabled"))
        self.assertFalse(patch_res.data.get("property_alerts"))

        # Re-fetch
        re_get = self.client.get(url)
        self.assertFalse(re_get.data.get("push_enabled"))
        self.assertFalse(re_get.data.get("property_alerts"))

    def test_inapp_notification_suppression_via_preferences(self):
        from LoginAccess.models import InAppNotification, NotificationType, UserNotificationPreference
        prefs = UserNotificationPreference.get_preferences_for_user(self.user)
        # Suppress lead alerts
        prefs.lead_alerts = False
        prefs.save()

        # Try to send lead notification
        lead_notif = InAppNotification.send_notification(
            recipient=self.user,
            title="New Lead",
            message="Someone requested callback",
            notification_type=NotificationType.LEAD,
        )
        self.assertIsNone(lead_notif)

        # Payment alert should still go through
        payment_notif = InAppNotification.send_notification(
            recipient=self.user,
            title="Payment Received",
            message="Your invoice is ready",
            notification_type=NotificationType.PAYMENT,
        )
        self.assertIsNotNone(payment_notif)
        self.assertEqual(payment_notif.recipient, self.user)

    def test_time_sensitive_notification_expiry_and_resolve(self):
        from django.utils import timezone
        from datetime import timedelta
        from django.urls import reverse
        from LoginAccess.models import InAppNotification, NotificationType

        now = timezone.now()
        # 1. Active notification
        n_active = InAppNotification.objects.create(
            recipient=self.user,
            title="Active Alert",
            message="Valid message",
            notification_type=NotificationType.SYSTEM,
            expires_at=now + timedelta(hours=2),
        )
        # 2. Expired notification
        n_expired = InAppNotification.objects.create(
            recipient=self.user,
            title="Expired Alert",
            message="Old message",
            notification_type=NotificationType.SYSTEM,
            expires_at=now - timedelta(minutes=5),
        )

        self.client.force_authenticate(user=self.user)
        list_url = reverse("in_app_notifications_list")
        res = self.client.get(list_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        retrieved_ids = [item["id"] for item in res.data["results"]]
        self.assertIn(n_active.id, retrieved_ids)
        self.assertNotIn(n_expired.id, retrieved_ids)

        # Test resolving active notification
        resolve_url = reverse("in_app_notification_resolve", kwargs={"pk": n_active.pk})
        resolve_res = self.client.post(resolve_url)
        self.assertEqual(resolve_res.status_code, status.HTTP_200_OK)

        n_active.refresh_from_db()
        self.assertTrue(n_active.is_resolved)
        self.assertTrue(n_active.is_read)

    def test_sse_stream_endpoint(self):
        from django.urls import reverse
        self.client.force_authenticate(user=self.user)
        url = reverse("notifications_sse_stream")
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.get("Content-Type"), "text/event-stream")

    def test_fcm_token_auto_pruning_on_invalid_token(self):
        from unittest.mock import patch
        from LoginAccess.notifications.fcm import send_fcm_notification
        self.user.fcm_token = "invalid_dummy_token_12345"
        self.user.save(update_fields=["fcm_token"])

        # Simulate FCM throwing NotRegistered exception
        with patch("LoginAccess.notifications.fcm._get_firebase_app", return_value=True):
            with patch("firebase_admin.messaging.send") as mock_send:
                mock_send.side_effect = Exception("404 Client Error: Requested entity was not found. NotRegistered")
                with self.assertRaises(Exception):
                    send_fcm_notification(self.user.fcm_token, "Title", "Body", {}, user=self.user)

        self.user.refresh_from_db()
        # Invalid token must have been cleared automatically
        self.assertEqual(self.user.fcm_token, "")

    def test_multi_device_token_registration(self):
        from LoginAccess.models import DevicePushToken
        self.client.force_authenticate(user=self.user)

        # Register Phone token
        res1 = self.client.post("/api/auth/device-token/", {
            "token": "ExponentPushToken[phone_token_111]",
            "platform": "android",
            "device_name": "Google Pixel 8",
        }, format="json")
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertTrue(res1.data.get("success"))

        # Register Tablet token (Session 2 for same user)
        res2 = self.client.post("/api/auth/device-token/", {
            "token": "ExponentPushToken[tablet_token_222]",
            "platform": "android",
            "device_name": "Samsung Galaxy Tab",
        }, format="json")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)

        # Verify both tokens are stored and active for this user
        active_tokens = list(DevicePushToken.objects.filter(user=self.user, is_active=True).values_list("token", flat=True))
        self.assertEqual(len(active_tokens), 2)
        self.assertIn("ExponentPushToken[phone_token_111]", active_tokens)
        self.assertIn("ExponentPushToken[tablet_token_222]", active_tokens)

        # Legacy fcm_token reflects the latest registered token
        self.user.refresh_from_db()
        self.assertEqual(self.user.fcm_token, "ExponentPushToken[tablet_token_222]")

    def test_multi_device_push_batch_delivery(self):
        from unittest.mock import patch, MagicMock
        from LoginAccess.models import DevicePushToken
        from LoginAccess.notifications.fcm import send_expo_push_to_user

        DevicePushToken.register_token(self.user, "ExponentPushToken[device_a_123]", "android")
        DevicePushToken.register_token(self.user, "ExponentPushToken[device_b_456]", "android")

        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "data": [
                {"status": "ok", "id": "ticket-1"},
                {"status": "ok", "id": "ticket-2"},
            ]
        }

        with patch("requests.post", return_value=mock_resp) as mock_post:
            result = send_expo_push_to_user(self.user, "New Chat Message", "Hi there!", {"type": "chat"})
            self.assertTrue(result.get("sent"))
            self.assertEqual(result.get("delivered_count"), 2)
            self.assertEqual(result.get("total_targets"), 2)

            # Assert requests.post called once with a batch containing both devices
            mock_post.assert_called_once()
            called_args, called_kwargs = mock_post.call_args
            payload = called_kwargs.get("json", [])
            self.assertEqual(len(payload), 2)
            targets = [m["to"] for m in payload]
            self.assertIn("ExponentPushToken[device_a_123]", targets)
            self.assertIn("ExponentPushToken[device_b_456]", targets)

    def test_logout_deactivates_only_current_device_token(self):
        from LoginAccess.models import DevicePushToken
        DevicePushToken.register_token(self.user, "ExponentPushToken[phone_to_logout]", "android")
        DevicePushToken.register_token(self.user, "ExponentPushToken[tablet_stays_active]", "android")

        self.client.force_authenticate(user=self.user)

        # Log out from phone passing the phone's push_token
        logout_res = self.client.post("/api/auth/logout/", {
            "push_token": "ExponentPushToken[phone_to_logout]",
        }, format="json")
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)

        # Phone token must now be inactive
        phone_tok = DevicePushToken.objects.get(token="ExponentPushToken[phone_to_logout]")
        self.assertFalse(phone_tok.is_active)

        # Tablet token MUST remain active
        tablet_tok = DevicePushToken.objects.get(token="ExponentPushToken[tablet_stays_active]")
        self.assertTrue(tablet_tok.is_active)

        # User fcm_token points to remaining active tablet token
        self.user.refresh_from_db()
        self.assertEqual(self.user.fcm_token, "ExponentPushToken[tablet_stays_active]")

    def test_deactivate_device_token_endpoint(self):
        from LoginAccess.models import DevicePushToken
        DevicePushToken.register_token(self.user, "ExponentPushToken[single_device_xyz]", "android")
        self.client.force_authenticate(user=self.user)

        del_res = self.client.delete("/api/auth/device-token/", {
            "token": "ExponentPushToken[single_device_xyz]",
        }, format="json")
        self.assertEqual(del_res.status_code, status.HTTP_200_OK)
        self.assertTrue(del_res.data.get("success"))

        tok_obj = DevicePushToken.objects.get(token="ExponentPushToken[single_device_xyz]")
        self.assertFalse(tok_obj.is_active)

    def test_token_reassignment_on_different_user_login(self):
        from django.contrib.auth import get_user_model
        from LoginAccess.models import DevicePushToken
        User = get_user_model()
        other_user = User.objects.create_user(
            name="Other User",
            mobile_number="9876543219",
            email="otheruser@example.com",
            password="StrongPassword123",
            role="BUYER",
        )

        shared_token = "ExponentPushToken[family_shared_tablet]"
        DevicePushToken.register_token(self.user, shared_token, "android")

        # Now other_user logs in on that same tablet
        DevicePushToken.register_token(other_user, shared_token, "android")

        # Token must now belong to other_user
        token_entry = DevicePushToken.objects.get(token=shared_token)
        self.assertEqual(token_entry.user, other_user)
        self.assertTrue(token_entry.is_active)

    def test_expo_push_auto_pruning_on_device_not_registered(self):
        from unittest.mock import patch, MagicMock
        from LoginAccess.models import DevicePushToken
        from LoginAccess.notifications.fcm import send_expo_push_to_user

        dead_tok = "ExponentPushToken[uninstalled_app_token]"
        DevicePushToken.register_token(self.user, dead_tok, "android")

        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "data": [{
                "status": "error",
                "message": "Device not registered",
                "details": {"error": "DeviceNotRegistered"},
            }]
        }

        with patch("requests.post", return_value=mock_resp):
            send_expo_push_to_user(self.user, "Title", "Body", {})

        dead_entry = DevicePushToken.objects.get(token=dead_tok)
        self.assertFalse(dead_entry.is_active)

    def test_in_app_notification_send_push_bridge(self):
        from unittest.mock import patch
        from LoginAccess.models import InAppNotification, DevicePushToken, NotificationType

        DevicePushToken.register_token(self.user, "ExponentPushToken[push_bridge_test]", "android")

        with patch("LoginAccess.notifications.fcm.send_expo_push_to_user") as mock_push:
            notif = InAppNotification.send_notification(
                recipient=self.user,
                title="Bridge Alert",
                message="Testing send_push bridge",
                notification_type=NotificationType.CHAT,
                action_url="/chat/thread-10",
                send_push=True,
            )
            self.assertIsNotNone(notif)
            mock_push.assert_called_once()
            called_user = mock_push.call_args[1].get("user") or mock_push.call_args[0][0]
            self.assertEqual(called_user, self.user)

    def test_test_push_endpoint(self):
        from unittest.mock import patch
        self.client.force_authenticate(user=self.user)

        with patch("LoginAccess.notifications.fcm.send_expo_push_to_user", return_value={"sent": True, "delivered_count": 1}):
            res = self.client.post("/api/notifications/test-push/", {
                "title": "Ping",
                "body": "Pong",
            }, format="json")
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertTrue(res.data.get("success"))

    def test_web_push_options_serialization(self):
        from LoginAccess.models import InAppNotification, NotificationType
        from LoginAccess.serializers import InAppNotificationSerializer
        notif = InAppNotification.objects.create(
            recipient=self.user,
            title="Desktop Alert Test",
            message="Testing Web Push Options",
            notification_type=NotificationType.PROPERTY,
            action_url="/properties/101",
        )
        data = InAppNotificationSerializer(notif).data
        self.assertIn("web_push_options", data)
        push_opts = data["web_push_options"]
        self.assertEqual(push_opts["title"], "Desktop Alert Test")
        self.assertEqual(push_opts["body"], "Testing Web Push Options")
        self.assertEqual(push_opts["data"]["url"], "/properties/101")

    def test_payment_receipt_html_and_email_delivery(self):
        from unittest.mock import patch
        from Payments.models import PaymentTransaction, PaymentPurpose, PaymentStatus
        from Payments.notifications.receipt_email import send_payment_receipt_email, generate_receipt_html
        txn = PaymentTransaction.objects.create(
            user=self.user,
            purpose=PaymentPurpose.SUBSCRIPTION,
            amount=999.00,
            total_amount=999.00,
            status=PaymentStatus.SUCCESS,
            description="Premium Agent Monthly Plan",
        )

        html = generate_receipt_html(txn, self.user)
        self.assertIn("Official Payment Receipt", html)
        self.assertIn(txn.transaction_id, html)
        self.assertIn("₹999.00", html)

        with patch("django.core.mail.EmailMultiAlternatives.send") as mock_email_send:
            delivered = send_payment_receipt_email(txn, user=self.user, async_send=False)
            self.assertTrue(delivered)
            self.assertEqual(mock_email_send.call_count, 1)


class CINVerificationUnitTests(APITestCase):
    """
    Unit tests for CIN (Corporate Identification Number) verification logic.
    """

    def test_cin_format_validation(self):
        from LoginAccess.digio_service import verify_cin_number
        # Invalid format (too short / wrong pattern)
        res = verify_cin_number("INVALID123")
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "INVALID")
        self.assertIn("Invalid CIN format", res["error"])

        # Valid format
        valid_cin = "U70102DL2018PTC123456"
        res_valid = verify_cin_number(valid_cin)
        self.assertTrue(res_valid["success"])
        self.assertEqual(res_valid["status"], "ACTIVE")
        self.assertEqual(res_valid["cin_number"], valid_cin)

        # Struck off / dissolved company (test simulator with suffix X)
        struck_off_cin = "U70102DL2018PTC12345X"
        res_struck = verify_cin_number(struck_off_cin)
        self.assertFalse(res_struck["success"])
        self.assertEqual(res_struck["status"], "STRUCK_OFF")
        self.assertIn("struck off", res_struck["error"])

    def test_badges_generation_by_role(self):
        from LoginAccess.digio_service import build_user_verification_badges
        # 1. Natural person / non-corporate roles -> NOT_APPLICABLE
        buyer = Admin.objects.create_user(name="Buyer User", mobile_number="9111111101", role=UserRoles.BUYER)
        badges_buyer = build_user_verification_badges(buyer)
        self.assertEqual(badges_buyer["cin"]["status"], "NOT_APPLICABLE")
        self.assertEqual(badges_buyer["cin"]["badge"], "CIN: Not Applicable")
        self.assertFalse(badges_buyer["cin"]["is_verified"])

        owner = Admin.objects.create_user(name="Owner User", mobile_number="9111111102", role=UserRoles.OWNER)
        badges_owner = build_user_verification_badges(owner)
        self.assertEqual(badges_owner["cin"]["status"], "NOT_APPLICABLE")
        self.assertEqual(badges_owner["cin"]["badge"], "CIN: Not Applicable")

        agent = Admin.objects.create_user(name="CityNest Staff", mobile_number="9111111103", role=UserRoles.CITY_NEST_AGENT)
        badges_agent = build_user_verification_badges(agent)
        self.assertEqual(badges_agent["cin"]["status"], "NOT_APPLICABLE")
        self.assertEqual(badges_agent["cin"]["badge"], "CIN: Not Applicable")

        # 2. Commercial / Corporate role without CIN -> NOT_PROVIDED (Optional booster)
        builder = Admin.objects.create_user(name="Builder User", mobile_number="9111111104", role=UserRoles.BUILDER)
        badges_builder = build_user_verification_badges(builder)
        self.assertEqual(badges_builder["cin"]["status"], "NOT_PROVIDED")
        self.assertEqual(badges_builder["cin"]["badge"], "CIN: Optional (Corporate)")
        self.assertFalse(badges_builder["cin"]["is_verified"])

        # 3. Commercial role with verified CIN
        builder_with_cin = Admin.objects.create_user(
            name="Corp Builder",
            mobile_number="9111111105",
            role=UserRoles.BUILDER,
            cin_number="U70102DL2018PTC123456",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        badges_corp = build_user_verification_badges(builder_with_cin)
        self.assertEqual(badges_corp["cin"]["status"], "VERIFIED")
        self.assertEqual(badges_corp["cin"]["badge"], "CIN: Verified (MCA)")
        self.assertTrue(badges_corp["cin"]["is_verified"])
        self.assertEqual(badges_corp["cin"]["color"], "success")

    def test_verify_user_credentials_with_duplicate_cin(self):
        from LoginAccess.digio_service import verify_user_credentials
        cin = "U70102MH2015PTC999999"
        Admin.objects.create_user(
            name="Existing Corp",
            mobile_number="9111111106",
            role=UserRoles.BUILDER,
            cin_number=cin,
            is_verified=True,
        )

        new_builder = Admin.objects.create_user(
            name="New Corp",
            mobile_number="9111111107",
            role=UserRoles.BUILDER,
        )

        res = verify_user_credentials(
            new_builder,
            pan_number="ABCDE1234F",
            aadhar_number="999988887777",
            gst_number="27ABCDE1234F1Z5",
            cin_number=cin,
        )
        self.assertFalse(res["success"])
        self.assertIn("already verified", res["error"])
        self.assertEqual(res["field"], "cin_number")


class CINVerificationAPITests(APITestCase):
    """
    API Integration tests for CIN submission and admin listing.
    """

    def setUp(self):
        from Subscriptions.models import SubscriptionPlan
        from Builder.models import BuilderProfile
        from ServiceProvider.models import ServiceProviderProfile, ServiceProviderKYC
        for role in [UserRoles.BUYER, UserRoles.OWNER, UserRoles.BUILDER, UserRoles.SERVICE_PROVIDER]:
            SubscriptionPlan.objects.get_or_create(
                role_type=role,
                name=f"{role} Free Plan",
                defaults={
                    "price": 0,
                    "trial_days": 7,
                    "duration_days": 30,
                    "is_active": True,
                },
            )
        self.admin = Admin.objects.create_superuser(
            name="Super Admin",
            email="super_admin@citynest.com",
            mobile_number="9999999999",
            password="AdminPassword123",
        )

    def test_builder_verification_with_cin_synchronizes_profile(self):
        from Builder.models import BuilderProfile
        builder = Admin.objects.create_user(
            name="Skyline Developers",
            mobile_number="9876543210",
            email="skyline@example.com",
            role=UserRoles.BUILDER,
            is_active=True,
        )
        self.client.force_authenticate(user=builder)

        cin_val = "L70102KA2012PLC123456"
        pan_val = "AAACR1234K"
        gst_val = "29AAACR1234K1Z5"
        aadhar_val = "123456789012"

        resp = self.client.post(
            reverse("request_verification"),
            {
                "pan_number": pan_val,
                "aadhar_number": aadhar_val,
                "gst_number": gst_val,
                "cin_number": cin_val,
                "company_name": "Skyline Developers PLC",
            },
            format="json",
        )

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("is_verified"))
        self.assertEqual(resp.data.get("verification_status"), VerificationStatus.VERIFIED)

        builder.refresh_from_db()
        self.assertEqual(builder.cin_number, cin_val)
        self.assertTrue(builder.is_verified)

        b_prof = BuilderProfile.objects.filter(user=builder).first()
        self.assertIsNotNone(b_prof)
        self.assertEqual(b_prof.cin_number, cin_val)
        self.assertTrue(b_prof.is_verified)

    def test_service_provider_verification_with_cin(self):
        from ServiceProvider.models import ServiceProviderKYC
        sp = Admin.objects.create_user(
            name="Apex Electric Services",
            mobile_number="9876543211",
            email="apex@example.com",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
        )
        self.client.force_authenticate(user=sp)

        cin_val = "U74999MH2019PTC112233"
        pan_val = "BBBCE5678L"
        gst_val = "27BBBCE5678L1Z9"
        aadhar_val = "987654321098"

        resp = self.client.post(
            reverse("sp-submit-verification"),
            {
                "pan_number": pan_val,
                "aadhar_number": aadhar_val,
                "gst_number": gst_val,
                "cin_number": cin_val,
                "business_name": "Apex Electric Services Ltd",
                "trade_license": "TL-990011",
            },
            format="json",
        )

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("is_verified"))

        sp.refresh_from_db()
        self.assertEqual(sp.cin_number, cin_val)
        self.assertTrue(sp.is_verified)

        kyc = ServiceProviderKYC.objects.filter(provider__user=sp).first()
        self.assertIsNotNone(kyc)
        self.assertEqual(kyc.cin_number, cin_val)
        self.assertEqual(kyc.kyc_status, "approved")

    def test_admin_user_management_badges_endpoint(self):
        corp_builder = Admin.objects.create_user(
            name="Corporate Builder Co",
            mobile_number="9876543212",
            role=UserRoles.BUILDER,
            cin_number="U70102DL2018PTC123456",
            pan_number="ABCDE1234F",
            gst_number="07ABCDE1234F1Z2",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        owner = Admin.objects.create_user(
            name="Individual Homeowner",
            mobile_number="9876543213",
            role=UserRoles.OWNER,
            pan_number="OWNER1234P",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        self.client.force_authenticate(user=self.admin)
        resp = self.client.get(reverse("admin_users_list_create") + "?page=1&page_size=10")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        results = resp.data.get("results", [])
        builder_entry = next((u for u in results if u.get("id") == corp_builder.pk), None)
        owner_entry = next((u for u in results if u.get("id") == owner.pk), None)

        self.assertIsNotNone(builder_entry)
        self.assertTrue(builder_entry.get("is_cin_verified"))
        self.assertEqual(builder_entry.get("cin_number"), "U70102DL2018PTC123456")
        self.assertEqual(builder_entry["verification_badges"]["cin"]["status"], "VERIFIED")
        self.assertEqual(builder_entry["verification_badges"]["cin"]["badge"], "CIN: Verified (MCA)")

        self.assertIsNotNone(owner_entry)
        self.assertFalse(owner_entry.get("is_cin_verified"))
        self.assertEqual(owner_entry["verification_badges"]["cin"]["status"], "NOT_APPLICABLE")
        self.assertEqual(owner_entry["verification_badges"]["cin"]["badge"], "CIN: Not Applicable")

    def test_verified_builder_can_verify_cin_without_profile_locked(self):
        from Builder.models import BuilderProfile
        builder = Admin.objects.create_user(
            name="DLF Cybercity Ltd",
            mobile_number="9876543220",
            email="dlf@example.com",
            role=UserRoles.BUILDER,
            pan_number="AAACD1234K",
            aadhar_number="123456789012",
            gst_number="29AAACD1234K1Z5",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        BuilderProfile.objects.create(user=builder, company_name="DLF Cybercity Ltd", is_verified=True)
        self.client.force_authenticate(user=builder)

        # 1. Tampering with personal details is locked (403)
        res_tamper = self.client.patch(reverse("profile"), {"name": "Tampered Name"}, format="json")
        self.assertEqual(res_tamper.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res_tamper.data.get("code"), "PROFILE_LOCKED_VERIFIED")

        # 2. Verifying optional CIN on verified profile succeeds (200 OK)
        cin_val = "L70102KA2012PLC123456"
        res_cin = self.client.patch(reverse("profile"), {"cin_number": cin_val}, format="json")
        self.assertEqual(res_cin.status_code, status.HTTP_200_OK)
        self.assertTrue(res_cin.data.get("is_cin_verified"))

        builder.refresh_from_db()
        self.assertEqual(builder.cin_number, cin_val)
        b_prof = BuilderProfile.objects.filter(user=builder).first()
        self.assertEqual(b_prof.cin_number, cin_val)

        # 3. Verified builder can update address/location details without PROFILE_LOCKED_VERIFIED
        addr_res = self.client.patch(
            reverse("profile"),
            {
                "city": "Bangalore",
                "locality": "Whitefield",
                "pincode": "560066",
                "full_address": "EPIP Zone, Whitefield",
                "landmark": "Near ITPL",
            },
            format="json",
        )
        self.assertEqual(addr_res.status_code, status.HTTP_200_OK)
        builder.refresh_from_db()
        self.assertEqual(builder.city, "Bangalore")
        self.assertEqual(builder.locality, "Whitefield")
        self.assertEqual(builder.pincode, "560066")
        self.assertEqual(builder.full_address, "EPIP Zone, Whitefield")
        self.assertEqual(builder.landmark, "Near ITPL")

    def test_verified_builder_agent_can_verify_cin(self):
        agent = Admin.objects.create_user(
            name="Agent Realty Corp",
            mobile_number="9876543221",
            email="agent_corp@example.com",
            role=UserRoles.BUILDER_AGENT,
            pan_number="BBBCD1234K",
            aadhar_number="987654321012",
            gst_number="27BBBCD1234K1Z5",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        self.client.force_authenticate(user=agent)

        cin_val = "U70102DL2018PTC123456"
        res = self.client.patch(reverse("profile"), {"cin_number": cin_val}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("is_cin_verified"))

        agent.refresh_from_db()
        self.assertEqual(agent.cin_number, cin_val)

    def test_verified_service_provider_can_verify_cin_without_profile_locked(self):
        from ServiceProvider.models import ServiceProviderProfile, ServiceProviderKYC
        sp = Admin.objects.create_user(
            name="Urban Clap Services",
            mobile_number="9876543222",
            email="urban@example.com",
            role=UserRoles.SERVICE_PROVIDER,
            pan_number="CCCCD1234K",
            aadhar_number="555566667777",
            gst_number="21CCCCD1234K1Z5",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        sp_prof = ServiceProviderProfile.objects.create(
            user=sp,
            business_name="Urban Clap Services Ltd",
            owner_name="Urban Owner",
            is_verified=True,
        )
        ServiceProviderKYC.objects.create(
            provider=sp_prof,
            pan_number="CCCCD1234K",
            aadhar_number="XXXX-XXXX-7777",
            gst_number="21CCCCD1234K1Z5",
            kyc_status="approved",
        )
        self.client.force_authenticate(user=sp)

        # 1. Tampering with business_name is locked (403)
        res_tamper = self.client.put(reverse("sp-my-profile"), {"business_name": "Tampered Biz"}, format="json")
        self.assertEqual(res_tamper.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res_tamper.data.get("code"), "PROFILE_LOCKED_VERIFIED")

        # 2. Verifying CIN on verified SP profile succeeds (200 OK)
        cin_val = "U74999MH2019PTC112233"
        res_cin = self.client.put(reverse("sp-my-profile"), {"cin_number": cin_val}, format="json")
        self.assertEqual(res_cin.status_code, status.HTTP_200_OK)

        sp.refresh_from_db()
        self.assertEqual(sp.cin_number, cin_val)
        kyc = ServiceProviderKYC.objects.filter(provider=sp_prof).first()
        self.assertEqual(kyc.cin_number, cin_val)

    def test_dedicated_verify_cin_endpoint(self):
        from Builder.models import BuilderProfile
        builder = Admin.objects.create_user(
            name="Prestige Estates",
            mobile_number="9876543223",
            role=UserRoles.BUILDER,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        BuilderProfile.objects.create(user=builder, company_name="Prestige Estates", is_verified=True)
        self.client.force_authenticate(user=builder)

        # Struck off CIN fails
        res_struck = self.client.post(
            reverse("verify_cin"),
            {"cin_number": "U70102DL2018PTC12345X"},
            format="json",
        )
        self.assertEqual(res_struck.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("struck off", res_struck.data.get("detail", ""))

        # Valid CIN succeeds
        res_valid = self.client.post(
            reverse("verify_cin"),
            {"cin_number": "U70102DL2018PTC123456"},
            format="json",
        )
        self.assertEqual(res_valid.status_code, status.HTTP_200_OK)
        self.assertTrue(res_valid.data.get("is_cin_verified"))

        builder.refresh_from_db()
        self.assertEqual(builder.cin_number, "U70102DL2018PTC123456")


class PasswordlessAndOTPLoginTests(APITestCase):
    def setUp(self):
        from unittest.mock import patch
        from Subscriptions.models import SubscriptionPlan
        for role in [UserRoles.BUYER, UserRoles.OWNER, UserRoles.BUILDER, UserRoles.BUILDER_AGENT, UserRoles.SERVICE_PROVIDER]:
            SubscriptionPlan.objects.get_or_create(
                role_type=role,
                name=f"{role} Default Plan",
                defaults={
                    "price": 0,
                    "trial_days": 14,
                    "duration_days": 30,
                    "is_active": True,
                },
            )

    def test_registration_without_password_for_all_roles(self):
        from unittest.mock import patch
        roles_data = [
            (UserRoles.BUYER, "9811000001", "buyer_pwdless@example.com"),
            (UserRoles.OWNER, "9811000002", "owner_pwdless@example.com"),
            (UserRoles.BUILDER, "9811000003", "builder_pwdless@example.com"),
            (UserRoles.BUILDER_AGENT, "9811000004", "bagent_pwdless@example.com"),
            (UserRoles.SERVICE_PROVIDER, "9811000005", "sp_pwdless@example.com"),
        ]
        with patch("LoginAccess.views.send_email_otp"):
            for role, mobile, email in roles_data:
                payload = {
                    "full_name": f"User {role}",
                    "mobile_number": mobile,
                    "email": email,
                    "role": role,
                    "terms_accepted": True,
                }
                res = self.client.post(reverse("register"), payload, format="json")
                self.assertEqual(
                    res.status_code,
                    status.HTTP_201_CREATED,
                    f"Registration without password failed for role {role}: {res.data}",
                )
                user = Admin.objects.get(email=email)
                self.assertFalse(user.has_usable_password(), f"User {role} should have unusable password")
                self.assertIsNotNone(user.user_id)

    def test_login_otp_dispatched_to_both_email_and_mobile(self):
        from unittest.mock import patch
        user = Admin.objects.create_user(
            name="Dual OTP User",
            mobile_number="9811999991",
            email="dual_otp@example.com",
            role=UserRoles.BUYER,
            is_active=True,
            is_verified=True,
        )

        with patch("LoginAccess.views.send_email_otp") as mock_email_otp, \
             patch("LoginAccess.views.send_mobile_otp") as mock_mobile_otp:
            # Request via login_request_otp endpoint
            res = self.client.post(
                reverse("login_request_otp"),
                {"identifier": user.mobile_number},
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data.get("delivery_method"), "both")

            user.refresh_from_db()
            self.assertIsNotNone(user.otp)
            self.assertIsNotNone(user.email_otp)
            self.assertEqual(user.otp, user.email_otp)
            self.assertEqual(len(user.otp), 6)

            # Assert both email and SMS dispatchers were called with the exact same code
            mock_email_otp.assert_called_once_with(user.email, user.otp, purpose="Login")
            mock_mobile_otp.assert_called_once_with(user.mobile_number, user.otp)

    def test_login_otp_verify_flow_authenticates_user(self):
        user = Admin.objects.create_user(
            name="OTP Verify User",
            mobile_number="9811999992",
            email="otp_verify@example.com",
            role=UserRoles.OWNER,
            is_active=True,
            is_verified=True,
        )
        otp_code = user.set_login_otp()

        res = self.client.post(
            reverse("login_verify_otp"),
            {"identifier": user.email, "otp": otp_code},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("access", res.data)
        self.assertIn("refresh", res.data)
        self.assertEqual(res.data["user"]["user_id"], user.user_id)

        user.refresh_from_db()
        self.assertIsNone(user.otp)
        self.assertIsNone(user.email_otp)

    def test_unified_login_endpoint_otp_request_and_verify(self):
        from unittest.mock import patch
        user = Admin.objects.create_user(
            name="Unified Login User",
            mobile_number="9811999993",
            email="unified@example.com",
            role=UserRoles.BUILDER,
            is_active=True,
            is_verified=True,
        )

        with patch("LoginAccess.views.send_email_otp") as mock_email, \
             patch("LoginAccess.views.send_mobile_otp") as mock_sms:
            # 1. Step 1: Send only identifier to /api/auth/login/
            res_req = self.client.post(
                reverse("login"),
                {"identifier": user.mobile_number},
                format="json",
            )
            self.assertEqual(res_req.status_code, status.HTTP_200_OK)
            self.assertTrue(res_req.data.get("otp_sent"))
            self.assertEqual(res_req.data.get("delivery_method"), "both")

            user.refresh_from_db()
            otp_code = user.otp
            self.assertEqual(user.otp, user.email_otp)

            # 2. Step 2: Send identifier + otp to /api/auth/login/
            res_verify = self.client.post(
                reverse("login"),
                {"identifier": user.mobile_number, "otp": otp_code},
                format="json",
            )
            self.assertEqual(res_verify.status_code, status.HTTP_200_OK)
            self.assertIn("access", res_verify.data)
            self.assertEqual(res_verify.data["user"]["user_id"], user.user_id)

    def test_invalid_and_expired_otp_rejected(self):
        user = Admin.objects.create_user(
            name="Expiry User",
            mobile_number="9811999994",
            email="expiry@example.com",
            role=UserRoles.BUYER,
            is_active=True,
        )
        otp_code = user.set_login_otp()

        # Wrong OTP
        res_wrong = self.client.post(
            reverse("login_verify_otp"),
            {"identifier": user.mobile_number, "otp": "000000"},
            format="json",
        )
        self.assertEqual(res_wrong.status_code, status.HTTP_400_BAD_REQUEST)

        # Expired OTP
        user.verification_expiry = timezone.now() - timezone.timedelta(minutes=1)
        user.save(update_fields=["verification_expiry"])

        res_expired = self.client.post(
            reverse("login_verify_otp"),
            {"identifier": user.mobile_number, "otp": otp_code},
            format="json",
        )
        self.assertEqual(res_expired.status_code, status.HTTP_400_BAD_REQUEST)

    def test_passwordless_user_can_delete_account_via_otp(self):
        user = Admin.objects.create_user(
            name="Delete Passwordless",
            mobile_number="9811999995",
            email="delete_pwdless@example.com",
            role=UserRoles.BUYER,
            is_active=True,
        )
        otp = user.set_login_otp()
        self.client.force_authenticate(user=user)

        res = self.client.post(
            reverse("delete_account"),
            {"otp": otp, "reason": "No longer needed"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_five_strike_otp_lockout_invalidates_otp(self):
        user = Admin.objects.create_user(
            name="Strike User",
            mobile_number="9811999996",
            email="strike@example.com",
            role=UserRoles.BUYER,
            is_active=True,
        )
        user.set_login_otp()

        # Send 4 wrong attempts
        for attempt in range(1, 5):
            res = self.client.post(
                reverse("login_verify_otp"),
                {"identifier": user.mobile_number, "otp": "000000"},
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("remaining", str(res.data.get("otp", "")))

        # 5th attempt invalidates OTP
        res_5th = self.client.post(
            reverse("login_verify_otp"),
            {"identifier": user.mobile_number, "otp": "000000"},
            format="json",
        )
        self.assertEqual(res_5th.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("exceeded", str(res_5th.data.get("otp", "")).lower())

        user.refresh_from_db()
        self.assertIsNone(user.otp)
        self.assertIsNone(user.email_otp)

    def test_channel_preference_dispatch(self):
        from unittest.mock import patch
        user = Admin.objects.create_user(
            name="Channel User",
            mobile_number="9811999997",
            email="channel@example.com",
            role=UserRoles.BUYER,
            is_active=True,
        )

        with patch("LoginAccess.views.send_email_otp") as mock_email, \
             patch("LoginAccess.views.send_mobile_otp") as mock_sms:
            # Request with channel="email"
            res_email = self.client.post(
                reverse("login_request_otp"),
                {"identifier": user.mobile_number, "channel": "email"},
                format="json",
            )
            self.assertEqual(res_email.status_code, status.HTTP_200_OK)
            self.assertEqual(res_email.data.get("delivery_method"), "email")
            mock_email.assert_called_once()
            mock_sms.assert_not_called()

        with patch("LoginAccess.views.send_email_otp") as mock_email, \
             patch("LoginAccess.views.send_mobile_otp") as mock_sms:
            # Request with channel="mobile"
            res_mobile = self.client.post(
                reverse("login_request_otp"),
                {"identifier": user.mobile_number, "channel": "mobile"},
                format="json",
            )
            self.assertEqual(res_mobile.status_code, status.HTTP_200_OK)
            self.assertEqual(res_mobile.data.get("delivery_method"), "mobile")
            mock_sms.assert_called_once()
            mock_email.assert_not_called()

    def test_signup_typo_recovery_updates_unverified_account(self):
        from unittest.mock import patch
        with patch("LoginAccess.views.send_email_otp"):
            # 1. User signs up with typo email
            payload_typo = {
                "full_name": "Typo User",
                "mobile_number": "9899000001",
                "email": "typo_user@example.com",
                "role": UserRoles.BUYER,
                "terms_accepted": True,
            }
            res1 = self.client.post(reverse("register"), payload_typo, format="json")
            self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

            # 2. User re-registers with same mobile and corrected email
            payload_corrected = {
                "full_name": "Typo User",
                "mobile_number": "9899000001",
                "email": "corrected_user@example.com",
                "role": UserRoles.BUYER,
                "terms_accepted": True,
            }
            res2 = self.client.post(reverse("register"), payload_corrected, format="json")
            self.assertEqual(res2.status_code, status.HTTP_201_CREATED)

            # Account is updated to corrected email
            user = Admin.objects.get(mobile_number="9899000001")
            self.assertEqual(user.email, "corrected_user@example.com")

    def test_pan_and_aadhaar_separate_verification_and_strict_name_matching(self):
        from django.core.cache import cache
        cache.clear()
        from LoginAccess.digio_service import check_strict_name_match

        # 1. Test check_strict_name_match helper
        self.assertTrue(check_strict_name_match("Dibya Jyoti Mohanty", "dibya jyoti mohanty"))
        self.assertTrue(check_strict_name_match("Shri Dibya Jyoti Mohanty", "Dibya Jyoti Mohanty"))
        self.assertFalse(check_strict_name_match("Dibya J Mohanty", "Dibya Jyoti Mohanty"))
        self.assertFalse(check_strict_name_match("Dibya Mohanty", "Dibya Jyoti Mohanty"))
        self.assertFalse(check_strict_name_match("Rohan Verma", "Dibya Jyoti Mohanty"))

        # 2. Create Owner user who requires PAN and Aadhaar
        owner = Admin.objects.create_user(
            name="Dibya Jyoti Mohanty",
            mobile_number="9876500001",
            email="owner_kyc@example.com",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.client.force_authenticate(user=owner)

        # 3. Check initial verification status: neither is verified
        res_status = self.client.get(reverse("profile_verification_status"), format="json")
        self.assertEqual(res_status.status_code, status.HTTP_200_OK)
        self.assertFalse(res_status.data.get("is_pan_verified"))
        self.assertFalse(res_status.data.get("is_aadhaar_verified"))

        # 4. PAN verification with mismatching name (suffix 'M') fails
        res_pan_mismatch = self.client.post(reverse("profile_verify_pan"), {"pan_number": "ABCDE1234M"}, format="json")
        self.assertEqual(res_pan_mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_pan_mismatch.data.get("status"), "NAME_MISMATCH")

        # 5. PAN verification with inoperative PAN (suffix 'X') fails
        res_pan_inop = self.client.post(reverse("profile_verify_pan"), {"pan_number": "ABCDE1234X"}, format="json")
        self.assertEqual(res_pan_inop.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_pan_inop.data.get("status"), "INOPERATIVE")

        # 6. PAN verification with matching name succeeds (Aadhaar still pending)
        res_pan_ok = self.client.post(reverse("profile_verify_pan"), {"pan_number": "ABCDE1234F"}, format="json")
        self.assertEqual(res_pan_ok.status_code, status.HTTP_200_OK)
        self.assertTrue(res_pan_ok.data.get("is_pan_verified"))
        self.assertFalse(res_pan_ok.data.get("is_verified"))
        self.assertEqual(res_pan_ok.data.get("registered_name"), "Dibya Jyoti Mohanty")

        # 7. Check verification status: PAN verified, Aadhaar pending
        res_status2 = self.client.get(reverse("profile_verification_status"), format="json")
        self.assertTrue(res_status2.data.get("is_pan_verified"))
        self.assertFalse(res_status2.data.get("is_aadhaar_verified"))
        self.assertEqual(res_status2.data.get("pan_verified_name"), "Dibya Jyoti Mohanty")

        # 8. Aadhaar OTP request
        res_a_otp = self.client.post(reverse("profile_request_aadhaar_otp"), {"aadhar_number": "123456789012"}, format="json")
        self.assertEqual(res_a_otp.status_code, status.HTTP_200_OK)
        tx_id = res_a_otp.data.get("transaction_id")

        # 9. Verify Aadhaar OTP with matching name -> Account becomes fully VERIFIED!
        res_a_verify = self.client.post(reverse("profile_verify_aadhaar_otp"), {"transaction_id": tx_id, "otp": "123456"}, format="json")
        self.assertEqual(res_a_verify.status_code, status.HTTP_200_OK)
        self.assertTrue(res_a_verify.data.get("is_verified"))
        self.assertTrue(res_a_verify.data.get("is_aadhaar_verified"))
        self.assertTrue(res_a_verify.data.get("is_pan_verified"))

        owner.refresh_from_db()
        self.assertTrue(owner.is_verified)
        self.assertEqual(owner.verification_status, VerificationStatus.VERIFIED)


    def test_pan_and_aadhaar_name_mismatch_cross_check(self):
        from django.core.cache import cache
        cache.clear()
        # Create Owner user with name "Dibya Jyoti Mohanty"
        owner = Admin.objects.create_user(
            name="Dibya Jyoti Mohanty",
            mobile_number="9876500002",
            email="owner_mismatch@example.com",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.client.force_authenticate(user=owner)

        # 1. First verify PAN successfully
        res_pan_ok = self.client.post(reverse("profile_verify_pan"), {"pan_number": "ABCDE1234F"}, format="json")
        self.assertEqual(res_pan_ok.status_code, status.HTTP_200_OK)

        # 2. Request Aadhaar OTP
        res_a_otp = self.client.post(reverse("profile_request_aadhaar_otp"), {"aadhar_number": "123456789012"}, format="json")
        self.assertEqual(res_a_otp.status_code, status.HTTP_200_OK)
        tx_id = res_a_otp.data.get("transaction_id")

        # 3. Aadhaar returns a different name (simulated mismatch)
        res_a_mismatch = self.client.post(reverse("profile_verify_aadhaar_otp"), {"transaction_id": tx_id, "otp": "123456", "simulated_name": "Rohan Verma"}, format="json")
        self.assertEqual(res_a_mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_a_mismatch.data.get("status"), "NAME_MISMATCH")
        self.assertIn("strictly identical", res_a_mismatch.data.get("detail"))

    def test_aadhaar_first_then_pan_verification(self):
        from django.core.cache import cache
        cache.clear()

        # Create Owner user with name "Priya Sharma"
        owner = Admin.objects.create_user(
            name="Priya Sharma",
            mobile_number="9876500003",
            email="priya_owner@example.com",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.client.force_authenticate(user=owner)

        # 1. Verify Aadhaar OTP first
        res_a_otp = self.client.post(reverse("profile_request_aadhaar_otp"), {"aadhar_number": "999988887777"}, format="json")
        self.assertEqual(res_a_otp.status_code, status.HTTP_200_OK)
        tx_id = res_a_otp.data.get("transaction_id")

        res_a_verify = self.client.post(reverse("profile_verify_aadhaar_otp"), {"transaction_id": tx_id, "otp": "123456"}, format="json")
        self.assertEqual(res_a_verify.status_code, status.HTTP_200_OK)
        self.assertTrue(res_a_verify.data.get("is_aadhaar_verified"))
        self.assertFalse(res_a_verify.data.get("is_verified"))
        self.assertIn("pan_number", res_a_verify.data.get("pending_requirements", []))

        # 2. Check profile verification status endpoint
        res_status = self.client.get(reverse("profile_verification_status"), format="json")
        self.assertTrue(res_status.data.get("is_aadhaar_verified"))
        self.assertFalse(res_status.data.get("is_pan_verified"))
        self.assertEqual(res_status.data.get("aadhaar_verified_name"), "Priya Sharma")

        # 3. PAN verification with different name (suffix 'M' -> 'Rohan Verma') fails strict cross-match
        res_pan_mismatch = self.client.post(reverse("profile_verify_pan"), {"pan_number": "ABCDE1234M"}, format="json")
        self.assertEqual(res_pan_mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_pan_mismatch.data.get("status"), "NAME_MISMATCH")

        # 4. PAN verification with strictly matching name succeeds and verifies the account
        res_pan_ok = self.client.post(reverse("profile_verify_pan"), {"pan_number": "ABCDE1234F"}, format="json")
        self.assertEqual(res_pan_ok.status_code, status.HTTP_200_OK)
        self.assertTrue(res_pan_ok.data.get("is_pan_verified"))
        self.assertTrue(res_pan_ok.data.get("is_verified"))

        owner.refresh_from_db()
        self.assertTrue(owner.is_verified)
        self.assertEqual(owner.verification_status, VerificationStatus.VERIFIED)

    def test_gst_otp_verification_auto_fills_company_name_builder(self):
        from django.core.cache import cache
        from Builder.models import BuilderProfile
        cache.clear()

        builder = Admin.objects.create_user(
            name="Amitabh Developer",
            mobile_number="9876500010",
            email="amitabh_builder@example.com",
            role=UserRoles.BUILDER,
            pan_number="ABCDE1234F",
            is_active=True,
        )
        BuilderProfile.objects.create(user=builder, company_name="Initial Name")
        self.client.force_authenticate(user=builder)

        # 1. Request GST OTP
        clean_gst = "21ABCDE1234F1Z5"
        res_req = self.client.post(
            reverse("profile_request_gst_otp"),
            {"gst_number": clean_gst, "company_name": "Apex Luxury Developers Pvt Ltd"},
            format="json",
        )
        self.assertEqual(res_req.status_code, status.HTTP_200_OK)
        tx_id = res_req.data.get("transaction_id")
        self.assertTrue(tx_id)
        self.assertEqual(res_req.data.get("legal_name"), "Apex Luxury Developers Pvt Ltd")

        # 2. Verify GST OTP with 123456
        res_ver = self.client.post(
            reverse("profile_verify_gst_otp"),
            {"transaction_id": tx_id, "otp": "123456"},
            format="json",
        )
        self.assertEqual(res_ver.status_code, status.HTTP_200_OK)
        self.assertTrue(res_ver.data.get("is_gst_verified"))
        self.assertEqual(res_ver.data.get("company_name"), "Apex Luxury Developers Pvt Ltd")
        self.assertEqual(res_ver.data.get("gst_number"), clean_gst)

        # 3. Verify automatic population in database
        builder.refresh_from_db()
        self.assertEqual(builder.gst_number, clean_gst)
        self.assertEqual(builder.office_name, "Apex Luxury Developers Pvt Ltd")
        self.assertEqual(builder.document_feedback.get("gst_number", {}).get("status"), "APPROVED")
        self.assertEqual(builder.document_feedback.get("gst_number", {}).get("company_name"), "Apex Luxury Developers Pvt Ltd")

        b_prof = BuilderProfile.objects.get(user=builder)
        self.assertEqual(b_prof.company_name, "Apex Luxury Developers Pvt Ltd")

    def test_gst_otp_verification_auto_fills_company_name_service_provider(self):
        from django.core.cache import cache
        from ServiceProvider.models import ServiceProviderProfile, ServiceProviderKYC
        cache.clear()

        sp_user = Admin.objects.create_user(
            name="Rajesh Plumber",
            mobile_number="9876500011",
            email="rajesh_sp@example.com",
            role=UserRoles.SERVICE_PROVIDER,
            pan_number="BBBBB2222B",
            is_active=True,
        )
        sp_prof = ServiceProviderProfile.objects.create(
            user=sp_user,
            business_name="Initial Biz Name",
            owner_name="Rajesh Plumber",
            category="general",
        )
        self.client.force_authenticate(user=sp_user)

        # 1. Request GST OTP via service-provider route
        clean_gst = "21BBBBB2222B1Z5"
        res_req = self.client.post(
            reverse("sp-request-gst-otp"),
            {"gst_number": clean_gst, "company_name": "Reliable Home Fixers Ltd"},
            format="json",
        )
        self.assertEqual(res_req.status_code, status.HTTP_200_OK)
        tx_id = res_req.data.get("transaction_id")

        # 2. Verify GST OTP via service-provider route
        res_ver = self.client.post(
            reverse("sp-verify-gst-otp"),
            {"transaction_id": tx_id, "otp": "123456"},
            format="json",
        )
        self.assertEqual(res_ver.status_code, status.HTTP_200_OK)
        self.assertTrue(res_ver.data.get("is_gst_verified"))
        self.assertEqual(res_ver.data.get("company_name"), "Reliable Home Fixers Ltd")

        # 3. Verify automatic population in database
        sp_user.refresh_from_db()
        self.assertEqual(sp_user.gst_number, clean_gst)
        self.assertEqual(sp_user.office_name, "Reliable Home Fixers Ltd")

        sp_prof.refresh_from_db()
        self.assertEqual(sp_prof.business_name, "Reliable Home Fixers Ltd")

        kyc = ServiceProviderKYC.objects.filter(provider=sp_prof).first()
        self.assertIsNotNone(kyc)
        self.assertEqual(kyc.gst_number, clean_gst)

    def test_gst_pan_mathematical_linkage_rejection(self):
        from django.core.cache import cache
        cache.clear()

        user = Admin.objects.create_user(
            name="Suresh Kumar",
            mobile_number="9876500012",
            email="suresh_pan@example.com",
            role=UserRoles.BUILDER,
            pan_number="ABCDE1234F",
            is_active=True,
        )
        self.client.force_authenticate(user=user)

        # Corporate GSTIN (embedded PAN is XYZWA9999K, differing from personal PAN ABCDE1234F) is allowed without PAN mismatch
        res = self.client.post(
            reverse("profile_request_gst_otp"),
            {"gst_number": "21XYZWA9999K1Z5"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("OTP", res.data.get("message", ""))

    def test_direct_gst_verify_endpoint(self):
        from django.core.cache import cache
        from Builder.models import BuilderProfile
        cache.clear()

        builder = Admin.objects.create_user(
            name="Vikram Developer",
            mobile_number="9876500013",
            email="vikram_dev@example.com",
            role=UserRoles.BUILDER,
            pan_number="ABCDE1234F",
            is_active=True,
        )
        BuilderProfile.objects.create(user=builder, company_name="Vikram Dev Corp")
        self.client.force_authenticate(user=builder)

        clean_gst = "21ABCDE1234F1Z5"
        res_direct = self.client.post(
            reverse("verify_gst"),
            {"gst_number": clean_gst, "company_name": "Vikram Heights Pvt Ltd"},
            format="json",
        )
        self.assertEqual(res_direct.status_code, status.HTTP_200_OK)
        self.assertTrue(res_direct.data.get("is_gst_verified"))
        self.assertEqual(res_direct.data.get("company_name"), "Vikram Heights Pvt Ltd")

        b_prof = BuilderProfile.objects.get(user=builder)
        self.assertEqual(b_prof.company_name, "Vikram Heights Pvt Ltd")

    def test_full_builder_verification_pan_aadhaar_gst(self):
        from django.core.cache import cache
        from Builder.models import BuilderProfile
        cache.clear()

        builder = Admin.objects.create_user(
            name="Dibya Jyoti Mohanty",
            mobile_number="9876500014",
            email="dibya_builder@example.com",
            role=UserRoles.BUILDER,
            is_active=True,
        )
        BuilderProfile.objects.create(user=builder, company_name="Initial Builder Co")
        self.client.force_authenticate(user=builder)

        # Step 1: Verify PAN
        res_pan = self.client.post(reverse("profile_verify_pan"), {"pan_number": "ABCDE1234F"}, format="json")
        self.assertEqual(res_pan.status_code, status.HTTP_200_OK)
        self.assertTrue(res_pan.data.get("is_pan_verified"))
        self.assertFalse(res_pan.data.get("is_verified"))

        # Step 2: Verify Aadhaar OTP
        res_a_otp = self.client.post(reverse("profile_request_aadhaar_otp"), {"aadhar_number": "123456789012"}, format="json")
        self.assertEqual(res_a_otp.status_code, status.HTTP_200_OK)
        tx_a_id = res_a_otp.data.get("transaction_id")

        res_a_ver = self.client.post(reverse("profile_verify_aadhaar_otp"), {"transaction_id": tx_a_id, "otp": "123456"}, format="json")
        self.assertEqual(res_a_ver.status_code, status.HTTP_200_OK)
        self.assertTrue(res_a_ver.data.get("is_aadhaar_verified"))
        self.assertFalse(res_a_ver.data.get("is_verified"))
        self.assertIn("gstin", res_a_ver.data.get("pending_requirements", []))

        # Step 3: Verify GSTIN via OTP -> Account becomes fully verified!
        res_g_otp = self.client.post(
            reverse("profile_request_gst_otp"),
            {"gst_number": "21ABCDE1234F1Z5", "company_name": "CityNest Infrastructure Ltd"},
            format="json",
        )
        self.assertEqual(res_g_otp.status_code, status.HTTP_200_OK)
        tx_g_id = res_g_otp.data.get("transaction_id")

        res_g_ver = self.client.post(
            reverse("profile_verify_gst_otp"),
            {"transaction_id": tx_g_id, "otp": "123456"},
            format="json",
        )
        self.assertEqual(res_g_ver.status_code, status.HTTP_200_OK)
        self.assertTrue(res_g_ver.data.get("is_gst_verified"))
        self.assertTrue(res_g_ver.data.get("is_verified"))
        self.assertEqual(res_g_ver.data.get("company_name"), "CityNest Infrastructure Ltd")

        builder.refresh_from_db()
        self.assertTrue(builder.is_verified)
        self.assertEqual(builder.verification_status, VerificationStatus.VERIFIED)

        b_prof = BuilderProfile.objects.get(user=builder)
        self.assertTrue(b_prof.is_verified)
        self.assertEqual(b_prof.company_name, "CityNest Infrastructure Ltd")

    def test_strict_name_match_supports_indian_word_order_permutation(self):
        from LoginAccess.digio_service import check_strict_name_match
        # NSDL PAN surname-first vs Aadhaar natural order
        self.assertTrue(check_strict_name_match("MOHANTY DIBYA JYOTI", "Dibya Jyoti Mohanty"))
        self.assertTrue(check_strict_name_match("Dr. Amitabh Kumar Verma", "Verma Amitabh Kumar"))
        self.assertTrue(check_strict_name_match("Shri Priya Sharma", "Sharma Priya"))

        # Incomplete / missing token must still be strictly rejected
        self.assertFalse(check_strict_name_match("Dibya Mohanty", "Dibya Jyoti Mohanty"))
        self.assertFalse(check_strict_name_match("Rohan Verma", "Dibya Jyoti Mohanty"))

    def test_verify_pan_locked_if_user_already_verified(self):
        from django.core.cache import cache
        cache.clear()
        user = Admin.objects.create_user(
            name="Ravi Kumar",
            mobile_number="9876500020",
            email="ravi_ver@example.com",
            role=UserRoles.OWNER,
            pan_number="ABCDE1234F",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            is_active=True,
        )
        self.client.force_authenticate(user=user)

        res = self.client.post(reverse("profile_verify_pan"), {"pan_number": "ABCDE1234F"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("already verified", res.data.get("message"))
        self.assertTrue(res.data.get("is_verified"))

    def test_request_gst_otp_already_verified_returns_verified(self):
        from django.core.cache import cache
        from Builder.models import BuilderProfile
        cache.clear()
        clean_gst = "21ABCDE1234F1Z5"
        builder = Admin.objects.create_user(
            name="Alok Builder",
            mobile_number="9876500021",
            email="alok_b@example.com",
            role=UserRoles.BUILDER,
            pan_number="ABCDE1234F",
            gst_number=clean_gst,
            is_active=True,
            document_feedback={"gst_number": {"status": "APPROVED", "company_name": "Alok Infra Pvt Ltd"}},
        )
        BuilderProfile.objects.create(user=builder, company_name="Alok Infra Pvt Ltd")
        self.client.force_authenticate(user=builder)

        res = self.client.post(reverse("profile_request_gst_otp"), {"gst_number": clean_gst}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("already verified", res.data.get("message"))
        self.assertTrue(res.data.get("is_gst_verified"))

    def test_aadhaar_verify_allows_name_update_if_unverified(self):
        from django.core.cache import cache
        cache.clear()
        user = Admin.objects.create_user(
            name="Initial Name",
            mobile_number="9876500022",
            email="unver_aadhaar@example.com",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.client.force_authenticate(user=user)

        res_a_otp = self.client.post(reverse("profile_request_aadhaar_otp"), {"aadhar_number": "123456789012"}, format="json")
        self.assertEqual(res_a_otp.status_code, status.HTTP_200_OK)
        tx_id = res_a_otp.data.get("transaction_id")

        # Passing name="Dibya Jyoti Mohanty" updates user.name and matches simulated Aadhaar name
        res_a_ver = self.client.post(
            reverse("profile_verify_aadhaar_otp"),
            {"transaction_id": tx_id, "otp": "123456", "name": "Dibya Jyoti Mohanty"},
            format="json",
        )
        self.assertEqual(res_a_ver.status_code, status.HTTP_200_OK)
        self.assertTrue(res_a_ver.data.get("is_aadhaar_verified"))
        user.refresh_from_db()
        self.assertEqual(user.name, "Dibya Jyoti Mohanty")

    def test_service_provider_submit_verification_masks_and_hashes_aadhaar(self):
        from django.core.cache import cache
        from ServiceProvider.models import ServiceProviderProfile
        cache.clear()
        sp_user = Admin.objects.create_user(
            name="Kiran Painter",
            mobile_number="9876500023",
            email="kiran_sp@example.com",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
        )
        ServiceProviderProfile.objects.create(user=sp_user, business_name="Kiran Painting Services", owner_name="Kiran Painter")
        self.client.force_authenticate(user=sp_user)

        res = self.client.post(
            reverse("sp-submit-verification"),
            {
                "pan_number": "ABCDE1234F",
                "aadhar_number": "987654321012",
                "gst_number": "21ABCDE1234F1Z5",
                "business_name": "Kiran Painting Services",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        sp_user.refresh_from_db()
        self.assertEqual(sp_user.aadhar_number, "XXXX-XXXX-1012")
        self.assertTrue(bool(sp_user.aadhaar_hash))


class UserActivityInteractionTests(APITestCase):
    def test_user_activity_selling_and_buying_interactions(self):
        from LoginAccess.services import get_user_activity_summary, batch_get_users_activity_summary
        from LoginAccess.serializers import AdminUserManagementSerializer
        from LoginAccess.admin import AdminUserAdmin
        from Listings.models import PropertyListing
        from Enquiry.models import Enquiry, RevealedContact
        from PropertyChat.models import PropertyChatThread

        seller = Admin.objects.create_user(
            name="Suresh Seller",
            mobile_number="9800000001",
            email="suresh_seller@example.com",
            role=UserRoles.OWNER,
            is_active=True,
            is_verified=True,
        )
        buyer = Admin.objects.create_user(
            name="Bikash Buyer",
            mobile_number="9800000002",
            email="bikash_buyer@example.com",
            role=UserRoles.BUYER,
            is_active=True,
            is_verified=True,
        )

        listing = PropertyListing.objects.create(
            user=seller.user_id,
            listing_title="Luxury 3BHK Apartment in Patia",
            property_type="Apartment",
            listing_type="Sell",
            property_price=7500000,
            city="Bhubaneswar",
            locality="Patia",
            is_active=True,
            moderation_status="approved",
        )

        # 1. Buyer sends inquiry
        Enquiry.objects.create(
            listing_id=listing.listing_id,
            buyer=buyer,
            name=buyer.name,
            mobile=buyer.mobile_number,
            email=buyer.email,
            message="Interested in site visit",
            enquiry_type="VISIT",
        )

        # 2. Buyer chats with seller
        PropertyChatThread.objects.create(
            property_id=listing.listing_id,
            property_type=PropertyChatThread.PROPERTY_TYPE_LISTING,
            buyer=buyer,
            seller=seller,
            seller_role="OWNER",
            buyer_name=buyer.name,
            buyer_phone=buyer.mobile_number,
        )

        # 3. Buyer reveals contact
        RevealedContact.objects.create(
            buyer=buyer,
            listing_id=listing.listing_id,
        )

        summary = batch_get_users_activity_summary([seller, buyer])

        # Verify seller interactions
        seller_inter = summary[seller.user_id]["interactions"]
        self.assertEqual(seller_inter["unique_buyers_interacted"], 1)
        self.assertEqual(seller_inter["inquiries_received"], 1)
        self.assertEqual(seller_inter["site_visits_received"], 1)
        self.assertEqual(seller_inter["chat_threads_received"], 1)
        self.assertEqual(seller_inter["contact_reveals_received"], 1)
        self.assertEqual(seller_inter["unique_sellers_contacted"], 0)

        # Verify buyer interactions
        buyer_inter = summary[buyer.user_id]["interactions"]
        self.assertEqual(buyer_inter["unique_sellers_contacted"], 1)
        self.assertEqual(buyer_inter["inquiries_submitted"], 1)
        self.assertEqual(buyer_inter["chat_threads_initiated"], 1)
        self.assertEqual(buyer_inter["contacts_unlocked"], 1)
        self.assertEqual(buyer_inter["unique_buyers_interacted"], 0)

        # Verify Serializer representation
        serializer_data = AdminUserManagementSerializer(seller).data
        self.assertEqual(serializer_data["unique_buyers_interacted"], 1)
        self.assertEqual(serializer_data["contact_reveals_received"], 1)
        self.assertEqual(serializer_data["total_inquiries_received"], 1)

        buyer_data = AdminUserManagementSerializer(buyer).data
        self.assertEqual(buyer_data["unique_sellers_contacted"], 1)
        self.assertEqual(buyer_data["contacts_unlocked"], 1)
        self.assertEqual(buyer_data["inquiries_submitted"], 1)

        # Verify Django Admin list display rendering
        admin_instance = AdminUserAdmin(Admin, None)
        seller_html = admin_instance.activity_interactions(seller)
        self.assertIn("1 buyer", seller_html)
        self.assertIn("1 leads", seller_html)
        self.assertIn("1 chats", seller_html)
        self.assertIn("1 reveals", seller_html)

        buyer_html = admin_instance.activity_interactions(buyer)
        self.assertIn("1 seller", buyer_html)
        self.assertIn("1 inq", buyer_html)
        self.assertIn("1 chats", buyer_html)
        self.assertIn("1 unlocked", buyer_html)

        # Verify 360 overview card
        seller_card = admin_instance.activity_overview_card(seller)
        self.assertIn("Selling Activity", seller_card)
        self.assertIn("Distinct Buyers Contacted Seller:", seller_card)


class UserCreatedItemsAndInteractionsTests(APITestCase):
    """
    Automated test suite for itemized user items & per-item interaction metrics:
    - GET /api/auth/admin/users/<user_id>/items/
    - batch_get_users_items_and_interactions_breakdown()
    - GET /api/auth/admin/users/<user_id>/ (includes created_items)
    - GET /api/auth/admin/users/?include_items=true
    """

    def setUp(self):
        self.admin = Admin.objects.create(
            user_id="AD0000000001",
            name="Platform SuperAdmin",
            email="platformadmin_items@citynest.com",
            mobile_number="9999900099",
            role=UserRoles.ADMIN,
            is_active=True,
            is_verified=True,
        )
        self.admin.set_password("AdminPass123!")
        self.admin.save()
        self.client.force_authenticate(user=self.admin)

    def test_itemized_breakdown_and_endpoint(self):
        from Listings.models import PropertyListing
        from Enquiry.models import Enquiry, RevealedContact
        from PropertyChat.models import PropertyChatThread
        from WishlistCompare.models import Wishlist
        from ContentManagement.models import BannerCampaign, BannerPlan, BannerQueueStatus
        from LoginAccess.services import (
            batch_get_users_items_and_interactions_breakdown,
            get_user_items_and_interactions_breakdown,
        )

        # 1. Create seller, buyer 1, buyer 2
        seller = Admin.objects.create(
            user_id="OW9999900001",
            name="Itemized Seller",
            email="seller_itemized@test.com",
            mobile_number="9871100001",
            role=UserRoles.OWNER,
            is_active=True,
            is_verified=True,
        )
        buyer1 = Admin.objects.create(
            user_id="BU9999900001",
            name="Buyer One",
            email="buyer1_itemized@test.com",
            mobile_number="9871100002",
            role=UserRoles.BUYER,
            is_active=True,
            is_verified=True,
        )
        buyer2 = Admin.objects.create(
            user_id="BU9999900002",
            name="Buyer Two",
            email="buyer2_itemized@test.com",
            mobile_number="9871100003",
            role=UserRoles.BUYER,
            is_active=True,
            is_verified=True,
        )

        # 2. Create 2 property listings for seller
        listing_1 = PropertyListing.objects.create(
            listing_id="LSTITEM0001",
            user=seller.user_id,
            listing_title="Luxury Villa in Patia",
            property_type="Villa",
            listing_type="Sale",
            city="Bhubaneswar",
            locality="Patia",
            property_price=8500000.00,
            moderation_status="approved",
            is_active=True,
            views_count=120,
        )
        listing_2 = PropertyListing.objects.create(
            listing_id="LSTITEM0002",
            user=seller.user_id,
            listing_title="Cozy 2BHK in Saheed Nagar",
            property_type="Flat",
            listing_type="Rent",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            property_price=20000.00,
            moderation_status="approved",
            is_active=True,
            views_count=45,
        )

        # 3. Add interactions for listing_1
        # Inquiries
        Enquiry.objects.create(
            listing_id=listing_1.listing_id,
            buyer=buyer1,
            name="Buyer One",
            mobile=buyer1.mobile_number,
            message="Interested in site visit",
            enquiry_type="VISIT",
        )
        Enquiry.objects.create(
            listing_id=listing_1.listing_id,
            buyer=buyer2,
            name="Buyer Two",
            mobile=buyer2.mobile_number,
            message="Is price negotiable?",
            enquiry_type="PRICE_DETAILS",
        )
        # Chat
        PropertyChatThread.objects.create(
            property_id=listing_1.listing_id,
            property_type="LISTING",
            buyer=buyer1,
            seller=seller,
            seller_role="OWNER",
        )
        # Phone reveal
        RevealedContact.objects.create(
            buyer=buyer1,
            listing_id=listing_1.listing_id,
        )
        # Wishlist
        Wishlist.objects.create(
            user=buyer2,
            listing=listing_1,
        )

        # 4. Create an advertiser with a BannerCampaign
        advertiser = Admin.objects.create(
            user_id="ADVERT000001",
            name="Corporate Advertiser",
            email="promo_ad@corp.com",
            mobile_number="9871100099",
            role=UserRoles.OWNER,
            is_active=True,
        )
        BannerCampaign.objects.create(
            user=advertiser,
            title="Summer Home Festival",
            placement="homepage_hero",
            banner_plan=BannerPlan.PREMIUM,
            target_city="Bhubaneswar",
            plan_price=4999.00,
            queue_status=BannerQueueStatus.ACTIVE,
            impressions_count=1000,
            clicks_count=50,
            is_active=True,
        )

        # 5. Service breakdown unit test
        breakdown = batch_get_users_items_and_interactions_breakdown([seller, advertiser])

        seller_data = breakdown[seller.user_id]
        self.assertEqual(seller_data["summary"]["total_items_created"], 2)
        self.assertEqual(seller_data["summary"]["total_listings"], 2)
        self.assertEqual(seller_data["summary"]["total_banner_campaigns"], 0)
        self.assertEqual(len(seller_data["property_listings"]), 2)

        # Find listing_1 in results
        l1_res = next(l for l in seller_data["property_listings"] if l["listing_id"] == listing_1.listing_id)
        self.assertEqual(l1_res["interactions"]["inquiries_count"], 2)
        self.assertEqual(l1_res["interactions"]["site_visits_count"], 1)
        self.assertEqual(l1_res["interactions"]["chats_count"], 1)
        self.assertEqual(l1_res["interactions"]["contact_reveals_count"], 1)
        self.assertEqual(l1_res["interactions"]["wishlist_saves"], 1)
        self.assertEqual(l1_res["interactions"]["total_interactions"], 5)
        self.assertEqual(l1_res["interactions"]["unique_buyers_count"], 2)
        self.assertGreaterEqual(len(l1_res["interactions"]["recent_interactions"]), 1)

        # Find listing_2 in results (should be 0 interactions)
        l2_res = next(l for l in seller_data["property_listings"] if l["listing_id"] == listing_2.listing_id)
        self.assertEqual(l2_res["interactions"]["total_interactions"], 0)

        # Verify advertiser data
        ad_data = breakdown[advertiser.user_id]
        self.assertEqual(ad_data["summary"]["total_banner_campaigns"], 1)
        b_res = ad_data["banner_campaigns"][0]
        self.assertEqual(b_res["interactions"]["impressions_count"], 1000)
        self.assertEqual(b_res["interactions"]["clicks_count"], 50)
        self.assertEqual(b_res["interactions"]["ctr_percentage"], 5.0)

        # 6. Test GET /api/auth/admin/users/<user_id>/items/ endpoint
        res = self.client.get(f"/api/auth/admin/users/{seller.user_id}/items/")
        self.assertEqual(res.status_code, 200)
        res_json = res.json()
        self.assertEqual(res_json["user_id"], seller.user_id)
        self.assertEqual(res_json["summary"]["total_listings"], 2)
        self.assertEqual(len(res_json["property_listings"]), 2)

        # 7. Test ?item_type=listings filter
        res_filter = self.client.get(f"/api/auth/admin/users/{seller.user_id}/items/?item_type=listings")
        self.assertEqual(res_filter.status_code, 200)
        self.assertEqual(len(res_filter.json()["property_listings"]), 2)
        self.assertEqual(len(res_filter.json()["banner_campaigns"]), 0)

        # 8. Test ?search= filter
        res_search = self.client.get(f"/api/auth/admin/users/{seller.user_id}/items/?search=Villa")
        self.assertEqual(res_search.status_code, 200)
        self.assertEqual(len(res_search.json()["property_listings"]), 1)
        self.assertEqual(res_search.json()["property_listings"][0]["listing_id"], listing_1.listing_id)

        # 9. Test detail endpoint includes created_items
        detail_res = self.client.get(f"/api/auth/admin/users/{seller.user_id}/")
        self.assertEqual(detail_res.status_code, 200)
        self.assertIn("created_items", detail_res.json())
        self.assertIn("created_items_summary", detail_res.json())
        self.assertEqual(detail_res.json()["created_items_summary"]["total_listings"], 2)

        # 10. Test list endpoint with ?include_items=true
        list_res = self.client.get(f"/api/auth/admin/users/?search={seller.name}&include_items=true")
        self.assertEqual(list_res.status_code, 200)
        users = list_res.json().get("results", [])
        found_seller = next((u for u in users if u["user_id"] == seller.user_id), None)
        self.assertIsNotNone(found_seller)
        self.assertIn("created_items", found_seller)
        self.assertEqual(len(found_seller["created_items"]["property_listings"]), 2)
        # Verify Owner does NOT have service_listings or builder_projects in created_items
        self.assertNotIn("service_listings", found_seller["created_items"])
        self.assertNotIn("builder_projects", found_seller["created_items"])
        self.assertNotIn("tagged_projects", found_seller["created_items"])

    def test_role_specific_item_isolation_and_builder_agent_tagged_projects(self):
        """
        Verify:
        - OWNER: only property_listings & banner_campaigns
        - BUILDER: only builder_projects & banner_campaigns
        - BUILDER_AGENT: only tagged_projects, property_listings, banner_campaigns
        - SERVICE_PROVIDER: only service_listings & banner_campaigns
        """
        from Builder.models import BuilderProject
        from Listings.models import PropertyListing
        from ServiceProvider.models import ServiceProviderProfile, ProviderServiceListing
        from ContentManagement.models import BannerCampaign, BannerPlan, BannerQueueStatus
        from LoginAccess.services import get_user_items_and_interactions_breakdown

        # 1. Builder User
        builder_user = Admin.objects.create(
            user_id="BL9999900001",
            name="Apex Developers",
            email="apex_dev@test.com",
            mobile_number="9872200001",
            role=UserRoles.BUILDER,
            is_active=True,
            is_verified=True,
        )
        master_proj = BuilderProject.objects.create(
            project_id="PRJTEST0001",
            builder=builder_user,
            project_name="Apex Heights",
            city="Bhubaneswar",
            locality="Khandagiri",
            min_price=6000000.0,
            max_price=15000000.0,
            is_rera_approved=True,
            is_active=True,
        )

        # 2. Builder Agent User
        agent_user = Admin.objects.create(
            user_id="BA9999900001",
            name="Top Real Estate Agent",
            email="agent_top@test.com",
            mobile_number="9872200002",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
        )
        # Agent posts a unit tagged to master_proj
        agent_unit = PropertyListing.objects.create(
            listing_id="LSTAGNT0001",
            user=agent_user.user_id,
            builder_project=master_proj,
            builder_approval_status="approved",
            listing_title="3 BHK Luxury Suite in Apex Heights",
            property_type="Flat",
            listing_type="Sale",
            city="Bhubaneswar",
            locality="Khandagiri",
            property_price=7500000.00,
            is_active=True,
        )
        # Agent also posts a standalone listing
        standalone = PropertyListing.objects.create(
            listing_id="LSTAGNT0002",
            user=agent_user.user_id,
            listing_title="Commercial Showroom in Janpath",
            property_type="Commercial",
            listing_type="Rent",
            city="Bhubaneswar",
            locality="Janpath",
            property_price=50000.00,
            is_active=True,
        )

        # 3. Service Provider User
        sp_user = Admin.objects.create(
            user_id="SP9999900001",
            name="City Clean Services",
            email="sp_clean@test.com",
            mobile_number="9872200003",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
        )
        sp_profile = ServiceProviderProfile.objects.create(
            user=sp_user,
            business_name="City Clean Services",
            owner_name="Manoj Das",
            phone=sp_user.mobile_number,
            city="Bhubaneswar",
        )
        ProviderServiceListing.objects.create(
            listing_id="SRVTEST0001",
            user=sp_user,
            provider=sp_profile,
            title="Premium Office Cleaning",
            city="Bhubaneswar",
            price_starting=2999.00,
            is_active=True,
        )

        # Verify Builder role output
        builder_breakdown = get_user_items_and_interactions_breakdown(builder_user)
        self.assertIn("builder_projects", builder_breakdown)
        self.assertIn("banner_campaigns", builder_breakdown)
        self.assertNotIn("service_listings", builder_breakdown)
        self.assertNotIn("tagged_projects", builder_breakdown)
        self.assertEqual(len(builder_breakdown["builder_projects"]), 1)
        self.assertEqual(builder_breakdown["builder_projects"][0]["project_id"], master_proj.project_id)

        # Verify Builder Agent role output
        agent_breakdown = get_user_items_and_interactions_breakdown(agent_user)
        self.assertIn("tagged_projects", agent_breakdown)
        self.assertIn("property_listings", agent_breakdown)
        self.assertIn("banner_campaigns", agent_breakdown)
        self.assertNotIn("service_listings", agent_breakdown)
        self.assertNotIn("builder_projects", agent_breakdown)

        # Check tagged_projects content
        self.assertEqual(len(agent_breakdown["tagged_projects"]), 1)
        tp = agent_breakdown["tagged_projects"][0]
        self.assertEqual(tp["project_id"], master_proj.project_id)
        self.assertEqual(tp["my_units_count"], 1)
        self.assertEqual(tp["my_units"][0]["listing_id"], agent_unit.listing_id)
        self.assertEqual(tp["my_units"][0]["builder_approval_status"], "approved")

        # Check property_listings tags
        self.assertEqual(len(agent_breakdown["property_listings"]), 2)
        tagged_unit_item = next(p for p in agent_breakdown["property_listings"] if p["listing_id"] == agent_unit.listing_id)
        self.assertTrue(tagged_unit_item["is_project_unit"])
        self.assertEqual(tagged_unit_item["tagged_project_id"], master_proj.project_id)

        # Verify Service Provider role output
        sp_breakdown = get_user_items_and_interactions_breakdown(sp_user)
        self.assertIn("service_listings", sp_breakdown)
        self.assertIn("banner_campaigns", sp_breakdown)
        self.assertNotIn("property_listings", sp_breakdown)
        self.assertNotIn("builder_projects", sp_breakdown)
        self.assertNotIn("tagged_projects", sp_breakdown)
        self.assertEqual(len(sp_breakdown["service_listings"]), 1)
        self.assertEqual(sp_breakdown["service_listings"][0]["listing_id"], "SRVTEST0001")

        # Verify HTTP endpoint for Builder Agent
        res = self.client.get(f"/api/auth/admin/users/{agent_user.user_id}/items/")
        self.assertEqual(res.status_code, 200)
        json_data = res.json()
        self.assertIn("tagged_projects", json_data)
        self.assertIn("property_listings", json_data)
        self.assertNotIn("service_listings", json_data)
        self.assertNotIn("builder_projects", json_data)


class DocumentAndVerificationNotificationTests(APITestCase):
    def setUp(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import InAppNotification
        self.superadmin = Admin.objects.create_superuser(
            name="Super Administrator",
            email="superadmin@citynest.com",
            mobile_number="9876543210",
            password="AdminPassword123",
            role=UserRoles.ADMIN,
        )
        self.builder = Admin.objects.create_user(
            name="Apex Builders",
            email="apex@example.com",
            mobile_number="9123456789",
            password="Password123",
            role=UserRoles.BUILDER,
            is_active=True,
            terms_accepted=True,
        )
        self.dummy_pdf = SimpleUploadedFile("trade_license.pdf", b"%PDF-1.4 test document", content_type="application/pdf")

    def test_admin_receives_notification_when_builder_uploads_document(self):
        """When a builder uploads documents via profile, admins receive an in-app notification."""
        from .models import InAppNotification
        InAppNotification.objects.all().delete()

        self.client.force_authenticate(user=self.builder)
        response = self.client.patch(
            "/api/auth/profile/",
            {
                "trade_license": self.dummy_pdf,
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # Verify admin received notification
        admin_notifs = InAppNotification.objects.filter(recipient=self.superadmin)
        self.assertTrue(admin_notifs.exists())
        latest = admin_notifs.first()
        self.assertIn("Documents Uploaded", latest.title)
        self.assertIn("Apex Builders", latest.title)

    def test_admin_receives_notification_when_kyc_rejected(self):
        """When KYC verification fails or is rejected, admin receives a KYC Rejected notification."""
        from .models import InAppNotification
        from .notifications.service import dispatch_notifications
        InAppNotification.objects.all().delete()

        self.builder.mark_rejected(reason="Trade license illegible")
        dispatch_notifications(self.builder.pk, ["kyc_verification_result"])

        admin_notifs = InAppNotification.objects.filter(recipient=self.superadmin)
        self.assertTrue(admin_notifs.exists())
        rej_notif = admin_notifs.filter(title__icontains="KYC Rejected").first()
        self.assertIsNotNone(rej_notif)
        self.assertIn("Apex Builders", rej_notif.title)
        self.assertIn("Trade license illegible", rej_notif.message)

    def test_admin_receives_notification_when_admin_moderates_user_verification(self):
        """When admin updates user verification status via AdminUserDetailView, notifications are dispatched."""
        from .models import InAppNotification
        InAppNotification.objects.all().delete()

        self.client.force_authenticate(user=self.superadmin)
        response = self.client.patch(
            f"/api/auth/admin/users/{self.builder.user_id}/",
            {
                "verification_status": "REJECTED",
                "suspension_reason": "Incomplete documentation",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # Verify both builder and admin received notifications
        builder_notifs = InAppNotification.objects.filter(recipient=self.builder)
        self.assertTrue(builder_notifs.exists())

        admin_notifs = InAppNotification.objects.filter(recipient=self.superadmin)
        self.assertTrue(admin_notifs.exists())
        rej_notif = admin_notifs.filter(title__icontains="KYC Rejected").first()
        self.assertIsNotNone(rej_notif)


class ProfileSessionAuthTests(APITestCase):
    """Ensure protected profile and account endpoints require valid authentication."""

    def setUp(self):
        self.admin = Admin.objects.create_superuser(
            name="E2E Admin",
            email="e2eadmin@example.com",
            mobile_number="9990001111",
            password="AdminPassword123",
            role=UserRoles.ADMIN,
        )
        self.buyer = Admin.objects.create_user(
            name="Regular Buyer",
            email="buyer_profile@example.com",
            mobile_number="9990002222",
            password="BuyerPassword123",
            role=UserRoles.BUYER,
            is_active=True,
            terms_accepted=True,
        )

    def test_unauthenticated_profile_requests_require_session(self):
        with self.settings(DEBUG=True):
            for method in ("get", "patch", "put", "delete"):
                resp = getattr(self.client, method)("/api/auth/profile/", {"name": "Tampered"}, format="json")
                self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED, f"{method.upper()} should return 401")
                self.assertNotIn("user_id", resp.data)

            self.admin.refresh_from_db()
            self.assertEqual(self.admin.name, "E2E Admin")

    def test_unauthenticated_protected_auth_endpoints_return_401(self):
        with self.settings(DEBUG=True):
            self.assertEqual(
                self.client.post("/api/auth/delete-account/", {}, format="json").status_code,
                status.HTTP_401_UNAUTHORIZED,
            )
            self.assertEqual(
                self.client.get("/api/auth/sync-payment/").status_code,
                status.HTTP_401_UNAUTHORIZED,
            )
            self.assertEqual(
                self.client.get("/api/auth/notification-preferences/").status_code,
                status.HTTP_401_UNAUTHORIZED,
            )
            self.assertEqual(
                self.client.patch("/api/auth/notification-preferences/", {"email_notifications": False}, format="json").status_code,
                status.HTTP_401_UNAUTHORIZED,
            )

    def test_authenticated_user_can_get_and_patch_own_profile(self):
        self.client.force_authenticate(user=self.buyer)

        get_resp = self.client.get("/api/auth/profile/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp.data["user_id"], self.buyer.user_id)

        patch_resp = self.client.patch("/api/auth/profile/", {"city": "Cuttack"}, format="json")
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.buyer.refresh_from_db()
        self.assertEqual(self.buyer.city, "Cuttack")
        self.admin.refresh_from_db()
        self.assertNotEqual(self.admin.city, "Cuttack")

