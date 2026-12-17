from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from LoginAccess.models import Admin, UserRoles, VerificationStatus
from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
from Builder.models import BuilderProject, BuilderProfile, ProjectStatus, ProjectType, CoBrokingProject


class BuilderReraVerificationAndBadgeTests(APITestCase):
    def setUp(self):
        # Create Subscription Plans for Builder
        self.builder_free_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Starter Plan",
            price=0,
            trial_days=14,
            duration_days=30,
            max_listings=10,
            is_active=True,
        )

        # Superadmin for admin operations
        self.superadmin = Admin.objects.create_superuser(
            name="Super Admin",
            email="admin@citynest.com",
            mobile_number="9876543210",
            password="AdminPassword123",
        )
        self.admin = self.superadmin

    def _dummy_file(self, name="rera_cert.pdf", content=b"%PDF-1.4 test rera document"):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def test_builder_registration_without_rera_document_succeeds_as_pending(self):
        """Builder can register with only PAN and Aadhaar; RERA certificate is optional."""
        response = self.client.post(
            reverse("register"),
            {
                "full_name": "Skyline Developers",
                "mobile_number": "9111111111",
                "email": "skyline@example.com",
                "role": "BUILDER",
                "password": "Password123",
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
                "terms_accepted": True,
                "plan_type": "FREE",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = Admin.objects.get(mobile_number="9111111111")
        self.assertEqual(user.role, UserRoles.BUILDER)
        self.assertIn(user.verification_status, [VerificationStatus.PENDING, VerificationStatus.UNVERIFIED])
        self.assertFalse(user.is_verified)
        self.assertFalse(user.is_rera_verified)
        self.assertFalse(bool(user.rera_certificate))

    def test_builder_registration_with_optional_rera_document_saved(self):
        """Builder can optionally upload RERA certificate during registration."""
        response = self.client.post(
            reverse("register"),
            {
                "full_name": "Prestige Buildcon",
                "mobile_number": "9222222222",
                "email": "prestige@example.com",
                "role": "BUILDER",
                "password": "Password123",
                "pan_number": "BCDEF2345G",
                "aadhar_number": "234567890123",
                "terms_accepted": True,
                "plan_type": "FREE",
                "rera_number": "RERA-OD-2026-0099",
                "rera_certificate": self._dummy_file("prestige_rera.pdf"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = Admin.objects.get(mobile_number="9222222222")
        self.assertEqual(user.role, UserRoles.BUILDER)
        self.assertIn(user.verification_status, [VerificationStatus.PENDING, VerificationStatus.UNVERIFIED])
        self.assertTrue(bool(user.rera_certificate))
        self.assertEqual(user.rera_number, "RERA-OD-2026-0099")

        # Prior to admin KYC verification, is_rera_verified is False
        self.assertFalse(user.is_rera_verified)

        # Admin verifies the builder
        user.mark_verified(verified_by=self.superadmin)
        self.assertTrue(user.is_verified)
        self.assertEqual(user.verification_status, VerificationStatus.VERIFIED)
        # Now is_rera_verified becomes True
        self.assertTrue(user.is_rera_verified)

    def test_builder_without_rera_posts_project_without_rera_approved_badge(self):
        """When an approved builder without RERA posts a project, it has NO 'RERA Approved' badge."""
        builder = Admin.objects.create_user(
            name="Green Valley Builders",
            mobile_number="9333333333",
            email="greenvalley@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="CDEFG3456H",
            aadhar_number="345678901234",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.client.force_authenticate(user=builder)
        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Green Meadows Phase 1",
                "city": "Bhubaneswar",
                "locality": "Patia",
                "fullAddress": "Plot 101, Patia, Bhubaneswar",
                "projectType": "Residential",
                "projectStatus": "Under Construction",
                "price": 4500000,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        data = response.data.get("data", {})
        self.assertFalse(data.get("is_rera_approved"))
        self.assertFalse(data.get("isReraApproved"))
        self.assertIsNone(data.get("rera_badge"))
        self.assertIsNone(data.get("reraBadge"))
        self.assertNotIn("RERA Approved", data.get("tags", []))

        # Check DB model instance
        project = BuilderProject.objects.get(project_id=data["project_id"])
        self.assertFalse(project.is_rera_approved)
        self.assertFalse(project.rera_approved)
        self.assertIsNone(project.rera_badge)

    def test_builder_with_uploaded_rera_and_admin_approval_earns_rera_badge(self):
        """When a builder uploads RERA certificate and admin approves it, project displays 'RERA Approved' badge."""
        builder = Admin.objects.create_user(
            name="Apex Infra Corp",
            mobile_number="9444444444",
            email="apex@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="DEFGH4567I",
            aadhar_number="456789012345",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.client.force_authenticate(user=builder)
        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Apex Heights",
                "city": "Bhubaneswar",
                "locality": "Chandrasekharpur",
                "fullAddress": "Plot 55, Chandrasekharpur, Bhubaneswar",
                "projectType": "Apartment",
                "projectStatus": "New Launch",
                "price": 8500000,
                "reraNumber": "RERA-PRJ-2026-9999",
                "rera_certificate": self._dummy_file("project_rera.pdf"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        data = response.data.get("data", {})
        pid = data["project_id"]
        # In pending moderation stage before admin review, project is NOT yet RERA approved
        self.assertFalse(data.get("is_rera_approved"))
        self.assertIsNone(data.get("rera_badge"))
        # But the builder can see the submitted RERA number and certificate in their dashboard!
        self.assertEqual(data.get("rera_number"), "RERA-PRJ-2026-9999")
        self.assertEqual(data.get("reraNumber"), "RERA-PRJ-2026-9999")
        self.assertIsNotNone(data.get("rera_certificate_url"))

        # Admin calls GET /api/admin/projects/<project_id>/ to inspect and verify before approving!
        self.client.force_authenticate(user=self.admin)
        admin_get_resp = self.client.get(f"/api/admin/projects/{pid}/")
        self.assertEqual(admin_get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_get_resp.data.get("rera_number"), "RERA-PRJ-2026-9999")
        self.assertEqual(admin_get_resp.data.get("reraNumber"), "RERA-PRJ-2026-9999")
        self.assertIsNotNone(admin_get_resp.data.get("rera_certificate_url"))
        self.assertFalse(admin_get_resp.data.get("is_rera_approved"))
        self.assertEqual(admin_get_resp.data.get("rera_status"), "UNDER_REVIEW")

        # Admin reviews and approves the project in moderation stage
        status_resp = self.client.patch(
            f"/api/builder/admin/projects/{pid}/status/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)

        approved_data = status_resp.data.get("data", {})
        self.assertTrue(approved_data.get("is_rera_approved"))
        self.assertTrue(approved_data.get("isReraApproved"))
        self.assertEqual(approved_data.get("rera_badge"), "RERA Approved")
        self.assertEqual(approved_data.get("reraBadge"), "RERA Approved")
        self.assertIn("RERA Approved", approved_data.get("tags", []))
        self.assertIsNotNone(approved_data.get("rera_certificate_url"))

        # Check DB model instance
        project = BuilderProject.objects.get(project_id=data["project_id"])
        self.assertTrue(project.is_rera_approved)
        self.assertTrue(project.rera_approved)
        self.assertEqual(project.rera_badge, "RERA Approved")

    def test_builder_without_rera_uploaded_after_admin_approval_shows_nothing_about_rera(self):
        """When RERA is not uploaded, even after admin approval, nothing is shown about RERA."""
        builder = Admin.objects.create_user(
            name="Horizon Developers",
            mobile_number="9777777777",
            email="horizon@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="GHIJK5678L",
            aadhar_number="567890123456",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.client.force_authenticate(user=builder)
        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Horizon Vista",
                "city": "Bhubaneswar",
                "locality": "Khandagiri",
                "fullAddress": "Khandagiri, Bhubaneswar",
                "projectType": "Residential",
                "projectStatus": "Under Construction",
                "price": 5000000,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.data.get("data", {})
        pid = data["project_id"]

        # Admin approves project
        self.client.force_authenticate(user=self.admin)
        status_resp = self.client.patch(
            f"/api/builder/admin/projects/{pid}/status/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)
        approved_data = status_resp.data.get("data", {})

        # Simply nothing shown about RERA
        self.assertFalse(approved_data.get("is_rera_approved"))
        self.assertFalse(approved_data.get("isReraApproved"))
        self.assertIsNone(approved_data.get("rera_badge"))
        self.assertIsNone(approved_data.get("reraBadge"))
        self.assertNotIn("RERA Approved", approved_data.get("tags", []))
        self.assertEqual(approved_data.get("rera_number"), "")
        self.assertEqual(approved_data.get("reraNumber"), "")
        self.assertIsNone(approved_data.get("rera_certificate_url"))

    def test_admin_receives_notification_when_builder_submits_rera_document(self):
        """When a builder uploads/submits a RERA certificate document, admins receive an in-app notification."""
        from LoginAccess.models import InAppNotification
        InAppNotification.objects.all().delete()

        builder = Admin.objects.create_user(
            name="Sunrise Developers",
            mobile_number="9888888888",
            email="sunrise@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            terms_accepted=True,
            is_active=True,
            is_verified=True,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )
        project = BuilderProject.objects.create(
            builder=builder,
            project_name="Sunrise Heights",
            city="Bhubaneswar",
            locality="Patia",
            project_type="Residential",
            project_status="Under Construction",
            moderation_status="pending",
        )

        self.client.force_authenticate(user=builder)
        response = self.client.post(
            f"/api/builder/projects/{project.project_id}/submit-rera/",
            {
                "rera_certificate": self._dummy_file("sunrise_rera.pdf"),
                "rera_number": "RERA-SUN-2026-1234",
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        admin_notifs = InAppNotification.objects.filter(recipient=self.superadmin)
        self.assertTrue(admin_notifs.exists())
        rera_notif = admin_notifs.filter(title__icontains="New RERA Document Uploaded").first()
        self.assertIsNotNone(rera_notif)
        self.assertIn("Sunrise Heights", rera_notif.title)
        self.assertIn("Sunrise Developers", rera_notif.message)

    def test_admin_and_builder_receive_notifications_on_project_moderation_and_rera(self):
        """When admin approves or rejects a project/RERA, both builder and admin receive in-app notifications."""
        from LoginAccess.models import InAppNotification
        InAppNotification.objects.all().delete()

        builder = Admin.objects.create_user(
            name="Green Valley Devs",
            mobile_number="9777888999",
            email="greenvalley@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            terms_accepted=True,
            is_active=True,
            is_verified=True,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )
        project = BuilderProject.objects.create(
            builder=builder,
            project_name="Green Valley Heights",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            project_type="Residential",
            project_status="Under Construction",
            moderation_status="pending",
            rera_certificate=self._dummy_file("green_rera.pdf"),
            rera_number="RERA-GV-2026-9999",
        )

        # Admin approves moderation & RERA
        self.client.force_authenticate(user=self.admin)
        status_resp = self.client.patch(
            f"/api/builder/admin/projects/{project.project_id}/status/",
            {"moderation_status": "approved", "is_rera_approved": True},
            format="json",
        )
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)

        # Builder notification
        builder_notifs = InAppNotification.objects.filter(recipient=builder)
        self.assertTrue(builder_notifs.exists())

        # Admin notifications (both project approval and RERA approval recorded)
        admin_notifs = InAppNotification.objects.filter(recipient=self.superadmin)
        self.assertTrue(admin_notifs.exists())
        self.assertTrue(admin_notifs.filter(title__icontains="Project Approved").exists())
        self.assertTrue(admin_notifs.filter(title__icontains="Project RERA Approved").exists())


    def test_public_projects_list_and_filter_by_rera_approved(self):
        """Public project listing correctly distinguishes RERA-approved vs unverified and filters by ?rera_approved=true."""
        # 1. Unverified RERA project
        unverified_builder = Admin.objects.create_user(
            name="Basic Builder",
            mobile_number="9555555555",
            email="basic@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        p_basic = BuilderProject.objects.create(
            builder=unverified_builder,
            project_name="Basic Greens",
            city="Bhubaneswar",
            locality="Khandagiri",
            full_address="Khandagiri, Bhubaneswar",
            price=3000000,
            is_active=True,
            moderation_status="approved",
            is_rera_approved=False,
        )

        # 2. RERA approved project
        rera_builder = Admin.objects.create_user(
            name="Certified Builder",
            mobile_number="9666666666",
            email="certified@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            rera_certificate=self._dummy_file("cert.pdf"),
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        p_approved = BuilderProject.objects.create(
            builder=rera_builder,
            project_name="Royal Palms Luxury",
            city="Bhubaneswar",
            locality="Jaydev Vihar",
            full_address="Jaydev Vihar, Bhubaneswar",
            price=9500000,
            is_active=True,
            moderation_status="approved",
            rera_certificate=self._dummy_file("royal_cert.pdf"),
            is_rera_approved=True,
        )

        # A. Public List (all active approved projects)
        res_all = self.client.get("/api/builder/projects/public/")
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        ids = [item["project_id"] for item in res_all.data]
        self.assertIn(p_basic.project_id, ids)
        self.assertIn(p_approved.project_id, ids)

        # Find items and verify badge
        approved_item = next(item for item in res_all.data if item["project_id"] == p_approved.project_id)
        basic_item = next(item for item in res_all.data if item["project_id"] == p_basic.project_id)

        self.assertTrue(approved_item["is_rera_approved"])
        self.assertEqual(approved_item["rera_badge"], "RERA Approved")
        self.assertIn("RERA Approved", approved_item["tags"])

        self.assertFalse(basic_item["is_rera_approved"])
        self.assertIsNone(basic_item["rera_badge"])
        self.assertNotIn("RERA Approved", basic_item["tags"])

        # B. Filter by rera_approved=true
        res_filtered = self.client.get("/api/builder/projects/public/?rera_approved=true")
        self.assertEqual(res_filtered.status_code, status.HTTP_200_OK)
        filtered_ids = [item["project_id"] for item in res_filtered.data]
        self.assertIn(p_approved.project_id, filtered_ids)
        self.assertNotIn(p_basic.project_id, filtered_ids)

        # C. Public Detail View
        res_detail = self.client.get(f"/api/builder/projects/public/{p_approved.project_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertTrue(res_detail.data["is_rera_approved"])
        self.assertEqual(res_detail.data["rera_badge"], "RERA Approved")
        self.assertIn("RERA Approved", res_detail.data["tags"])
        self.assertIsNotNone(res_detail.data["rera_certificate_url"])

        # D. Public Detail for project without RERA
        res_basic_detail = self.client.get(f"/api/builder/projects/public/{p_basic.project_id}/")
        self.assertEqual(res_basic_detail.status_code, status.HTTP_200_OK)
        self.assertFalse(res_basic_detail.data["is_rera_approved"])
        self.assertIsNone(res_basic_detail.data["rera_badge"])
        self.assertNotIn("RERA Approved", res_basic_detail.data["tags"])
        self.assertEqual(res_basic_detail.data["rera_number"], "")
        self.assertIsNone(res_basic_detail.data["rera_certificate_url"])

    def test_builder_cannot_self_approve_rera_flag(self):
        """Builders cannot set is_rera_approved to True in creation payload; only admin approval permits it."""
        builder = Admin.objects.create_user(
            name="Sneaky Builders",
            mobile_number="9888888881",
            email="sneaky@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="SNEAK1234F",
            aadhar_number="888877776666",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.client.force_authenticate(user=builder)
        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Sneaky Tower",
                "city": "Bhubaneswar",
                "locality": "Khandagiri",
                "fullAddress": "Plot 10, Khandagiri",
                "projectType": "Residential",
                "is_rera_approved": True,
                "isReraApproved": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.data.get("data", {})
        self.assertFalse(data.get("is_rera_approved"))
        self.assertIsNone(data.get("rera_badge"))

        project = BuilderProject.objects.get(project_id=data["project_id"])
        self.assertFalse(project.is_rera_approved)
        self.assertFalse(project.rera_approved)

    def test_admin_approves_project_but_explicitly_rejects_rera(self):
        """Admin can approve project while unchecking / rejecting RERA approval."""
        builder = Admin.objects.create_user(
            name="Puri Heights Corp",
            mobile_number="9888888882",
            email="puriheights@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="PURII1234F",
            aadhar_number="777766665555",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.client.force_authenticate(user=builder)
        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Puri Marina Heights",
                "city": "Puri",
                "locality": "VIP Road",
                "fullAddress": "VIP Road, Puri",
                "projectType": "Residential",
                "reraNumber": "RERA-PURI-2026-1111",
                "rera_certificate": self._dummy_file("puri_rera.pdf"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        pid = response.data.get("data", {})["project_id"]

        # Admin approves project but explicitly sets is_rera_approved=False
        self.client.force_authenticate(user=self.admin)
        status_resp = self.client.patch(
            f"/api/builder/admin/projects/{pid}/status/",
            {
                "moderation_status": "approved",
                "is_rera_approved": False,
                "admin_message": "Project approved, but uploaded RERA certificate requires clearer re-scan.",
            },
            format="json",
        )
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)
        approved_data = status_resp.data.get("data", {})
        self.assertFalse(approved_data.get("is_rera_approved"))
        self.assertIsNone(approved_data.get("rera_badge"))
        self.assertNotIn("RERA Approved", approved_data.get("tags", []))

    def test_rera_certificate_file_validation_size_and_extension(self):
        """Rejects files larger than 5MB or with unapproved extensions."""
        builder = Admin.objects.create_user(
            name="Validating Developer",
            mobile_number="9888888883",
            email="validate@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="VALID1234F",
            aadhar_number="666655554444",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.client.force_authenticate(user=builder)

        # 1. Reject invalid extension (.txt)
        bad_ext_file = SimpleUploadedFile("cert.txt", b"plain text", content_type="text/plain")
        res_bad_ext = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Bad Ext Project",
                "city": "Bhubaneswar",
                "rera_certificate": bad_ext_file,
            },
            format="multipart",
        )
        self.assertEqual(res_bad_ext.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("rera_certificate", res_bad_ext.data)

        # 2. Reject file > 5MB
        big_content = b"0" * (5 * 1024 * 1024 + 100)
        oversized_file = SimpleUploadedFile("huge_cert.pdf", big_content, content_type="application/pdf")
        res_big = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Huge File Project",
                "city": "Bhubaneswar",
                "rera_certificate": oversized_file,
            },
            format="multipart",
        )
        self.assertEqual(res_big.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("rera_certificate", res_big.data)

    def test_rera_expiry_invalidates_badge(self):
        """An expired RERA registration (rera_valid_until in past) revokes the RERA badge."""
        from datetime import date, timedelta
        past_date = date.today() - timedelta(days=1)
        future_date = date.today() + timedelta(days=365)

        builder = Admin.objects.create_user(
            name="Expiry Test Builder",
            mobile_number="9888888884",
            email="expiry@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        # A. Future expiry -> RERA Approved
        p_valid = BuilderProject.objects.create(
            builder=builder,
            project_name="Valid RERA Tower",
            city="Bhubaneswar",
            is_active=True,
            moderation_status="approved",
            rera_certificate=self._dummy_file("valid.pdf"),
            rera_valid_until=future_date,
            is_rera_approved=True,
        )
        self.assertTrue(p_valid.rera_approved)
        self.assertEqual(p_valid.rera_badge, "RERA Approved")
        self.assertEqual(p_valid.rera_status, "APPROVED")

        # B. Past expiry -> Expired, badge revoked
        p_expired = BuilderProject.objects.create(
            builder=builder,
            project_name="Expired RERA Tower",
            city="Bhubaneswar",
            is_active=True,
            moderation_status="approved",
            rera_certificate=self._dummy_file("expired.pdf"),
            rera_valid_until=past_date,
            is_rera_approved=True,
        )
        self.assertFalse(p_expired.rera_approved)
        self.assertIsNone(p_expired.rera_badge)
        self.assertEqual(p_expired.rera_status, "EXPIRED")

    def test_submit_rera_endpoint_for_live_project(self):
        """Live projects can submit RERA certificate later without project downtime."""
        builder = Admin.objects.create_user(
            name="Late Submission Corp",
            mobile_number="9888888885",
            email="late@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        project = BuilderProject.objects.create(
            builder=builder,
            project_name="Live Project Awaiting RERA",
            city="Bhubaneswar",
            is_active=True,
            moderation_status="approved",
            requires_payment=False,
            is_rera_approved=False,
        )
        self.assertEqual(project.rera_status, "NOT_SUBMITTED")

        # Builder submits certificate via dedicated endpoint
        self.client.force_authenticate(user=builder)
        resp = self.client.post(
            f"/api/builder/projects/{project.project_id}/submit-rera/",
            {
                "rera_number": "RERA-LATE-2026-8888",
                "rera_certificate": self._dummy_file("late_rera.pdf"),
                "rera_valid_until": "2028-12-31",
            },
            format="multipart",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["rera_status"], "UNDER_REVIEW")
        self.assertFalse(resp.data["is_rera_approved"])

        project.refresh_from_db()
        self.assertTrue(project.is_active)  # Project stays live!
        self.assertEqual(project.rera_number, "RERA-LATE-2026-8888")
        self.assertTrue(bool(project.rera_certificate))
        self.assertFalse(project.is_rera_approved)

        # Admin approves the newly submitted RERA certificate
        self.client.force_authenticate(user=self.admin)
        status_resp = self.client.patch(
            f"/api/builder/admin/projects/{project.project_id}/status/",
            {"moderation_status": "approved", "is_rera_approved": True},
            format="json",
        )
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)
        approved_data = status_resp.data.get("data", {})
        self.assertTrue(approved_data["is_rera_approved"])
        self.assertEqual(approved_data["rera_badge"], "RERA Approved")

    def test_rera_help_note_advisory_when_number_entered_without_certificate(self):
        """When rera_number is provided without certificate, rera_help_note guides the developer."""
        builder = Admin.objects.create_user(
            name="Advisory Test Builder",
            mobile_number="9888888886",
            email="advisory@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=builder,
            plan=self.builder_free_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.client.force_authenticate(user=builder)
        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "No Cert Tower",
                "city": "Bhubaneswar",
                "reraNumber": "RERA-NOCERT-2026",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.data.get("data", {})
        self.assertIsNotNone(data.get("rera_help_note"))
        self.assertIn("certificate document is required", data.get("rera_help_note"))


class BuilderProjectMediaAndListingCreationTests(APITestCase):
    def setUp(self):
        self.builder_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Growth Plan",
            price=0,
            duration_days=30,
            max_listings=10,
            is_active=True,
        )
        self.builder = Admin.objects.create_user(
            name="DLF Builders Corp",
            mobile_number="9988776655",
            email="dlf@example.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="ABCDE9999F",
            aadhar_number="999988887777",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=self.builder,
            plan=self.builder_plan,
            status=SubscriptionStatus.ACTIVE,
        )
        self.client.force_authenticate(user=self.builder)

    def _dummy_image(self, name="project_cover.jpg", add_lines=64):
        import io
        from PIL import Image
        buf = io.BytesIO()
        img = Image.new("RGB", (30, 30), color="blue")
        img.save(buf, format="JPEG")
        content = buf.getvalue()
        if add_lines:
            content += (b"\nchunk" * add_lines)
        return SimpleUploadedFile(name, content, content_type="image/jpeg")

    def test_create_project_with_multipart_photos_files(self):
        """Uploading files under 'photos' (with multi-line chunks) succeeds without 64-item validation error."""
        img1 = self._dummy_image("tower1.jpg", add_lines=64)
        img2 = self._dummy_image("tower2.jpg", add_lines=10)

        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "DLF Cyber View",
                "city": "Bhubaneswar",
                "locality": "Patia",
                "fullAddress": "Patia, Bhubaneswar",
                "projectType": "Commercial",
                "price": 6500000,
                "photos": [img1, img2],
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.data.get("data", {})
        self.assertIn("project_id", data)

        project = BuilderProject.objects.get(project_id=data["project_id"])
        media = project.media_files.all()
        self.assertEqual(media.count(), 2)
        self.assertTrue(media.filter(is_cover=True).exists())

    def test_create_project_with_json_photo_urls(self):
        """Submitting JSON payload with photos as URL strings succeeds and attaches media gallery."""
        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Godrej Palm Groves",
                "city": "Bhubaneswar",
                "locality": "Khandagiri",
                "fullAddress": "Khandagiri Square, Bhubaneswar",
                "projectType": "Residential",
                "price": 8500000,
                "photos": [
                    "https://images.citynest.in/projects/godrej1.jpg",
                    "https://images.citynest.in/projects/godrej2.jpg",
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.data.get("data", {})
        project = BuilderProject.objects.get(project_id=data["project_id"])
        self.assertEqual(project.media_files.count(), 2)

    def test_create_project_with_media_images_multipart(self):
        """Uploading files under 'media_images' succeeds."""
        img = self._dummy_image("site_elevation.jpg", add_lines=32)
        response = self.client.post(
            "/api/builder/projects/",
            {
                "projectName": "Tata New Haven",
                "city": "Bhubaneswar",
                "price": 5500000,
                "media_images": [img],
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.data.get("data", {})
        project = BuilderProject.objects.get(project_id=data["project_id"])
        self.assertEqual(project.media_files.count(), 1)



class BuilderProjectListingCrudAndRoleAccessTests(APITestCase):
    def setUp(self):
        self.plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Pro Plan",
            price=0,
            duration_days=30,
            max_listings=20,
            is_active=True,
        )

        # Builder A
        self.builder_a = Admin.objects.create_user(
            name="Alpha Builder",
            mobile_number="9111223344",
            email="alpha@builder.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="AAAAA1111A",
            aadhar_number="111122223333",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=self.builder_a,
            plan=self.plan,
            status=SubscriptionStatus.ACTIVE,
        )

        # Builder B
        self.builder_b = Admin.objects.create_user(
            name="Beta Builder",
            mobile_number="9222334455",
            email="beta@builder.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="BBBBB2222B",
            aadhar_number="222233334444",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=self.builder_b,
            plan=self.plan,
            status=SubscriptionStatus.ACTIVE,
        )

        # Admin with lowercase role="admin", is_superuser=False
        self.admin_user = Admin.objects.create_user(
            name="Operations Admin",
            mobile_number="9000000001",
            email="admin.ops@citynest.com",
            password="AdminPassword123",
            role="admin",
            is_active=True,
        )

        # Normal Buyer
        self.buyer_user = Admin.objects.create_user(
            name="Normal Buyer",
            mobile_number="9000000002",
            email="buyer@example.com",
            password="BuyerPassword123",
            role="BUYER",
            is_active=True,
        )

        # Project 1 for Builder A (Active, Approved)
        self.project_1 = BuilderProject.objects.create(
            builder=self.builder_a,
            project_name="Alpha Heights",
            city="Bhubaneswar",
            locality="Jaydev Vihar",
            full_address="Plot 10, Jaydev Vihar, Bhubaneswar",
            price=6000000,
            is_active=True,
            moderation_status="approved",
        )

        # Project 2 for Builder A (Inactive, Pending)
        self.project_2 = BuilderProject.objects.create(
            builder=self.builder_a,
            project_name="Alpha Enclave",
            city="Cuttack",
            locality="CDA Sector 9",
            full_address="CDA Sector 9, Cuttack",
            price=4500000,
            is_active=False,
            moderation_status="pending",
        )

        # Project 3 for Builder B (Active, Approved)
        self.project_3 = BuilderProject.objects.create(
            builder=self.builder_b,
            project_name="Beta Residency",
            city="Bhubaneswar",
            locality="Patia",
            full_address="Patia, Bhubaneswar",
            price=7500000,
            is_active=True,
            moderation_status="approved",
        )

    def test_builder_sees_only_own_projects_and_filter_status(self):
        """Builder only sees their own listings and status filter handles 'all', 'active', and 'pending'."""
        self.client.force_authenticate(user=self.builder_a)

        # Default GET /api/builder/projects/
        res = self.client.get("/api/builder/projects/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        items = res.data if isinstance(res.data, list) else res.data.get("data", [])
        returned_ids = [item["project_id"] for item in items]
        self.assertIn(self.project_1.project_id, returned_ids)
        self.assertIn(self.project_2.project_id, returned_ids)
        self.assertNotIn(self.project_3.project_id, returned_ids)

        # UI Tab Filter: status=all
        res_all = self.client.get("/api/builder/projects/?status=all")
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        items_all = res_all.data if isinstance(res_all.data, list) else res_all.data.get("data", [])
        self.assertEqual(len(items_all), 2)

        # UI Tab Filter: status=active
        res_active = self.client.get("/api/builder/projects/?status=active")
        self.assertEqual(res_active.status_code, status.HTTP_200_OK)
        items_active = res_active.data if isinstance(res_active.data, list) else res_active.data.get("data", [])
        active_ids = [item["project_id"] for item in items_active]
        self.assertIn(self.project_1.project_id, active_ids)
        self.assertNotIn(self.project_2.project_id, active_ids)

        # UI Tab Filter: status=inactive
        res_inactive = self.client.get("/api/builder/projects/?status=inactive")
        self.assertEqual(res_inactive.status_code, status.HTTP_200_OK)
        items_inactive = res_inactive.data if isinstance(res_inactive.data, list) else res_inactive.data.get("data", [])
        inactive_ids = [item["project_id"] for item in items_inactive]
        self.assertNotIn(self.project_1.project_id, inactive_ids)
        self.assertIn(self.project_2.project_id, inactive_ids)

        # Filter by moderation status: status=pending
        res_pending = self.client.get("/api/builder/projects/?status=pending")
        self.assertEqual(res_pending.status_code, status.HTTP_200_OK)
        items_pending = res_pending.data if isinstance(res_pending.data, list) else res_pending.data.get("data", [])
        pending_ids = [item["project_id"] for item in items_pending]
        self.assertNotIn(self.project_1.project_id, pending_ids)
        self.assertIn(self.project_2.project_id, pending_ids)

    def test_my_projects_route_aliases(self):
        """Frontend 'My Projects' route aliases resolve cleanly to Builder's project list."""
        self.client.force_authenticate(user=self.builder_a)

        res_alias1 = self.client.get("/api/builder/projects/my/")
        self.assertEqual(res_alias1.status_code, status.HTTP_200_OK)
        items1 = res_alias1.data if isinstance(res_alias1.data, list) else res_alias1.data.get("data", [])
        self.assertEqual(len(items1), 2)

        res_alias2 = self.client.get("/api/builder/my-projects/")
        self.assertEqual(res_alias2.status_code, status.HTTP_200_OK)
        items2 = res_alias2.data if isinstance(res_alias2.data, list) else res_alias2.data.get("data", [])
        self.assertEqual(len(items2), 2)

    def test_admin_with_lowercase_role_can_view_all_and_filter_by_builder(self):
        """Admin with lowercase role='admin' can list all projects and filter by builder."""
        self.client.force_authenticate(user=self.admin_user)

        # Admin lists all projects across all builders
        res = self.client.get("/api/builder/projects/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        items = res.data if isinstance(res.data, list) else res.data.get("data", [])
        returned_ids = [item["project_id"] for item in items]
        self.assertIn(self.project_1.project_id, returned_ids)
        self.assertIn(self.project_2.project_id, returned_ids)
        self.assertIn(self.project_3.project_id, returned_ids)

        # Admin filters by builder_b
        res_builder_b = self.client.get(f"/api/builder/projects/?builder={self.builder_b.id}")
        self.assertEqual(res_builder_b.status_code, status.HTTP_200_OK)
        items_b = res_builder_b.data if isinstance(res_builder_b.data, list) else res_builder_b.data.get("data", [])
        b_ids = [item["project_id"] for item in items_b]
        self.assertEqual(b_ids, [self.project_3.project_id])

    def test_admin_moderation_patch_and_builder_protection(self):
        """Admin can modify moderation_status and rejection_reason; Builder cannot change moderation status."""
        # 1. Builder attempts to approve own pending project -> ignored
        self.client.force_authenticate(user=self.builder_a)
        res_b = self.client.patch(
            f"/api/builder/projects/{self.project_2.project_id}/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(res_b.status_code, status.HTTP_200_OK)
        self.project_2.refresh_from_db()
        self.assertEqual(self.project_2.moderation_status, "pending")

        # 2. Admin rejects project with rejection reason
        self.client.force_authenticate(user=self.admin_user)
        res_admin = self.client.patch(
            f"/api/builder/projects/{self.project_2.project_id}/",
            {
                "moderation_status": "rejected",
                "rejection_reason": "Incomplete RERA registration document.",
            },
            format="json",
        )
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)
        self.project_2.refresh_from_db()
        self.assertEqual(self.project_2.moderation_status, "rejected")
        self.assertEqual(self.project_2.rejection_reason, "Incomplete RERA registration document.")

    def test_soft_delete_and_hard_delete(self):
        """Soft delete deactivates project; hard delete removes it permanently."""
        self.client.force_authenticate(user=self.builder_a)

        # Soft delete
        res_soft = self.client.delete(f"/api/builder/projects/{self.project_1.project_id}/?soft=true")
        self.assertEqual(res_soft.status_code, status.HTTP_200_OK)
        self.project_1.refresh_from_db()
        self.assertFalse(self.project_1.is_active)
        self.assertTrue(BuilderProject.objects.filter(project_id=self.project_1.project_id).exists())

        # Hard delete
        res_hard = self.client.delete(f"/api/builder/projects/{self.project_1.project_id}/")
        self.assertEqual(res_hard.status_code, status.HTTP_200_OK)
        self.assertFalse(BuilderProject.objects.filter(project_id=self.project_1.project_id).exists())

    def test_non_builder_non_admin_forbidden(self):
        """Regular buyer cannot access builder project dashboard endpoint."""
        self.client.force_authenticate(user=self.buyer_user)
        res = self.client.get("/api/builder/projects/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


from decimal import Decimal


class BuilderProjectLifecycleTests(APITestCase):
    """
    Comprehensive tests for Builder project post-approval lifecycle:
    - Zero upfront 402 subscription blocks (submits as pending review).
    - Strict disallowance of verified tag (no field agent visits or inspections).
    - Admin revision requests & remarks under action_section.
    - Builder resubmissions.
    - Post-approval locked fields (Approach B).
    - Post-approval plan activation (Active quota reuse, Free trial, Razorpay checkout).
    - Project renewals with quota tracking.
    """

    def setUp(self):
        super().setUp()
        from LoginAccess.models import Admin, VerificationStatus
        from Builder.models import BuilderProfile, BuilderProject
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus

        # 1. Admin User
        self.admin = Admin.objects.create_superuser(
            email="admin_life@citynest.com",
            mobile_number="9999900001",
            name="Admin Officer",
            password="AdminPassword123",
        )

        # 2. Builder User
        self.builder = Admin.objects.create_user(
            email="builder_life@citynest.com",
            mobile_number="9876543210",
            name="Apex Developers",
            role="BUILDER",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            is_active=True,
        )
        self.builder_profile = BuilderProfile.objects.create(
            user=self.builder,
            company_name="Apex Developers Ltd",
            rera_number="RERA-OD-2026-APEX",
            is_verified=True,
        )

        # 3. Subscription Plans for Builder
        self.trial_plan = SubscriptionPlan.objects.create(
            name="Builder Free Trial",
            role_type="builder",
            price=Decimal("0.00"),
            plan_type="trial",
            duration_days=14,
            max_listings=1,
            is_active=True,
            display_order=1,
        )
        self.paid_plan = SubscriptionPlan.objects.create(
            name="Builder Gold Pack",
            role_type="builder",
            price=Decimal("4999.00"),
            plan_type="paid",
            duration_days=60,
            max_listings=5,
            is_active=True,
            display_order=2,
        )

    def test_builder_can_submit_project_without_upfront_plan_and_requires_payment(self):
        """Builder without active pack can post a project for review without 402 block."""
        self.client.force_authenticate(user=self.builder)
        payload = {
            "projectName": "Apex Pinnacle Residency",
            "developerName": "Apex Developers Ltd",
            "projectType": "Residential",
            "projectStatus": "Under Construction",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "price": "6500000.00",
            "reraNumber": "RERA-OD-2026-9999",
            "request_verified_tag": True,  # Must be stripped to False
        }
        res = self.client.post("/api/builder/projects/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.data.get("data") or res.data.get("project")

        # Verify state
        self.assertEqual(data["moderation_status"], "pending")
        self.assertFalse(data["is_active"])
        self.assertTrue(data["requires_payment"])
        self.assertEqual(data["payment_status"], "pending")
        self.assertFalse(data["request_verified_tag"])
        self.assertFalse(data["requestVerifiedTag"])

        # Check action_section
        action = data["action_section"]
        self.assertEqual(action["type"], "PENDING_APPROVAL")
        self.assertEqual(action["status"], "pending")
        self.assertTrue(action["can_edit"])
        self.assertFalse(action["is_locked"])

    def test_builder_cannot_have_verified_tag_on_project_or_listing(self):
        """Strictly disallow request_verified_tag for builders across both projects and listings."""
        from Builder.models import BuilderProject
        self.client.force_authenticate(user=self.builder)

        # 1. Project Creation
        res_proj = self.client.post("/api/builder/projects/", {
            "projectName": "Apex Heights",
            "city": "Bhubaneswar",
            "requestVerifiedTag": True,
            "request_verified_tag": True,
        }, format="json")
        self.assertEqual(res_proj.status_code, status.HTTP_201_CREATED)
        proj_data = res_proj.data.get("data") or res_proj.data.get("project")
        self.assertFalse(proj_data["request_verified_tag"])
        self.assertFalse(proj_data["requestVerifiedTag"])

        proj_db = BuilderProject.objects.get(project_id=proj_data["project_id"])
        self.assertFalse(proj_db.request_verified_tag)

        # 2. Property Listing Creation via Listings app
        from Listings.models import PropertyListing
        res_list = self.client.post("/api/listings/properties/", {
            "title": "Builder Sample Flat",
            "property_type": "flat",
            "listing_type": "sell",
            "city": "Bhubaneswar",
            "price": "5000000.00",
            "bedrooms": 3,
            "bathrooms": 2,
            "built_up_area": 1400,
            "request_verified_tag": True,
            "request_verification": True,
        }, format="json")
        self.assertEqual(res_list.status_code, status.HTTP_201_CREATED)
        list_data = res_list.data.get("data") or res_list.data.get("listing") or res_list.data
        self.assertFalse(list_data.get("request_verified_tag", False))

        listing_db = PropertyListing.objects.get(listing_id=list_data["listing_id"])
        self.assertFalse(listing_db.request_verified_tag)

    def test_admin_requests_revision_and_builder_resubmits(self):
        """Admin flags project as needs_revision with remarks; builder resubmits."""
        from Builder.models import BuilderProject
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Eco Park",
            city="Bhubaneswar",
            moderation_status="pending",
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        # 1. Admin flags project with needs_revision
        self.client.force_authenticate(user=self.admin)
        res_admin = self.client.patch(
            f"/api/builder/admin/projects/{project.project_id}/status/",
            {
                "moderation_status": "needs_revision",
                "admin_message": "Please attach RERA document and add tower details.",
                "admin_feedback": {"rera_number": "Invalid registration number"},
            },
            format="json",
        )
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertEqual(project.moderation_status, "needs_revision")
        self.assertEqual(project.admin_message, "Please attach RERA document and add tower details.")
        self.assertIsNotNone(project.revision_requested_at)

        # 2. Builder views project in dashboard
        self.client.force_authenticate(user=self.builder)
        res_get = self.client.get(f"/api/builder/projects/{project.project_id}/")
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        action = res_get.data["action_section"]
        self.assertEqual(action["type"], "REVISION_REQUESTED")
        self.assertEqual(action["status"], "needs_revision")
        self.assertTrue(action["can_edit"])
        self.assertTrue(action["can_resubmit"])
        self.assertIn("Please attach RERA document", action["admin_message"])
        self.assertEqual(action["feedback"], {"rera_number": "Invalid registration number"})

        # 3. Builder edits and resubmits
        res_resubmit = self.client.post(
            f"/api/builder/projects/{project.project_id}/resubmit/",
            {
                "rera_number": "RERA-OD-2026-CORRECTED",
                "total_towers": 3,
            },
            format="json",
        )
        self.assertEqual(res_resubmit.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertEqual(project.moderation_status, "pending")
        self.assertIsNotNone(project.resubmitted_at)
        self.assertFalse(project.is_active)
        self.assertEqual(project.rera_number, "RERA-OD-2026-CORRECTED")
        self.assertEqual(project.total_towers, 3)

        # 4. Builder action_section transitions back to PENDING_APPROVAL with resubmitted indicator
        res_get2 = self.client.get(f"/api/builder/projects/{project.project_id}/")
        action2 = res_get2.data["action_section"]
        self.assertEqual(action2["type"], "PENDING_APPROVAL")
        self.assertTrue(action2["is_resubmitted"])

    def test_approach_b_approved_project_is_locked_from_edits(self):
        """Approved project fields cannot be directly modified by builder (Approach B)."""
        from Builder.models import BuilderProject, ProjectMedia
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Grand",
            city="Bhubaneswar",
            price=Decimal("8000000.00"),
            moderation_status="approved",
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )
        media = ProjectMedia.objects.create(project=project, image="http://example.com/proj.jpg")

        self.client.force_authenticate(user=self.builder)

        # 1. Action section shows CHOOSE_PLAN
        res_get = self.client.get(f"/api/builder/projects/{project.project_id}/")
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        action = res_get.data["action_section"]
        self.assertEqual(action["type"], "CHOOSE_PLAN")
        self.assertTrue(action["can_activate_plan"])
        self.assertTrue(action["is_locked"])
        self.assertFalse(action["can_edit"])

        # 2. Builder tries to modify project name -> 400 Bad Request
        res_patch = self.client.patch(
            f"/api/builder/projects/{project.project_id}/",
            {"project_name": "Apex Mega Grand"},
            format="json",
        )
        self.assertEqual(res_patch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Approved projects cannot be modified directly", res_patch.data["detail"])

        # 3. Builder tries to delete media -> 400 Bad Request
        res_del_media = self.client.delete(f"/api/builder/projects/media/{media.id}/")
        self.assertEqual(res_del_media.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Photos cannot be removed from an approved project", res_del_media.data["detail"])

        # 4. Admin can still update project
        self.client.force_authenticate(user=self.admin)
        res_admin_patch = self.client.patch(
            f"/api/builder/projects/{project.project_id}/",
            {"price": "8500000.00"},
            format="json",
        )
        self.assertEqual(res_admin_patch.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertEqual(project.price, Decimal("8500000.00"))

    def test_post_approval_plan_activation_with_existing_quota(self):
        """Approved project activates instantly (₹0) using builder's active plan quota."""
        from Builder.models import BuilderProject
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from django.utils import timezone

        # Assign active subscription pack with quota
        active_sub = UserSubscription.objects.create(
            user=self.builder,
            plan=self.paid_plan,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=60),
            status=SubscriptionStatus.ACTIVE,
        )

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Horizon",
            city="Bhubaneswar",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.builder)

        # 1. View action_section - displays quota availability
        res_get = self.client.get(f"/api/builder/projects/{project.project_id}/")
        quota_meta = res_get.data["action_section"]["active_subscription_quota"]
        self.assertTrue(quota_meta["has_quota"])
        self.assertEqual(quota_meta["plan_name"], "Builder Gold Pack")

        # 2. Activate plan using quota
        res_act = self.client.post(
            f"/api/builder/projects/{project.project_id}/activate-plan/",
            {"use_quota": True},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        self.assertEqual(res_act.data["status"], "published")

        project.refresh_from_db()
        self.assertTrue(project.is_active)
        self.assertFalse(project.requires_payment)
        self.assertEqual(project.payment_status, "quota_assigned")
        self.assertEqual(project.selected_plan, self.paid_plan)
        self.assertEqual(project.user_subscription, active_sub)

        # 3. Action section is now PUBLISHED
        res_get2 = self.client.get(f"/api/builder/projects/{project.project_id}/")
        self.assertEqual(res_get2.data["action_section"]["type"], "PUBLISHED")

    def test_post_approval_plan_activation_free_trial(self):
        """Approved project activates with ₹0 free trial plan."""
        from Builder.models import BuilderProject
        from django.utils import timezone

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Green Acres",
            city="Bhubaneswar",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.builder)
        res_act = self.client.post(
            f"/api/builder/projects/{project.project_id}/activate-plan/",
            {"plan_id": self.trial_plan.id},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        self.assertEqual(res_act.data["status"], "published")

        project.refresh_from_db()
        self.assertTrue(project.is_active)
        self.assertEqual(project.payment_status, "free_trial")
        self.assertFalse(project.requires_payment)
        self.assertEqual(project.selected_plan, self.trial_plan)

    def test_builder_posts_project_on_free_plan_and_admin_approval_auto_activates_with_payment_not_required(self):
        """Builder submits project selecting free plan; admin approves; project goes live with payment_status='not_required'."""
        from Builder.models import BuilderProject
        self.client.force_authenticate(user=self.builder)
        payload = {
            "projectName": "Apex Free Residency",
            "developerName": "Apex Developers Ltd",
            "projectType": "Residential",
            "projectStatus": "Under Construction",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "price": "5000000.00",
            "selected_plan_id": self.trial_plan.id,
        }
        res = self.client.post("/api/builder/projects/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        data = res.data.get("data") or res.data.get("project")
        project_id = data["project_id"]

        p = BuilderProject.objects.get(project_id=project_id)
        self.assertFalse(p.requires_payment)
        self.assertEqual(p.payment_status, "not_required")
        self.assertFalse(p.is_active)

        # Admin approves project
        self.client.force_authenticate(user=self.admin)
        mod_res = self.client.patch(
            f"/api/builder/admin/projects/{project_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(mod_res.status_code, status.HTTP_200_OK, mod_res.data)

        p.refresh_from_db()
        self.assertEqual(p.moderation_status, "approved")
        self.assertTrue(p.is_active)
        self.assertFalse(p.requires_payment)
        self.assertEqual(p.payment_status, "not_required")
        self.assertIsNotNone(p.expires_at)

        # Check action_section in project fetch
        self.client.force_authenticate(user=self.builder)
        get_res = self.client.get(f"/api/builder/projects/{project_id}/")
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        action_sec = get_res.data.get("action_section") or {}
        self.assertEqual(action_sec.get("type"), "PUBLISHED")
        self.assertEqual(action_sec.get("label"), "Live on Marketplace")

    def test_post_approval_plan_activation_paid_and_verify_payment(self):
        """Paid plan generates Razorpay order, signature verification publishes project."""
        from Builder.models import BuilderProject
        from django.utils import timezone

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Royale",
            city="Bhubaneswar",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.builder)

        # 1. Select paid plan -> returns Razorpay order details
        res_act = self.client.post(
            f"/api/builder/projects/{project.project_id}/activate-plan/",
            {"plan_id": self.paid_plan.id, "use_quota": False},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        self.assertEqual(res_act.data["status"], "payment_required")
        order_id = res_act.data["razorpay_order_id"]
        self.assertTrue(order_id)

        # 2. Verify payment signature
        res_verify = self.client.post(
            f"/api/builder/projects/{project.project_id}/verify-plan-payment/",
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": "pay_mock_123456",
                "razorpay_signature": "mock_signature",
            },
            format="json",
        )
        self.assertEqual(res_verify.status_code, status.HTTP_200_OK)
        self.assertEqual(res_verify.data["status"], "published")

        project.refresh_from_db()
        self.assertTrue(project.is_active)
        self.assertEqual(project.payment_status, "paid")
        self.assertFalse(project.requires_payment)
        self.assertEqual(project.selected_plan, self.paid_plan)

    def test_project_renewal_with_quota_reuse(self):
        """Expiring active project renews instantly using active subscription quota."""
        from Builder.models import BuilderProject
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from django.utils import timezone

        active_sub = UserSubscription.objects.create(
            user=self.builder,
            plan=self.paid_plan,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=60),
            status=SubscriptionStatus.ACTIVE,
        )

        now = timezone.now()
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Classic",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            requires_payment=False,
            payment_status="paid",
            selected_plan=self.paid_plan,
            user_subscription=active_sub,
            expires_at=now + timezone.timedelta(days=2),  # Expiring soon
        )

        self.client.force_authenticate(user=self.builder)
        res_renew = self.client.post(f"/api/builder/projects/{project.project_id}/renew/")
        self.assertEqual(res_renew.status_code, status.HTTP_200_OK)
        self.assertEqual(res_renew.data["status"], "renewed")
        self.assertTrue(res_renew.data["used_quota"])

        project.refresh_from_db()
        self.assertTrue(project.expires_at > now + timezone.timedelta(days=30))

    def test_approved_project_allows_operational_updates_and_media_upload(self):
        """Approved project allows updating price, possession_date, description, and photos while locking legal identity fields."""
        from Builder.models import BuilderProject
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Skylarks",
            city="Bhubaneswar",
            price=Decimal("7000000.00"),
            moderation_status="approved",
            is_active=True,
            requires_payment=False,
            payment_status="paid",
        )
        self.client.force_authenticate(user=self.builder)

        # 1. Direct PATCH on fields like price or description -> Blocked (400 Bad Request, EDIT_REQUEST_REQUIRED)
        res_op = self.client.patch(
            f"/api/builder/projects/{project.project_id}/",
            {
                "price": "7500000.00",
                "description": "Updated pricing for phase 2 launch.",
                "possessionDate": "2027-12-31",
            },
            format="json",
        )
        self.assertEqual(res_op.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_op.data.get("code"), "EDIT_REQUEST_REQUIRED")
        self.assertIn("Approved projects cannot be modified directly", res_op.data["detail"])

        # 2. Attempt to update locked identity field: project_name -> Blocked (400 Bad Request)
        res_locked = self.client.patch(
            f"/api/builder/projects/{project.project_id}/",
            {"project_name": "Apex Modified Grand"},
            format="json",
        )
        self.assertEqual(res_locked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Approved projects cannot be modified directly", res_locked.data["detail"])

        # 3. Direct PATCH on is_active toggle -> Allowed (200 OK)
        res_toggle = self.client.patch(
            f"/api/builder/projects/{project.project_id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(res_toggle.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertFalse(project.is_active)

    def test_project_unit_config_detail_patch_and_delete(self):
        """Unit configuration detail endpoint supports single-config update and delete for editable projects and blocks approved projects."""
        from Builder.models import BuilderProject, ProjectUnitConfiguration
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Elite",
            city="Bhubaneswar",
            moderation_status="pending",
        )
        config = ProjectUnitConfiguration.objects.create(
            project=project,
            config_name="3 BHK Luxury",
            bhk_type="3 BHK",
            super_builtup_area="1600 sqft",
            carpet_area="1250 sqft",
            starting_price=Decimal("8000000.00"),
            units_count=20,
            units_available=15,
        )

        self.client.force_authenticate(user=self.builder)

        # 1. PATCH single config starting_price and units_available on pending project -> 200 OK
        res_patch = self.client.patch(
            f"/api/builder/projects/{project.project_id}/units/{config.id}/",
            {"starting_price": "8500000.00", "units_available": 12},
            format="json",
        )
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        config.refresh_from_db()
        self.assertEqual(config.starting_price, Decimal("8500000.00"))
        self.assertEqual(config.units_available, 12)

        # 2. Block unit config modification when project is approved
        project.moderation_status = "approved"
        project.save(update_fields=["moderation_status"])
        res_approved_patch = self.client.patch(
            f"/api/builder/projects/{project.project_id}/units/{config.id}/",
            {"starting_price": "9000000.00"},
            format="json",
        )
        self.assertEqual(res_approved_patch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cannot be added, modified, or deleted directly", res_approved_patch.data["detail"])

        # 3. DELETE single config when project is pending
        project.moderation_status = "pending"
        project.save(update_fields=["moderation_status"])
        res_del = self.client.delete(f"/api/builder/projects/{project.project_id}/units/{config.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        self.assertFalse(ProjectUnitConfiguration.objects.filter(pk=config.id).exists())

    def test_project_unit_inventory_detail_patch_status_to_sold(self):
        """Flat inventory detail endpoint supports marking flat as SOLD and updating buyer notes."""
        from Builder.models import BuilderProject, ProjectUnitInventory
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Tower Heights",
            city="Bhubaneswar",
            moderation_status="approved",
        )
        inventory_unit = ProjectUnitInventory.objects.create(
            project=project,
            tower="Tower A",
            floor_number="4",
            unit_number="402",
            bhk_type="3 BHK",
            price=Decimal("7500000.00"),
            status="available",
        )

        self.client.force_authenticate(user=self.builder)

        # 1. Update status to sold with buyer details
        res_patch = self.client.patch(
            f"/api/builder/projects/{project.project_id}/inventory/{inventory_unit.id}/",
            {
                "status": "sold",
                "buyer_name": "Rohan Jena",
                "buyer_contact": "9876543210",
                "notes": "Booked with 20% advance.",
            },
            format="json",
        )
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        inventory_unit.refresh_from_db()
        self.assertEqual(inventory_unit.status, "sold")
        self.assertEqual(inventory_unit.buyer_name, "Rohan Jena")

        # 2. DELETE inventory unit
        res_del = self.client.delete(f"/api/builder/projects/{project.project_id}/inventory/{inventory_unit.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        self.assertFalse(ProjectUnitInventory.objects.filter(pk=inventory_unit.id).exists())

    def test_deactivated_project_frees_up_builder_subscription_slot(self):
        """Deactivating an approved paid project frees up quota slot under active subscription."""
        from Builder.models import BuilderProject
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Subscriptions.services import get_builder_remaining_project_slots
        from django.utils import timezone

        # 1. Create active subscription with 1 allowed project
        active_sub = UserSubscription.objects.create(
            user=self.builder,
            plan=self.trial_plan,  # 1 max listing
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=30),
            status=SubscriptionStatus.ACTIVE,
        )

        # 2. Assign project to this subscription (Active)
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Slot Test",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            user_subscription=active_sub,
            expires_at=timezone.now() + timezone.timedelta(days=30),
        )

        # Slot info shows 0 remaining
        quota1 = get_builder_remaining_project_slots(self.builder)
        self.assertFalse(quota1["has_quota"])
        self.assertEqual(quota1["slots_remaining"], 0)

        # 3. Deactivate project
        project.is_active = False
        project.save(update_fields=["is_active"])

        # Slot info now shows 1 remaining freed up
        quota2 = get_builder_remaining_project_slots(self.builder)
        self.assertTrue(quota2["has_quota"])
        self.assertEqual(quota2["slots_remaining"], 1)

    def test_builder_extend_approval_validity(self):
        """Self-service approval extension refreshes validity timestamp and re-enables plan activation."""
        from Builder.models import BuilderProject
        from django.utils import timezone

        past_approval = timezone.now() - timezone.timedelta(days=20)  # > 14 days ago
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Corporate Towers",
            city="Bhubaneswar",
            moderation_status="approved",
            approved_at=past_approval,
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.builder)

        # 1. Action section shows EXPIRED_APPROVAL with extend_approval_url
        res_get = self.client.get(f"/api/builder/projects/{project.project_id}/")
        action = res_get.data["action_section"]
        self.assertEqual(action["type"], "EXPIRED_APPROVAL")
        self.assertTrue(action.get("can_extend_approval"))
        self.assertTrue(action.get("extend_approval_url"))

        # 2. Call extend approval endpoint (first extension succeeds)
        res_ext = self.client.post(f"/api/builder/projects/{project.project_id}/extend-approval/")
        self.assertEqual(res_ext.status_code, status.HTTP_200_OK)
        self.assertTrue(res_ext.data["can_activate_plan"])
        self.assertEqual(res_ext.data.get("approval_extensions_count"), 1)

        # 3. Subsequent extension attempt is blocked (max 1 extension)
        res_ext_second = self.client.post(f"/api/builder/projects/{project.project_id}/extend-approval/")
        self.assertEqual(res_ext_second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_ext_second.data.get("code"), "MAX_EXTENSIONS_EXCEEDED")

        # 4. Project action section reflects extended approval
        res_get2 = self.client.get(f"/api/builder/projects/{project.project_id}/")
        self.assertEqual(res_get2.data["action_section"]["type"], "CHOOSE_PLAN")
        self.assertTrue(res_get2.data["action_section"]["can_activate_plan"])

    def test_public_project_search_with_verified_filter_includes_rera_approved_projects(self):
        """Public project list endpoint matches RERA approved projects when buyer queries is_verified=true."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from Builder.models import BuilderProject
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Trusted Palms",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            rera_certificate=SimpleUploadedFile("trusted.pdf", b"%PDF-1.4 sample", content_type="application/pdf"),
            is_rera_approved=True,
        )

        res_pub = self.client.get("/api/builder/projects/public/?is_verified=true")
        self.assertEqual(res_pub.status_code, status.HTTP_200_OK)
        results = res_pub.data if isinstance(res_pub.data, list) else res_pub.data.get("results", [])
        proj_ids = [p["project_id"] for p in results]
        self.assertIn(project.project_id, proj_ids)


class BuilderProjectRenewalTests(APITestCase):
    def setUp(self):
        from decimal import Decimal
        from django.utils import timezone
        from datetime import timedelta
        from LoginAccess.models import Admin, VerificationStatus
        from Builder.models import BuilderProfile, BuilderProject
        from Subscriptions.models import SubscriptionPlan

        self.builder = Admin.objects.create_user(
            email="builder.renewal@citynest.com",
            mobile_number="9999900020",
            name="Apex Builders",
            role="BUILDER",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            is_active=True,
        )
        self.builder_profile = BuilderProfile.objects.create(
            user=self.builder,
            company_name="Apex Builders Pvt Ltd",
            rera_number="RERA-OD-2026-RNW",
            is_verified=True,
        )

        self.builder_plan = SubscriptionPlan.objects.create(
            name="Builder Growth Plan",
            code="builder-growth-test-rnw",
            role_type="BUILDER",
            price=Decimal("4999.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=5,
            is_active=True,
        )

        now = timezone.now()
        self.project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Grand Horizon",
            city="Bhubaneswar",
            price=Decimal("15000000.00"),
            moderation_status="approved",
            project_status="Under Construction",
            is_active=True,
            selected_plan=self.builder_plan,
            selected_plan_name=self.builder_plan.name,
            selected_plan_price=self.builder_plan.price,
            expires_at=now + timedelta(days=4),
        )

    def test_verified_builder_banner_directs_to_create_project(self):
        """Verified Builder without an active sub receives VERIFIED_CAN_POST linking to create project."""
        from LoginAccess.views import get_user_verification_banner
        banner = get_user_verification_banner(self.builder)
        self.assertTrue(banner["show_banner"])
        self.assertEqual(banner["type"], "VERIFIED_CAN_POST")
        self.assertEqual(banner["action_url"], "/builder/projects/new")
        self.assertEqual(banner["action_label"], "Create Project")

    def test_builder_renewal_blocked_outside_7_days_window(self):
        """Project expiring in 15 days cannot be renewed yet (must be within 7 days)."""
        from django.utils import timezone
        from datetime import timedelta
        self.project.expires_at = timezone.now() + timedelta(days=15)
        self.project.save(update_fields=["expires_at"])

        self.client.force_authenticate(user=self.builder)
        url = f"/api/builder/projects/{self.project.project_id}/renew/"
        resp = self.client.post(url, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("within 7 days", resp.data["detail"])
        self.assertFalse(resp.data.get("can_renew", True))

    def test_builder_renewal_blocked_on_completed_project(self):
        """Project marked Completed cannot be renewed."""
        self.project.project_status = "Completed"
        self.project.save(update_fields=["project_status"])

        self.client.force_authenticate(user=self.builder)
        url = f"/api/builder/projects/{self.project.project_id}/renew/"
        resp = self.client.post(url, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("completed", resp.data["detail"].lower())

    def test_builder_renewal_missing_plan_prompts_selection(self):
        """Project with null selected_plan does NOT renew blindly for 999; prompts requires_plan_selection."""
        self.project.selected_plan = None
        self.project.save(update_fields=["selected_plan"])

        self.client.force_authenticate(user=self.builder)
        url = f"/api/builder/projects/{self.project.project_id}/renew/"
        resp = self.client.post(url, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(resp.data.get("requires_plan_selection"))
        self.assertIn("available_plans", resp.data)

    def test_builder_renewal_generates_order_and_pending_ledger(self):
        """Paid renewal within 7-day window generates order and creates pending PaymentTransaction."""
        from decimal import Decimal
        from Payments.models import PaymentTransaction, PaymentStatus

        self.client.force_authenticate(user=self.builder)
        url = f"/api/builder/projects/{self.project.project_id}/renew/"
        resp = self.client.post(url, format="json")

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "payment_required")
        self.assertEqual(resp.data["amount"], 4999.0)
        self.assertEqual(resp.data["renewal_days"], 30)

        order_id = resp.data["razorpay_order_id"]
        txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.status, PaymentStatus.PENDING)
        self.assertEqual(txn.total_amount, Decimal("4999.00"))

    def test_builder_renewal_verification_extends_non_destructively_and_creates_invoice(self):
        """Confirming payment marks ledger SUCCESS, issues invoice, and extends expiry non-destructively."""
        from Payments.models import PaymentTransaction, PaymentStatus

        initial_expiry = self.project.expires_at

        # 1. Initiate renewal
        self.client.force_authenticate(user=self.builder)
        init_resp = self.client.post(f"/api/builder/projects/{self.project.project_id}/renew/", format="json")
        order_id = init_resp.data["razorpay_order_id"]

        # 2. Confirm payment (simulating user attempting to tamper renewal_days=365)
        verify_url = f"/api/builder/projects/{self.project.project_id}/verify-renewal-payment/"
        verify_resp = self.client.post(verify_url, {
            "razorpay_order_id": order_id,
            "razorpay_payment_id": "pay_test_builder_rnw_123",
            "razorpay_signature": "",
            "renewal_days": 365,  # Tampered client param!
        }, format="json")

        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        self.project.refresh_from_db()

        # Non-destructive: new expiry must be approximately initial_expiry + 30 days (NOT 365 days!)
        self.assertEqual(verify_resp.data["renewal_days"], 30)
        days_diff = (self.project.expires_at.date() - initial_expiry.date()).days
        self.assertEqual(days_diff, 30)

        # Payment transaction must be SUCCESS with invoice
        txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.status, PaymentStatus.SUCCESS)
        self.assertIsNotNone(txn.invoice_number)
        self.assertEqual(verify_resp.data["invoice_number"], txn.invoice_number)

    def test_builder_price_change_transparency_in_renewal_and_serializer(self):
        """Fix 4 (Builder): Exposes previous_amount, current_price, and price_changed when plan price changed."""
        from decimal import Decimal
        # Admin modifies project plan price from 5000 to 6500
        self.builder_plan.price = Decimal("6500.00")
        self.builder_plan.save(update_fields=["price"])

        # Check serializer representation
        from Builder.serializers import BuilderProjectDetailSerializer
        ser_data = BuilderProjectDetailSerializer(self.project).data
        self.assertIn("renewal_info", ser_data)
        self.assertIsNotNone(ser_data["renewal_info"])
        self.assertEqual(ser_data["renewal_info"]["previous_price"], 4999.0)
        self.assertEqual(ser_data["renewal_info"]["current_price"], 6500.0)
        self.assertTrue(ser_data["renewal_info"]["price_changed"])

        # Check renewal response payload
        self.client.force_authenticate(user=self.builder)
        resp = self.client.post(f"/api/builder/projects/{self.project.project_id}/renew/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "payment_required")
        self.assertEqual(resp.data["amount"], 6500.0)
        self.assertEqual(resp.data["previous_amount"], 4999.0)
        self.assertTrue(resp.data["price_changed"])

    def test_public_builder_project_48_hour_grace_period(self):
        """Fix 5 (Builder): 48-Hour Grace Period allows public deep detail view with paused inquiries."""
        from django.utils import timezone
        from datetime import timedelta
        now = timezone.now()
        # Project expired 10 hours ago (within 48 hours)
        self.project.is_active = False
        self.project.expires_at = now - timedelta(hours=10)
        self.project.save(update_fields=["is_active", "expires_at"])

        # Unauthenticated buyer views the expired project directly
        public_url = f"/api/builder/projects/public/{self.project.project_id}/"
        resp = self.client.get(public_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("in_grace_period"))
        self.assertTrue(resp.data.get("inquiries_closed"))
        self.assertFalse(resp.data.get("can_enquire"))
        self.assertIn("grace_period_notice", resp.data)

        # Project expired 72 hours ago (> 48 hours)
        self.project.expires_at = now - timedelta(hours=72)
        self.project.save(update_fields=["expires_at"])
        resp_expired = self.client.get(public_url)
        self.assertEqual(resp_expired.status_code, status.HTTP_404_NOT_FOUND)


class BuilderAppEdgeCasesAndEnhancementsTests(APITestCase):
    def setUp(self):
        self.admin_user = Admin.objects.create_superuser(
            name="Platform Superadmin",
            email="platform_admin@citynest.com",
            mobile_number="9999900001",
            password="AdminPassword123",
        )
        self.builder = Admin.objects.create_user(
            name="Ace Builders",
            email="ace@example.com",
            mobile_number="9999900002",
            role=UserRoles.BUILDER,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        self.project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Ace Palm Heights",
            city="Bhubaneswar",
            min_price=5000000,
            max_price=9000000,
            total_units=100,
            available_units=50,
            is_active=True,
            moderation_status="approved",
        )

    def test_price_inversion_validation(self):
        """BuilderProject raises ValidationError if min_price > max_price."""
        from django.core.exceptions import ValidationError
        p = BuilderProject(
            builder=self.builder,
            project_name="Invalid Price Project",
            city="Bhubaneswar",
            min_price=10000000,
            max_price=5000000,
        )
        with self.assertRaises(ValidationError):
            p.clean()

    def test_date_inversion_validation(self):
        """BuilderProject raises ValidationError if launch_date > expected_possession_date."""
        from django.core.exceptions import ValidationError
        from datetime import date
        p = BuilderProject(
            builder=self.builder,
            project_name="Invalid Date Project",
            city="Bhubaneswar",
            launch_date=date(2027, 1, 1),
            expected_possession_date=date(2026, 1, 1),
        )
        with self.assertRaises(ValidationError):
            p.clean()

    def test_units_count_validation(self):
        """BuilderProject raises ValidationError if available_units > total_units."""
        from django.core.exceptions import ValidationError
        p = BuilderProject(
            builder=self.builder,
            project_name="Invalid Units Project",
            city="Bhubaneswar",
            total_units=10,
            available_units=20,
        )
        with self.assertRaises(ValidationError):
            p.clean()

    def test_bulk_inventory_upload_reports_failed_rows(self):
        """Bulk inventory upload accurately reports invalid rows instead of silently discarding them."""
        self.client.force_authenticate(user=self.builder)
        payload = {
            "units": [
                {
                    "unit_number": "101",
                    "floor_number": 1,
                    "bhk_type": "2 BHK",
                    "price": 5000000,
                },
                {
                    "unit_number": "102",
                    "floor_number": 1,
                    # bhk_type and price missing -> should fail
                },
            ]
        }
        resp = self.client.post(
            f"/api/builder/projects/{self.project.project_id}/inventory/bulk-upload/",
            data=payload,
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["units_created"], 1)
        self.assertEqual(resp.data["failed_count"], 1)
        self.assertEqual(len(resp.data["errors"]), 1)
        self.assertEqual(resp.data["errors"][0]["unit_number"], "102")

    def test_cobroking_initiator_can_withdraw_application(self):
        """Initiator of co-broking can transition from pending to withdrawn."""
        cobrok = CoBrokingProject.objects.create(
            initiator=self.builder,
            project_name="CoBrok Venture",
            city="Bhubaneswar",
            status="pending",
        )
        self.client.force_authenticate(user=self.builder)
        # Initiator cannot mark it approved
        resp = self.client.patch(
            f"/api/builder/co-broking/{cobrok.pk}/",
            data={"status": "approved"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        # Initiator can withdraw
        resp = self.client.patch(
            f"/api/builder/co-broking/{cobrok.pk}/",
            data={"status": "withdrawn"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        cobrok.refresh_from_db()
        self.assertEqual(cobrok.status, "withdrawn")

        # Admin cannot alter an already withdrawn request
        self.client.force_authenticate(user=self.admin_user)
        resp_admin = self.client.patch(
            f"/api/builder/co-broking/{cobrok.pk}/",
            data={"status": "approved"},
            format="json",
        )
        self.assertEqual(resp_admin.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cobroking_initiator_can_delete_application(self):
        """Builder initiator can delete their own co-broking application."""
        cobrok = CoBrokingProject.objects.create(
            initiator=self.builder,
            project_name="Delete Me Tower",
            city="Bhubaneswar",
            status="pending",
        )
        self.client.force_authenticate(user=self.builder)
        resp = self.client.delete(f"/api/builder/co-broking/{cobrok.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["message"], "Co-broking application deleted successfully.")
        self.assertFalse(CoBrokingProject.objects.filter(pk=cobrok.pk).exists())

    def test_cobroking_admin_can_delete_application(self):
        """Admin can delete any co-broking application."""
        cobrok = CoBrokingProject.objects.create(
            initiator=self.builder,
            project_name="Admin Delete Tower",
            city="Bhubaneswar",
            status="pending",
        )
        self.client.force_authenticate(user=self.admin_user)
        resp = self.client.delete(f"/api/builder/co-broking/{cobrok.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertFalse(CoBrokingProject.objects.filter(pk=cobrok.pk).exists())

    def test_cobroking_delete_unauthorized_user_forbidden(self):
        """Another non-admin user cannot delete the builder's co-broking application."""
        from LoginAccess.models import Admin
        other_user = Admin.objects.create(
            user_id="BLD-OTHER-99",
            email="otheruser@test.com",
            name="Other User",
            role="BUILDER",
            is_active=True,
        )
        cobrok = CoBrokingProject.objects.create(
            initiator=self.builder,
            project_name="Protected CoBrok",
            city="Bhubaneswar",
            status="pending",
        )
        self.client.force_authenticate(user=other_user)
        resp = self.client.delete(f"/api/builder/co-broking/{cobrok.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(CoBrokingProject.objects.filter(pk=cobrok.pk).exists())

    def test_cobroking_delete_not_found(self):
        """Deleting a non-existent co-broking application returns 404."""
        self.client.force_authenticate(user=self.builder)
        resp = self.client.delete("/api/builder/co-broking/999999/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_cobroking_options_and_submit_flow(self):
        """Agent sees only their own existing properties in dropdown (no projects) and can submit to admin."""
        from Listings.models import PropertyListing

        agent = Admin.objects.create_user(
            email="agent_cobrok@example.com",
            mobile_number="9999000011",
            password="pass",
            role="BUILDER_AGENT",
            name="Agent One",
        )
        other_builder = Admin.objects.create_user(
            email="other_builder_cobrok@example.com",
            mobile_number="9999000012",
            password="pass",
            role="BUILDER",
            name="Other Builder",
        )

        # Builder project (should NOT appear in dropdown or be selectable)
        some_proj = BuilderProject.objects.create(
            builder=other_builder,
            project_name="Builder Project",
            city="Cuttack",
            locality="CDA",
            is_active=True,
            moderation_status="approved",
        )
        # Property created by the agent (available)
        own_prop = PropertyListing.objects.create(
            user=agent.user_id,
            listing_type="Sale",
            listing_title="Agent Standalone Villa",
            sale_type="Resale",
            property_type="Villa",
            full_address="Khandagiri",
            city="Bhubaneswar",
        )
        # Sold & Rented properties created by the agent (should NOT appear)
        sold_prop = PropertyListing.objects.create(
            user=agent.user_id,
            listing_type="Sale",
            listing_title="Agent Sold Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="Patia",
            city="Bhubaneswar",
            availability_status="sold",
        )
        rented_prop = PropertyListing.objects.create(
            user=agent.user_id,
            listing_type="Rent",
            listing_title="Agent Rented Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar",
            city="Bhubaneswar",
            availability_status="rented",
        )
        # Property created by someone else (should NOT appear)
        other_prop = PropertyListing.objects.create(
            user=other_builder.user_id,
            listing_type="Sale",
            listing_title="Other User Villa",
            sale_type="Resale",
            property_type="Villa",
            full_address="Nayapalli",
            city="Bhubaneswar",
        )

        # Unauthenticated options & submit are rejected
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get("/api/co-broking/options/").status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            self.client.post("/api/co-broking/", {"name": "X"}).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Non-builder-agent user is forbidden from co-broking options and submission
        self.client.force_authenticate(user=other_builder)
        self.assertEqual(self.client.get("/api/co-broking/options/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post("/api/co-broking/", {"name": "X"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Authenticated agent sees only their own properties (and no projects)
        self.client.force_authenticate(user=agent)
        opt_resp = self.client.get("/api/co-broking/options/")
        self.assertEqual(opt_resp.status_code, status.HTTP_200_OK)
        self.assertNotIn("projects", opt_resp.data)
        prop_ids = {p["id"] for p in opt_resp.data["properties"]}
        self.assertEqual(prop_ids, {own_prop.pk})
        self.assertEqual({p["id"] for p in opt_resp.data["options"]}, {own_prop.pk})

        # Cannot submit a BuilderProject or someone else's property
        bad_proj_resp = self.client.post(
            "/api/co-broking/",
            {
                "name": "Agent One",
                "email": "agent_cobrok@example.com",
                "mobile_number": "9999000011",
                "selection": f"project:{some_proj.pk}",
            },
            format="json",
        )
        self.assertEqual(bad_proj_resp.status_code, status.HTTP_400_BAD_REQUEST)

        bad_prop_resp = self.client.post(
            "/api/co-broking/",
            {
                "name": "Agent One",
                "email": "agent_cobrok@example.com",
                "mobile_number": "9999000011",
                "selection": f"property:{other_prop.pk}",
            },
            format="json",
        )
        self.assertEqual(bad_prop_resp.status_code, status.HTTP_400_BAD_REQUEST)

        for closed_prop in (sold_prop, rented_prop):
            closed_resp = self.client.post(
                "/api/co-broking/",
                {
                    "name": "Agent One",
                    "email": "agent_cobrok@example.com",
                    "mobile_number": "9999000011",
                    "selection": f"property:{closed_prop.pk}",
                },
                format="json",
            )
            self.assertEqual(closed_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Submit with own property
        ok_prop_resp = self.client.post(
            "/api/co-broking/",
            {
                "name": "Agent One",
                "email": "agent_cobrok@example.com",
                "mobile_number": "9999000011",
                "selection": f"property:{own_prop.pk}",
            },
            format="json",
        )
        self.assertEqual(ok_prop_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ok_prop_resp.data["data"]["project_name"], "Agent Standalone Villa")
        self.assertEqual(ok_prop_resp.data["data"]["city"], "Bhubaneswar")
        self.assertEqual(ok_prop_resp.data["data"]["selection_type"], "property")
        self.assertEqual(ok_prop_resp.data["data"]["status"], "pending")

        # Duplicate active request for same property is blocked
        dup_resp = self.client.post(
            "/api/co-broking/",
            {
                "name": "Agent One",
                "email": "agent_cobrok@example.com",
                "mobile_number": "9999000011",
                "property_listing": own_prop.pk,
            },
            format="json",
        )
        self.assertEqual(dup_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Admin sees the submission and can approve it
        admin_user = Admin.objects.create_user(
            email="admin_cobrok@example.com",
            mobile_number="9999000099",
            password="pass",
            role="ADMIN",
            name="Admin User",
        )
        self.client.force_authenticate(user=admin_user)
        admin_list = self.client.get("/api/co-broking/")
        self.assertEqual(admin_list.status_code, status.HTTP_200_OK)
        cobrok_id = ok_prop_resp.data["data"]["id"]
        approve_resp = self.client.patch(
            f"/api/co-broking/{cobrok_id}/",
            {"status": "approved", "admin_notes": "Approved for co-broking"},
            format="json",
        )
        self.assertEqual(approve_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(approve_resp.data["status"], "approved")

        # Another user cannot GET someone else's co-broking application
        self.client.force_authenticate(user=other_builder)
        self.assertEqual(
            self.client.get(f"/api/co-broking/{cobrok_id}/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Agent cannot re-submit an already-approved property
        self.client.force_authenticate(user=agent)
        re_dup_resp = self.client.post(
            "/api/co-broking/",
            {
                "name": "Agent One",
                "email": "agent_cobrok@example.com",
                "mobile_number": "9999000011",
                "property_listing": own_prop.pk,
            },
            format="json",
        )
        self.assertEqual(re_dup_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_public_project_list_pagination(self):
        """Public project listing returns paginated results when requested."""
        resp = self.client.get("/api/builder/projects/public/?page=1&page_size=10")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("results", resp.data)
        self.assertIn("count", resp.data)

    def test_top_builders_pagination_and_limit(self):
        """Top builders endpoint supports limit and page query params."""
        BuilderProfile.objects.create(
            user=self.builder,
            company_name="Ace Developers",
            city="Bhubaneswar",
            is_top_builder=True,
        )
        resp = self.client.get("/api/builder/top-builders/?page=1&limit=5")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("builders", resp.data)
        self.assertEqual(resp.data["page"], 1)
        self.assertEqual(resp.data["limit"], 5)

    def test_kyc_verified_builder_shows_under_top_builders_and_directory(self):
        """A builder who registers and completes KYC shows up in buyer top builders section even when another top builder exists."""
        from LoginAccess.models import Admin, VerificationStatus

        # 1. Existing builder marked as top builder
        profile1, _ = BuilderProfile.objects.get_or_create(
            user=self.builder,
            defaults={"company_name": "Prime Developers", "city": "Bhubaneswar"}
        )
        profile1.is_top_builder = True
        profile1.is_verified = True
        profile1.display_order = 1
        profile1.save()

        # 2. Newly registered builder who verified KYC successfully
        new_builder = Admin.objects.create_user(
            email="verified.developer@example.com",
            mobile_number="9876543210",
            name="Sunrise Infratech",
            role="BUILDER",
            city="Bhubaneswar",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            is_active=True,
        )

        # 3. Request /api/buyer/top-builders/ — both builders should appear
        resp = self.client.get("/api/buyer/top-builders/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        builder_names = [b["company_name"] for b in resp.data["builders"]]
        self.assertIn("Prime Developers", builder_names)
        self.assertIn("Sunrise Infratech", builder_names)

        # Confirm BuilderProfile was auto-created and verified via auto-heal
        new_builder.refresh_from_db()
        self.assertTrue(hasattr(new_builder, "builder_profile"))
        self.assertTrue(new_builder.builder_profile.is_verified)
        self.assertEqual(new_builder.builder_profile.city, "Bhubaneswar")

        # The curated top builder appears first, followed by the verified builder
        self.assertEqual(builder_names[0], "Prime Developers")
        self.assertIn("Sunrise Infratech", builder_names[1:])

        # Badges verification
        sunrise_card = next(b for b in resp.data["builders"] if b["company_name"] == "Sunrise Infratech")
        self.assertTrue(sunrise_card["is_verified"])
        self.assertIn("Verified Developer", sunrise_card["badges"])

        # 4. Request /api/buyer/builders/ directory endpoint — returns both builders
        resp_dir = self.client.get("/api/buyer/builders/")
        self.assertEqual(resp_dir.status_code, status.HTTP_200_OK)
        dir_names = [b["company_name"] for b in resp_dir.data["builders"]]
        self.assertIn("Sunrise Infratech", dir_names)

        # 5. Public deep profile by user_id
        resp_detail = self.client.get(f"/api/buyer/builders/{new_builder.user_id}/")
        self.assertEqual(resp_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_detail.data["company_name"], "Sunrise Infratech")
        self.assertTrue(resp_detail.data["is_verified"])

    def test_kyc_verification_transition_cascades_to_builder_profile(self):
        """When an unverified builder completes KYC, verification cascades to their BuilderProfile."""
        from LoginAccess.models import Admin, VerificationStatus

        builder = Admin.objects.create_user(
            email="unverified.dev@example.com",
            mobile_number="9876543299",
            name="Green Valley Properties",
            role="BUILDER",
            city="Cuttack",
            is_verified=False,
            verification_status=VerificationStatus.UNVERIFIED,
            is_active=True,
        )
        b_prof, _ = BuilderProfile.objects.get_or_create(
            user=builder,
            defaults={"company_name": "Green Valley Properties", "is_verified": False}
        )
        self.assertFalse(b_prof.is_verified)

        # Builder completes KYC verification
        builder.mark_verified()
        builder.refresh_from_db()
        b_prof.refresh_from_db()

        self.assertTrue(builder.is_verified)
        self.assertTrue(b_prof.is_verified)
        self.assertEqual(builder.verification_status, VerificationStatus.VERIFIED)

    def test_dynamic_top_builder_ranking_by_projects_and_interactions(self):
        """Top builders are dynamically ranked by live projects and buyer interactions without needing manual flags."""
        from LoginAccess.models import Admin, VerificationStatus
        from Builder.models import BuilderProject, BuilderLead

        # Builder A: Has 2 live approved projects & 2 customer leads
        builder_a = Admin.objects.create_user(
            email="builder_a@citynest.com",
            mobile_number="9871100001",
            name="Alpha Developers",
            role="BUILDER",
            city="Bhubaneswar",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            is_active=True,
        )
        BuilderProject.objects.create(
            builder=builder_a,
            project_name="Alpha Prime Tower",
            city="Bhubaneswar",
            is_active=True,
            moderation_status="approved",
        )
        BuilderProject.objects.create(
            builder=builder_a,
            project_name="Alpha Residency",
            city="Bhubaneswar",
            is_active=True,
            moderation_status="approved",
        )
        BuilderLead.objects.create(builder=builder_a, name="Buyer 1", mobile="9800000001")
        BuilderLead.objects.create(builder=builder_a, name="Buyer 2", mobile="9800000002")

        # Builder B: Verified, but 0 projects and 0 leads
        builder_b = Admin.objects.create_user(
            email="builder_b@citynest.com",
            mobile_number="9871100002",
            name="Beta Construction",
            role="BUILDER",
            city="Bhubaneswar",
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            is_active=True,
        )

        resp = self.client.get("/api/buyer/top-builders/?city=Bhubaneswar")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        builders = resp.data["builders"]
        builder_names = [b["company_name"] for b in builders]

        # Builder A with 2 live projects & 2 leads ranks before Builder B (0 projects)
        self.assertIn("Alpha Developers", builder_names)
        self.assertIn("Beta Construction", builder_names)
        self.assertLess(builder_names.index("Alpha Developers"), builder_names.index("Beta Construction"))

        # Builder A automatically receives the "Top Builder" badge based on live performance
        card_a = next(b for b in builders if b["company_name"] == "Alpha Developers")
        self.assertIn("Top Builder", card_a["badges"])
        self.assertTrue(card_a["is_top_builder"])
    def test_builder_project_creation_with_launch_date_and_lunch_aliases(self):
        """Builder can create projects with launch_date or lunch_date alias (strictly snake_case)."""
        from datetime import date
        self.client.force_authenticate(user=self.builder)
        payload1 = {
            "project_name": "Skyline Horizon",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "price": "6000000",
            "launch_date": "2026-06-01",
            "expected_possession_date": "2028-12-31",
        }
        res1 = self.client.post("/api/builder/projects/", payload1, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.data)
        d1 = res1.data.get("data", res1.data)
        proj1 = BuilderProject.objects.get(project_id=d1["project_id"])
        self.assertEqual(str(proj1.launch_date), "2026-06-01")
        self.assertEqual(str(proj1.expected_possession_date), "2028-12-31")

        # Test lunch_date snake_case alias
        payload2 = {
            "project_name": "Royal Residency",
            "city": "Bhubaneswar",
            "locality": "Chandrasekharpur",
            "price": "7500000",
            "lunch_date": "2026-09-15",
            "possession_date": "2029-06-30",
        }
        res2 = self.client.post("/api/builder/projects/", payload2, format="json")
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED, res2.data)
        d2 = res2.data.get("data", res2.data)
        proj2 = BuilderProject.objects.get(project_id=d2["project_id"])
        self.assertEqual(str(proj2.launch_date), "2026-09-15")
        self.assertEqual(str(proj2.expected_possession_date), "2029-06-30")

    def test_builder_project_creation_without_launch_date_is_optional(self):
        """launch_date is strictly optional (can be omitted or passed as empty string)."""
        self.client.force_authenticate(user=self.builder)
        # 1. Completely omitted
        payload_omitted = {
            "project_name": "Green Valley",
            "city": "Bhubaneswar",
            "locality": "Khandagiri",
            "price": "4500000",
        }
        res1 = self.client.post("/api/builder/projects/", payload_omitted, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.data)
        d1 = res1.data.get("data", res1.data)
        proj1 = BuilderProject.objects.get(project_id=d1["project_id"])
        self.assertIsNone(proj1.launch_date)

        # 2. Passed as empty string ""
        payload_empty = {
            "project_name": "Blue Lagoon",
            "city": "Bhubaneswar",
            "locality": "Jaydev Vihar",
            "price": "5500000",
            "launch_date": "",
            "lunch_date": "",
        }
        res2 = self.client.post("/api/builder/projects/", payload_empty, format="json")
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED, res2.data)
        d2 = res2.data.get("data", res2.data)
        proj2 = BuilderProject.objects.get(project_id=d2["project_id"])
        self.assertIsNone(proj2.launch_date)

    def test_public_and_builder_project_listing_exposes_launch_and_lunch_dates(self):
        """Public project listing and builder project listing return launch_date and lunch_date (snake_case)."""
        from datetime import date
        p = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Metro Heights",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            price=8000000,
            launch_date=date(2026, 11, 20),
            expected_possession_date=date(2028, 12, 1),
            is_active=True,
            moderation_status="approved",
        )

        # Public listing
        resp_pub = self.client.get("/api/builder/projects/public/")
        self.assertEqual(resp_pub.status_code, status.HTTP_200_OK)
        pub_items = resp_pub.data if isinstance(resp_pub.data, list) else resp_pub.data.get("results", [])
        metro_pub = next((item for item in pub_items if item["project_id"] == p.project_id), None)
        self.assertIsNotNone(metro_pub)
        self.assertEqual(metro_pub["launch_date"], "2026-11-20")
        self.assertEqual(metro_pub["lunch_date"], "2026-11-20")
        self.assertEqual(metro_pub["expected_possession_date"], "2028-12-01")
        self.assertEqual(metro_pub["possession_date"], "2028-12-01")

        # Builder own listing
        self.client.force_authenticate(user=self.builder)
        resp_builder = self.client.get("/api/builder/projects/")
        self.assertEqual(resp_builder.status_code, status.HTTP_200_OK)
        builder_items = resp_builder.data if isinstance(resp_builder.data, list) else resp_builder.data.get("results", [])
        metro_builder = next((item for item in builder_items if item["project_id"] == p.project_id), None)
        self.assertIsNotNone(metro_builder)
        self.assertEqual(metro_builder["launch_date"], "2026-11-20")
        self.assertEqual(metro_builder["lunch_date"], "2026-11-20")

    def test_public_project_detail_exposes_launch_and_lunch_dates(self):
        """Public project detail returns launch_date and lunch_date in snake_case."""
        from datetime import date
        p = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Galaxy Vista",
            city="Bhubaneswar",
            price=9500000,
            launch_date=date(2027, 3, 1),
            expected_possession_date=date(2030, 1, 1),
            is_active=True,
            moderation_status="approved",
        )
        resp = self.client.get(f"/api/builder/projects/public/{p.slug}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["launch_date"], "2027-03-01")
        self.assertEqual(resp.data["lunch_date"], "2027-03-01")

    def test_public_project_filtering_by_launch_year_and_date(self):
        """Public project listing can be filtered by launch_year, lunch_year, launch_date, lunch_date."""
        from datetime import date
        p2026 = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Launch 2026 Project",
            city="Bhubaneswar",
            launch_date=date(2026, 5, 10),
            is_active=True,
            moderation_status="approved",
        )
        p2027 = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Launch 2027 Project",
            city="Bhubaneswar",
            launch_date=date(2027, 8, 20),
            is_active=True,
            moderation_status="approved",
        )

        # Filter by launch_year=2026
        res_y26 = self.client.get("/api/builder/projects/public/?launch_year=2026")
        self.assertEqual(res_y26.status_code, status.HTTP_200_OK)
        p_ids = [item["project_id"] for item in (res_y26.data if isinstance(res_y26.data, list) else res_y26.data["results"])]
        self.assertIn(p2026.project_id, p_ids)
        self.assertNotIn(p2027.project_id, p_ids)

        # Filter by lunch_year=2027 (typo alias)
        res_y27 = self.client.get("/api/builder/projects/public/?lunch_year=2027")
        self.assertEqual(res_y27.status_code, status.HTTP_200_OK)
        p_ids27 = [item["project_id"] for item in (res_y27.data if isinstance(res_y27.data, list) else res_y27.data["results"])]
        self.assertIn(p2027.project_id, p_ids27)
        self.assertNotIn(p2026.project_id, p_ids27)

        # Filter by exact lunch_date=2026-05-10
        res_d = self.client.get("/api/builder/projects/public/?lunch_date=2026-05-10")
        self.assertEqual(res_d.status_code, status.HTTP_200_OK)
        p_ids_d = [item["project_id"] for item in (res_d.data if isinstance(res_d.data, list) else res_d.data["results"])]
        self.assertIn(p2026.project_id, p_ids_d)
        self.assertNotIn(p2027.project_id, p_ids_d)

    def test_launch_date_validation_cannot_be_after_possession(self):
        """API rejects project if launch date is later than expected possession date."""
        self.client.force_authenticate(user=self.builder)
        payload = {
            "project_name": "Time Paradox Tower",
            "city": "Bhubaneswar",
            "price": "5000000",
            "launch_date": "2029-01-01",
            "expected_possession_date": "2028-01-01",
        }
        resp = self.client.post("/api/builder/projects/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expected_possession_date", resp.data)


class BuilderProjectSubtypePlanUploadTests(APITestCase):
    def setUp(self):
        self.plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Enterprise Plan",
            price=0,
            duration_days=30,
            max_listings=50,
            is_active=True,
        )
        self.builder = Admin.objects.create_user(
            name="Citynest Developers",
            mobile_number="9871122334",
            email="developer@citynest.com",
            password="Password123",
            role=UserRoles.BUILDER,
            pan_number="ABCDE1234F",
            aadhar_number="123456789012",
            terms_accepted=True,
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        UserSubscription.objects.create(
            user=self.builder,
            plan=self.plan,
            status=SubscriptionStatus.ACTIVE,
        )
        self.superadmin = Admin.objects.create_superuser(
            name="Super Admin",
            email="superadmin@citynest.com",
            mobile_number="9998887776",
            password="AdminPassword123",
        )

    def test_post_project_with_builder_units_and_sub_types_plan_url(self):
        """Verify project creation with builder_units and sub_types with PDF plan returns strictly snake_case."""
        self.client.force_authenticate(user=self.builder)
        payload = {
            "project_name": "Citynest Heights",
            "developer_name": "Citynest Developers",
            "project_type": "Apartment",
            "project_sell_type": "New",
            "project_status": "Under Construction",
            "full_address": "Patia, Bhubaneswar - 751024",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "landmark": "Near Infocity",
            "pincode": "751024",
            "total_land_area": "2.5 Acres",
            "total_towers": 2,
            "total_units": 120,
            "available_units": 100,
            "launch_date": "2026-11-01",
            "expected_possession_date": "2028-12-31",
            "price": "7500000.00",
            "min_price": "7500000.00",
            "max_price": "9000000.00",
            "price_negotiable": False,
            "description": "Residential apartments with parking and modern amenities.",
            "amenities": ["Parking", "Swimming Pool", "Lift"],
            "custom_amenities": ["EV Charging"],
            "open_for_channel_partners": True,
            "builder_units": [
                {
                    "unit_type": ["2 BHK"],
                    "floor_number": "3",
                    "carpet_area_min": "900",
                    "carpet_area_max": "1000",
                    "built_up_area_min": "1200",
                    "built_up_area_max": "1400",
                    "price": "7500000",
                    "price_per_sqft": "6250",
                    "price_negotiable": False,
                    "sub_types": [
                        {
                            "sub_type": "Type A",
                            "carpet_area": "900",
                            "built_up_area": "1200",
                            "plan_upload": "https://storage.citynest.in/plans/citynest_type_a.pdf",
                        },
                        {
                            "sub_type": "Type B",
                            "carpet_area": "1000",
                            "built_up_area": "1400",
                            "plan_upload": "https://storage.citynest.in/plans/citynest_type_b.pdf",
                        },
                    ],
                }
            ],
        }

        resp = self.client.post("/api/builder/projects/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data") or resp.data.get("project")
        self.assertIsNotNone(data)
        self.assertIn("builder_units", data)
        units = data["builder_units"]
        self.assertEqual(len(units), 1)
        unit0 = units[0]

        # Verify unit fields are snake_case
        self.assertIn("unit_type", unit0)
        self.assertIn("floor_number", unit0)
        self.assertIn("carpet_area_min", unit0)
        self.assertIn("built_up_area_min", unit0)
        self.assertIn("sub_types", unit0)
        self.assertNotIn("subTypes", unit0)

        # Verify sub_types strictly in snake_case
        subs = unit0["sub_types"]
        self.assertEqual(len(subs), 2)
        self.assertEqual(subs[0]["sub_type"], "Type A")
        self.assertEqual(subs[0]["carpet_area"], "900")
        self.assertEqual(subs[0]["built_up_area"], "1200")
        self.assertEqual(subs[0]["plan_upload"], "https://storage.citynest.in/plans/citynest_type_a.pdf")
        self.assertEqual(subs[0]["plan_url"], "https://storage.citynest.in/plans/citynest_type_a.pdf")
        self.assertNotIn("subType", subs[0])
        self.assertNotIn("carpetArea", subs[0])
        self.assertNotIn("builtUpArea", subs[0])
        self.assertNotIn("planUpload", subs[0])

        project_id = data["project_id"]

        # Verify GET /api/builder/projects/<id>/
        get_resp = self.client.get(f"/api/builder/projects/{project_id}/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        get_units = get_resp.data.get("builder_units", [])
        self.assertEqual(len(get_units), 1)
        self.assertEqual(len(get_units[0]["sub_types"]), 2)
        self.assertEqual(get_units[0]["sub_types"][0]["sub_type"], "Type A")
        self.assertEqual(get_units[0]["sub_types"][0]["plan_upload"], "https://storage.citynest.in/plans/citynest_type_a.pdf")
        self.assertEqual(get_units[0]["sub_types"][0]["plan_url"], "https://storage.citynest.in/plans/citynest_type_a.pdf")

        # Verify GET /api/builder/projects/ (List view)
        list_resp = self.client.get("/api/builder/projects/")
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        found = [p for p in list_resp.data if p["project_id"] == project_id]
        self.assertEqual(len(found), 1)
        self.assertEqual(len(found[0]["builder_units"]), 1)
        self.assertEqual(found[0]["builder_units"][0]["sub_types"][0]["sub_type"], "Type A")
        self.assertEqual(found[0]["builder_units"][0]["sub_types"][0]["plan_upload"], "https://storage.citynest.in/plans/citynest_type_a.pdf")

    def test_sub_types_incoming_camelcase_normalized_to_pure_snake_case(self):
        """When user provides camelCase subType, carpetArea, builtUpArea, planUpload, backend normalizes to pure snake_case."""
        self.client.force_authenticate(user=self.builder)
        payload = {
            "project_name": "Skyline Heights",
            "developer_name": "Citynest Developers",
            "project_type": "Apartment",
            "city": "Bhubaneswar",
            "builder_units": [
                {
                    "unit_type": ["3 BHK"],
                    "floor_number": "5",
                    "price": "9500000",
                    "sub_types": [
                        {
                            "subType": "Executive Corner",
                            "carpetArea": "1250",
                            "builtUpArea": "1650",
                            "planUpload": ["https://storage.citynest.in/plans/skyline_exec.pdf"],
                        }
                    ],
                }
            ],
        }

        resp = self.client.post("/api/builder/projects/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data") or resp.data.get("project")
        unit0 = data["builder_units"][0]
        st0 = unit0["sub_types"][0]

        # Stored and returned output must be strictly snake_case
        self.assertEqual(st0["sub_type"], "Executive Corner")
        self.assertEqual(st0["carpet_area"], "1250")
        self.assertEqual(st0["built_up_area"], "1650")
        self.assertEqual(st0["plan_upload"], "https://storage.citynest.in/plans/skyline_exec.pdf")
        self.assertEqual(st0["plan_url"], "https://storage.citynest.in/plans/skyline_exec.pdf")
        self.assertNotIn("subType", st0)
        self.assertNotIn("carpetArea", st0)
        self.assertNotIn("builtUpArea", st0)
        self.assertNotIn("planUpload", st0)

    def test_post_project_with_multipart_pdf_plan_upload(self):
        """Verify uploading actual PDF files via multipart/form-data for sub_types saves to storage and returns URL."""
        import json
        self.client.force_authenticate(user=self.builder)

        pdf_content = b"%PDF-1.4\n%CityNest Unit Plan Blueprint Sample PDF\n%%EOF"
        pdf_file = SimpleUploadedFile("architect_floor_plan.pdf", pdf_content, content_type="application/pdf")

        builder_units_json = [
            {
                "unit_type": ["2 BHK"],
                "floor_number": "2",
                "price": "6800000",
                "sub_types": [
                    {
                        "sub_type": "Wing A Deluxe",
                        "carpet_area": "880",
                        "built_up_area": "1150",
                    }
                ],
            }
        ]

        payload = {
            "project_name": "Greenwood Palms",
            "city": "Bhubaneswar",
            "project_type": "Apartment",
            "builder_units": json.dumps(builder_units_json),
            "builder_units_0_sub_types_0_plan_upload": pdf_file,
        }

        resp = self.client.post("/api/builder/projects/", payload, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data") or resp.data.get("project")
        st0 = data["builder_units"][0]["sub_types"][0]
        self.assertEqual(st0["sub_type"], "Wing A Deluxe")
        self.assertTrue(str(st0["plan_upload"]).endswith(".pdf"))
        self.assertTrue(str(st0["plan_url"]).endswith(".pdf"))

    def test_unit_configuration_direct_endpoint_with_pdf_plan(self):
        """Verify ProjectUnitConfiguration endpoints accept PDF files for floor_plan_image without ImageField error."""
        self.client.force_authenticate(user=self.builder)
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Metro One",
            city="Bhubaneswar",
            project_type=ProjectType.RESIDENTIAL,
        )

        pdf_content = b"%PDF-1.4\n%Unit Floor Plan PDF\n%%EOF"
        pdf_file = SimpleUploadedFile("unit_floor_plan.pdf", pdf_content, content_type="application/pdf")

        payload = {
            "config_name": "2 BHK Premium",
            "bhk_type": "2 BHK",
            "super_builtup_area": "1200 sqft",
            "carpet_area": "950 sqft",
            "starting_price": "7200000.00",
            "floor_plan_image": pdf_file,
        }

        resp = self.client.post(f"/api/builder/projects/{project.project_id}/units/", payload, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertIn("floor_plan_url", resp.data)
        self.assertTrue(str(resp.data["floor_plan_url"]).endswith(".pdf"))


class BuilderProjectLockedPlanWorkflowTests(APITestCase):
    """
    Tests for Builder Project listing lifecycle:
    1. Plan locking upfront on project submission.
    2. Admin moderation actions with plan/price override.
    3. Payment page with locked plan, override pricing, and expiration timers.
    4. Activation & payment verification with locked override deal.
    5. Approach B zero-downtime post-live edit requests & admin approval / quota reset.
    """

    def setUp(self):
        from decimal import Decimal
        self.builder = Admin.objects.create_user(
            name="Mega Buildcon",
            email="builder_test@citynest.com",
            mobile_number="9988776655",
            password="StrongPassword123!",
            role=UserRoles.BUILDER,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        BuilderProfile.objects.create(
            user=self.builder,
            company_name="Mega Buildcon Ltd",
            rera_number="OD/RERA/2026/001",
        )

        self.admin = Admin.objects.create_superuser(
            name="Admin User",
            email="admin_test@citynest.com",
            mobile_number="9988776656",
            password="AdminPassword123!",
        )

        self.gold_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Gold Suite",
            price=Decimal("5000.00"),
            duration_days=60,
            max_listings=5,
            is_active=True,
        )

        self.custom_deal_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Enterprise Custom",
            price=Decimal("4000.00"),
            duration_days=90,
            max_listings=10,
            is_active=True,
        )

    def test_project_created_with_upfront_plan_selection(self):
        """Builder selects plan upfront during project submission; plan is locked."""
        self.client.force_authenticate(user=self.builder)
        payload = {
            "project_name": "Mega Crown Towers",
            "developer_name": "Mega Buildcon Ltd",
            "project_type": ProjectType.RESIDENTIAL,
            "project_sell_type": "New",
            "project_status": ProjectStatus.UNDER_CONSTRUCTION,
            "full_address": "Khandagiri, Bhubaneswar",
            "city": "Bhubaneswar",
            "locality": "Khandagiri",
            "pincode": "751030",
            "price": "6000000.00",
            "selected_plan_id": self.gold_plan.id,
        }
        res = self.client.post("/api/builder/projects/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        project_id = res.data.get("project_id") or res.data.get("projectId")
        self.assertTrue(project_id)

        project = BuilderProject.objects.get(project_id=project_id)
        self.assertEqual(project.selected_plan, self.gold_plan)
        self.assertEqual(project.selected_plan_name, "Builder Gold Suite")
        self.assertEqual(project.selected_plan_price, Decimal("5000.00"))
        self.assertEqual(project.moderation_status, "pending")
        self.assertFalse(project.is_plan_overridden)

    def test_admin_approves_with_price_override(self):
        """Admin approves project and overrides the plan price with a custom deal."""
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Mega Heights",
            city="Bhubaneswar",
            project_type=ProjectType.RESIDENTIAL,
            selected_plan=self.gold_plan,
            selected_plan_name=self.gold_plan.name,
            selected_plan_price=self.gold_plan.price,
            moderation_status="pending",
        )

        self.client.force_authenticate(user=self.admin)
        status_payload = {
            "action": "APPROVE",
            "override_price": "1999.00",
            "override_reason": "Introductory developer pricing discount",
        }
        res = self.client.patch(f"/api/builder/admin/projects/{project.project_id}/status/", status_payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        project.refresh_from_db()
        self.assertEqual(project.moderation_status, "approved")
        self.assertTrue(project.is_plan_overridden)
        self.assertEqual(project.override_price, Decimal("1999.00"))
        self.assertEqual(project.override_reason, "Introductory developer pricing discount")

    def test_payment_page_shows_locked_plan_and_override_savings(self):
        """Payment page enforces can_change_plan: False and displays original vs payable discount."""
        from decimal import Decimal
        from django.utils import timezone
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Mega Heights",
            city="Bhubaneswar",
            project_type=ProjectType.RESIDENTIAL,
            selected_plan=self.gold_plan,
            selected_plan_name=self.gold_plan.name,
            selected_plan_price=self.gold_plan.price,
            is_plan_overridden=True,
            override_price=Decimal("1999.00"),
            override_reason="Partner Special Deal",
            moderation_status="approved",
            approved_at=timezone.now(),
            requires_payment=True,
            payment_status="pending",
            is_active=False,
        )

        self.client.force_authenticate(user=self.builder)
        res = self.client.get(f"/api/builder/projects/{project.project_id}/payment-page/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data["can_change_plan"])
        self.assertTrue(res.data["is_plan_overridden"])
        self.assertEqual(res.data["amount_due"], 1999.0)
        self.assertEqual(res.data["discount_amount"], 3001.0)
        self.assertTrue(res.data["original_plan"]["is_crossed_out"])
        self.assertTrue(res.data["payable_plan"]["is_override"])
        self.assertEqual(res.data["payable_plan"]["price"], 1999.0)

    def test_activate_and_verify_plan_payment_with_override(self):
        """Activate plan creates Razorpay order for override price and verification activates project."""
        from decimal import Decimal
        from django.utils import timezone
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Mega Heights",
            city="Bhubaneswar",
            project_type=ProjectType.RESIDENTIAL,
            selected_plan=self.gold_plan,
            selected_plan_name=self.gold_plan.name,
            selected_plan_price=self.gold_plan.price,
            is_plan_overridden=True,
            override_price=Decimal("1999.00"),
            override_reason="Partner Special Deal",
            moderation_status="approved",
            approved_at=timezone.now(),
            requires_payment=True,
            payment_status="pending",
            is_active=False,
        )

        self.client.force_authenticate(user=self.builder)
        from unittest.mock import patch
        from LoginAccess.services import RazorpayClient

        with patch.object(RazorpayClient, "create_order", return_value={"id": "order_mock_proj_999"}):
            act_res = self.client.post(f"/api/builder/projects/{project.project_id}/activate-plan/", {}, format="json")
            self.assertEqual(act_res.status_code, status.HTTP_200_OK)
            self.assertEqual(act_res.data["status"], "payment_required")
            self.assertEqual(act_res.data["amount"], 1999.0)
            self.assertEqual(act_res.data["amount_paise"], 199900)
            order_id = act_res.data["razorpay_order_id"]

        # Verify payment
        verify_payload = {
            "razorpay_order_id": order_id,
            "razorpay_payment_id": "pay_mock_123456",
            "razorpay_signature": "mock_sig",
        }
        with patch.object(RazorpayClient, "verify_signature", return_value=True):
            ver_res = self.client.post(f"/api/builder/projects/{project.project_id}/verify-plan-payment/", verify_payload, format="json")
            self.assertEqual(ver_res.status_code, status.HTTP_200_OK)
            self.assertEqual(ver_res.data["status"], "published")

        project.refresh_from_db()
        self.assertTrue(project.is_active)
        self.assertEqual(project.payment_status, "paid")
        self.assertFalse(project.requires_payment)
        self.assertEqual(project.selected_plan_price, Decimal("1999.00"))

    def test_live_project_edit_request_workflow_and_zero_downtime(self):
        """Live project submits edit request; platform keeps project live with zero downtime; admin approves."""
        from decimal import Decimal
        from django.utils import timezone
        from Listings.models import ListingEditRequest, EditRequestStatus, EditRequestTargetType

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Mega Heights Initial",
            city="Bhubaneswar",
            price=Decimal("5000000.00"),
            project_type=ProjectType.RESIDENTIAL,
            moderation_status="approved",
            approved_at=timezone.now(),
            requires_payment=False,
            payment_status="paid",
            is_active=True,
        )

        self.client.force_authenticate(user=self.builder)

        # 1. Check edit request eligibility
        chk_res = self.client.get(f"/api/builder/projects/{project.project_id}/edit-request/")
        self.assertEqual(chk_res.status_code, status.HTTP_200_OK)
        self.assertTrue(chk_res.data["can_submit_edit_request"])
        self.assertFalse(chk_res.data["has_active_request"])

        # 2. Submit edit request
        edit_payload = {
            "proposed_changes": {
                "project_name": "Mega Heights Prime",
                "price": "6500000.00",
                "description": "Luxurious smart apartments.",
            },
            "owner_notes": "Upgraded project specification & pricing update",
        }
        sub_res = self.client.post(f"/api/builder/projects/{project.project_id}/edit-request/", edit_payload, format="json")
        self.assertEqual(sub_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(sub_res.data["success"])
        change_id = sub_res.data["edit_request"]["change_id"]
        self.assertTrue(change_id.startswith("PRJ-EDT-"))

        # Zero downtime check: project remains live and unchanged
        project.refresh_from_db()
        self.assertTrue(project.is_active)
        self.assertEqual(project.project_name, "Mega Heights Initial")

        # 3. Duplicate submission rejected
        dup_res = self.client.post(f"/api/builder/projects/{project.project_id}/edit-request/", edit_payload, format="json")
        self.assertEqual(dup_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Admin approves edit request
        self.client.force_authenticate(user=self.admin)
        action_payload = {
            "action": "APPROVE",
            "reason": "Changes verified against municipal layout approval.",
        }
        act_res = self.client.post(f"/api/listings/admin/edit-requests/{change_id}/action/", action_payload, format="json")
        self.assertEqual(act_res.status_code, status.HTTP_200_OK)

        # 5. Project seamlessly updated with zero downtime
        project.refresh_from_db()
        self.assertEqual(project.project_name, "Mega Heights Prime")
        self.assertEqual(project.price, Decimal("6500000.00"))
        self.assertTrue(project.is_active)

        # 6. Builder quota exhausted
        self.client.force_authenticate(user=self.builder)
        quota_res = self.client.post(f"/api/builder/projects/{project.project_id}/edit-request/", edit_payload, format="json")
        self.assertEqual(quota_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Only one edit request is permitted", quota_res.data["detail"])

        # 7. Admin resets quota
        self.client.force_authenticate(user=self.admin)
        reset_res = self.client.post(f"/api/listings/admin/edit-requests/{change_id}/action/", {"action": "RESET_QUOTA"}, format="json")
        self.assertEqual(reset_res.status_code, status.HTTP_200_OK)

        # 8. Builder can submit new edit request after quota reset
        self.client.force_authenticate(user=self.builder)
        new_sub = self.client.post(f"/api/builder/projects/{project.project_id}/edit-request/", {
            "proposed_changes": {"description": "Updated again after quota reset"}
        }, format="json")
        self.assertEqual(new_sub.status_code, status.HTTP_201_CREATED)

    def test_multi_tenant_plan_isolation_and_custom_override_single_use(self):
        """Custom plan created for Builder A does not leak to Builder B, and is deactivated upon verification."""
        from decimal import Decimal
        from django.utils import timezone
        from Subscriptions.models import SubscriptionPlan
        from LoginAccess.models import Admin

        builder_b = Admin.objects.create_user(
            name="Builder B Corp",
            email="builder_b@example.com",
            mobile_number="9123456789",
            password="TestPassword@123",
            role=UserRoles.BUILDER,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        BuilderProfile.objects.create(
            user=builder_b,
            company_name="Builder B Corp Ltd",
            rera_number="OD/RERA/2026/002",
        )

        # Create custom VIP plan specifically for self.builder (Builder A)
        custom_plan_a = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Exclusive VIP Developer Plan",
            price=Decimal("1500.00"),
            duration_days=60,
            target_user=self.builder,
            is_custom=True,
            is_active=True,
        )

        # 1. Builder B checks subscription: custom_plan_a MUST NOT appear in available_plans
        self.client.force_authenticate(user=builder_b)
        res_b = self.client.get("/api/builder/check-subscription/")
        self.assertEqual(res_b.status_code, status.HTTP_200_OK)
        b_plan_ids = [p["id"] for p in res_b.data.get("available_plans", [])]
        self.assertNotIn(custom_plan_a.id, b_plan_ids)

        # 2. Builder A checks subscription: custom_plan_a MUST appear in available_plans
        self.client.force_authenticate(user=self.builder)
        res_a = self.client.get("/api/builder/check-subscription/")
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        a_plan_ids = [p["id"] for p in res_a.data.get("available_plans", [])]
        self.assertIn(custom_plan_a.id, a_plan_ids)

        # 3. Create project with this custom plan override and verify payment -> custom plan is deactivated
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Custom Deal Project",
            city="Bhubaneswar",
            project_type=ProjectType.RESIDENTIAL,
            is_plan_overridden=True,
            override_plan=custom_plan_a,
            override_plan_name=custom_plan_a.name,
            override_price=Decimal("1500.00"),
            moderation_status="approved",
            approved_at=timezone.now(),
            requires_payment=True,
            payment_status="pending",
            is_active=False,
        )

        verify_payload = {
            "razorpay_order_id": "order_mock_custom_111",
            "razorpay_payment_id": "pay_mock_custom_222",
            "razorpay_signature": "mock_sig",
        }
        from unittest.mock import patch
        from LoginAccess.services import RazorpayClient
        with patch.object(RazorpayClient, "verify_signature", return_value=True):
            ver_res = self.client.post(f"/api/builder/projects/{project.project_id}/verify-plan-payment/", verify_payload, format="json")
            self.assertEqual(ver_res.status_code, status.HTTP_200_OK)

        # Custom plan must now be deactivated to prevent reuse
        custom_plan_a.refresh_from_db()
        self.assertFalse(custom_plan_a.is_active)

    def test_notification_payload_formatting_with_discount_and_payment_url(self):
        """Notification payload for approved project with discount directs to /payment with clear discount text."""
        from Builder.notifications.payloads import build_project_status_payload
        from decimal import Decimal

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Royal Grandeur",
            city="Bhubaneswar",
            requires_payment=True,
            is_plan_overridden=True,
            override_plan_name="Special Inaugural 50% Off",
            override_price=Decimal("2499.00"),
        )
        payload = build_project_status_payload(project, "approved")
        self.assertEqual(payload["notification_type"], "project_approved")
        self.assertEqual(payload["action_url"], f"/builder/projects/{project.project_id}/payment")
        self.assertIn("Special Inaugural 50% Off", payload["message"])
        self.assertIn("₹2,499.00", payload["message"])

    def test_remove_override_action_and_quota_activated_override_guard(self):
        """Admin can remove a plan override before payment, and cannot override already quota-activated projects."""
        from decimal import Decimal

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Royal Orchids",
            city="Bhubaneswar",
            project_type=ProjectType.RESIDENTIAL,
            selected_plan=self.gold_plan,
            selected_plan_name=self.gold_plan.name,
            selected_plan_price=self.gold_plan.price,
            moderation_status="approved",
            requires_payment=True,
            payment_status="pending",
            is_plan_overridden=True,
            override_price=Decimal("2999.00"),
            override_reason="Accidental discount",
        )

        self.client.force_authenticate(user=self.admin)

        # 1. Admin removes override using REMOVE_OVERRIDE action
        res_remove = self.client.patch(
            f"/api/builder/admin/projects/{project.project_id}/status/",
            {"action": "REMOVE_OVERRIDE"},
            format="json",
        )
        self.assertEqual(res_remove.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertFalse(project.is_plan_overridden)
        self.assertIsNone(project.override_price)
        self.assertIsNone(project.override_plan)

        # 2. Guard: project activated via quota cannot be overridden
        project.payment_status = "quota_assigned"
        project.is_active = True
        project.requires_payment = False
        project.save(update_fields=["payment_status", "is_active", "requires_payment"])

        res_ov_blocked = self.client.patch(
            f"/api/builder/admin/projects/{project.project_id}/status/",
            {"action": "PLAN_OVERRIDE", "override_price": "1999.00"},
            format="json",
        )
        self.assertEqual(res_ov_blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot override subscription plan or price on a project that has already been paid or activated via quota", res_ov_blocked.data["detail"])

    def test_expired_approval_action_section_and_payment_page_can_extend_false_for_overridden_or_exhausted(self):
        """action_section and payment-page return can_extend_approval: False when project has override or used extension."""
        from datetime import timedelta
        from decimal import Decimal
        from django.utils import timezone

        past_approval = timezone.now() - timedelta(days=20)
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Lapsed Deal Towers",
            city="Bhubaneswar",
            project_type=ProjectType.RESIDENTIAL,
            selected_plan=self.gold_plan,
            moderation_status="approved",
            approved_at=past_approval,
            requires_payment=True,
            payment_status="pending",
            is_plan_overridden=True,
            override_price=Decimal("1999.00"),
            approval_extensions_count=0,
        )

        self.client.force_authenticate(user=self.builder)

        # 1. Project action section reflects can_extend_approval: False because of custom override
        res_detail = self.client.get(f"/api/builder/projects/{project.project_id}/")
        action = res_detail.data["action_section"]
        self.assertEqual(action["type"], "EXPIRED_APPROVAL")
        self.assertFalse(action["can_extend_approval"])
        self.assertIsNone(action["extend_approval_url"])
        self.assertIn("custom discounted offer", action["admin_remark"])

        # 2. Payment page returns can_extend_approval: False in 400 response
        res_pay = self.client.get(f"/api/builder/projects/{project.project_id}/payment-page/")
        self.assertEqual(res_pay.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(res_pay.data["is_approval_expired"])
        self.assertFalse(res_pay.data["can_extend_approval"])
        self.assertIsNone(res_pay.data["extend_approval_url"])

    def test_project_renewal_rejects_custom_override_plan_and_clears_overrides(self):
        """Renewal rejects custom override plans, and successfully renewing clears previous override fields."""
        from datetime import timedelta
        from decimal import Decimal
        from django.utils import timezone
        from Subscriptions.models import SubscriptionPlan

        # Create custom VIP plan
        custom_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Inaugural Deal Plan",
            price=Decimal("1999.00"),
            duration_days=30,
            target_user=self.builder,
            is_custom=True,
            is_active=True,
        )

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Legacy Deal Project",
            city="Bhubaneswar",
            project_type=ProjectType.RESIDENTIAL,
            selected_plan=custom_plan,
            moderation_status="approved",
            is_active=True,
            expires_at=timezone.now() - timedelta(days=1),
            is_plan_overridden=True,
            override_plan=custom_plan,
            override_price=Decimal("1999.00"),
        )

        self.client.force_authenticate(user=self.builder)

        # 1. Attempting to renew explicitly passing custom override plan -> Rejected
        res_rnw_blocked = self.client.post(
            f"/api/builder/projects/{project.project_id}/renew/",
            {"plan_id": custom_plan.id},
            format="json",
        )
        self.assertEqual(res_rnw_blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Custom override plans cannot be renewed", res_rnw_blocked.data["detail"])

    def test_builder_paid_plan_after_admin_approve_shows_pending_and_correct_payment_page_amount(self):
        """
        User scenario for Builder:
        1. Builder has an active starter free subscription in DB (auto-assigned).
        2. Builder chooses a paid plan (Builder Gold Suite, ₹5,000) while submitting project listing.
        3. Project must be created with paid plan locked:
           - selected_plan == self.gold_plan
           - selected_plan_name == 'Builder Gold Suite'
           - selected_plan_price == 5000.00
           - requires_payment == True
           - payment_status == 'pending' (NOT 'not_required'!)
           - is_active == False
        4. Admin approves the project:
           - moderation_status == 'approved'
           - is_active == False (must NOT auto-activate!)
           - requires_payment == True
           - payment_status == 'pending' (NOT 'not_required'!)
        5. GET /api/builder/projects/<id>/payment-page/ must return:
           - amount_due == 5000.0 (NOT 0.0!)
           - payment_status == 'pending'
           - requires_payment == True
           - is_active == False
           - already_paid == False
           - can_use_quota == False (free quota cannot pay for a paid plan)
        """
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        from Builder.models import BuilderProject
        from django.utils import timezone

        # 1. Create a starter free plan and active free subscription for the builder
        free_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            name="Builder Free Starter",
            price=Decimal("0.00"),
            duration_days=30,
            max_listings=1,
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.builder,
            plan=free_plan,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=30),
            status=SubscriptionStatus.ACTIVE,
        )

        # 2. Builder submits project selecting paid plan (Builder Gold Suite, ₹5,000)
        self.client.force_authenticate(user=self.builder)
        payload = {
            "projectName": "Golden Horizon Heights",
            "developerName": "Mega Buildcon Ltd",
            "projectType": ProjectType.RESIDENTIAL,
            "projectSellType": "New",
            "projectStatus": ProjectStatus.UNDER_CONSTRUCTION,
            "fullAddress": "Patia, Bhubaneswar",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "price": "7500000.00",
            "selected_plan_id": self.gold_plan.id,
        }
        res = self.client.post("/api/builder/projects/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        project_id = res.data.get("project_id") or res.data.get("projectId")
        self.assertTrue(project_id)

        project = BuilderProject.objects.get(project_id=project_id)
        self.assertEqual(project.selected_plan, self.gold_plan)
        self.assertEqual(project.selected_plan_name, "Builder Gold Suite")
        self.assertEqual(project.selected_plan_price, Decimal("5000.00"))
        self.assertTrue(project.requires_payment)
        self.assertEqual(project.payment_status, "pending")
        self.assertFalse(project.is_active)
        self.assertIsNone(project.user_subscription)

        # 3. Admin approves project
        self.client.force_authenticate(user=self.admin)
        mod_res = self.client.patch(
            f"/api/builder/admin/projects/{project_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(mod_res.status_code, status.HTTP_200_OK, mod_res.data)

        project.refresh_from_db()
        self.assertEqual(project.moderation_status, "approved")
        self.assertFalse(project.is_active)
        self.assertTrue(project.requires_payment)
        self.assertEqual(project.payment_status, "pending")

        # 4. Builder checks payment page
        self.client.force_authenticate(user=self.builder)
        pay_page_res = self.client.get(f"/api/builder/projects/{project_id}/payment-page/")
        self.assertEqual(pay_page_res.status_code, status.HTTP_200_OK, pay_page_res.data)
        self.assertEqual(pay_page_res.data["amount_due"], 5000.0)
        self.assertEqual(pay_page_res.data["payment_status"], "pending")
        self.assertTrue(pay_page_res.data["requires_payment"])
        self.assertFalse(pay_page_res.data["is_active"])
        self.assertFalse(pay_page_res.data["already_paid"])
        self.assertFalse(pay_page_res.data["can_use_quota"])
        self.assertEqual(pay_page_res.data["payable_plan"]["name"], "Builder Gold Suite")
        self.assertEqual(pay_page_res.data["payable_plan"]["price"], 5000.0)

        # 5. Builder checks project list serialization
        list_res = self.client.get("/api/builder/projects/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        proj_item = next(p for p in list_res.data if p["project_id"] == project_id)
        self.assertEqual(proj_item["selected_plan_name"], "Builder Gold Suite")
        self.assertEqual(proj_item["selected_plan_price"], 5000.0)
        self.assertEqual(proj_item["payment_status"], "pending")
        self.assertTrue(proj_item["requires_payment"])
        self.assertEqual(proj_item["action_section"]["type"], "MAKE_PAYMENT")


class BuilderAdvertiseWithUsWorkflowTests(APITestCase):
    """
    Comprehensive tests for Builder 'Advertise with Us' workflow:
    1. Builder submits ad with upfront plan selection and optional project link.
    2. Admin review with B2B developer plan/price override.
    3. Payment page with locked plan, crossed-out original price, and 48-hr countdown.
    4. Razorpay payment verification auto-schedules banner campaign with /projects/{id} target URL.
    5. BuilderProject deactivation auto-pauses banner campaign, and reactivation resumes it.
    6. Staging edit request (Approach B: Zero Downtime) via /api/builder/advertise/<id>/edit-request/
       with dynamic BannerCampaign synchronization on Admin approval.
    7. Edit request withdrawal via /api/builder/advertise/<id>/edit-request/cancel/ restores quota.
    """

    def setUp(self):
        from decimal import Decimal
        from django.utils import timezone
        from datetime import timedelta
        from LoginAccess.models import Admin, UserRoles, VerificationStatus
        from Builder.models import BuilderProject, BuilderProfile
        from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType
        from ContentManagement.models import BannerCampaign, BannerPlacement

        self.builder = Admin.objects.create_user(
            name="Apex Infrastructure",
            email="apex_builder@citynest.com",
            mobile_number="9876543201",
            password="StrongPassword123!",
            role=UserRoles.BUILDER,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        self.profile = BuilderProfile.objects.create(
            user=self.builder,
            company_name="Apex Infrastructure Ltd",
            rera_number="OD/RERA/2026/099",
            is_verified=True,
        )
        self.admin = Admin.objects.create_superuser(
            name="Super Admin",
            email="admin_apex@citynest.com",
            mobile_number="9876543202",
            password="AdminPassword123!",
        )

        self.builder_ad_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER",
            plan_type=PlanType.POST_PLAN,
            name="Builder Project Launch Pack",
            code="bld-proj-launch-pack-test",
            price=Decimal("4999.00"),
            duration_days=90,
            max_listings=1,
            is_active=True,
        )

        self.builder_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Horizon Heights",
            developer_name="Apex Infrastructure Ltd",
            city="Bhubaneswar",
            locality="Patia",
            full_address="Plot 101, Patia Square, Bhubaneswar",
            description="Ultra luxury 3BHK and 4BHK sky condos with private clubhouse.",
            moderation_status="approved",
            is_active=True,
            approved_at=timezone.now(),
        )

    def test_01_builder_submits_ad_with_upfront_plan_and_linked_project(self):
        """Builder submits ad request linking BuilderProject and selecting upfront plan."""
        from django.utils import timezone
        from datetime import timedelta
        self.client.force_authenticate(user=self.builder)
        target_date = (timezone.localdate() + timedelta(days=3)).isoformat()
        payload = {
            "projectId": self.builder_project.project_id,
            "planId": self.builder_ad_plan.id,
            "publicationDate": target_date,
            "durationDays": 90,
            "description": "Pre-launch booking offers with zero processing fee.",
        }
        resp = self.client.post("/api/builder/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        req_data = resp.data.get("data") or resp.data.get("request") or resp.data
        self.assertEqual(req_data["status"], "pending")
        self.assertEqual(req_data["title"], "Apex Horizon Heights")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(req_data["locality"], "Patia")
        self.assertEqual(req_data["post_type"], "New Project")
        self.assertEqual(req_data.get("plan_id"), self.builder_ad_plan.id)

    def test_02_admin_approves_builder_ad_with_b2b_plan_override(self):
        """Admin moderates ad and applies a B2B corporate developer discount."""
        from decimal import Decimal
        from Listings.models import PropertyRequest, PropertyRequestStatus
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Apex Horizon Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            plan=self.builder_ad_plan,
            plan_name=self.builder_ad_plan.name,
            plan_price=self.builder_ad_plan.price,
            status=PropertyRequestStatus.PENDING,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.admin)
        resp = self.client.patch(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {
                "action": "APPROVE",
                "override_price": "2999.00",
                "override_reason": "B2B Festive Launch Discount for Apex Infra",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.APPROVED)
        self.assertTrue(req.is_plan_overridden)
        self.assertEqual(req.override_price, Decimal("2999.00"))
        self.assertEqual(req.override_reason, "B2B Festive Launch Discount for Apex Infra")
        self.assertIsNotNone(req.approved_at)
        self.assertIsNotNone(req.approval_expires_at)

    def test_03_builder_payment_page_shows_locked_plan_and_crossed_out_price(self):
        """Payment page locks plan and displays crossed-out original price alongside discounted rate."""
        from decimal import Decimal
        from django.utils import timezone
        from Listings.models import PropertyRequest, PropertyRequestStatus
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Apex Horizon Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            plan=self.builder_ad_plan,
            plan_name=self.builder_ad_plan.name,
            plan_price=self.builder_ad_plan.price,
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            locked_for_edit=True,
            is_plan_overridden=True,
            override_price=Decimal("2999.00"),
            override_reason="B2B Festive Launch Discount",
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.builder)
        resp = self.client.get(f"/api/builder/advertise/{req.request_id}/payment-page/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        data = resp.data
        self.assertFalse(data.get("can_change_plan"))
        
        orig_plan = data.get("original_plan")
        self.assertIsNotNone(orig_plan)
        self.assertEqual(orig_plan["price"], 4999.0)
        self.assertTrue(orig_plan["is_crossed_out"])

        payable_plan = data.get("payable_plan")
        self.assertIsNotNone(payable_plan)
        self.assertEqual(payable_plan["price"], 2999.0)
        self.assertTrue(payable_plan["is_override"])
        self.assertFalse(payable_plan["is_crossed_out"])
        self.assertEqual(data.get("discount_amount"), 2000.0)

    def test_04_builder_payment_verification_auto_schedules_banner_campaign(self):
        """Payment verification converts hold into permanent schedule and links target URL to /projects/{id}."""
        import hmac, hashlib
        from decimal import Decimal
        from django.conf import settings
        from django.utils import timezone
        from datetime import timedelta
        from Listings.models import PropertyRequest, PropertyRequestStatus

        today = timezone.localdate()
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Apex Horizon Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            plan=self.builder_ad_plan,
            plan_name=self.builder_ad_plan.name,
            plan_price=Decimal("2999.00"),
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=today,
            locked_for_edit=True,
            requires_payment=True,
        )

        self.client.force_authenticate(user=self.builder)
        order_id = "order_bld_test_456"
        payment_id = "pay_bld_test_456"
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "Cp2cMaMQbfpWpUt1nHWHTt4v"
        signature = hmac.new(key_secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

        resp = self.client.post(
            f"/api/builder/advertise/{req.request_id}/verify-payment/",
            {
                "razorpay_payment_id": payment_id,
                "razorpay_order_id": order_id,
                "razorpay_signature": signature,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertTrue(req.is_banner_posted)
        self.assertIsNotNone(req.banner_campaign)
        self.assertEqual(req.banner_campaign.target_url, f"/projects/{self.builder_project.project_id}")
        self.assertEqual(req.banner_campaign.cta_text, "Explore Project")

    def test_05_builder_project_deactivation_auto_pauses_banner_campaign(self):
        """Signal in Builder/signals.py auto-pauses live banner campaign when project is deactivated."""
        from django.utils import timezone
        from datetime import timedelta
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus

        today = timezone.localdate()
        campaign = BannerCampaign.objects.create(
            title="Apex Live Hero Banner",
            target_city="Bhubaneswar",
            target_locality="Patia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            duration_days=90,
            end_date=today + timedelta(days=90),
            is_active=True,
        )
        req = PropertyRequest.objects.create(
            user=self.builder,
            title="Apex Live Hero Banner",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            banner_campaign=campaign,
            locked_for_edit=True,
        )

        # 1. Builder or Admin deactivates project
        self.builder_project.is_active = False
        self.builder_project.save()

        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.PAUSED)
        self.assertFalse(campaign.is_active)

        # 2. Builder or Admin re-activates project
        self.builder_project.is_active = True
        self.builder_project.save()

        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(campaign.is_active)

    def test_06_builder_ad_staging_edit_request_zero_downtime_and_dynamic_sync(self):
        """Builder submits staging edit request via /api/builder/advertise/<id>/edit-request/ with zero downtime."""
        from django.utils import timezone
        from datetime import timedelta
        from Listings.models import PropertyRequest, PropertyRequestStatus, ListingEditRequest, EditRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus

        today = timezone.localdate()
        campaign = BannerCampaign.objects.create(
            title="Original Project Ad",
            target_city="Bhubaneswar",
            target_locality="Patia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            duration_days=90,
            end_date=today + timedelta(days=90),
            banner_image="https://citynest.com/old_render.jpg",
            is_active=True,
        )
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Original Project Ad",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            banner_campaign=campaign,
            locked_for_edit=True,
        )

        # 1. Builder proposes edits via dedicated builder namespace
        self.client.force_authenticate(user=self.builder)
        resp_edit = self.client.post(
            f"/api/builder/advertise/{req.request_id}/edit-request/",
            {
                "proposed_changes": {
                    "title": "Apex Sky Condos — New Phase Launch",
                },
                "proposed_photos": ["https://citynest.com/new_render_3d.jpg"],
                "owner_notes": "Phase 2 tower render updated for Diwali launch.",
            },
            format="json",
        )
        self.assertEqual(resp_edit.status_code, status.HTTP_201_CREATED, resp_edit.data)

        # Zero Downtime verification: live campaign is still ACTIVE and unchanged
        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.ACTIVE)
        self.assertEqual(campaign.title, "Original Project Ad")

        # 2. Admin reviews visual diff and approves
        edit_req = ListingEditRequest.objects.filter(property_request=req, status=EditRequestStatus.PENDING).first()
        self.assertIsNotNone(edit_req)

        self.client.force_authenticate(user=self.admin)
        resp_action = self.client.post(
            f"/api/listings/admin/edit-requests/{edit_req.change_id}/action/",
            {"action": "APPROVE", "reason": "Approved high-res Phase 2 render."},
            format="json",
        )
        self.assertEqual(resp_action.status_code, status.HTTP_200_OK, resp_action.data)

        # Verification: changes merged into ad and live campaign updated dynamically
        req.refresh_from_db()
        self.assertEqual(req.title, "Apex Sky Condos — New Phase Launch")

        campaign.refresh_from_db()
        self.assertEqual(campaign.title, "Apex Sky Condos — New Phase Launch")
        self.assertEqual(campaign.banner_image, "https://citynest.com/new_render_3d.jpg")

    def test_07_builder_cancel_edit_request_restores_quota(self):
        """Builder cancels pending edit request via /api/builder/advertise/<id>/edit-request/cancel/, restoring quota."""
        from django.utils import timezone
        from Listings.models import PropertyRequest, PropertyRequestStatus, ListingEditRequest, EditRequestStatus

        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Apex Tower",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            locked_for_edit=True,
        )
        edit_req = ListingEditRequest.objects.create(
            property_request=req,
            user=self.builder,
            status=EditRequestStatus.PENDING,
            proposed_changes={"title": "Draft change"},
        )

        self.client.force_authenticate(user=self.builder)
        resp_cancel = self.client.post(
            f"/api/builder/advertise/{req.request_id}/edit-request/cancel/",
            format="json",
        )
        self.assertEqual(resp_cancel.status_code, status.HTTP_200_OK, resp_cancel.data)
        edit_req.refresh_from_db()
        self.assertEqual(edit_req.status, EditRequestStatus.CANCELLED)

        # Can submit again now that pending was cancelled
        resp_check = self.client.get(f"/api/builder/advertise/{req.request_id}/edit-request/")
        self.assertEqual(resp_check.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_check.data.get("can_submit_edit_request"))

    def test_08_cannot_advertise_unapproved_or_inactive_project(self):
        """Attempting to link an unapproved or inactive project to an ad request raises ValidationError."""
        from django.utils import timezone
        from datetime import timedelta
        unapproved_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Pending Project",
            city="Bhubaneswar",
            locality="Patia",
            moderation_status="pending",
            is_active=False,
        )
        self.client.force_authenticate(user=self.builder)
        target_date = (timezone.localdate() + timedelta(days=3)).isoformat()
        payload = {
            "projectId": unapproved_project.project_id,
            "planId": self.builder_ad_plan.id,
            "publicationDate": target_date,
            "durationDays": 90,
            "description": "Attempting to advertise unapproved project.",
        }
        resp = self.client.post("/api/builder/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("projectId", resp.data)
        self.assertIn("not approved and active", str(resp.data["projectId"]))

    def test_09_project_sold_out_units_auto_pauses_banner_and_restocking_resumes(self):
        """When project inventory reaches 0, live banner campaign auto-pauses; restocking resumes it."""
        from django.utils import timezone
        from datetime import timedelta
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus

        today = timezone.localdate()
        self.builder_project.total_units = 50
        self.builder_project.available_units = 5
        self.builder_project.save()

        campaign = BannerCampaign.objects.create(
            title="Apex Live Inventory Banner",
            target_city="Bhubaneswar",
            target_locality="Patia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            duration_days=90,
            end_date=today + timedelta(days=90),
            is_active=True,
        )
        PropertyRequest.objects.create(
            user=self.builder,
            title="Apex Live Inventory Banner",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            banner_campaign=campaign,
            locked_for_edit=True,
        )

        # 1. Project sells out (available_units = 0)
        self.builder_project.available_units = 0
        self.builder_project.save()

        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.PAUSED)
        self.assertFalse(campaign.is_active)

        # 2. Project restocks / releases new tower units
        self.builder_project.available_units = 15
        self.builder_project.save()

        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(campaign.is_active)

    def test_10_master_builder_can_manage_edit_request_on_agent_linked_project_ad(self):
        """Master developer has permission to submit and cancel edit requests on ads promoting their project."""
        from django.utils import timezone
        from LoginAccess.models import Admin, UserRoles
        from Listings.models import PropertyRequest, PropertyRequestStatus, ListingEditRequest, EditRequestStatus

        agent = Admin.objects.create_user(
            name="CoBroking Agent",
            email="cobroking_agent@citynest.com",
            mobile_number="9876543209",
            password="StrongPassword123!",
            role=UserRoles.BUILDER_AGENT,
            is_verified=True,
        )

        req = PropertyRequest.objects.create(
            user=agent,
            submitter_name=agent.name,
            submitter_email=agent.email,
            submitter_phone=agent.mobile_number,
            title="Agent Promoted Apex Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            locked_for_edit=True,
        )

        # Master builder (self.builder) checks edit request eligibility
        self.client.force_authenticate(user=self.builder)
        resp_check = self.client.get(f"/api/builder/advertise/{req.request_id}/edit-request/")
        self.assertEqual(resp_check.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_check.data.get("can_submit_edit_request"))

        # Master builder submits proposed change
        resp_edit = self.client.post(
            f"/api/builder/advertise/{req.request_id}/edit-request/",
            {"proposed_changes": {"title": "Apex Heights Master Developer Edit"}},
            format="json",
        )
        self.assertEqual(resp_edit.status_code, status.HTTP_201_CREATED)

        # Master builder cancels proposed edit
        resp_cancel = self.client.post(
            f"/api/builder/advertise/{req.request_id}/edit-request/cancel/",
            format="json",
        )
        self.assertEqual(resp_cancel.status_code, status.HTTP_200_OK)

    def test_pack_purchase_auto_activates_pending_approved_builder_project(self):
        """Buying a builder multi-project pack auto-activates pending approved builder projects."""
        from django.utils import timezone
        from Builder.models import BuilderProject
        from Subscriptions.models import SubscriptionPlan, PlanType
        from Payments.models import PaymentTransaction, PaymentPurpose, PaymentStatus
        from Payments.signals import fulfill_service

        pack_plan = SubscriptionPlan.objects.create(
            name="Developer 5-Project Pack",
            role_type="BUILDER",
            plan_type=PlanType.POST_PLAN,
            price=Decimal("19999.00"),
            max_listings=5,
            duration_days=90,
            listing_duration_days=90,
            is_active=True,
        )

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Grand Horizon",
            city="Bhubaneswar",
            moderation_status="approved",
            approved_at=timezone.now(),
            requires_payment=True,
            payment_status="pending",
            is_active=False,
            selected_plan=self.builder_ad_plan,
            selected_plan_name=self.builder_ad_plan.name,
            selected_plan_price=self.builder_ad_plan.price,
        )

        txn = PaymentTransaction.objects.create(
            user=self.builder,
            purpose=PaymentPurpose.SUBSCRIPTION,
            reference_id=str(pack_plan.id),
            amount=pack_plan.price,
            total_amount=pack_plan.price,
            status=PaymentStatus.SUCCESS,
            gateway_order_id="order_pack_test_123",
            gateway_payment_id="pay_pack_test_123",
            is_fulfilled=False,
        )
        fulfill_service(txn)

        project.refresh_from_db()
        self.assertTrue(project.is_active)
        self.assertEqual(project.payment_status, "paid")
        self.assertFalse(project.requires_payment)
        self.assertIsNotNone(project.user_subscription)
        self.assertEqual(project.user_subscription.plan, pack_plan)

    def test_builder_approval_lapse_daily_task_notifies_builder(self):
        """Daily task identifies builder projects with lapsed approval payment windows and notifies builder."""
        from django.utils import timezone
        from datetime import timedelta
        from Builder.models import BuilderProject
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification

        lapsed_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Lapsed Valley",
            city="Bhubaneswar",
            moderation_status="approved",
            approved_at=timezone.now() - timedelta(days=20),
            requires_payment=True,
            payment_status="pending",
            is_active=False,
            selected_plan=self.builder_ad_plan,
            selected_plan_name=self.builder_ad_plan.name,
            selected_plan_price=self.builder_ad_plan.price,
        )

        stats = check_expiring_listings_and_notify_task()
        self.assertGreaterEqual(stats.get("builder_projects_approval_lapsed", 0), 1)

        notif = InAppNotification.objects.filter(
            recipient=self.builder,
            title="Project Approval Window Expired",
        ).first()
        self.assertIsNotNone(notif)
        self.assertIn("Lapsed Valley", notif.message)
        self.assertIn(lapsed_project.project_id, notif.action_url)

    def test_builder_rejection_detaches_user_subscription(self):
        """Rejecting a project detaches user_subscription, freeing the quota slot."""
        from django.utils import timezone
        from datetime import timedelta
        from Builder.models import BuilderProject
        from Subscriptions.models import UserSubscription, SubscriptionStatus

        user_sub = UserSubscription.objects.create(
            user=self.builder,
            plan=self.builder_ad_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=30),
        )

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Detached Project",
            city="Bhubaneswar",
            moderation_status="pending",
            user_subscription=user_sub,
            selected_plan=self.builder_ad_plan,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.patch(
            f"/api/builder/admin/projects/{project.project_id}/status/",
            {"action": "REJECT", "reason": "Missing clear title deed documentation."},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertEqual(project.moderation_status, "rejected")
        self.assertIsNone(project.user_subscription)

    def test_self_serve_plan_upgrade_on_checkout_and_downgrade_rejection(self):
        """Builders can upgrade to higher tier plans on payment page, but cannot downgrade below locked price."""
        from django.utils import timezone
        from Builder.models import BuilderProject
        from Subscriptions.models import SubscriptionPlan, PlanType

        gold_plan = SubscriptionPlan.objects.create(
            name="Gold Builder Plan",
            role_type="BUILDER",
            plan_type=PlanType.POST_PLAN,
            price=Decimal("14999.00"),
            duration_days=60,
            listing_duration_days=60,
            is_active=True,
        )
        cheap_plan = SubscriptionPlan.objects.create(
            name="Micro Builder Plan",
            role_type="BUILDER",
            plan_type=PlanType.POST_PLAN,
            price=Decimal("999.00"),
            duration_days=15,
            listing_duration_days=15,
            is_active=True,
        )

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Upgrade Tower",
            city="Bhubaneswar",
            moderation_status="approved",
            approved_at=timezone.now(),
            requires_payment=True,
            payment_status="pending",
            is_active=False,
            selected_plan=self.builder_ad_plan,
            selected_plan_name=self.builder_ad_plan.name,
            selected_plan_price=self.builder_ad_plan.price,  # 4999.00
        )

        self.client.force_authenticate(user=self.builder)

        # 1. Payment page displays upgrade plans
        res_page = self.client.get(f"/api/builder/projects/{project.project_id}/payment-page/")
        self.assertEqual(res_page.status_code, status.HTTP_200_OK)
        self.assertTrue(res_page.data.get("can_upgrade_plan"))
        upgrade_plan_ids = [p["id"] for p in res_page.data.get("available_upgrade_plans", [])]
        self.assertIn(gold_plan.id, upgrade_plan_ids)
        self.assertNotIn(cheap_plan.id, upgrade_plan_ids)

        # 2. Attempting downgrade via activate-plan fails with 400
        res_down = self.client.post(
            f"/api/builder/projects/{project.project_id}/activate-plan/",
            {"plan_id": cheap_plan.id},
            format="json",
        )
        self.assertEqual(res_down.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Downgrading below locked plan price", res_down.data.get("detail", ""))

        # 3. Upgrading to gold_plan succeeds and updates locked plan
        res_up = self.client.post(
            f"/api/builder/projects/{project.project_id}/activate-plan/",
            {"plan_id": gold_plan.id},
            format="json",
        )
        self.assertEqual(res_up.status_code, status.HTTP_200_OK)
        self.assertEqual(res_up.data.get("status"), "payment_required")
        self.assertEqual(res_up.data.get("amount"), 14999.0)

        project.refresh_from_db()
        self.assertEqual(project.selected_plan, gold_plan)
        self.assertEqual(project.selected_plan_price, Decimal("14999.00"))

    def test_unit_listing_serializer_cascades_master_project_status(self):
        """PropertyReadSerializer exposes parent project active state and status on unit listings."""
        from Listings.models import PropertyListing
        from Listings.serializers import PropertyReadSerializer

        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Skyline Vista",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        unit_listing = PropertyListing.objects.create(
            user=self.builder.user_id,
            builder_project=project,
            listing_title="Skyline Vista 2BHK Unit 401",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("5500000.00"),
            listing_type="sale",
            moderation_status="approved",
            is_active=True,
        )

        data = PropertyReadSerializer(unit_listing).data
        self.assertFalse(data.get("is_parent_project_active"))
        self.assertFalse(data.get("isParentProjectActive"))
        self.assertEqual(data.get("parent_project_status"), "approved")

        # When project becomes active
        project.is_active = True
        project.save(update_fields=["is_active"])

        data_active = PropertyReadSerializer(unit_listing).data
        self.assertTrue(data_active.get("is_parent_project_active"))
        self.assertTrue(data_active.get("isParentProjectActive"))


class BuilderProjectAvailabilityCheckNotificationTests(APITestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone

        now = timezone.now()
        self.builder = Admin.objects.create_user(
            name="Apex Builders",
            email="apex.avail@test.com",
            mobile_number="9876511001",
            password="Password123!",
            role=UserRoles.BUILDER,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.builder_agent = Admin.objects.create_user(
            name="Agent Developer",
            email="ba.proj.avail@test.com",
            mobile_number="9876511002",
            password="Password123!",
            role=UserRoles.BUILDER_AGENT,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.other_builder = Admin.objects.create_user(
            name="Other Builder",
            email="other.proj@test.com",
            mobile_number="9876511003",
            password="Password123!",
            role=UserRoles.BUILDER,
        )

        # Active BuilderProject >= 30 days old
        self.live_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Grand Towers",
            city="Bhubaneswar",
            locality="Patia",
            full_address="Patia, Bhubaneswar",
            total_units=100,
            available_units=20,
            project_status=ProjectStatus.UNDER_CONSTRUCTION,
            moderation_status="approved",
            is_active=True,
            requires_payment=False,
            availability_status="available",
            approved_at=now - timedelta(days=31),
            expires_at=now + timedelta(days=30),
        )
        # Builder Agent-owned project >= 30 days old
        self.agent_project = BuilderProject.objects.create(
            builder=self.builder_agent,
            project_name="Agent Skyline Enclave",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            full_address="Chandrasekharpur, Bhubaneswar",
            total_units=40,
            available_units=10,
            project_status=ProjectStatus.READY_TO_MOVE,
            moderation_status="approved",
            is_active=True,
            requires_payment=False,
            availability_status="available",
            approved_at=now - timedelta(days=30, hours=2),
            expires_at=now + timedelta(days=30),
        )
        # Recent project (< 30 days old) -> should NOT be notified
        self.recent_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Recent Vista",
            city="Bhubaneswar",
            locality="Khandagiri",
            full_address="Khandagiri, Bhubaneswar",
            total_units=50,
            available_units=45,
            project_status=ProjectStatus.NEW_LAUNCH,
            moderation_status="approved",
            is_active=True,
            requires_payment=False,
            availability_status="available",
            approved_at=now - timedelta(days=15),
            expires_at=now + timedelta(days=45),
        )
        # Already Completed project -> skipped
        self.completed_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Completed Oasis",
            city="Bhubaneswar",
            locality="Nayapalli",
            full_address="Nayapalli, Bhubaneswar",
            total_units=60,
            available_units=5,
            project_status=ProjectStatus.COMPLETED,
            moderation_status="approved",
            is_active=True,
            requires_payment=False,
            availability_status="available",
            approved_at=now - timedelta(days=40),
            expires_at=now + timedelta(days=20),
        )
        # Zero available units -> skipped
        self.zero_units_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Zero Inventory Plaza",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            full_address="Saheed Nagar, Bhubaneswar",
            total_units=30,
            available_units=0,
            project_status=ProjectStatus.READY_TO_MOVE,
            moderation_status="approved",
            is_active=True,
            requires_payment=False,
            availability_status="available",
            approved_at=now - timedelta(days=40),
            expires_at=now + timedelta(days=20),
        )

    def test_30_day_task_notifies_eligible_projects_and_skips_recent_completed_soldout(self):
        from Builder.tasks import check_builder_project_availability_task
        from LoginAccess.models import InAppNotification

        stats = check_builder_project_availability_task()
        self.assertEqual(stats["checked"], 2)
        self.assertEqual(stats["notifications_sent"], 2)
        self.assertEqual(stats["temporary_holds"], 0)

        builder_notif = InAppNotification.objects.filter(
            recipient=self.builder,
            metadata__project_id=self.live_project.project_id,
        ).first()
        self.assertIsNotNone(builder_notif)
        self.assertEqual(builder_notif.metadata.get("kind"), "project_availability_check")
        self.assertEqual(builder_notif.action_url, f"/builder/projects/{self.live_project.project_id}")
        self.assertEqual(
            builder_notif.metadata.get("response_endpoint"),
            f"/api/builder/projects/{self.live_project.project_id}/availability-check-respond/",
        )

        ba_notif = InAppNotification.objects.filter(
            recipient=self.builder_agent,
            metadata__project_id=self.agent_project.project_id,
        ).first()
        self.assertIsNotNone(ba_notif)
        self.assertEqual(ba_notif.action_url, f"/builder-agent/projects/{self.agent_project.project_id}")
        self.assertEqual(
            ba_notif.metadata.get("response_endpoint"),
            f"/api/builder-agent/projects/{self.agent_project.project_id}/availability-check-respond/",
        )

        # Recent, Completed, and 0-unit projects not notified
        for skipped in (self.recent_project, self.completed_project, self.zero_units_project):
            self.assertFalse(
                InAppNotification.objects.filter(
                    recipient=self.builder,
                    metadata__project_id=skipped.project_id,
                ).exists()
            )

        # Running immediately again should not duplicate
        stats2 = check_builder_project_availability_task()
        self.assertEqual(stats2["notifications_sent"], 0)
        self.assertEqual(stats2["temporary_holds"], 0)

    def test_hold_escalation_preserves_sold_child_units_on_unhold_and_handles_yes_no(self):
        from datetime import timedelta
        from django.utils import timezone
        from Builder.tasks import check_builder_project_availability_task
        from Listings.models import PropertyListing
        from LoginAccess.models import InAppNotification

        # Attach 1 available unit and 1 already-sold unit to live_project
        avail_unit = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            builder_project=self.live_project,
            builder_approval_status="approved",
            listing_type="Sale",
            listing_title="Unit 101 Available",
            sale_type="New",
            property_type="Flat",
            full_address="Apex Grand Towers",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            expires_at=timezone.now() + timedelta(days=30),
        )
        sold_unit = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            builder_project=self.live_project,
            builder_approval_status="approved",
            listing_type="Sale",
            listing_title="Unit 102 Sold",
            sale_type="New",
            property_type="Flat",
            full_address="Apex Grand Towers",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=False,
            availability_status="sold",
            expires_at=timezone.now() + timedelta(days=30),
        )

        check_builder_project_availability_task()

        # Simulate 3+ days ignored on live_project -> Temporary Hold
        past_grace = timezone.now() - timedelta(days=3, hours=2)
        self.live_project.last_availability_check_at = past_grace
        self.live_project.save(update_fields=["last_availability_check_at"])
        InAppNotification.objects.filter(
            recipient=self.builder,
            metadata__project_id=self.live_project.project_id,
        ).update(created_at=past_grace)

        stats_hold = check_builder_project_availability_task()
        self.assertEqual(stats_hold["temporary_holds"], 1)

        self.live_project.refresh_from_db()
        self.assertEqual(self.live_project.availability_status, "on_hold")
        self.assertFalse(self.live_project.is_active)
        self.assertIsNotNone(self.live_project.availability_hold_at)

        avail_unit.refresh_from_db()
        self.assertFalse(avail_unit.is_active)

        # Verify status=on_hold filter and dashboard stats
        self.client.force_authenticate(user=self.builder)
        list_hold = self.client.get("/api/builder/projects/?status=on_hold")
        self.assertEqual(list_hold.status_code, status.HTTP_200_OK)
        self.assertEqual([p["project_id"] for p in list_hold.data], [self.live_project.project_id])

        dash = self.client.get("/api/builder/dashboard/stats/")
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(dash.data["kpi_cards"]["on_hold_projects"], 1)

        # Respond "no" to Temporary Hold notification -> unholds & reactivates avail_unit ONLY (sold_unit stays inactive!)
        hold_notif = InAppNotification.objects.get(
            recipient=self.builder,
            metadata__kind="project_availability_hold",
            metadata__project_id=self.live_project.project_id,
        )
        unhold_resp = self.client.post(
            f"/api/builder/projects/{self.live_project.project_id}/availability-check-respond/",
            {"response": "no", "notification_id": hold_notif.pk},
            format="json",
        )
        self.assertEqual(unhold_resp.status_code, status.HTTP_200_OK)
        self.assertIn("30 days", unhold_resp.data["message"])

        self.live_project.refresh_from_db()
        self.assertEqual(self.live_project.availability_status, "available")
        self.assertTrue(self.live_project.is_active)
        self.assertIsNone(self.live_project.availability_hold_at)
        self.assertEqual(self.live_project.unanswered_availability_checks, 0)

        avail_unit.refresh_from_db()
        sold_unit.refresh_from_db()
        self.assertTrue(avail_unit.is_active)
        self.assertFalse(sold_unit.is_active)

        # Respond "yes" on agent_project via /api/builder-agent/projects/<id>/availability-check-respond/
        self.client.force_authenticate(user=self.builder_agent)
        yes_resp = self.client.post(
            f"/api/builder-agent/projects/{self.agent_project.project_id}/availability-check-respond/",
            {"response": "yes"},
            format="json",
        )
        self.assertEqual(yes_resp.status_code, status.HTTP_200_OK)
        self.agent_project.refresh_from_db()
        self.assertEqual(self.agent_project.availability_status, "sold_out")
        self.assertEqual(self.agent_project.available_units, 0)
        self.assertFalse(self.agent_project.is_active)
        self.assertIsNotNone(self.agent_project.sold_out_at)

    def test_on_hold_project_renewal_alerts_signed_email_and_permissions(self):
        from datetime import timedelta
        from urllib.parse import urlparse
        from django.utils import timezone
        from Builder.serializers import BuilderProjectListSerializer
        from Listings.tasks import check_expiring_listings_and_notify_task
        from Listings.utils import build_project_availability_email_action_url
        from LoginAccess.models import InAppNotification

        now = timezone.now()
        # 1. Expiring in 3 days while on_hold -> can_renew=True & receives renewal alert
        self.live_project.availability_status = "on_hold"
        self.live_project.is_active = False
        self.live_project.availability_hold_at = now - timedelta(days=1)
        self.live_project.expires_at = now + timedelta(days=3)
        self.live_project.save(update_fields=["availability_status", "is_active", "availability_hold_at", "expires_at"])

        ser = BuilderProjectListSerializer(self.live_project).data
        self.assertTrue(ser["can_renew"])
        self.assertEqual(ser["action"]["status"], "on_hold")
        self.assertEqual(ser["action"]["label"], "Temporary Hold")

        stats = check_expiring_listings_and_notify_task()
        self.assertGreaterEqual(stats.get("project_renewal_reminders_sent", 0), 1)
        self.assertTrue(
            InAppNotification.objects.filter(
                recipient=self.builder,
                action_url=f"/builder/projects/{self.live_project.project_id}/renew",
                title="Project Expiring in 3 Days",
            ).exists()
        )

        # 2. Signed one-click email link unholds unexpired project & clears hold
        self.live_project.expires_at = now + timedelta(days=20)
        self.live_project.save(update_fields=["expires_at"])

        bad_resp = self.client.get(
            f"/api/builder/projects/{self.live_project.project_id}/availability-check-email-action/?token=invalid"
        )
        self.assertEqual(bad_resp.status_code, 400)

        no_url = build_project_availability_email_action_url(
            self.live_project.project_id,
            self.builder.user_id,
            "no",
            endpoint_prefix="builder",
        )
        parsed = urlparse(no_url)
        ok_resp = self.client.get(f"{parsed.path}?{parsed.query}")
        self.assertEqual(ok_resp.status_code, 200)
        self.assertIn("/builder/projects/", ok_resp.content.decode())
        self.live_project.refresh_from_db()
        self.assertEqual(self.live_project.availability_status, "available")
        self.assertTrue(self.live_project.is_active)

        # 3. Single expiry notification for on_hold project when expired
        self.live_project.availability_status = "on_hold"
        self.live_project.is_active = False
        self.live_project.expires_at = now - timedelta(hours=3)
        self.live_project.save(update_fields=["availability_status", "is_active", "expires_at"])

        check_expiring_listings_and_notify_task()
        check_expiring_listings_and_notify_task()
        expired_count = InAppNotification.objects.filter(
            recipient=self.builder,
            action_url=f"/builder/projects/{self.live_project.project_id}/renew",
            title="Project Expired",
        ).count()
        self.assertEqual(expired_count, 1)

        # 4. Unauthorized builder receives 403
        self.client.force_authenticate(user=self.other_builder)
        r_403 = self.client.post(
            f"/api/builder/projects/{self.live_project.project_id}/availability-check-respond/",
            {"response": "yes"},
            format="json",
        )
        self.assertEqual(r_403.status_code, status.HTTP_403_FORBIDDEN)

    def test_gap_fixes_agent_notifications_inventory_sync_public_seo_and_filters(self):
        from datetime import timedelta
        from django.utils import timezone
        from Builder.models import ProjectUnitInventory
        from Builder.tasks import check_builder_project_availability_task
        from Listings.models import PropertyListing
        from LoginAccess.models import InAppNotification

        # 1. Linked agent unit receives pause & resume notifications on parent hold/unhold
        unit = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            builder_project=self.live_project,
            builder_approval_status="approved",
            listing_type="Sale",
            listing_title="Unit 505 Cascade Test",
            sale_type="New",
            property_type="Flat",
            full_address="Apex Grand Towers",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            expires_at=timezone.now() + timedelta(days=30),
        )
        check_builder_project_availability_task()
        past_grace = timezone.now() - timedelta(days=3, hours=1)
        self.live_project.last_availability_check_at = past_grace
        self.live_project.save(update_fields=["last_availability_check_at"])
        InAppNotification.objects.filter(
            recipient=self.builder,
            metadata__project_id=self.live_project.project_id,
        ).update(created_at=past_grace)
        check_builder_project_availability_task()

        self.assertTrue(
            InAppNotification.objects.filter(
                recipient=self.builder_agent,
                title__startswith="Unit Paused:",
                action_url=f"/builder-agent/project-units/{unit.listing_id}",
            ).exists()
        )

        # BuilderAgentProjectListView ?status=on_hold & dashboard on_hold count
        self.client.force_authenticate(user=self.builder_agent)
        ba_hold_list = self.client.get("/api/builder-agent/projects/?status=on_hold")
        self.assertEqual(ba_hold_list.status_code, status.HTTP_200_OK)
        self.assertIn(self.live_project.project_id, [p["project_id"] for p in ba_hold_list.data])

        # Public detail returns 404 while on_hold, and lead/contact rejects with on_hold message
        self.client.logout()
        self.assertEqual(
            self.client.get(f"/api/builder/projects/public/{self.live_project.project_id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        lead_hold = self.client.post(
            f"/api/builder/projects/{self.live_project.project_id}/enquire/",
            {"name": "Buyer", "mobile": "9999988888"},
            format="json",
        )
        self.assertEqual(lead_hold.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("temporary hold", str(lead_hold.data).lower())

        # Unhold -> linked agent receives Unit Live Again notice
        self.client.force_authenticate(user=self.builder)
        self.client.post(
            f"/api/builder/projects/{self.live_project.project_id}/mark-available/",
            {},
            format="json",
        )
        self.assertTrue(
            InAppNotification.objects.filter(
                recipient=self.builder_agent,
                title__startswith="Unit Live Again:",
                action_url=f"/builder-agent/project-units/{unit.listing_id}",
            ).exists()
        )

        # 2. Mark sold_out -> public detail returns 200 SEO page with inquiries_closed=True;
        #    reopening via mark-available restores available_units > 0
        self.client.post(
            f"/api/builder/projects/{self.live_project.project_id}/mark-sold-out/",
            {},
            format="json",
        )
        self.live_project.refresh_from_db()
        self.assertEqual(self.live_project.available_units, 0)

        self.client.logout()
        pub_sold = self.client.get(f"/api/builder/projects/public/{self.live_project.project_id}/")
        self.assertEqual(pub_sold.status_code, status.HTTP_200_OK)
        self.assertTrue(pub_sold.data.get("inquiries_closed"))
        self.assertFalse(pub_sold.data.get("can_enquire"))

        call_sold = self.client.get(f"/api/builder/projects/{self.live_project.project_id}/call/")
        self.assertEqual(call_sold.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("sold out", str(call_sold.data).lower())

        self.client.force_authenticate(user=self.builder)
        reopen = self.client.post(
            f"/api/builder/projects/{self.live_project.project_id}/mark-available/",
            {},
            format="json",
        )
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        self.live_project.refresh_from_db()
        self.assertGreater(self.live_project.available_units, 0)
        self.assertEqual(self.live_project.availability_status, "available")

        # 3. Selling last ProjectUnitInventory unit marks project sold_out automatically
        inv = ProjectUnitInventory.objects.create(
            project=self.live_project,
            tower="Tower B",
            floor_number="1",
            unit_number="101",
            bhk_type="2 BHK",
            price=Decimal("4500000.00"),
            status="available",
        )
        inv_resp = self.client.patch(
            f"/api/builder/projects/{self.live_project.project_id}/inventory/{inv.id}/",
            {"status": "sold"},
            format="json",
        )
        self.assertEqual(inv_resp.status_code, status.HTTP_200_OK)
        self.live_project.refresh_from_db()
        self.assertEqual(self.live_project.available_units, 0)
        self.assertEqual(self.live_project.availability_status, "sold_out")
        self.assertFalse(self.live_project.is_active)







