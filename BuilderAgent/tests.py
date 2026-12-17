from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from Listings.models import PropertyListing
from Builder.models import BuilderProject, BuilderLead
from LoginAccess.models import Admin, UserRoles
from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus


class BuilderAgentTwoDistinctApisTests(APITestCase):
    def setUp(self):
        # 1. Builder Agent / Independent Broker
        self.builder_agent = Admin.objects.create(
            user_id="BA882001",
            name="Rajesh Commercial Broker",
            email="rajesh.broker@example.com",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.builder_agent.set_password("pass1234")
        self.builder_agent.save()

        # 2. City Nest Field Agent (Field Inspector)
        self.field_agent = Admin.objects.create(
            user_id="CNA882002",
            name="Vikram Inspector",
            email="vikram.inspector@citynest.test",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.field_agent.set_password("pass1234")
        self.field_agent.save()

        # 3. Create Subscription Plan for Agent
        self.agent_plan = SubscriptionPlan.objects.create(
            name="Agent Commercial Dual Plan",
            role_type="AGENT",
            plan_type="SUBSCRIPTION",
            price=Decimal("1999.00"),
            duration_days=30,
            max_listings=10,
            is_active=True,
        )

        # Assign active subscription to builder_agent
        self.sub = UserSubscription.objects.create(
            user=self.builder_agent,
            plan=self.agent_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        # 4. Platform Admin
        self.admin = Admin.objects.create(
            user_id="ADM990001",
            name="Super Admin",
            email="admin@citynest.test",
            role=UserRoles.ADMIN,
            is_active=True,
            is_superuser=True,
        )
        self.admin.set_password("pass1234")
        self.admin.save()

        # 5. Builder Agent without active subscription
        self.new_agent = Admin.objects.create(
            user_id="BA882003",
            name="Priya Independent Broker",
            email="priya.broker@example.com",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.new_agent.set_password("pass1234")
        self.new_agent.save()

    # =========================================================================
    # 1. BUILDER AGENT ACCESS TESTS (/api/builder-agent/)
    # =========================================================================

    def test_builder_agent_check_subscription_and_eligibility(self):
        """Builder Agent can query eligibility and see remaining property and project quota."""
        self.client.force_authenticate(user=self.builder_agent)

        res = self.client.get("/api/builder-agent/check-subscription/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("success"))
        self.assertTrue(res.data.get("can_post_property"))
        self.assertTrue(res.data.get("can_post_project"))
        self.assertEqual(res.data["property_quota"]["max_allowed"], 10)
        self.assertEqual(res.data["property_quota"]["remaining"], 10)
        self.assertEqual(res.data["project_quota"]["max_allowed"], 10)
        self.assertEqual(res.data["project_quota"]["remaining"], 10)

    def test_builder_agent_property_crud_lifecycle(self):
        """Builder Agent can create, filter, view, patch, and delete properties via /api/builder-agent/properties/."""
        self.client.force_authenticate(user=self.builder_agent)

        # 1. POST Property
        payload = {
            "listing_type": "Sale",
            "listing_title": "Bandra Luxury 3BHK Apartment",
            "property_type": "Flat",
            "full_address": "Linking Road, Bandra West",
            "city": "Mumbai",
            "expected_price": "25000000",
            "ownership_type": "Freehold",
            "selected_plan_id": self.agent_plan.id,
        }
        res_post = self.client.post("/api/builder-agent/properties/", payload, format="multipart")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        listing_data = res_post.data.get("listing") or res_post.data
        listing_id = listing_data["listing_id"]
        self.assertTrue(listing_id.startswith("LST"))

        # 2. GET Properties list
        res_list = self.client.get("/api/builder-agent/properties/")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_list.data), 1)
        self.assertEqual(res_list.data[0]["listing_id"], listing_id)

        # 3. GET with filter ?status=pending (newly posted non-admin property is pending moderation)
        res_filter = self.client.get("/api/builder-agent/properties/?status=pending")
        self.assertEqual(res_filter.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_filter.data), 1)

        # 4. PATCH Property
        patch_payload = {"listing_title": "Bandra Ultra-Luxury 3BHK Apartment"}
        res_patch = self.client.patch(f"/api/builder-agent/properties/{listing_id}/", patch_payload)
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(res_patch.data["listing_title"], "Bandra Ultra-Luxury 3BHK Apartment")

        # 5. DELETE Property
        res_del = self.client.delete(f"/api/builder-agent/properties/{listing_id}/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        self.assertEqual(PropertyListing.objects.filter(listing_id=listing_id).count(), 0)

    def test_builder_agent_project_crud_lifecycle(self):
        """Builder Agent can create, list, patch, and delete master projects via /api/builder-agent/projects/."""
        self.client.force_authenticate(user=self.builder_agent)

        # 1. POST Project
        payload = {
            "project_name": "Godrej Horizon Towers",
            "project_type": "Residential",
            "city": "Mumbai",
            "locality": "Wadala",
            "full_address": "Rafi Ahmed Kidwai Marg, Wadala",
            "status": "Under Construction",
            "rera_number": "P51900034567",
            "rera_status": "APPROVED",
            "selected_plan_id": self.agent_plan.id,
        }
        res_post = self.client.post("/api/builder-agent/projects/", payload, format="multipart")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        proj_data = res_post.data.get("data") or res_post.data.get("project") or res_post.data
        project_id = proj_data["project_id"]
        self.assertTrue(project_id.startswith("PRJ"))

        # 2. GET Projects list
        res_list = self.client.get("/api/builder-agent/projects/")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_list.data), 1)
        self.assertEqual(res_list.data[0]["project_id"], project_id)

        # 3. PATCH Project
        patch_payload = {"description": "Premier luxury high-rise development with sea views"}
        res_patch = self.client.patch(f"/api/builder-agent/projects/{project_id}/", patch_payload)
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)

        # 4. DELETE Project
        res_del = self.client.delete(f"/api/builder-agent/projects/{project_id}/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        self.assertEqual(BuilderProject.objects.filter(project_id=project_id).count(), 0)

    def test_builder_agent_dashboard_metrics(self):
        """Builder Agent dashboard provides aggregated metrics and recent listings."""
        self.client.force_authenticate(user=self.builder_agent)

        # Create 1 property and 1 project
        prop = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            listing_type="Sale",
            listing_title="Bandra 2BHK",
            property_type="Flat",
            full_address="Pali Hill, Bandra",
            city="Mumbai",
            is_active=True,
            moderation_status="approved",
        )
        proj = BuilderProject.objects.create(
            builder=self.builder_agent,
            project_name="Pali Heights",
            city="Mumbai",
            locality="Pali Hill",
            full_address="Pali Hill",
            is_active=True,
            moderation_status="approved",
        )

        res = self.client.get("/api/builder-agent/dashboard/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["metrics"]["properties"]["total"], 1)
        self.assertEqual(res.data["metrics"]["properties"]["active"], 1)
        self.assertEqual(res.data["metrics"]["projects"]["total"], 1)
        self.assertEqual(res.data["metrics"]["projects"]["active"], 1)
        self.assertEqual(len(res.data["recent_properties"]), 1)
        self.assertEqual(len(res.data["recent_projects"]), 1)

    # =========================================================================
    # 2. ROLE ISOLATION & BOUNDARY TESTS
    # =========================================================================

    def test_citynest_agent_strictly_forbidden_from_builder_agent_api(self):
        """City Nest Field Agent cannot access any /api/builder-agent/ endpoints."""
        self.client.force_authenticate(user=self.field_agent)

        # Properties
        res1 = self.client.get("/api/builder-agent/properties/")
        self.assertEqual(res1.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("City Nest Field Agents are inspection officers", res1.data.get("detail", ""))

        res2 = self.client.post("/api/builder-agent/properties/", {"listing_title": "Test"})
        self.assertEqual(res2.status_code, status.HTTP_403_FORBIDDEN)

        # Projects
        res3 = self.client.get("/api/builder-agent/projects/")
        self.assertEqual(res3.status_code, status.HTTP_403_FORBIDDEN)

        res4 = self.client.post("/api/builder-agent/projects/", {"project_name": "Test"})
        self.assertEqual(res4.status_code, status.HTTP_403_FORBIDDEN)

        # Dashboard & Subscription
        res5 = self.client.get("/api/builder-agent/dashboard/")
        self.assertEqual(res5.status_code, status.HTTP_403_FORBIDDEN)

        res6 = self.client.get("/api/builder-agent/check-subscription/")
        self.assertEqual(res6.status_code, status.HTTP_403_FORBIDDEN)

    def test_citynest_agent_cannot_post_master_projects(self):
        """City Nest Field Agent cannot post projects via POST /api/builder/projects/."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.post("/api/builder/projects/", {
            "project_name": "Unauthorized Project",
            "city": "Mumbai",
            "full_address": "Test",
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("Only builders, agents, and admins can post projects", res.data.get("detail", ""))

        res_elig = self.client.get("/api/builder/check-subscription/")
        self.assertEqual(res_elig.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("City Nest Field Agents are inspection officers", res_elig.data.get("detail", ""))

    def test_builder_agent_cannot_access_field_agent_portal(self):
        """Builder Agent cannot access /api/agent/properties/ inspection checklist."""
        self.client.force_authenticate(user=self.builder_agent)

        res = self.client.get("/api/agent/properties/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("Permission denied", res.data.get("detail", ""))

    def test_unauthenticated_requests_rejected(self):
        """Unauthenticated requests to /api/builder-agent/ receive 401 or 403."""
        res_prop = self.client.get("/api/builder-agent/properties/")
        self.assertEqual(res_prop.status_code, status.HTTP_401_UNAUTHORIZED)

        res_proj = self.client.get("/api/builder-agent/projects/")
        self.assertEqual(res_proj.status_code, status.HTTP_401_UNAUTHORIZED)

    # =========================================================================
    # 3. BUILDER AGENT LISTING LIFECYCLE TESTS
    # =========================================================================

    def test_builder_agent_cannot_request_verified_tag_on_property(self):
        """Enforces request_verified_tag=False on property creation by Builder Agent, and admin cannot generate verif payment link."""
        self.client.force_authenticate(user=self.builder_agent)

        payload = {
            "listing_type": "Sale",
            "listing_title": "Bandra Luxury Apartment With Tag Attempt",
            "property_type": "Flat",
            "full_address": "Pali Naka, Bandra West",
            "city": "Mumbai",
            "expected_price": "18000000",
            "ownership_type": "Freehold",
            "request_verified_tag": True,
            "request_verification": True,
        }
        res = self.client.post("/api/builder-agent/properties/", payload, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        listing_id = res.data.get("listing", {}).get("listing_id") or res.data.get("listing_id")
        listing = PropertyListing.objects.get(listing_id=listing_id)

        # Verified Tag MUST be False, verification_fee_amount must be 0.00
        self.assertFalse(listing.request_verified_tag)
        self.assertEqual(listing.verification_status, "unverified")
        self.assertFalse(listing.verification_fee_paid)
        self.assertEqual(listing.verification_fee_amount, Decimal("0.00"))

        # Admin attempting to generate a physical verification payment link must be rejected
        self.client.force_authenticate(user=self.admin)
        res_link = self.client.post(
            f"/api/listings/admin/properties/{listing_id}/generate-verification-payment/",
            {"amount": 999.00},
            format="json",
        )
        self.assertEqual(res_link.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("not applicable for Builder or Builder Agent", str(res_link.data))

    def test_builder_agent_property_post_approval_quota_activation_workflow(self):
        """Builder Agent listing approved by admin moves to CHOOSE_PLAN and activates with quota (₹0)."""
        self.client.force_authenticate(user=self.new_agent)

        # 1. Create property without upfront quota
        payload = {
            "listing_type": "Sale",
            "listing_title": "Andheri Modern Office Space",
            "property_type": "Commercial",
            "full_address": "Chakala, Andheri East",
            "city": "Mumbai",
            "expected_price": "12000000",
            "ownership_type": "Freehold",
        }
        res_post = self.client.post("/api/builder-agent/properties/", payload, format="multipart")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        listing_id = res_post.data.get("listing", {}).get("listing_id") or res_post.data.get("listing_id")

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertEqual(listing.moderation_status, "pending")
        self.assertFalse(listing.is_active)
        self.assertTrue(listing.requires_payment)

        # 2. Admin approves listing -> remains inactive pending plan activation
        self.client.force_authenticate(user=self.admin)
        res_approve = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(res_approve.status_code, status.HTTP_200_OK)

        # 3. Agent views detail: action_section is CHOOSE_PLAN
        self.client.force_authenticate(user=self.new_agent)
        res_detail = self.client.get(f"/api/builder-agent/properties/{listing_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        action_sec = res_detail.data.get("action_section", {})
        self.assertEqual(action_sec.get("type"), "CHOOSE_PLAN")
        self.assertTrue(action_sec.get("can_activate_plan"))

        # Agent now acquires subscription quota
        UserSubscription.objects.create(
            user=self.new_agent,
            plan=self.agent_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        # 4. Agent activates using active dual quota via dedicated endpoint
        res_act = self.client.post(
            f"/api/builder-agent/properties/{listing_id}/activate-plan/",
            {"use_quota": True},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertTrue(listing.is_active)
        self.assertIn(listing.payment_status, ["paid", "not_required"])
        self.assertFalse(listing.requires_payment)

    def test_builder_agent_property_post_approval_paid_plan_checkout(self):
        """Builder Agent without active subscription activates approved listing via Razorpay payment."""
        self.client.force_authenticate(user=self.new_agent)

        # 1. Create property without subscription
        payload = {
            "listing_type": "Rent",
            "listing_title": "Powai Lake View 2BHK",
            "property_type": "Flat",
            "full_address": "Hiranandani Gardens, Powai",
            "city": "Mumbai",
            "expected_rent": "65000",
            "ownership_type": "Freehold",
        }
        res_post = self.client.post("/api/builder-agent/properties/", payload, format="multipart")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        listing_id = res_post.data.get("listing", {}).get("listing_id") or res_post.data.get("listing_id")

        # 2. Admin approves
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )

        # 3. Agent activates with paid plan ID -> payment required
        self.client.force_authenticate(user=self.new_agent)
        res_act = self.client.post(
            f"/api/builder-agent/properties/{listing_id}/activate-plan/",
            {"plan_id": self.agent_plan.id, "use_quota": False},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        self.assertEqual(res_act.data.get("status"), "payment_required")
        order_id = res_act.data.get("razorpay_order_id")
        self.assertTrue(bool(order_id))

        # 4. Agent verifies payment via dedicated endpoint
        res_verif = self.client.post(
            f"/api/builder-agent/properties/{listing_id}/verify-plan-payment/",
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": "pay_mock_agent_123456",
                "razorpay_signature": "mock_sig_ok",
            },
            format="json",
        )
        self.assertEqual(res_verif.status_code, status.HTTP_200_OK)
        self.assertEqual(res_verif.data.get("status"), "published")

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.payment_status, "paid")

    def test_builder_agent_property_revision_and_resubmit(self):
        """Admin requests revision; Agent edits and resubmits via dedicated resubmit endpoint."""
        self.client.force_authenticate(user=self.builder_agent)

        # 1. Create property
        payload = {
            "listing_type": "Sale",
            "listing_title": "Dadar Commercial Shop",
            "property_type": "Commercial",
            "full_address": "Dadar TT Circle",
            "city": "Mumbai",
            "expected_price": "9000000",
            "ownership_type": "Freehold",
        }
        res_post = self.client.post("/api/builder-agent/properties/", payload, format="multipart")
        listing_id = res_post.data.get("listing", {}).get("listing_id") or res_post.data.get("listing_id")

        # 2. Admin requests revision
        self.client.force_authenticate(user=self.admin)
        res_rev = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {
                "moderation_status": "needs_revision",
                "admin_message": "Please update accurate carpet area and shop floor number.",
                "admin_feedback": {"carpet_area": "Missing area certificate"},
            },
            format="json",
        )
        self.assertEqual(res_rev.status_code, status.HTTP_200_OK)

        # 3. Agent views detail: action_section is REVISION_REQUESTED
        self.client.force_authenticate(user=self.builder_agent)
        res_detail = self.client.get(f"/api/builder-agent/properties/{listing_id}/")
        self.assertEqual(res_detail.data["action_section"]["type"], "REVISION_REQUESTED")
        self.assertTrue(res_detail.data["action_section"]["can_edit"])
        self.assertTrue(res_detail.data["action_section"]["can_resubmit"])

        # 4. Agent edits property
        self.client.patch(
            f"/api/builder-agent/properties/{listing_id}/",
            {"description": "Updated shop specifications and carpet area"},
            format="json",
        )

        # 5. Agent resubmits via dedicated endpoint
        res_resub = self.client.post(f"/api/builder-agent/properties/{listing_id}/resubmit/")
        self.assertEqual(res_resub.status_code, status.HTTP_200_OK)

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertEqual(listing.moderation_status, "pending")
        self.assertFalse(listing.is_active)
        self.assertIsNotNone(listing.resubmitted_at)

    def test_builder_agent_property_approach_b_field_locking(self):
        """Approved property locks core identity fields but allows operational fields (price, description) without unpublishing."""
        self.client.force_authenticate(user=self.builder_agent)

        prop = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            listing_type="Sale",
            listing_title="Colaba Sea Face 3BHK",
            property_type="Flat",
            full_address="Cuffe Parade",
            city="Mumbai",
            locality="Cuffe Parade",
            carpet_area=1800,
            property_price=45000000,
            is_active=True,
            moderation_status="approved",
        )

        # Attempt to modify locked core identity field (e.g. city) -> rejected
        res_lock1 = self.client.patch(
            f"/api/builder-agent/properties/{prop.listing_id}/",
            {"city": "Pune"},
            format="json",
        )
        self.assertEqual(res_lock1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Approved listings cannot be modified directly", str(res_lock1.data))

        # Attempt to modify locked core identity field (e.g. property_type) -> rejected
        res_lock2 = self.client.patch(
            f"/api/builder-agent/properties/{prop.listing_id}/",
            {"property_type": "Villa"},
            format="json",
        )
        self.assertEqual(res_lock2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Approved listings cannot be modified directly", str(res_lock2.data))

        # Operational updates (e.g. expected_price, description) -> allowed!
        res_oper = self.client.patch(
            f"/api/builder-agent/properties/{prop.listing_id}/",
            {
                "expected_price": "42000000",
                "description": "Price revised for quick sale, sea-facing balcony",
            },
            format="json",
        )
        self.assertEqual(res_oper.status_code, status.HTTP_200_OK)
        prop.refresh_from_db()
        self.assertEqual(Decimal(str(prop.property_price)), Decimal("42000000"))
        self.assertTrue(prop.is_active)

    def test_builder_agent_property_renewal_workflow(self):
        """Builder Agent can renew active/expiring property via dedicated renew endpoint."""
        self.client.force_authenticate(user=self.builder_agent)

        prop = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            listing_type="Sale",
            listing_title="Juhu Beach Villa",
            property_type="Villa",
            full_address="Juhu Tara Road",
            city="Mumbai",
            is_active=True,
            moderation_status="approved",
            selected_plan=self.agent_plan,
            user_subscription=self.sub,
        )

        res_renew = self.client.post(
            f"/api/builder-agent/properties/{prop.listing_id}/renew/",
            {"use_quota": True},
            format="json",
        )
        self.assertEqual(res_renew.status_code, status.HTTP_200_OK)
        prop.refresh_from_db()
        self.assertTrue(prop.is_active)
        self.assertIsNotNone(prop.expires_at)

    def test_builder_agent_master_project_lifecycle_workflow(self):
        """Complete master project lifecycle: creation, revision, resubmit, approval extension, quota activation, Approach B, renewal."""
        self.client.force_authenticate(user=self.new_agent)

        # 1. Agent creates project without upfront quota
        payload = {
            "project_name": "Lodha Park Royale",
            "project_type": "Residential",
            "city": "Mumbai",
            "locality": "Worli",
            "full_address": "Pandurang Budhkar Marg, Worli",
            "status": "New Launch",
            "rera_number": "P51900099887",
            "rera_status": "APPROVED",
        }
        res_post = self.client.post("/api/builder-agent/projects/", payload, format="multipart")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        proj_id = res_post.data.get("data", {}).get("project_id") or res_post.data.get("project_id")
        project = BuilderProject.objects.get(project_id=proj_id)

        # Verified Tag is not applicable / default False
        self.assertFalse(project.request_verified_tag)
        self.assertTrue(project.requires_payment)
        self.assertFalse(project.is_active)

        # 2. Admin requests revision
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/builder/admin/projects/{proj_id}/status/",
            {"moderation_status": "needs_revision", "admin_message": "Please attach RERA brochure"},
            format="json",
        )

        # 3. Agent resubmits via dedicated endpoint
        self.client.force_authenticate(user=self.new_agent)
        res_resub = self.client.post(
            f"/api/builder-agent/projects/{proj_id}/resubmit/",
            {"description": "Attached brochure details"},
            format="json",
        )
        self.assertEqual(res_resub.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertEqual(project.moderation_status, "pending")

        # 4. Admin approves
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/builder/admin/projects/{proj_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )

        # 5. Agent extends approval validity via dedicated endpoint
        self.client.force_authenticate(user=self.new_agent)
        res_ext = self.client.post(f"/api/builder-agent/projects/{proj_id}/extend-approval/")
        self.assertEqual(res_ext.status_code, status.HTTP_200_OK)

        # Agent acquires subscription quota post-approval
        UserSubscription.objects.create(
            user=self.new_agent,
            plan=self.agent_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        # 6. Agent activates project using dual quota
        res_act = self.client.post(
            f"/api/builder-agent/projects/{proj_id}/activate-plan/",
            {"use_quota": True},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertTrue(project.is_active)
        self.assertEqual(project.payment_status, "quota_assigned")

        # 7. Approach B on approved project: core fields locked, operational fields allowed
        res_lock = self.client.patch(
            f"/api/builder-agent/projects/{proj_id}/",
            {"project_name": "Tampered Name", "rera_number": "P51999999999"},
            format="json",
        )
        self.assertEqual(res_lock.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Approved projects cannot be modified directly", str(res_lock.data))

        res_oper = self.client.patch(
            f"/api/builder-agent/projects/{proj_id}/",
            {"description": "Updated master project description with club house specs"},
            format="json",
        )
        self.assertEqual(res_oper.status_code, status.HTTP_200_OK)

        # 8. Project Renewal via dedicated endpoint: outside 7-day window returns 400
        res_blocked = self.client.post(
            f"/api/builder-agent/projects/{proj_id}/renew/",
            {"use_quota": True},
            format="json",
        )
        self.assertEqual(res_blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("within 7 days", res_blocked.data["detail"])

        # When expiring within 7 days, renewal succeeds via pooled quota
        from django.utils import timezone
        from datetime import timedelta
        project.expires_at = timezone.now() + timedelta(days=4)
        project.save(update_fields=["expires_at"])

        res_renew = self.client.post(
            f"/api/builder-agent/projects/{proj_id}/renew/",
            {"use_quota": True},
            format="json",
        )
        self.assertEqual(res_renew.status_code, status.HTTP_200_OK)

    def test_builder_agent_creation_without_upfront_subscription(self):
        """Verified Builder Agent without active subscription can draft and submit listings without 402."""
        self.client.force_authenticate(user=self.new_agent)

        res_elig = self.client.get("/api/builder-agent/check-subscription/")
        self.assertEqual(res_elig.status_code, status.HTTP_200_OK)
        self.assertTrue(res_elig.data["can_post_property"])
        self.assertTrue(res_elig.data["can_post_project"])
        self.assertFalse(res_elig.data["can_activate_property"])
        self.assertFalse(res_elig.data["can_activate_project"])

        payload = {
            "listing_type": "Sale",
            "listing_title": "Chembur 1BHK Starter Home",
            "property_type": "Flat",
            "full_address": "Sion Trombay Road",
            "city": "Mumbai",
            "expected_price": "8500000",
            "ownership_type": "Freehold",
        }
        res_prop = self.client.post("/api/builder-agent/properties/", payload, format="multipart")
        self.assertEqual(res_prop.status_code, status.HTTP_201_CREATED)
        listing_id = res_prop.data.get("listing", {}).get("listing_id") or res_prop.data.get("listing_id")
        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertEqual(listing.moderation_status, "pending")
        self.assertTrue(listing.requires_payment)

    def test_builder_agent_quota_pooling(self):
        """Builder Agent subscription quota pools both property listings and master projects."""
        from Subscriptions.services import get_user_remaining_listing_slots, get_builder_remaining_project_slots
        from Subscriptions.models import PlanRole, PlanType
        # Create an active subscription with max_listings = 2
        two_slot_plan = SubscriptionPlan.objects.create(
            name="Commercial Agent Starter",
            role_type=PlanRole.AGENT,
            plan_type=PlanType.SUBSCRIPTION,
            price=2999.00,
            duration_days=30,
            max_listings=2,
            is_active=True,
        )
        sub = UserSubscription.objects.create(
            user=self.builder_agent,
            plan=two_slot_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        quota_prop = get_user_remaining_listing_slots(self.builder_agent)
        quota_proj = get_builder_remaining_project_slots(self.builder_agent)
        self.assertEqual(quota_prop["slots_remaining"], 2)
        self.assertEqual(quota_proj["slots_remaining"], 2)

        # 1. Activate 1 property under this subscription
        prop = PropertyListing.objects.create(
            listing_id="BA-PROP-001",
            user=self.builder_agent.user_id,
            listing_title="Commercial Office",
            moderation_status="approved",
            requires_payment=True,
            user_subscription=sub,
            is_active=True,
        )

        quota_after_prop = get_user_remaining_listing_slots(self.builder_agent)
        self.assertEqual(quota_after_prop["slots_remaining"], 1)
        quota_proj_after_prop = get_builder_remaining_project_slots(self.builder_agent)
        self.assertEqual(quota_proj_after_prop["slots_remaining"], 1)

        # 2. Activate 1 project under this subscription
        proj = BuilderProject.objects.create(
            project_id="BA-PROJ-001",
            builder=self.builder_agent,
            project_name="Commercial Complex",
            moderation_status="approved",
            requires_payment=True,
            user_subscription=sub,
            is_active=True,
        )

        quota_final_prop = get_user_remaining_listing_slots(self.builder_agent)
        quota_final_proj = get_builder_remaining_project_slots(self.builder_agent)
        self.assertEqual(quota_final_prop["slots_remaining"], 0)
        self.assertEqual(quota_final_proj["slots_remaining"], 0)
        self.assertFalse(quota_final_prop["has_quota"])
        self.assertFalse(quota_final_proj["has_quota"])

    def test_property_approval_extension_and_contextual_action_data(self):
        """Property approval validity extension resets validity window and updates action_data URLs."""
        from django.utils import timezone
        prop = PropertyListing.objects.create(
            listing_id="BA-PROP-EXT",
            user=self.builder_agent.user_id,
            listing_title="Expired Office Suite",
            moderation_status="approved",
            requires_payment=True,
            is_active=False,
            approved_at=timezone.now() - timezone.timedelta(days=20),  # Expired
        )
        self.client.force_authenticate(user=self.builder_agent)

        # Detail serializer returns APPROVAL_EXPIRED with extend_approval_url
        res_get = self.client.get(f"/api/builder-agent/properties/{prop.listing_id}/")
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        action_data = res_get.data.get("action") or res_get.data.get("action_section") or {}
        self.assertEqual(action_data.get("type"), "APPROVAL_EXPIRED")
        self.assertTrue(action_data.get("can_extend_approval"))
        self.assertIn("/api/builder-agent/properties/BA-PROP-EXT/extend-approval/", action_data.get("extend_approval_url"))

        # Self-service extension endpoint
        res_ext = self.client.post(f"/api/builder-agent/properties/{prop.listing_id}/extend-approval/")
        self.assertEqual(res_ext.status_code, status.HTTP_200_OK)
        self.assertEqual(res_ext.data.get("status"), "success")
        prop.refresh_from_db()
        self.assertTrue(timezone.now() - prop.approved_at < timezone.timedelta(minutes=1))

    def test_builder_agent_project_unit_and_inventory_endpoints(self):
        """Builder Agent can manage project unit configurations and inventory through dedicated endpoints."""
        proj = BuilderProject.objects.create(
            project_id="BA-PROJ-UNITS",
            builder=self.builder_agent,
            project_name="Apex Business Towers",
            moderation_status="pending",
        )
        self.client.force_authenticate(user=self.builder_agent)

        # 1. Create Unit Configuration
        res_unit = self.client.post(
            f"/api/builder-agent/projects/{proj.project_id}/units/",
            {
                "config_name": "Executive Office Suite",
                "bhk_type": "Commercial",
                "carpet_area": "1200 sq.ft",
                "super_builtup_area": "1500 sq.ft",
                "starting_price": "12500000.00",
            },
            format="json",
        )
        self.assertEqual(res_unit.status_code, status.HTTP_201_CREATED)
        config_id = res_unit.data["id"]

        # 2. Update Unit Configuration
        res_unit_up = self.client.patch(
            f"/api/builder-agent/projects/{proj.project_id}/units/{config_id}/",
            {"starting_price": "13000000.00"},
            format="json",
        )
        self.assertEqual(res_unit_up.status_code, status.HTTP_200_OK)
        self.assertEqual(str(res_unit_up.data["starting_price"]), "13000000.00")

        # 3. Create Unit Inventory
        res_inv = self.client.post(
            f"/api/builder-agent/projects/{proj.project_id}/inventory/",
            {
                "tower": "Tower A",
                "floor_number": "5",
                "unit_number": "501",
                "bhk_type": "Commercial",
                "price": "13000000.00",
                "status": "available",
            },
            format="json",
        )
        self.assertEqual(res_inv.status_code, status.HTTP_201_CREATED)
        unit_id = res_inv.data["id"]

        # 4. Mark unit sold via inventory detail
        res_inv_patch = self.client.patch(
            f"/api/builder-agent/projects/{proj.project_id}/inventory/{unit_id}/",
            {"status": "sold"},
            format="json",
        )
        self.assertEqual(res_inv_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(res_inv_patch.data["status"], "sold")

    def test_builder_agent_leads_crm_and_dashboard(self):
        """Unified leads endpoint aggregates enquiries from both property listings and master projects."""
        from Enquiry.models import Enquiry
        from Builder.models import BuilderLead

        prop = PropertyListing.objects.create(
            listing_id="BA-PROP-LEAD",
            user=self.builder_agent.user_id,
            listing_title="Retail Showroom",
            is_active=True,
        )
        proj = BuilderProject.objects.create(
            project_id="BA-PROJ-LEAD",
            builder=self.builder_agent,
            project_name="Metro Plaza",
            is_active=True,
        )

        # Create Property Enquiry
        Enquiry.objects.create(
            listing_id=prop.listing_id,
            name="Commercial Investor",
            mobile="9876543210",
            email="investor@retail.com",
            message="Interested in 2000 sq.ft showroom",
            status="new",
        )

        # Create Project Lead
        BuilderLead.objects.create(
            builder=self.builder_agent,
            project=proj,
            name="Retail Brand Owner",
            mobile="9123456789",
            email="brand@metro.com",
            message="Looking for ground floor anchor space",
            status="new",
        )

        self.client.force_authenticate(user=self.builder_agent)

        # 1. Fetch unified leads list
        res_leads = self.client.get("/api/builder-agent/leads/")
        self.assertEqual(res_leads.status_code, status.HTTP_200_OK)
        self.assertEqual(res_leads.data["count"], 2)
        lead_types = {lead["lead_type"] for lead in res_leads.data["leads"]}
        self.assertEqual(lead_types, {"PROPERTY", "PROJECT"})

        # 2. Patch a lead
        first_lead_id = res_leads.data["leads"][0]["id"]
        res_patch = self.client.patch(
            f"/api/builder-agent/leads/{first_lead_id}/",
            {"status": "contacted", "notes": "Called client, scheduled tour"},
            format="json",
        )
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(res_patch.data["status"], "contacted")

        # 3. Check dashboard leads metrics
        res_dash = self.client.get("/api/builder-agent/dashboard/")
        self.assertEqual(res_dash.status_code, status.HTTP_200_OK)
        leads_metrics = res_dash.data["metrics"]["leads"]
        self.assertEqual(leads_metrics["total"], 2)
        self.assertEqual(leads_metrics["property_leads"], 1)
        self.assertEqual(leads_metrics["project_leads"], 1)
        self.assertIn("recent_leads", res_dash.data)

    def test_builder_agent_public_broker_attribution(self):
        """Public project view correctly surfaces Builder Agent agency name, broker license, and channel partner label."""
        from LoginAccess.models import AgentProfile
        AgentProfile.objects.update_or_create(
            user=self.builder_agent,
            defaults={
                "agency_name": "Apex Commercial Realty",
                "license_number": "RERA-AGT-987654",
                "experience_years": 8,
            },
        )
        proj = BuilderProject.objects.create(
            project_id="BA-PROJ-ATTR",
            builder=self.builder_agent,
            project_name="Apex Gateway Tech Park",
            moderation_status="approved",
            is_active=True,
        )

        res_pub = self.client.get(f"/api/builder/projects/public/{proj.project_id}/")
        self.assertEqual(res_pub.status_code, status.HTTP_200_OK)
        self.assertEqual(res_pub.data.get("posted_by"), "BUILDER_AGENT")
        self.assertEqual(res_pub.data.get("posted_by_label"), "Builder Agent / Channel Partner")
        self.assertEqual(res_pub.data.get("broker_license"), "RERA-AGT-987654")
        self.assertEqual(res_pub.data.get("agency_name"), "Apex Commercial Realty")
        builder_prof = res_pub.data.get("builder_profile") or {}
        self.assertEqual(builder_prof.get("agency_name"), "Apex Commercial Realty")
        self.assertEqual(builder_prof.get("license_number"), "RERA-AGT-987654")

    def test_builder_agent_notifications_endpoints_and_routing(self):
        """Verifies Builder Agent notifications inbox, mark-read, dashboard integration, and contextualized routing."""
        from LoginAccess.models import InAppNotification, NotificationType
        from BuilderAgent.notifications.service import send_builder_agent_notification
        from BuilderAgent.notifications.payloads import (
            build_lead_notification_payload,
            build_moderation_notification_payload,
        )
        from Builder.notifications.payloads import (
            build_project_status_payload,
            build_new_builder_lead_payload,
        )

        self.client.force_authenticate(user=self.builder_agent)

        agent_project = BuilderProject.objects.create(
            project_id="BA-NOTIF-PROJ",
            builder=self.builder_agent,
            project_name="Metro View Tower",
            moderation_status="approved",
            is_active=True,
        )

        # 1. Verify helper payload routing
        mod_payload = build_moderation_notification_payload(
            agent_project, item_type="PROJECT", status="needs_revision", note="Update RERA document"
        )
        self.assertEqual(mod_payload["action_url"], f"/builder-agent/projects/{agent_project.project_id}/edit")

        proj_payload = build_project_status_payload(agent_project, status="approved")
        self.assertEqual(proj_payload["action_url"], f"/builder-agent/projects/{agent_project.project_id}")

        lead = BuilderLead.objects.create(
            project=agent_project,
            name="Rahul Roy",
            mobile="9876543210",
            message="Interested in 3 BHK",
        )
        lead_payload = build_new_builder_lead_payload(lead)
        self.assertEqual(lead_payload["action_url"], f"/builder-agent/leads/proj_{lead.id}")

        # Clear existing notifications from previous setup so we test exactly the dispatched items
        InAppNotification.objects.filter(recipient=self.builder_agent).delete()

        # 2. Dispatch in-app notifications
        send_builder_agent_notification(
            recipient=self.builder_agent,
            title="Project Approved!",
            message="Your project has been approved.",
            payload=proj_payload,
            notification_type=NotificationType.APPROVAL,
        )
        send_builder_agent_notification(
            recipient=self.builder_agent,
            title="New Lead!",
            message="Rahul Roy enquired for your project.",
            payload=lead_payload,
            notification_type=NotificationType.LEAD,
        )

        # 3. GET /api/builder-agent/notifications/
        res_list = self.client.get("/api/builder-agent/notifications/")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertTrue(res_list.data["success"])
        self.assertEqual(res_list.data["unread_count"], 2)
        self.assertEqual(len(res_list.data["notifications"]), 2)

        # 4. PATCH /api/builder-agent/notifications/<id>/read/
        notif_id = res_list.data["notifications"][0]["id"]
        res_read = self.client.patch(f"/api/builder-agent/notifications/{notif_id}/read/")
        self.assertEqual(res_read.status_code, status.HTTP_200_OK)
        self.assertTrue(res_read.data["notification"]["is_read"])
        self.assertEqual(res_read.data["unread_count"], 1)

        # 5. Check dashboard integration
        res_dash = self.client.get("/api/builder-agent/dashboard/")
        self.assertEqual(res_dash.status_code, status.HTTP_200_OK)
        notif_metrics = res_dash.data["metrics"]["notifications"]
        self.assertEqual(notif_metrics["unread"], 1)
        self.assertEqual(notif_metrics["total"], 2)
        self.assertGreaterEqual(len(res_dash.data["recent_notifications"]), 1)

        # 6. POST /api/builder-agent/notifications/mark-all-read/
        res_mark_all = self.client.post("/api/builder-agent/notifications/mark-all-read/")
        self.assertEqual(res_mark_all.status_code, status.HTTP_200_OK)
        self.assertEqual(res_mark_all.data["unread_count"], 0)
        self.assertEqual(res_mark_all.data["updated_count"], 1)

        # Verify all are now read
        res_list_after = self.client.get("/api/builder-agent/notifications/?is_read=false")
        self.assertEqual(res_list_after.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_list_after.data["notifications"]), 0)

    def test_builder_agent_signals_and_profile_autoprovisioning(self):
        """Verifies BuilderAgent signals: welcome notification, verification alert, and defense-in-depth zero-verified-tag."""
        from LoginAccess.models import InAppNotification

        # 1. Create a brand new BUILDER_AGENT user
        new_agent = Admin.objects.create(
            user_id="BA-SIG-9999",
            name="Sneha Capital Realty",
            email="sneha.realty@example.com",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=False,
            verification_status="UNVERIFIED",
        )

        # 2. Assert welcome InAppNotification was dispatched by post_save signal
        welcome_notif = InAppNotification.objects.filter(recipient=new_agent, title__icontains="Welcome").first()
        self.assertIsNotNone(welcome_notif)
        self.assertEqual(welcome_notif.action_url, "/builder-agent/dashboard/")

        # 4. Trigger verification update
        new_agent.is_verified = True
        new_agent.verification_status = "VERIFIED"
        new_agent.save()

        # Assert verification notification was dispatched
        verif_notif = InAppNotification.objects.filter(recipient=new_agent, title__icontains="Account Verified").first()
        self.assertIsNotNone(verif_notif)

        # 5. Test defense-in-depth pre_save signal: PropertyListing zero-verified-tag enforcement
        tampered_prop = PropertyListing.objects.create(
            listing_id="BA-SIG-PROP",
            user=new_agent.user_id,
            listing_title="Luxury Penthouse",
            request_verified_tag=True,  # Tampered attempt
        )
        tampered_prop.refresh_from_db()
        self.assertFalse(tampered_prop.request_verified_tag)

    def test_builder_agent_verification_banner_dual_post(self):
        """Verified Builder Agent without active sub receives VERIFIED_CAN_POST with dual property & project actions."""
        from LoginAccess.views import get_user_verification_banner
        banner = get_user_verification_banner(self.new_agent)
        self.assertTrue(banner["show_banner"])
        self.assertEqual(banner["type"], "VERIFIED_CAN_POST")
        self.assertIn("properties and create master projects", banner["message"])
        self.assertTrue(banner.get("can_post_property"))
        self.assertTrue(banner.get("can_post_project"))
        self.assertEqual(banner["property_post_url"], "/builder-agent/properties/new")
        self.assertEqual(banner["project_post_url"], "/builder-agent/projects/new")

    def test_builder_agent_property_renewal_price_change_and_grace_period(self):
        """Builder Agent property renewal: price transparency and 48h public grace period."""
        from django.utils import timezone
        from datetime import timedelta

        # 1. Price change transparency
        prop = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            listing_title="Worli Sea Face Apartment",
            listing_type="Sale",
            property_type="Apartment",
            full_address="Worli, Mumbai",
            city="Mumbai",
            is_active=True,
            moderation_status="approved",
            selected_plan=self.agent_plan,
            selected_plan_name=self.agent_plan.name,
            selected_plan_price=self.agent_plan.price,  # 1999.00
            expires_at=timezone.now() + timedelta(days=3),
        )

        # Admin increases plan price to 2499.00
        self.agent_plan.price = Decimal("2499.00")
        self.agent_plan.save(update_fields=["price"])

        self.client.force_authenticate(user=self.builder_agent)
        res_rnw = self.client.post(
            f"/api/builder-agent/properties/{prop.listing_id}/renew/",
            {"use_active_quota": False},  # direct checkout
            format="json",
        )
        self.assertEqual(res_rnw.status_code, status.HTTP_200_OK)
        self.assertEqual(res_rnw.data["status"], "payment_required")
        self.assertEqual(res_rnw.data["amount"], 2499.0)
        self.assertEqual(res_rnw.data["previous_amount"], 1999.0)
        self.assertTrue(res_rnw.data["price_changed"])

        # 2. 48-Hour Grace Period for public property detail
        prop.is_active = False
        prop.expires_at = timezone.now() - timedelta(hours=8)
        prop.save(update_fields=["is_active", "expires_at"])

        res_pub = self.client.get(f"/api/listings/properties/public/{prop.listing_id}/")
        self.assertEqual(res_pub.status_code, status.HTTP_200_OK)
        self.assertTrue(res_pub.data.get("in_grace_period"))
        self.assertTrue(res_pub.data.get("inquiries_closed"))
        self.assertFalse(res_pub.data.get("can_enquire"))

    def test_builder_agent_project_renewal_price_change_and_grace_period(self):
        """Builder Agent project renewal: price transparency and 48h public grace period."""
        from django.utils import timezone
        from datetime import timedelta

        project = BuilderProject.objects.create(
            builder=self.builder_agent,
            project_name="Ocean Crest Towers",
            project_type="Residential",
            city="Mumbai",
            locality="Bandra West",
            moderation_status="approved",
            is_active=True,
            selected_plan=self.agent_plan,
            selected_plan_name=self.agent_plan.name,
            selected_plan_price=self.agent_plan.price,  # 2499.00
            expires_at=timezone.now() + timedelta(days=3),
        )

        # Admin increases plan price to 2999.00
        self.agent_plan.price = Decimal("2999.00")
        self.agent_plan.save(update_fields=["price"])

        self.client.force_authenticate(user=self.builder_agent)
        res_rnw = self.client.post(
            f"/api/builder-agent/projects/{project.project_id}/renew/",
            {"use_quota": False},  # direct checkout
            format="json",
        )
        self.assertEqual(res_rnw.status_code, status.HTTP_200_OK)
        self.assertEqual(res_rnw.data["status"], "payment_required")
        self.assertEqual(res_rnw.data["amount"], 2999.0)
        self.assertEqual(res_rnw.data["previous_amount"], 1999.0)
        self.assertTrue(res_rnw.data["price_changed"])

        # 48-Hour Grace Period for public project detail
        project.is_active = False
        project.expires_at = timezone.now() - timedelta(hours=14)
        project.save(update_fields=["is_active", "expires_at"])

        res_pub = self.client.get(f"/api/builder/projects/public/{project.project_id}/")
        self.assertEqual(res_pub.status_code, status.HTTP_200_OK)
        self.assertTrue(res_pub.data.get("in_grace_period"))
        self.assertTrue(res_pub.data.get("inquiries_closed"))
        self.assertFalse(res_pub.data.get("can_enquire"))

        # 6. Test defense-in-depth pre_save signal: BuilderProject zero-verified-tag enforcement
        tampered_proj = BuilderProject.objects.create(
            project_id="BA-SIG-PROJ",
            builder=self.new_agent,
            project_name="Royal Heights",
            request_verified_tag=True,  # Tampered attempt
        )
        tampered_proj.refresh_from_db()
        self.assertFalse(tampered_proj.request_verified_tag)

    def test_dynamic_solution_1_single_renewal_pack_fallback_prevention(self):
        """
        Dynamic Solution 1: Prevents overcharging the entire multi-listing bundle pack fee (e.g. ₹4,999)
        when renewing an individual property or project via direct checkout.
        """
        from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType
        from Listings.models import ListingLifecycleConfig
        now = timezone.now()

        # Multi-pack plan: 10 listings for ₹4,999
        ten_pack_plan = SubscriptionPlan.objects.create(
            name="Mega Commercial Pack",
            code="mega-comm-pack-rnw",
            role_type="AGENT",
            plan_type=PlanType.SUBSCRIPTION,
            price=Decimal("4999.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=10,
            is_active=True,
        )

        prop = PropertyListing.objects.create(
            listing_id="BA-DYN-PROP-01",
            user=self.builder_agent.user_id,
            listing_title="Executive Commercial Tower",
            city="Bhubaneswar",
            is_active=True,
            moderation_status="approved",
            selected_plan=ten_pack_plan,
            selected_plan_name=ten_pack_plan.name,
            selected_plan_price=ten_pack_plan.price,
            expires_at=now + timedelta(days=2),
        )

        # 1. Add an active single renewal plan to catalog (max_listings=1, price=₹499)
        single_renewal_plan = SubscriptionPlan.objects.create(
            name="Commercial Single Property Renewal",
            code="comm-single-prop-rnw",
            role_type="AGENT",
            plan_type=PlanType.POST_PLAN,
            price=Decimal("499.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=1,
            is_active=True,
        )

        self.client.force_authenticate(user=self.builder_agent)
        res_rnw = self.client.post(
            f"/api/builder-agent/properties/{prop.listing_id}/renew/",
            {"use_active_quota": False},
            format="json",
        )

        self.assertEqual(res_rnw.status_code, status.HTTP_200_OK)
        self.assertEqual(res_rnw.data["status"], "payment_required")
        # Dynamically resolved single plan price (499.00) instead of full pack price (4999.00)
        self.assertEqual(res_rnw.data["amount"], 499.0)
        self.assertEqual(res_rnw.data["plan_id"], single_renewal_plan.id)
        self.assertTrue(res_rnw.data.get("resolved_from_pack"))

        # 2. Test dynamic unit proration when enabled via plan features or platform config
        single_renewal_plan.is_active = False
        single_renewal_plan.save(update_fields=["is_active"])

        cfg = ListingLifecycleConfig.get_config()
        cfg.enable_dynamic_unit_renewal = True
        cfg.save(update_fields=["enable_dynamic_unit_renewal"])

        res_dyn = self.client.post(
            f"/api/builder-agent/properties/{prop.listing_id}/renew/",
            {"use_active_quota": False},
            format="json",
        )
        self.assertEqual(res_dyn.status_code, status.HTTP_200_OK)
        # Prorated unit price: 4999.00 / 10 = 499.90
        self.assertEqual(res_dyn.data["amount"], 499.90)
        self.assertTrue(res_dyn.data.get("is_dynamic_unit_price"))
        self.assertTrue(res_dyn.data.get("resolved_from_pack"))

    def test_dynamic_solution_2_project_quota_weight_calculation(self):
        """
        Dynamic Solution 2: Master projects consume dynamic quota weight in pooled commercial subscriptions,
        recalculating available project slots vs property slots accordingly.
        """
        from Subscriptions.models import SubscriptionPlan, UserSubscription, PlanRole, PlanType, SubscriptionStatus
        from Listings.models import ListingLifecycleConfig
        from Subscriptions.services import get_user_remaining_listing_slots, get_builder_remaining_project_slots

        # Set dynamic project weight = 2 (1 project = 2 slots)
        cfg = ListingLifecycleConfig.get_config()
        cfg.project_quota_weight = 2
        cfg.save(update_fields=["project_quota_weight"])

        # 6-slot plan for commercial agent
        six_slot_plan = SubscriptionPlan.objects.create(
            name="Commercial Weighted Pack",
            code="comm-weighted-pack",
            role_type=PlanRole.AGENT,
            plan_type=PlanType.SUBSCRIPTION,
            price=3999.00,
            duration_days=30,
            max_listings=6,
            is_active=True,
        )
        sub = UserSubscription.objects.create(
            user=self.builder_agent,
            plan=six_slot_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        quota_prop = get_user_remaining_listing_slots(self.builder_agent)
        quota_proj = get_builder_remaining_project_slots(self.builder_agent)
        self.assertEqual(quota_prop["slots_remaining"], 6)
        self.assertEqual(quota_proj["slots_remaining"], 3)  # 6 slots // 2 = 3 projects

        # 1. Activate 1 master project (consumes 2 slots)
        proj = BuilderProject.objects.create(
            project_id="BA-W-PROJ-01",
            builder=self.builder_agent,
            project_name="Metro Logistics Park",
            moderation_status="approved",
            requires_payment=True,
            user_subscription=sub,
            is_active=True,
            expires_at=timezone.now() + timedelta(days=2),
        )

        q_prop_1 = get_user_remaining_listing_slots(self.builder_agent)
        q_proj_1 = get_builder_remaining_project_slots(self.builder_agent)
        self.assertEqual(q_prop_1["slots_remaining"], 4)   # 6 - 2 = 4
        self.assertEqual(q_proj_1["slots_remaining"], 2)   # 4 // 2 = 2 projects

        # 2. Activate 3 property listings (consumes 3 slots)
        for i in range(1, 4):
            PropertyListing.objects.create(
                listing_id=f"BA-W-PROP-0{i}",
                user=self.builder_agent.user_id,
                listing_title=f"Warehouse Unit {i}",
                moderation_status="approved",
                requires_payment=True,
                user_subscription=sub,
                is_active=True,
            )

        # Total used = (1 project * 2) + 3 properties = 5 slots. Remaining raw slots = 1.
        q_prop_final = get_user_remaining_listing_slots(self.builder_agent)
        q_proj_final = get_builder_remaining_project_slots(self.builder_agent)

        # 1 slot remaining: sufficient for 1 property, insufficient for another project (requires 2)
        self.assertEqual(q_prop_final["slots_remaining"], 1)
        self.assertTrue(q_prop_final["has_quota"])

        self.assertEqual(q_proj_final["slots_remaining"], 0)  # 1 // 2 = 0
        self.assertFalse(q_proj_final["has_quota"])

        # 3. Renewing project using quota consumes project_quota_weight renewal slots
        # Give user 2 more slots by upgrading max_listings to 8
        sub.max_listings = 8
        sub.save(update_fields=["max_listings"])

        self.client.force_authenticate(user=self.builder_agent)
        res_renew = self.client.post(
            f"/api/builder-agent/projects/{proj.project_id}/renew/",
            {"use_quota": True},
            format="json",
        )
        self.assertEqual(res_renew.status_code, status.HTTP_200_OK)
        self.assertTrue(res_renew.data.get("used_quota"))

        sub.refresh_from_db()
        # used_renewal_slots should have incremented by project_quota_weight (2)
        self.assertEqual(sub.used_renewal_slots, 2)

    # ==============================================================================
    # BUILDER AGENT ADVERTISE WITH US TESTS (Master Projects & Properties)
    # ==============================================================================

    def test_builder_agent_submits_ad_with_linked_project(self):
        """Builder Agent submits an ad request linking a Master Project."""
        proj = BuilderProject.objects.create(
            project_id="BA-AD-PROJ-01",
            builder=self.builder_agent,
            project_name="Metro Agent Heights",
            city="Bhubaneswar",
            locality="Patia",
            developer_name="Metro Developers",
            moderation_status="approved",
            is_active=True,
        )
        self.client.force_authenticate(user=self.builder_agent)
        payload = {
            "post_type": "New Project",
            "projectId": proj.project_id,
            "description": "Exclusive pre-launch residential apartments.",
            "publication_date": (timezone.now().date() + timedelta(days=3)).isoformat(),
        }
        resp = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        req_data = resp.data.get("data") or resp.data.get("request") or resp.data
        self.assertEqual(req_data["title"], "Metro Agent Heights")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(req_data["locality"], "Patia")
        self.assertIsNotNone(req_data.get("builderProject"))
        self.assertEqual(req_data["builderProject"]["projectId"], proj.project_id)

    def test_builder_agent_cannot_link_other_builder_project(self):
        """Builder Agent cannot link another builder's project to an ad request."""
        other_builder = Admin.objects.create(
            user_id="BLD99901",
            name="Other Developer",
            email="other.dev@citynest.test",
            role=UserRoles.BUILDER,
            is_active=True,
        )
        other_proj = BuilderProject.objects.create(
            project_id="OTHER-PROJ-99",
            builder=other_builder,
            project_name="Rival Towers",
            city="Bhubaneswar",
            locality="Patia",
        )
        self.client.force_authenticate(user=self.builder_agent)
        payload = {
            "post_type": "New Project",
            "projectId": other_proj.project_id,
            "description": "Unauthorized attempt",
        }
        resp = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("projectId", resp.data)
        self.assertIn("Permission denied", str(resp.data["projectId"]))

    def test_builder_agent_submits_ad_with_linked_property(self):
        """Builder Agent submits an ad request linking an individual Property Listing."""
        prop = PropertyListing.objects.create(
            listing_id="BA-AD-PROP-01",
            user=self.builder_agent.user_id,
            listing_title="Luxury 3BHK Penthouse in Patia",
            city="Bhubaneswar",
            locality="Patia",
            property_type="Apartment",
            property_price=Decimal("8500000.00"),
        )
        self.client.force_authenticate(user=self.builder_agent)
        payload = {
            "listingId": prop.listing_id,
            "description": "Penthouse showcase promo ad.",
            "publication_date": (timezone.now().date() + timedelta(days=2)).isoformat(),
        }
        resp = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        req_data = resp.data.get("data") or resp.data.get("request") or resp.data
        self.assertEqual(req_data["title"], "Luxury 3BHK Penthouse in Patia")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(req_data["locality"], "Patia")
        self.assertIsNotNone(req_data.get("propertyListing"))
        self.assertEqual(req_data["propertyListing"]["listingId"], prop.listing_id)

    def test_builder_agent_cannot_link_other_user_property(self):
        """Builder Agent cannot link another creator's property listing."""
        other_prop = PropertyListing.objects.create(
            listing_id="OTHER-PROP-88",
            user="OTHER_USER_123",
            listing_title="Rival Resale Flat",
            city="Bhubaneswar",
            locality="Saheed Nagar",
        )
        self.client.force_authenticate(user=self.builder_agent)
        payload = {
            "listingId": other_prop.listing_id,
            "description": "Unauthorized listing link attempt",
        }
        resp = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("listingId", resp.data)
        self.assertIn("Permission denied", str(resp.data["listingId"]))

    def test_builder_agent_submits_standalone_ad(self):
        """Builder Agent submits a standalone agency/brand ad without project or listing."""
        self.client.force_authenticate(user=self.builder_agent)
        payload = {
            "title": "Top Commercial Real Estate Advisory in Odisha",
            "post_type": "BANNER",
            "city": "Bhubaneswar",
            "locality": "Infocity",
            "description": "Connect with certified commercial consultants.",
        }
        resp = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        req_data = resp.data.get("data") or resp.data.get("request") or resp.data
        self.assertEqual(req_data["title"], "Top Commercial Real Estate Advisory in Odisha")
        self.assertIsNone(req_data.get("builderProject"))
        self.assertIsNone(req_data.get("propertyListing"))

    def test_builder_agent_payment_page_shows_agent_plans_and_density(self):
        """Payment page displays AGENT-specific POST_PLAN packages and future density."""
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole
        agent_post_plan = SubscriptionPlan.objects.create(
            name="Agent Prime 30-Day Post Plan",
            code="agent-post-30-test",
            role_type=PlanRole.AGENT,
            plan_type=PlanType.POST_PLAN,
            price=Decimal("4999.00"),
            duration_days=30,
            is_active=True,
        )
        future_date = timezone.now().date() + timedelta(days=5)
        from Listings.models import PropertyRequest, PropertyRequestStatus
        req = PropertyRequest.objects.create(
            user=self.builder_agent,
            title="Agent Showcase Banner",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=future_date,
            locked_for_edit=True,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.builder_agent)
        resp = self.client.get(f"/api/builder-agent/advertise/{req.request_id}/payment-page/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        available_plan_ids = [p["id"] for p in resp.data.get("available_plans", [])]
        self.assertIn(agent_post_plan.id, available_plan_ids)
        self.assertIn("target_date_density", resp.data["banner_capacity"])

    def test_builder_agent_select_plan_with_quota_auto_publishes_and_deducts_quota(self):
        """Builder Agent with active subscription quota activates ad directly and quota decrements."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from Subscriptions.services import get_builder_remaining_project_slots
        # Check initial quota before ad:
        slots_before = get_builder_remaining_project_slots(self.builder_agent)

        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole
        agent_post_plan = SubscriptionPlan.objects.create(
            name="Agent Dual 60-Day Post Plan",
            code="agent-post-60-test",
            role_type=PlanRole.AGENT,
            plan_type=PlanType.POST_PLAN,
            price=Decimal("6999.00"),
            duration_days=60,
            is_active=True,
        )
        req = PropertyRequest.objects.create(
            user=self.builder_agent,
            title="Agent Auto Pub Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=timezone.now().date(),
            locked_for_edit=True,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.builder_agent)
        resp = self.client.post(
            f"/api/builder-agent/advertise/{req.request_id}/select-plan/",
            {"plan_id": agent_post_plan.id},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertTrue(resp.data.get("is_covered"))
        self.assertEqual(resp.data.get("payment_status"), "paid")
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertTrue(req.is_banner_posted)

        # Quota must be decremented:
        slots_after = get_builder_remaining_project_slots(self.builder_agent)
        self.assertLess(slots_after["raw_slots_remaining"], slots_before["raw_slots_remaining"])

    def test_builder_agent_property_ad_deep_link_and_sold_pause(self):
        """Property ad deep links to /properties/{id} and auto-pauses when marked sold."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from Listings.models import PropertyListing, PropertyMedia, PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerQueueStatus
        from Listings.views import auto_schedule_banner_campaign

        prop = PropertyListing.objects.create(
            listing_id="BA-PROP-SOLD-TEST",
            user=self.builder_agent.user_id,
            listing_title="Prime Corner Commercial Space",
            city="Bhubaneswar",
            locality="Jayadev Vihar",
            is_active=True,
            availability_status="available",
            moderation_status="approved",
        )
        dummy_file = SimpleUploadedFile("shop.jpg", b"shop_bytes", content_type="image/jpeg")
        PropertyMedia.objects.create(
            listing=prop,
            image=dummy_file,
        )
        req = PropertyRequest.objects.create(
            user=self.builder_agent,
            title="Prime Corner Commercial Space",
            city="Bhubaneswar",
            locality="Jayadev Vihar",
            property_listing=prop,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            publication_date=timezone.now().date(),
        )
        campaign = auto_schedule_banner_campaign(req)
        self.assertIsNotNone(campaign)
        self.assertEqual(campaign.target_url, f"/properties/{prop.listing_id}")
        self.assertEqual(campaign.cta_text, "View Property")
        self.assertTrue(bool(campaign.banner_image))

        # Mark property as sold -> signal pauses banner
        prop.availability_status = "sold"
        prop.save()

        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.PAUSED)
        self.assertFalse(campaign.is_active)

        # Mark property as available again -> signal resumes banner
        prop.availability_status = "available"
        prop.save()

        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(campaign.is_active)

    def test_builder_agent_advertise_permission_denies_non_agents(self):
        """Owner/non-agent accounts are blocked with 403 from /api/builder-agent/advertise/."""
        from LoginAccess.models import Admin
        owner_user = Admin.objects.create(
            user_id="OW-REG-01",
            email="regularowner@test.com",
            name="Regular Owner",
            role="OWNER",
            is_active=True,
        )
        self.client.force_authenticate(user=owner_user)
        resp = self.client.get("/api/builder-agent/advertise/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        # Builder Agent is permitted
        self.client.force_authenticate(user=self.builder_agent)
        resp_agent = self.client.get("/api/builder-agent/advertise/")
        self.assertEqual(resp_agent.status_code, status.HTTP_200_OK)

    def test_builder_agent_ad_approval_notification_routes_to_agent_portal(self):
        """Ad approval notification action_url routes to /builder-agent/advertise/... for Builder Agents."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from LoginAccess.models import InAppNotification
        req = PropertyRequest.objects.create(
            user=self.builder_agent,
            title="Agent Notification Routing Test",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.PENDING,
        )
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(
            f"/api/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        notif = InAppNotification.objects.filter(recipient=self.builder_agent).order_by("-created_at").first()
        self.assertIsNotNone(notif)
        self.assertEqual(notif.action_url, f"/builder-agent/advertise/{req.request_id}/payment")

    def test_builder_agent_can_link_authorized_cobroking_project(self):
        """Builder Agent can link partner builder's project when holding an approved CoBroking partnership."""
        from Builder.models import BuilderProject, CoBrokingProject, CoBrokingStatus
        from LoginAccess.models import Admin
        other_builder = Admin.objects.create(
            user_id="BLD-PARTNER-01",
            email="partnerbuilder@test.com",
            name="Partner Developer",
            role="BUILDER",
            is_active=True,
        )
        proj = BuilderProject.objects.create(
            project_id="BP-PARTNER-COBROK-01",
            builder=other_builder,
            project_name="Cyber City Business Park",
            city="Bhubaneswar",
            locality="Infocity",
            rera_number="RERA-OD-2026-9999",
            is_active=True,
            moderation_status="approved",
        )

        # 1. Without co-broking authorization -> Permission denied
        self.client.force_authenticate(user=self.builder_agent)
        payload = {
            "projectId": proj.project_id,
            "description": "Unauthorized attempt to broker external project",
        }
        resp_unauth = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp_unauth.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("neither its registered builder nor an approved co-broking partner", str(resp_unauth.data))

        # 2. Agent gains approved CoBrokingProject partnership for this project
        CoBrokingProject.objects.create(
            initiator=self.builder_agent,
            project_name="Cyber City Business Park",
            rera_number="RERA-OD-2026-9999",
            city="Bhubaneswar",
            status=CoBrokingStatus.APPROVED,
        )

        # 3. Agent submits ad linking the authorized co-broking project -> Accepted!
        resp_auth = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp_auth.status_code, status.HTTP_201_CREATED, resp_auth.data)
        req_data = resp_auth.data.get("data") or resp_auth.data.get("request") or resp_auth.data
        self.assertEqual(req_data["title"], "Cyber City Business Park")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertIsNotNone(req_data.get("builderProject"))
        self.assertEqual(req_data["builderProject"]["projectId"], proj.project_id)

    def test_expired_banner_restores_builder_agent_quota(self):
        """Expired banner campaigns are excluded from used_ads, restoring agent's subscription quota."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerQueueStatus
        from Subscriptions.services import get_builder_remaining_project_slots

        slots_initial = get_builder_remaining_project_slots(self.builder_agent)["slots_remaining"]

        # 1. Create covered ad with active banner
        req = PropertyRequest.objects.create(
            user=self.builder_agent,
            title="Running Banner Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            is_covered_by_subscription=True,
            is_banner_posted=True,
        )
        today = timezone.localdate()
        banner = BannerCampaign.objects.create(
            user=self.builder_agent,
            title="Running Banner",
            advertiser_name="Agent",
            banner_image="banners/test.jpg",
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today - timedelta(days=10),
            end_date=today + timedelta(days=20),
            is_active=True,
        )
        req.banner_campaign = banner
        req.save(update_fields=["banner_campaign"])

        slots_with_active = get_builder_remaining_project_slots(self.builder_agent)["slots_remaining"]
        self.assertEqual(slots_with_active, slots_initial - 1)

        # 2. Banner expires
        banner.queue_status = BannerQueueStatus.EXPIRED
        banner.end_date = today - timedelta(days=1)
        banner.is_active = False
        banner.save(update_fields=["queue_status", "end_date", "is_active"])

        # Quota must be restored:
        slots_after_expiry = get_builder_remaining_project_slots(self.builder_agent)["slots_remaining"]
        self.assertEqual(slots_after_expiry, slots_initial)

    def test_builder_agent_advertise_active_filter_and_kpis(self):
        """Querying ?status=active filters for live banners; summary KPIs count live, awaiting payment, and expired ads."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerQueueStatus
        today = timezone.localdate()

        # 1. Live banner ad
        req_live = PropertyRequest.objects.create(
            user=self.builder_agent,
            title="Live Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
        )
        banner_live = BannerCampaign.objects.create(
            user=self.builder_agent,
            title="Live Banner",
            advertiser_name="Agent",
            banner_image="banners/live.jpg",
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )
        req_live.banner_campaign = banner_live
        req_live.save(update_fields=["banner_campaign"])

        # 2. Awaiting payment ad
        PropertyRequest.objects.create(
            user=self.builder_agent,
            title="Unpaid Approved Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="pending",
        )

        # 3. Expired ad
        req_exp = PropertyRequest.objects.create(
            user=self.builder_agent,
            title="Expired Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
        )
        banner_exp = BannerCampaign.objects.create(
            user=self.builder_agent,
            title="Expired Banner",
            advertiser_name="Agent",
            banner_image="banners/exp.jpg",
            queue_status=BannerQueueStatus.EXPIRED,
            start_date=today - timedelta(days=40),
            end_date=today - timedelta(days=10),
            is_active=False,
        )
        req_exp.banner_campaign = banner_exp
        req_exp.save(update_fields=["banner_campaign"])

        self.client.force_authenticate(user=self.builder_agent)

        # Test ?status=active
        resp_active = self.client.get("/api/builder-agent/advertise/?status=active")
        self.assertEqual(resp_active.status_code, status.HTTP_200_OK)
        active_ids = [item["id"] for item in resp_active.data.get("results", [])]
        self.assertIn(req_live.request_id, active_ids)
        self.assertNotIn(req_exp.request_id, active_ids)

        # Test KPIs in summary
        summary = resp_active.data.get("summary", {})
        self.assertGreaterEqual(summary.get("live_banners_count", 0), 1)
        self.assertGreaterEqual(summary.get("awaiting_payment_count", 0), 1)
        self.assertGreaterEqual(summary.get("expired_banners_count", 0), 1)


class BuilderAgentEdgeCasesAndEnhancementsTests(APITestCase):
    def setUp(self):
        self.admin = Admin.objects.create_superuser(
            name="Super Admin",
            email="admin_ba@citynest.com",
            mobile_number="9876500001",
            password="AdminPassword123",
        )
        self.agent = Admin.objects.create_user(
            name="Prime Commercials",
            email="prime@citynest.com",
            mobile_number="9876500002",
            role=UserRoles.BUILDER_AGENT,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )

    def test_lead_status_validation_rejects_invalid_choices(self):
        """PATCH /api/builder-agent/leads/<id>/ rejects invalid status values."""
        from Enquiry.models import Enquiry
        from Listings.models import PropertyListing

        prop = PropertyListing.objects.create(
            user=self.agent.user_id,
            listing_title="Prime 3BHK",
            city="Bhubaneswar",
            is_active=True,
        )
        enq = Enquiry.objects.create(
            listing_id=prop.listing_id,
            name="Buyer A",
            mobile="9876543210",
            status="new",
        )
        self.client.force_authenticate(user=self.agent)

        # Invalid status should return 400
        resp_bad = self.client.patch(
            f"/api/builder-agent/leads/prop_{enq.id}/",
            data={"status": "invalid_bogus_status"},
            format="json",
        )
        self.assertEqual(resp_bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid status should succeed
        resp_ok = self.client.patch(
            f"/api/builder-agent/leads/prop_{enq.id}/",
            data={"status": "qualified"},
            format="json",
        )
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)
        enq.refresh_from_db()
        self.assertEqual(enq.status, "qualified")

    def test_draft_type_separation_for_property_and_project(self):
        """BuilderAgentDraftView supports separate property and project drafts without overwriting."""
        self.client.force_authenticate(user=self.agent)

        # Save property draft
        resp_prop = self.client.post(
            "/api/builder-agent/draft/",
            data={"type": "property", "step": 2, "draft_data": {"property_name": "Flat 101"}},
            format="json",
        )
        self.assertEqual(resp_prop.status_code, status.HTTP_200_OK)

        # Save project draft
        resp_proj = self.client.post(
            "/api/builder-agent/draft/",
            data={"type": "project", "step": 3, "draft_data": {"project_name": "Mega Residency"}},
            format="json",
        )
        self.assertEqual(resp_proj.status_code, status.HTTP_200_OK)

        # Retrieve both drafts independently
        get_prop = self.client.get("/api/builder-agent/draft/?type=property")
        self.assertEqual(get_prop.status_code, status.HTTP_200_OK)
        self.assertEqual(get_prop.data["draft_data"]["property_name"], "Flat 101")

        get_proj = self.client.get("/api/builder-agent/draft/?type=project")
        self.assertEqual(get_proj.status_code, status.HTTP_200_OK)
        self.assertEqual(get_proj.data["draft_data"]["project_name"], "Mega Residency")

    def test_lead_list_pagination(self):
        """BuilderAgentLeadListView supports limit and page query params."""
        self.client.force_authenticate(user=self.agent)
        resp = self.client.get("/api/builder-agent/leads/?page=1&limit=10")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("leads", resp.data)
        self.assertIn("total_count", resp.data)
        self.assertEqual(resp.data["page"], 1)
        self.assertEqual(resp.data["limit"], 10)

    def test_notifications_pagination(self):
        """BuilderAgentNotificationListView supports limit and page query params."""
        self.client.force_authenticate(user=self.agent)
        resp = self.client.get("/api/builder-agent/notifications/?page=1&limit=5")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("notifications", resp.data)
        self.assertIn("total", resp.data)
        self.assertEqual(resp.data["page"], 1)
        self.assertEqual(resp.data["limit"], 5)

    def test_builder_agent_standalone_properties_and_project_units_separation(self):
        """
        Option 1: Builder Agent listings are cleanly separated:
        - /api/builder-agent/properties/ defaults to standalone properties only.
        - /api/builder-agent/project-units/ returns units tagged to developer projects.
        - /api/builder-agent/projects/ returns developer projects associated with the agent.
        """
        # Developer user who created the master project
        developer = Admin.objects.create(
            user_id="BLD882099",
            name="Lodha Developer",
            email="developer@lodha.test",
            role=UserRoles.BUILDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        dev_project = BuilderProject.objects.create(
            project_id="PRJ-LODHA-99",
            builder=developer,
            project_name="Lodha Bellissimo",
            developer_name="Lodha Group",
            project_type="Residential",
            city="Mumbai",
            locality="Mahalaxmi",
            is_active=True,
            moderation_status="approved",
            open_for_channel_partners=True,
        )

        agent_user = self.agent
        self.client.force_authenticate(user=agent_user)

        # 1. Post a standalone normal property
        standalone_prop = PropertyListing.objects.create(
            listing_id="BA-PROP-NORM-01",
            user=agent_user.user_id,
            listing_title="Standalone Bandra 2BHK",
            property_type="Flat",
            city="Mumbai",
            locality="Bandra",
            is_active=True,
            moderation_status="approved",
            builder_project=None,
        )

        # 2. Post a unit tagged to Lodha Bellissimo
        project_unit = PropertyListing.objects.create(
            listing_id="BA-UNIT-LODHA-01",
            user=agent_user.user_id,
            listing_title="Lodha Tower A 3BHK Penthouse",
            property_type="Flat",
            city="Mumbai",
            locality="Mahalaxmi",
            is_active=True,
            moderation_status="awaiting_builder",
            builder_approval_status="pending",
            builder_project=dev_project,
        )

        # 3. GET /api/builder-agent/properties/ (Default) -> Only standalone property!
        res_props = self.client.get("/api/builder-agent/properties/")
        self.assertEqual(res_props.status_code, status.HTTP_200_OK)
        prop_ids = [p["listing_id"] for p in res_props.data]
        self.assertIn("BA-PROP-NORM-01", prop_ids)
        self.assertNotIn("BA-UNIT-LODHA-01", prop_ids)

        # 4. GET /api/builder-agent/project-units/ -> Only project units!
        res_units = self.client.get("/api/builder-agent/project-units/")
        self.assertEqual(res_units.status_code, status.HTTP_200_OK)
        unit_ids = [u["listing_id"] for u in res_units.data]
        self.assertIn("BA-UNIT-LODHA-01", unit_ids)
        self.assertNotIn("BA-PROP-NORM-01", unit_ids)

        # 5. GET /api/builder-agent/projects/ -> Contains developer project with my_units attached!
        res_projs = self.client.get("/api/builder-agent/projects/")
        self.assertEqual(res_projs.status_code, status.HTTP_200_OK)
        proj_ids = [p["project_id"] for p in res_projs.data]
        self.assertIn("PRJ-LODHA-99", proj_ids)
        lodha_item = next(p for p in res_projs.data if p["project_id"] == "PRJ-LODHA-99")
        self.assertEqual(lodha_item["my_units_count"], 1)
        self.assertEqual(lodha_item["my_units"][0]["listing_id"], "BA-UNIT-LODHA-01")

        # 6. GET /api/builder-agent/projects/<project_id>/ -> Details + my_units
        res_detail = self.client.get(f"/api/builder-agent/projects/{dev_project.project_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(res_detail.data["my_units_count"], 1)
        self.assertEqual(res_detail.data["my_units"][0]["listing_id"], "BA-UNIT-LODHA-01")
        self.assertTrue(res_detail.data["is_developer_project"])

        # 7. GET /api/builder-agent/dashboard/ -> Separated metrics
        res_dash = self.client.get("/api/builder-agent/dashboard/")
        self.assertEqual(res_dash.status_code, status.HTTP_200_OK)
        metrics = res_dash.data["metrics"]
        self.assertEqual(metrics["properties"]["total"], 1)
        self.assertEqual(metrics["project_units"]["total"], 1)
        self.assertEqual(metrics["projects"]["total"], 1)
        self.assertIn("recent_project_units", res_dash.data)

    def test_builder_agent_project_unit_notifications_routing(self):
        """Verifies that project unit notifications route specifically to /builder-agent/project-units/."""
        from Builder.models import BuilderProject
        from Listings.models import PropertyListing
        from LoginAccess.models import InAppNotification, Admin, UserRoles
        from BuilderAgent.notifications.payloads import build_moderation_notification_payload
        from Listings.notifications.payloads import build_listing_created_payload, build_listing_approved_payload

        # 1. Developer and Project
        builder = Admin.objects.create_user(
            name="Oberoi Developer",
            email="oberoi_dev@citynest.com",
            mobile_number="9876500003",
            role=UserRoles.BUILDER,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        dev_project = BuilderProject.objects.create(
            project_id="PRJ-NOTIF-TEST-01",
            project_name="Oberoi Sky Heights",
            builder=builder,
            developer_name="Oberoi Realty",
            city="Mumbai",
            locality="Goregaon East",
            is_active=True,
            moderation_status="approved",
        )

        # 2. Tagged Project Unit
        unit_listing = PropertyListing.objects.create(
            listing_id="BA-NOTIF-UNIT-01",
            user=self.agent.user_id,
            builder_project=dev_project,
            listing_title="Luxury 3BHK at Oberoi Sky Heights",
            property_type="Residential Apartment",
            city="Mumbai",
            locality="Goregaon East",
            property_price=Decimal("35000000.00"),
            is_active=False,
            moderation_status="pending",
            builder_approval_status="pending",
        )

        # 3. Standalone Property
        prop_listing = PropertyListing.objects.create(
            listing_id="BA-NOTIF-PROP-01",
            user=self.agent.user_id,
            listing_title="Standalone 2BHK in Bandra",
            property_type="Residential Apartment",
            city="Mumbai",
            locality="Bandra West",
            property_price=Decimal("25000000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # A. Developer Approves Unit Request -> Check InAppNotification routing
        self.client.force_authenticate(user=builder)
        approve_res = self.client.post(
            f"/api/builder/agent-requests/{unit_listing.listing_id}/approve/",
            {"message": "Approved for marketing."},
        )
        self.assertEqual(approve_res.status_code, status.HTTP_200_OK)

        notif = InAppNotification.objects.filter(
            recipient=self.agent,
            action_url__icontains=unit_listing.listing_id,
        ).order_by("-id").first()
        self.assertIsNotNone(notif)
        self.assertEqual(notif.action_url, f"/builder-agent/project-units/{unit_listing.listing_id}/")

        # B. Moderation Payloads Routing
        unit_mod_payload = build_moderation_notification_payload(unit_listing, "PROPERTY", "approved")
        self.assertEqual(unit_mod_payload["action_url"], f"/builder-agent/project-units/{unit_listing.listing_id}")
        self.assertEqual(unit_mod_payload["item_type"], "PROJECT_UNIT")
        self.assertIn("project unit", unit_mod_payload["message"])

        prop_mod_payload = build_moderation_notification_payload(prop_listing, "PROPERTY", "approved")
        self.assertEqual(prop_mod_payload["action_url"], f"/builder-agent/properties/{prop_listing.listing_id}")
        self.assertEqual(prop_mod_payload["item_type"], "PROPERTY")
        self.assertIn("property", prop_mod_payload["message"])

        # C. Listings Notification Payloads
        created_payload = build_listing_created_payload(unit_listing)
        self.assertTrue(created_payload["is_project_unit"])
        self.assertEqual(created_payload["project_id"], "PRJ-NOTIF-TEST-01")

    def test_builder_agent_project_tagging_direct_publish_workflow(self):
        """
        Streamlined workflow:
        1. Agent without subscription tags an approved BuilderProject.
           -> 201 Created, requires_payment=False, payment_status='not_required', moderation_status='awaiting_builder', builder_approval_status='pending'.
        2. Developer approves unit request.
           -> 200 OK, directly published: moderation_status='approved', is_active=True, builder_approval_status='approved', Admin approval skipped.
        3. Unit inherits master project expiry.
        4. Plan activation on directly published project unit returns 200 (no plan needed).
        5. Developer cannot approve if project is inactive.
        """
        from Builder.models import BuilderProject
        from Listings.models import PropertyListing
        from LoginAccess.models import Admin, UserRoles
        from datetime import timedelta
        from django.utils import timezone
        from decimal import Decimal

        builder = Admin.objects.create_user(
            name="Oberoi Realty",
            email="oberoi@citynest.com",
            mobile_number="9876500003",
            role=UserRoles.BUILDER,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )

        future_exp = timezone.now() + timedelta(days=90)
        project = BuilderProject.objects.create(
            project_id="PRJ-DP-001",
            project_name="Oberoi Sky City",
            developer_name="Oberoi Realty",
            builder=builder,
            city="Mumbai",
            locality="Borivali East",
            is_active=True,
            moderation_status="approved",
            expires_at=future_exp,
        )

        # 1. Agent tags the project (no subscription exists for self.agent)
        self.client.force_authenticate(user=self.agent)
        tag_payload = {
            "listing_type": "Sale",
            "listing_title": "Oberoi Sky City 3BHK Luxury Tower A",
            "property_type": "Flat",
            "full_address": "Western Express Highway",
            "city": "Mumbai",
            "locality": "Borivali East",
            "expected_price": "35000000",
            "ownership_type": "Freehold",
            "builder_project": project.id,
            "noof_bhk": 3,
        }
        res_post = self.client.post("/api/builder-agent/properties/", tag_payload, format="multipart")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        unit_id = res_post.data.get("listing_id") or res_post.data.get("listing", {}).get("listing_id")
        self.assertIsNotNone(unit_id)

        unit = PropertyListing.objects.get(listing_id=unit_id)
        self.assertEqual(unit.moderation_status, "awaiting_builder")
        self.assertEqual(unit.builder_approval_status, "pending")
        self.assertFalse(unit.is_active)
        self.assertFalse(unit.requires_payment)
        self.assertEqual(unit.payment_status, "not_required")
        self.assertIsNone(unit.user_subscription)

        # 2. Builder approves the agent request
        self.client.force_authenticate(user=builder)
        res_approve = self.client.post(f"/api/builder/agent-requests/{unit.listing_id}/approve/")
        self.assertEqual(res_approve.status_code, status.HTTP_200_OK)
        self.assertTrue(res_approve.data.get("success"))
        self.assertEqual(res_approve.data.get("moderation_status"), "approved")
        self.assertTrue(res_approve.data.get("is_active"))

        unit.refresh_from_db()
        self.assertEqual(unit.moderation_status, "approved")
        self.assertEqual(unit.builder_approval_status, "approved")
        self.assertTrue(unit.is_active)
        self.assertFalse(unit.requires_payment)
        self.assertEqual(unit.payment_status, "not_required")
        self.assertIsNotNone(unit.approved_at)
        self.assertEqual(unit.expires_at.date(), future_exp.date())

        # 3. Agent checks plan activation on directly published unit
        self.client.force_authenticate(user=self.agent)
        res_act = self.client.post(f"/api/builder-agent/properties/{unit.listing_id}/activate-plan/", {"plan_id": 1})
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        self.assertFalse(res_act.data.get("payment_required"))

        # 4. Master project inactive guard test
        project.is_active = False
        project.save(update_fields=["is_active"])

        unit2 = PropertyListing.objects.create(
            listing_id="BA-DP-UNIT-02",
            user=self.agent.user_id,
            listing_title="Oberoi Sky City 2BHK",
            property_type="Flat",
            city="Mumbai",
            locality="Borivali East",
            builder_project=project,
            moderation_status="awaiting_builder",
            builder_approval_status="pending",
        )
        self.client.force_authenticate(user=builder)
        res_approve_blocked = self.client.post(f"/api/builder/agent-requests/{unit2.listing_id}/approve/")
        self.assertEqual(res_approve_blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("not currently active", res_approve_blocked.data.get("detail", ""))

    def test_builder_agent_untags_project_unit_workflow(self):
        """
        Validates that a Builder Agent can untag and withdraw their unit listing from a project.
        Verifies deactivation, status change to 'untagged', notification to the developer,
        and idempotency. Also verifies permissions and rejection for standalone properties.
        """
        from Builder.models import BuilderProject
        from Listings.models import PropertyListing
        from LoginAccess.models import Admin, UserRoles, InAppNotification

        builder = Admin.objects.create_user(
            name="DLF Limited",
            email="dlf_untag@citynest.com",
            mobile_number="9876500055",
            role=UserRoles.BUILDER,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        project = BuilderProject.objects.create(
            project_id="PRJ-UNTAG-01",
            project_name="DLF Cyber City",
            developer_name="DLF Limited",
            builder=builder,
            city="Bhubaneswar",
            locality="Patia",
            is_active=True,
            moderation_status="approved",
        )
        unit = PropertyListing.objects.create(
            listing_id="BA-UNTAG-U1",
            user=self.agent.user_id,
            listing_title="DLF Commercial Suite 401",
            property_type="Office Space",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=project,
            moderation_status="approved",
            builder_approval_status="approved",
            is_active=True,
        )

        # 1. Other agent cannot untag (403 Forbidden)
        other_agent = Admin.objects.create_user(
            name="Other Agent",
            email="other_agent_untag@citynest.com",
            mobile_number="9876500056",
            role=UserRoles.BUILDER_AGENT,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.client.force_authenticate(user=other_agent)
        res_forbidden = self.client.post(f"/api/builder-agent/project-units/{unit.listing_id}/untag/")
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Standalone non-project property cannot be untagged (400 Bad Request)
        standalone = PropertyListing.objects.create(
            listing_id="BA-STANDALONE-U1",
            user=self.agent.user_id,
            listing_title="Independent Villa in Patia",
            property_type="Villa",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=None,
            moderation_status="approved",
            is_active=True,
        )
        self.client.force_authenticate(user=self.agent)
        res_standalone = self.client.post(f"/api/builder-agent/project-units/{standalone.listing_id}/untag/")
        self.assertEqual(res_standalone.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Agent untags their unit listing from project
        res_untag = self.client.post(
            f"/api/builder-agent/project-units/{unit.listing_id}/untag/",
            {"reason": "Agency contract ended"},
        )
        self.assertEqual(res_untag.status_code, status.HTTP_200_OK)
        self.assertTrue(res_untag.data.get("success"))
        self.assertEqual(res_untag.data.get("builder_approval_status"), "untagged")
        self.assertFalse(res_untag.data.get("is_active"))

        unit.refresh_from_db()
        self.assertEqual(unit.builder_approval_status, "untagged")
        self.assertEqual(unit.moderation_status, "unlisted")
        self.assertFalse(unit.is_active)
        self.assertEqual(unit.builder_approval_message, "Agency contract ended")

        # 4. Check Developer received Notification
        dev_notif = InAppNotification.objects.filter(
            recipient=builder,
            title__icontains="Agent Untagged Unit",
        ).first()
        self.assertIsNotNone(dev_notif)
        self.assertIn("DLF Commercial Suite 401", dev_notif.message)
        self.assertIn("Agency contract ended", dev_notif.message)

        # 5. Idempotent call returns 200
        res_idempotent = self.client.post(f"/api/builder-agent/project-units/{unit.listing_id}/untag/")
        self.assertEqual(res_idempotent.status_code, status.HTTP_200_OK)
        self.assertIn("already been untagged", res_idempotent.data.get("message", ""))

    def test_builder_developer_untags_agent_unit_workflow(self):
        """
        Validates that a Developer can untag / revoke authorization for an agent's unit listing.
        Verifies deactivation, status change to 'untagged', notification to the agent,
        and that public search immediately hides the listing.
        """
        from Builder.models import BuilderProject
        from Listings.models import PropertyListing
        from LoginAccess.models import Admin, UserRoles, InAppNotification

        builder = Admin.objects.create_user(
            name="Godrej Properties",
            email="godrej_untag@citynest.com",
            mobile_number="9876500057",
            role=UserRoles.BUILDER,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        project = BuilderProject.objects.create(
            project_id="PRJ-UNTAG-02",
            project_name="Godrej Horizon",
            developer_name="Godrej Properties",
            builder=builder,
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            is_active=True,
            moderation_status="approved",
        )
        unit = PropertyListing.objects.create(
            listing_id="BA-UNTAG-U2",
            user=self.agent.user_id,
            listing_title="Godrej Horizon 3BHK Penthouse",
            property_type="Flat",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            builder_project=project,
            moderation_status="approved",
            builder_approval_status="approved",
            is_active=True,
        )

        # 1. Non-owning builder cannot untag (403 Forbidden)
        other_builder = Admin.objects.create_user(
            name="Unrelated Builder",
            email="unrelated_b@citynest.com",
            mobile_number="9876500058",
            role=UserRoles.BUILDER,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.client.force_authenticate(user=other_builder)
        res_forbidden = self.client.post(f"/api/builder/agent-requests/{unit.listing_id}/untag/")
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Developer untags the agent's unit
        self.client.force_authenticate(user=builder)
        res_untag = self.client.post(
            f"/api/builder/agent-requests/{unit.listing_id}/untag/",
            {"reason": "Direct sales exclusive for penthouses"},
        )
        self.assertEqual(res_untag.status_code, status.HTTP_200_OK)
        self.assertTrue(res_untag.data.get("success"))
        self.assertEqual(res_untag.data.get("builder_approval_status"), "untagged")

        unit.refresh_from_db()
        self.assertEqual(unit.builder_approval_status, "untagged")
        self.assertEqual(unit.moderation_status, "unlisted")
        self.assertFalse(unit.is_active)
        self.assertIn("Direct sales exclusive", unit.builder_approval_message)

        # 3. Check Builder Agent received Notification
        agent_notif = InAppNotification.objects.filter(
            recipient=self.agent,
            title__icontains="Project Unit Untagged",
        ).first()
        self.assertIsNotNone(agent_notif)
        self.assertIn("Direct sales exclusive", agent_notif.message)
        self.assertIn("Godrej Horizon", agent_notif.message)

        # 4. Public search excludes the untagged unit
        res_search = self.client.get("/api/listings/properties/public/?search=Penthouse")
        self.assertEqual(res_search.status_code, status.HTTP_200_OK)
        search_ids = [r.get("listing_id") for r in res_search.data.get("results", [])]
        self.assertNotIn(unit.listing_id, search_ids)

    def test_builder_agent_duplicate_unit_submission_prevention(self):
        """Prevents an agent from creating duplicate unit listings with the same title in a project."""
        from Builder.models import BuilderProject
        from Listings.models import PropertyListing
        from LoginAccess.models import Admin, UserRoles

        builder = Admin.objects.create_user(
            name="Lodha Group",
            email="lodha@citynest.com",
            mobile_number="9876500004",
            role=UserRoles.BUILDER,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        project = BuilderProject.objects.create(
            project_id="PRJ-DUP-01",
            project_name="Lodha Park",
            builder=builder,
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            listing_id="BA-DUP-01",
            user=self.agent.user_id,
            listing_title="Lodha Park Tower A 3BHK",
            property_type="Flat",
            city="Mumbai",
            builder_project=project,
            moderation_status="approved",
            builder_approval_status="approved",
            is_active=True,
        )

        self.client.force_authenticate(user=self.agent)
        payload = {
            "listing_type": "Sale",
            "listing_title": "Lodha Park Tower A 3BHK",
            "property_type": "Flat",
            "full_address": "Worli",
            "city": "Mumbai",
            "expected_price": "45000000",
            "ownership_type": "Freehold",
            "builder_project": project.id,
        }
        res_post = self.client.post("/api/builder-agent/properties/", payload, format="multipart")
        self.assertEqual(res_post.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already have an active approved listing", res_post.data.get("detail", ""))

    def test_master_project_renewal_and_deactivation_cascades_to_units(self):
        """Verifies that project renewal and deactivation cascade properly to child unit listings."""
        from Builder.models import BuilderProject
        from Listings.models import PropertyListing
        from LoginAccess.models import Admin, UserRoles
        from datetime import timedelta
        from django.utils import timezone

        builder = Admin.objects.create_user(
            name="Rustomjee",
            email="rustomjee@citynest.com",
            mobile_number="9876500005",
            role=UserRoles.BUILDER,
            password="Password123",
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        now = timezone.now()
        initial_exp = now + timedelta(days=30)
        project = BuilderProject.objects.create(
            project_id="PRJ-CAS-01",
            project_name="Rustomjee Seasons",
            builder=builder,
            is_active=True,
            moderation_status="approved",
            expires_at=initial_exp,
        )
        unit = PropertyListing.objects.create(
            listing_id="BA-CAS-01",
            user=self.agent.user_id,
            listing_title="Rustomjee Seasons 3BHK Unit",
            property_type="Flat",
            city="Mumbai",
            builder_project=project,
            moderation_status="approved",
            builder_approval_status="approved",
            is_active=True,
            expires_at=initial_exp,
        )

        # 1. Project is deactivated -> Unit is deactivated
        project.is_active = False
        project.save(update_fields=["is_active"])
        unit.refresh_from_db()
        self.assertFalse(unit.is_active)

        # 2. Project is reactivated -> Unit is reactivated
        project.is_active = True
        project.save(update_fields=["is_active"])
        unit.refresh_from_db()
        self.assertTrue(unit.is_active)

        # 3. Project is renewed -> Unit expires_at is updated
        new_exp = now + timedelta(days=120)
        project.expires_at = new_exp
        project.save(update_fields=["expires_at"])
        unit.refresh_from_db()
        self.assertEqual(unit.expires_at.date(), new_exp.date())


class BuilderAgentPropertyListingWorkflowTests(APITestCase):
    """
    Comprehensive tests for Builder Agent Property Listing Workflow:
    1. Standalone property submission with plan selection and Zero-Verified Tag enforcement.
    2. Admin Plan Override assigns role_type='BUILDER_AGENT' and REMOVE_OVERRIDE restores selected_plan.
    3. Dedicated payment page returns locked deal, savings transparency, and expiration countdown.
    4. Approval validity expiration blocks extension on override plans and limits standard listings to 1 extension.
    5. Zero-downtime edit request workflow (check, submit, cancel) under /api/builder-agent/.
    6. Property renewal rejects custom override plans and clears override flags upon standard renewal.
    """
    def setUp(self):
        from LoginAccess.models import Admin, UserRoles
        from Subscriptions.models import SubscriptionPlan
        self.agent = Admin.objects.create(
            user_id="BA-WF-001",
            name="Vikram Commercial Broker",
            email="vikram.wf@example.com",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.agent.set_password("Password123")
        self.agent.save()

        self.admin = Admin.objects.create(
            user_id="ADM-WF-001",
            name="Super Admin",
            email="admin.wf@citynest.test",
            role=UserRoles.ADMIN,
            is_active=True,
        )
        self.admin.set_password("AdminPassword123")
        self.admin.save()
        self.standard_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER_AGENT",
            name="Commercial Agent Launch Tier",
            price=Decimal("2999.00"),
            duration_days=45,
            max_listings=1,
            is_active=True,
        )

    def test_standalone_property_submission_with_plan_and_zero_verified_tag(self):
        """Builder Agent standalone property forces request_verified_tag=False and locks selected_plan."""
        self.client.force_authenticate(user=self.agent)
        payload = {
            "listing_title": "Prime Cyber Office Suite 402",
            "property_type": "Office Space",
            "listing_type": "rent",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "property_price": "65000.00",
            "selected_plan_id": self.standard_plan.id,
            "request_verified_tag": True,  # Attempting to request verified badge
        }
        res = self.client.post("/api/builder-agent/properties/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        listing = PropertyListing.objects.get(listing_id=res.data["listing_id"])
        # Zero-Verified Tag enforced
        self.assertFalse(listing.request_verified_tag)
        self.assertEqual(listing.verification_status, "unverified")
        # Plan & Payment queued for admin moderation
        self.assertEqual(listing.selected_plan, self.standard_plan)
        self.assertEqual(listing.selected_plan_name, self.standard_plan.name)
        self.assertEqual(listing.selected_plan_price, Decimal("2999.00"))
        self.assertTrue(listing.requires_payment)
        self.assertEqual(listing.payment_status, "pending")
        self.assertFalse(listing.is_active)
        self.assertEqual(listing.moderation_status, "pending")

    def test_admin_plan_override_assigns_builder_agent_role_and_remove_override(self):
        """Admin dynamic plan creation sets role_type='BUILDER_AGENT' and REMOVE_OVERRIDE reverts to selected_plan."""
        listing = PropertyListing.objects.create(
            listing_id="BA-PROP-OVR-01",
            user=self.agent.user_id,
            listing_title="Executive IT Park Floor",
            property_type="Office Space",
            city="Bhubaneswar",
            selected_plan=self.standard_plan,
            selected_plan_name=self.standard_plan.name,
            selected_plan_price=self.standard_plan.price,
            moderation_status="pending",
            requires_payment=True,
            payment_status="pending",
        )

        # Admin overrides with dynamic custom plan
        self.client.force_authenticate(user=self.admin)
        override_payload = {
            "action": "PLAN_OVERRIDE",
            "override_plan_name": "Commercial Broker Partner Special",
            "override_price": "999.00",
            "override_duration_days": 60,
            "override_reason": "Inaugural commercial brokerage incentive",
        }
        res = self.client.patch(f"/api/listings/admin/properties/{listing.listing_id}/", override_payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertTrue(listing.is_plan_overridden)
        self.assertEqual(listing.override_price, Decimal("999.00"))
        self.assertEqual(listing.override_plan.name, "Commercial Broker Partner Special")
        # Crucial check: role_type must be BUILDER_AGENT, NOT OWNER!
        self.assertEqual(listing.override_plan.role_type, "BUILDER_AGENT")
        self.assertEqual(listing.override_plan.target_user, self.agent)

        # Admin removes override via REMOVE_OVERRIDE
        res_rm = self.client.patch(f"/api/listings/admin/properties/{listing.listing_id}/", {"action": "REMOVE_OVERRIDE"}, format="json")
        self.assertEqual(res_rm.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertFalse(listing.is_plan_overridden)
        self.assertIsNone(listing.override_plan)
        self.assertIsNone(listing.override_price)
        self.assertEqual(listing.selected_plan, self.standard_plan)

    def test_payment_page_transparency_and_approval_extension_guards(self):
        """Payment page exposes locked deal, savings, and strictly prevents extension on overridden or exhausted listings."""
        listing = PropertyListing.objects.create(
            listing_id="BA-PROP-PAY-01",
            user=self.agent.user_id,
            listing_title="Bhubaneswar Trade Center Shop",
            property_type="Shop",
            city="Bhubaneswar",
            selected_plan=self.standard_plan,
            selected_plan_name=self.standard_plan.name,
            selected_plan_price=Decimal("2999.00"),
            override_price=Decimal("1499.00"),
            is_plan_overridden=True,
            override_reason="50% corporate agent discount",
            moderation_status="approved",
            requires_payment=True,
            payment_status="pending",
            approved_at=timezone.now(),
        )

        # 1. Active payment page inspection
        self.client.force_authenticate(user=self.agent)
        res = self.client.get(f"/api/builder-agent/properties/{listing.listing_id}/payment-page/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data["can_change_plan"])
        self.assertTrue(res.data["is_plan_overridden"])
        self.assertEqual(res.data["amount_due"], 1499.0)
        self.assertEqual(res.data["discount_amount"], 1500.0)
        self.assertTrue(res.data["original_plan"]["is_crossed_out"])

        # 2. Simulate approval validity expiration (approved 15 days ago)
        listing.approved_at = timezone.now() - timedelta(days=15)
        listing.save(update_fields=["approved_at"])

        res_exp = self.client.get(f"/api/builder-agent/properties/{listing.listing_id}/payment-page/")
        self.assertEqual(res_exp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(res_exp.data["is_approval_expired"])
        # Custom override plan CANNOT be self-extended
        self.assertFalse(res_exp.data["can_extend_approval"])

        # Attempting self-extension is blocked
        res_ext_block = self.client.post(f"/api/builder-agent/properties/{listing.listing_id}/extend-approval/", format="json")
        self.assertEqual(res_ext_block.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Custom discounted listings cannot be self-extended", res_ext_block.data["detail"])

        # 3. Clear override -> standard listing can be extended ONCE
        listing.is_plan_overridden = False
        listing.override_price = None
        listing.save(update_fields=["is_plan_overridden", "override_price"])

        res_std_exp = self.client.get(f"/api/builder-agent/properties/{listing.listing_id}/payment-page/")
        self.assertTrue(res_std_exp.data["can_extend_approval"])

        # First extension succeeds
        res_ext1 = self.client.post(f"/api/builder-agent/properties/{listing.listing_id}/extend-approval/", format="json")
        self.assertEqual(res_ext1.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.approval_extensions_count, 1)

        # Simulate second expiration
        listing.approved_at = timezone.now() - timedelta(days=15)
        listing.save(update_fields=["approved_at"])

        # Second extension attempt is strictly rejected
        res_ext2 = self.client.post(f"/api/builder-agent/properties/{listing.listing_id}/extend-approval/", format="json")
        self.assertEqual(res_ext2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Approval validity can only be extended once", res_ext2.data["detail"])

    def test_builder_agent_property_zero_downtime_edit_request(self):
        """Builder Agent checks eligibility, submits proposed edits, and cancels in-flight edit requests with zero downtime."""
        live_listing = PropertyListing.objects.create(
            listing_id="BA-PROP-LIVE-01",
            user=self.agent.user_id,
            listing_title="Patia Tech Park Space",
            property_type="Office Space",
            city="Bhubaneswar",
            property_price=Decimal("12000000.00"),
            moderation_status="approved",
            is_active=True,
            payment_status="paid",
            requires_payment=False,
            approved_at=timezone.now(),
        )

        self.client.force_authenticate(user=self.agent)

        # 1. Check eligibility
        chk = self.client.get(f"/api/builder-agent/properties/{live_listing.listing_id}/edit-request/")
        self.assertEqual(chk.status_code, status.HTTP_200_OK)
        self.assertTrue(chk.data["can_submit_edit_request"])

        # 2. Submit edit request
        edit_payload = {
            "proposed_changes": {
                "property_price": "11500000.00",
                "description": "Updated commercial floor area with new corporate reception.",
            },
            "owner_notes": "Client revised negotiable price for prompt lease.",
        }
        submit_res = self.client.post(f"/api/builder-agent/properties/{live_listing.listing_id}/edit-request/", edit_payload, format="json")
        self.assertEqual(submit_res.status_code, status.HTTP_201_CREATED)
        change_id = submit_res.data["edit_request"]["change_id"]

        # Live listing remains active with zero platform downtime
        live_listing.refresh_from_db()
        self.assertTrue(live_listing.is_active)
        self.assertEqual(live_listing.property_price, Decimal("12000000.00"))

        # 3. Cancel in-flight edit request
        cancel_res = self.client.post(f"/api/builder-agent/properties/{live_listing.listing_id}/edit-request/cancel/", format="json")
        self.assertEqual(cancel_res.status_code, status.HTTP_200_OK)
        self.assertTrue(cancel_res.data["can_submit_edit_request"])

    def test_builder_agent_property_renewal_rejects_override_and_clears_on_standard(self):
        """Property renewal rejects custom override plans and clears override flags upon standard renewal."""
        custom_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER_AGENT",
            name="One-off Broker Special",
            price=Decimal("499.00"),
            target_user=self.agent,
            is_custom=True,
            is_active=True,
        )
        expired_listing = PropertyListing.objects.create(
            listing_id="BA-PROP-RNW-01",
            user=self.agent.user_id,
            listing_title="Sahid Nagar Commercial Showroom",
            property_type="Shop",
            city="Bhubaneswar",
            selected_plan=self.standard_plan,
            override_plan=custom_plan,
            is_plan_overridden=True,
            override_price=Decimal("499.00"),
            moderation_status="approved",
            is_active=False,
            payment_status="paid",
            requires_payment=False,
            expires_at=timezone.now() - timedelta(days=2),
        )

        self.client.force_authenticate(user=self.agent)

        # Attempting renewal with custom override plan is rejected
        res_rej = self.client.post(f"/api/builder-agent/properties/{expired_listing.listing_id}/renew/", {"plan_id": custom_plan.id}, format="json")
        self.assertEqual(res_rej.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Custom override plans cannot be renewed", res_rej.data.get("detail", ""))

        # Renewing with standard catalog plan succeeds and clears override state
        standard_free_plan = SubscriptionPlan.objects.create(
            role_type="BUILDER_AGENT",
            name="Standard Broker Extension Plan",
            price=Decimal("0.00"),
            duration_days=30,
            max_listings=1,
            is_active=True,
        )
        res_ok = self.client.post(f"/api/builder-agent/properties/{expired_listing.listing_id}/renew/", {"plan_id": standard_free_plan.id}, format="json")
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)

        expired_listing.refresh_from_db()
        # Verify override state is cleanly purged
        self.assertFalse(expired_listing.is_plan_overridden)
        self.assertIsNone(expired_listing.override_plan)
        self.assertIsNone(expired_listing.override_price)
        self.assertEqual(expired_listing.selected_plan, standard_free_plan)

    def test_builder_agent_project_edit_request_and_payment_page_routing(self):
        """Builder Agent project edit-request resolves to BuilderProjectEditRequestView and payment-page routes to /builder-agent/."""
        from Builder.models import BuilderProject
        project = BuilderProject.objects.create(
            project_id="BA-PROJ-WF-01",
            project_name="Grand Tech Park",
            builder=self.agent,
            city="Bhubaneswar",
            locality="Patia",
            moderation_status="approved",
            is_active=True,
            payment_status="paid",
            requires_payment=False,
            approved_at=timezone.now(),
        )

        self.client.force_authenticate(user=self.agent)

        # 1. Edit request check resolves without ImportError
        chk = self.client.get(f"/api/builder-agent/projects/{project.project_id}/edit-request/")
        self.assertEqual(chk.status_code, status.HTTP_200_OK)
        self.assertTrue(chk.data["can_submit_edit_request"])

        # 2. Payment page returns builder-agent scoped URLs
        project.is_active = False
        project.requires_payment = True
        project.payment_status = "pending"
        project.selected_plan = self.standard_plan
        project.save(update_fields=["is_active", "requires_payment", "payment_status", "selected_plan"])

        res_pay = self.client.get(f"/api/builder-agent/projects/{project.project_id}/payment-page/")
        self.assertEqual(res_pay.status_code, status.HTTP_200_OK)
        self.assertIn("/api/builder-agent/projects/", res_pay.data["activate_plan_url"])

    def test_override_expiration_can_revert_to_extend(self):
        """Expired override listings can discard the override deal to self-extend under standard catalog terms."""
        listing = PropertyListing.objects.create(
            listing_id="BA-PROP-REVERT-01",
            user=self.agent.user_id,
            listing_title="Patia Premium Commercial Bay",
            property_type="Office",
            city="Bhubaneswar",
            selected_plan=self.standard_plan,
            override_price=Decimal("1200.00"),
            is_plan_overridden=True,
            moderation_status="approved",
            requires_payment=True,
            payment_status="pending",
            approved_at=timezone.now() - timedelta(days=15),
        )

        self.client.force_authenticate(user=self.agent)

        # 1. Payment page exposes deadlock breaker
        res_pay = self.client.get(f"/api/builder-agent/properties/{listing.listing_id}/payment-page/")
        self.assertEqual(res_pay.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(res_pay.data["is_approval_expired"])
        self.assertFalse(res_pay.data["can_extend_approval"])
        self.assertTrue(res_pay.data["can_revert_override_to_extend"])

        # 2. Self-extension without revert_override is rejected
        res_fail = self.client.post(f"/api/builder-agent/properties/{listing.listing_id}/extend-approval/", format="json")
        self.assertEqual(res_fail.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(res_fail.data["can_revert_override"])

        # 3. Discarding override allows self-extension
        res_ok = self.client.post(f"/api/builder-agent/properties/{listing.listing_id}/extend-approval/", {"revert_override": True}, format="json")
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertFalse(listing.is_plan_overridden)
        self.assertIsNone(listing.override_price)
        self.assertEqual(listing.approval_extensions_count, 1)


# ==============================================================================
# BUILDER AGENT ADVERTISE WITH US WORKFLOW TESTS
# ==============================================================================

class BuilderAgentAdvertiseWithUsWorkflowTests(APITestCase):
    """
    Comprehensive tests for Builder Agent 'Advertise with Us' workflow:
    1. Agent submits ad request with upfront plan selection and optional project link.
    2. Admin review with agency plan/price override.
    3. Payment page with locked plan, crossed-out original price, and 48-hr countdown.
    4. Razorpay payment verification auto-schedules banner campaign with /projects/{id} target URL.
    5. Agent submits ad linking an individual property listing.
    6. Staging edit request (Approach B: Zero Downtime) via /api/builder-agent/advertise/<id>/edit-request/
    7. Edit request withdrawal via /api/builder-agent/advertise/<id>/edit-request/cancel/ restores quota.
    8. Media upload via /api/builder-agent/advertise/<id>/media/
    9. Linking an unapproved project is rejected with 400.
    """

    def setUp(self):
        from decimal import Decimal
        from django.utils import timezone
        from datetime import timedelta
        from LoginAccess.models import Admin, UserRoles, VerificationStatus
        from Builder.models import BuilderProject, BuilderProfile
        from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType
        from ContentManagement.models import BannerCampaign, BannerPlacement
        from Listings.models import PropertyListing

        self.agent = Admin.objects.create_user(
            name="Suresh Channel Partner",
            email="suresh.agent@citynest.test",
            mobile_number="9876543299",
            password="StrongPassword123!",
            role=UserRoles.BUILDER_AGENT,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        self.admin = Admin.objects.create_superuser(
            name="Super Admin",
            email="admin_ba_adv@citynest.test",
            mobile_number="9876543298",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
        )

        self.agent_ad_plan = SubscriptionPlan.objects.create(
            role_type="AGENT",
            plan_type=PlanType.POST_PLAN,
            name="Agent Project Launch Pack",
            code="agent-proj-launch-pack-test",
            price=Decimal("2999.00"),
            duration_days=30,
            max_listings=1,
            is_active=True,
        )

        self.project = BuilderProject.objects.create(
            builder=self.agent,
            project_name="Metro Agent Heights",
            developer_name="Metro Realty",
            city="Bhubaneswar",
            locality="Patia",
            full_address="Plot 55, Patia Square, Bhubaneswar",
            description="Premium 3BHK residential units.",
            moderation_status="approved",
            is_active=True,
            approved_at=timezone.now(),
        )

    def test_01_builder_agent_submits_ad_with_upfront_plan_and_linked_project(self):
        """Builder Agent submits ad request linking BuilderProject and selecting upfront plan."""
        from django.utils import timezone
        from datetime import timedelta
        self.client.force_authenticate(user=self.agent)
        target_date = (timezone.localdate() + timedelta(days=2)).isoformat()
        payload = {
            "projectId": self.project.project_id,
            "planId": self.agent_ad_plan.id,
            "publicationDate": target_date,
            "durationDays": 30,
            "description": "Exclusive agent allocation with pre-launch pricing.",
        }
        resp = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        req_data = resp.data.get("data") or resp.data.get("request") or resp.data
        self.assertEqual(req_data["status"], "pending")
        self.assertEqual(req_data["title"], "Metro Agent Heights")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(req_data["locality"], "Patia")
        self.assertEqual(req_data["post_type"], "New Project")
        self.assertEqual(req_data.get("plan_id"), self.agent_ad_plan.id)

    def test_02_admin_approves_builder_agent_ad_with_plan_override(self):
        """Admin moderates ad and applies an agency discount."""
        from decimal import Decimal
        from Listings.models import AdvertisementRequest, AdvertisementRequestStatus
        req = AdvertisementRequest.objects.create(
            user=self.agent,
            submitter_name=self.agent.name,
            submitter_email=self.agent.email,
            submitter_phone=self.agent.mobile_number,
            title="Metro Agent Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.project,
            plan=self.agent_ad_plan,
            plan_name=self.agent_ad_plan.name,
            plan_price=self.agent_ad_plan.price,
            status=AdvertisementRequestStatus.PENDING,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.admin)
        resp = self.client.patch(
            f"/api/admin/advertise/{req.request_id}/status/",
            {
                "action": "APPROVE",
                "override_price": "1999.00",
                "override_reason": "Channel Partner Promotional Discount",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        req.refresh_from_db()
        self.assertEqual(req.status, AdvertisementRequestStatus.APPROVED)
        self.assertTrue(req.is_plan_overridden)
        self.assertEqual(req.override_price, Decimal("1999.00"))
        self.assertEqual(req.override_reason, "Channel Partner Promotional Discount")
        self.assertIsNotNone(req.approved_at)
        self.assertIsNotNone(req.approval_expires_at)

    def test_03_builder_agent_payment_page_shows_locked_plan_and_crossed_out_price(self):
        """Payment page locks plan and displays crossed-out original price alongside discounted rate."""
        from decimal import Decimal
        from django.utils import timezone
        from Listings.models import AdvertisementRequest, AdvertisementRequestStatus
        req = AdvertisementRequest.objects.create(
            user=self.agent,
            submitter_name=self.agent.name,
            submitter_email=self.agent.email,
            submitter_phone=self.agent.mobile_number,
            title="Metro Agent Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.project,
            plan=self.agent_ad_plan,
            plan_name=self.agent_ad_plan.name,
            plan_price=self.agent_ad_plan.price,
            status=AdvertisementRequestStatus.APPROVED,
            approved_at=timezone.now(),
            locked_for_edit=True,
            is_plan_overridden=True,
            override_price=Decimal("1999.00"),
            override_reason="Channel Partner Discount",
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.agent)
        resp = self.client.get(f"/api/builder-agent/advertise/{req.request_id}/pay/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        data = resp.data
        self.assertFalse(data.get("can_change_plan"))
        
        orig_plan = data.get("original_plan")
        self.assertIsNotNone(orig_plan)
        self.assertEqual(orig_plan["price"], 2999.0)
        self.assertTrue(orig_plan["is_crossed_out"])

        payable_plan = data.get("payable_plan")
        self.assertIsNotNone(payable_plan)
        self.assertEqual(payable_plan["price"], 1999.0)
        self.assertTrue(payable_plan["is_override"])
        self.assertEqual(data.get("discount_amount"), 1000.0)

    def test_04_builder_agent_payment_verification_schedules_banner_campaign(self):
        """Verifying payment creates/schedules the live banner campaign."""
        import hmac, hashlib
        from decimal import Decimal
        from django.conf import settings
        from django.utils import timezone
        from datetime import timedelta
        from Listings.models import AdvertisementRequest, AdvertisementRequestStatus
        from ContentManagement.models import BannerQueueStatus
        req = AdvertisementRequest.objects.create(
            user=self.agent,
            submitter_name=self.agent.name,
            submitter_email=self.agent.email,
            submitter_phone=self.agent.mobile_number,
            title="Metro Agent Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.project,
            plan=self.agent_ad_plan,
            plan_name=self.agent_ad_plan.name,
            plan_price=self.agent_ad_plan.price,
            status=AdvertisementRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=timezone.localdate() + timedelta(days=1),
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.agent)
        order_id = "order_test_ba_123"
        payment_id = "pay_test_ba_456"
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "Cp2cMaMQbfpWpUt1nHWHTt4v"
        signature = hmac.new(key_secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()
        payload = {
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature,
        }
        resp = self.client.post(f"/api/builder-agent/advertise/{req.request_id}/verify-payment/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertIsNotNone(req.banner_campaign)
        self.assertEqual(req.banner_campaign.queue_status, BannerQueueStatus.QUEUED)
        self.assertEqual(req.banner_campaign.target_url, f"/projects/{self.project.project_id}")

    def test_05_builder_agent_submits_ad_linking_property_listing(self):
        """Builder Agent submits an ad request linking an approved Property Listing."""
        from decimal import Decimal
        from django.utils import timezone
        from datetime import timedelta
        from Listings.models import PropertyListing
        prop = PropertyListing.objects.create(
            listing_id="BA-PROP-ADV-99",
            user=self.agent.user_id,
            listing_title="Luxury Penthouse in Patia",
            city="Bhubaneswar",
            locality="Patia",
            property_type="Apartment",
            property_price=Decimal("9500000.00"),
            moderation_status="approved",
            is_active=True,
        )
        self.client.force_authenticate(user=self.agent)
        payload = {
            "listingId": prop.listing_id,
            "planId": self.agent_ad_plan.id,
            "description": "Ready to move penthouse luxury flat.",
            "publication_date": (timezone.now().date() + timedelta(days=2)).isoformat(),
        }
        resp = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        req_data = resp.data.get("data") or resp.data.get("request") or resp.data
        self.assertEqual(req_data["title"], "Luxury Penthouse in Patia")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(req_data["locality"], "Patia")
        self.assertIsNotNone(req_data.get("propertyListing"))
        self.assertEqual(req_data["propertyListing"]["listingId"], prop.listing_id)

    def test_06_builder_agent_zero_downtime_staging_edit_request(self):
        """Live ad allows zero-downtime staging edit request submission."""
        from decimal import Decimal
        from django.utils import timezone
        from datetime import timedelta
        from Listings.models import AdvertisementRequest, AdvertisementRequestStatus, ListingEditRequest, EditRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        camp = BannerCampaign.objects.create(
            title="Metro Agent Heights",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            target_locality="Patia",
            start_date=timezone.localdate(),
            duration_days=30,
            end_date=timezone.localdate() + timedelta(days=30),
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
        )
        req = AdvertisementRequest.objects.create(
            user=self.agent,
            submitter_name=self.agent.name,
            submitter_email=self.agent.email,
            submitter_phone=self.agent.mobile_number,
            title="Metro Agent Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.project,
            plan=self.agent_ad_plan,
            status=AdvertisementRequestStatus.APPROVED,
            approved_at=timezone.now(),
            locked_for_edit=True,
            publication_date=timezone.localdate(),
            payment_status="paid",
            banner_campaign=camp,
        )

        self.client.force_authenticate(user=self.agent)
        # Check eligibility
        elig_resp = self.client.get(f"/api/builder-agent/advertise/{req.request_id}/edit-request/")
        self.assertEqual(elig_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(elig_resp.data["can_submit_edit_request"])

        # Submit proposed modifications
        resp = self.client.post(
            f"/api/builder-agent/advertise/{req.request_id}/edit-request/",
            {
                "title": "Metro Agent Heights - Festive Offers",
                "description": "Exclusive festival discounts on 3BHK condos.",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        
        # Live campaign remains ACTIVE (Zero Downtime)
        camp.refresh_from_db()
        self.assertEqual(camp.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(camp.is_active)
        self.assertEqual(camp.title, "Metro Agent Heights")

        # Staging edit request exists
        edit_req = ListingEditRequest.objects.filter(property_request=req).first()
        self.assertIsNotNone(edit_req)
        self.assertEqual(edit_req.status, EditRequestStatus.PENDING)
        self.assertEqual(edit_req.proposed_changes["title"], "Metro Agent Heights - Festive Offers")

    def test_07_builder_agent_cancel_staging_edit_restores_quota(self):
        """Cancelling an in-flight edit request restores the 1-lifetime edit quota."""
        from decimal import Decimal
        from django.utils import timezone
        from Listings.models import AdvertisementRequest, AdvertisementRequestStatus, ListingEditRequest, EditRequestStatus, EditRequestTargetType
        req = AdvertisementRequest.objects.create(
            user=self.agent,
            submitter_name=self.agent.name,
            submitter_email=self.agent.email,
            submitter_phone=self.agent.mobile_number,
            title="Metro Agent Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.project,
            status=AdvertisementRequestStatus.APPROVED,
            approved_at=timezone.now(),
            locked_for_edit=True,
            payment_status="paid",
        )
        edit_req = ListingEditRequest.objects.create(
            property_request=req,
            user=self.agent,
            target_type=EditRequestTargetType.ADVERTISEMENT,
            proposed_changes={"title": "Updated Title Draft"},
            status=EditRequestStatus.PENDING,
        )

        self.client.force_authenticate(user=self.agent)
        resp = self.client.post(f"/api/builder-agent/advertise/{req.request_id}/edit-request/cancel/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

        edit_req.refresh_from_db()
        self.assertEqual(edit_req.status, EditRequestStatus.CANCELLED)

        # Quota restored
        elig_resp = self.client.get(f"/api/builder-agent/advertise/{req.request_id}/edit-request/")
        self.assertEqual(elig_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(elig_resp.data["can_submit_edit_request"])

    def test_08_builder_agent_media_upload(self):
        """Builder Agent can upload banner images/media for ad request."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from Listings.models import AdvertisementRequest, AdvertisementRequestStatus
        req = AdvertisementRequest.objects.create(
            user=self.agent,
            submitter_name=self.agent.name,
            submitter_email=self.agent.email,
            submitter_phone=self.agent.mobile_number,
            title="Metro Agent Heights",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.project,
            status=AdvertisementRequestStatus.PENDING,
        )
        self.client.force_authenticate(user=self.agent)
        banner_file = SimpleUploadedFile("banner.jpg", b"fake_banner_bytes", content_type="image/jpeg")
        resp = self.client.post(
            f"/api/builder-agent/advertise/{req.request_id}/media/",
            {"photos": [banner_file]},
            format="multipart",
        )
        self.assertIn(resp.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED], resp.data)

    def test_09_builder_agent_cannot_link_unapproved_project(self):
        """Linking a project that is not approved fails with 400."""
        from django.utils import timezone
        from datetime import timedelta
        unapproved_proj = BuilderProject.objects.create(
            builder=self.agent,
            project_name="Unapproved Towers",
            developer_name="Metro Realty",
            city="Bhubaneswar",
            locality="Patia",
            moderation_status="pending",
            is_active=True,
        )
        self.client.force_authenticate(user=self.agent)
        target_date = (timezone.localdate() + timedelta(days=2)).isoformat()
        payload = {
            "projectId": unapproved_proj.project_id,
            "planId": self.agent_ad_plan.id,
            "publicationDate": target_date,
            "durationDays": 30,
        }
        resp = self.client.post("/api/builder-agent/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("projectId", resp.data)
        self.assertIn("not approved and active", str(resp.data["projectId"]))

    def test_08_builder_agent_cobroking_options_and_submit(self):
        """Builder Agent can fetch their own properties and submit a co-broking request under /api/builder-agent/co-broking/."""
        from Listings.models import PropertyListing

        prop = PropertyListing.objects.create(
            user=self.agent.user_id,
            listing_type="Sale",
            listing_title="Agent 3BHK Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="Patia Square",
            city="Bhubaneswar",
        )

        self.client.force_authenticate(user=self.agent)
        opt_resp = self.client.get("/api/builder-agent/co-broking/options/")
        self.assertEqual(opt_resp.status_code, status.HTTP_200_OK)
        self.assertNotIn("projects", opt_resp.data)
        prop_ids = {p["id"] for p in opt_resp.data["properties"]}
        self.assertIn(prop.pk, prop_ids)

        submit_resp = self.client.post(
            "/api/builder-agent/co-broking/",
            {
                "name": self.agent.name,
                "email": self.agent.email,
                "mobile_number": self.agent.mobile_number,
                "selection": f"property:{prop.pk}",
            },
            format="json",
        )
        self.assertEqual(submit_resp.status_code, status.HTTP_201_CREATED, submit_resp.data)
        cobrok_id = submit_resp.data["data"]["id"]
        self.assertEqual(submit_resp.data["data"]["project_name"], "Agent 3BHK Flat")
        self.assertEqual(submit_resp.data["data"]["status"], "pending")

        list_resp = self.client.get("/api/builder-agent/co-broking/")
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_resp.data), 1)
        self.assertEqual(list_resp.data[0]["id"], cobrok_id)


class BuilderAgentAvailabilityCheckNotificationTests(APITestCase):
    def setUp(self):
        now = timezone.now()
        self.builder_agent = Admin.objects.create(
            user_id="BA-AVAIL-01",
            name="Agent Availability Tester",
            email="ba.avail@test.com",
            mobile_number="9876500101",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.builder_agent.set_password("pass1234")
        self.builder_agent.save()

        self.other_agent = Admin.objects.create(
            user_id="BA-AVAIL-02",
            name="Other Agent",
            email="ba.other@test.com",
            mobile_number="9876500102",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
        )
        self.field_agent = Admin.objects.create(
            user_id="CNA-AVAIL-01",
            name="Field Inspector",
            email="cna.avail@test.com",
            mobile_number="9876500103",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
        )
        self.builder = Admin.objects.create(
            user_id="BLD-AVAIL-01",
            name="Developer User",
            email="bld.avail@test.com",
            mobile_number="9876500104",
            role=UserRoles.BUILDER,
            is_active=True,
        )

        self.project = BuilderProject.objects.create(
            project_id="BP-AVAIL-01",
            builder=self.builder,
            project_name="Skyline Residency",
            city="Bhubaneswar",
            locality="Patia",
            is_active=True,
            moderation_status="approved",
        )

        # Standalone Sale Property (>= 15 days)
        self.standalone_sale = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            listing_type="Sale",
            listing_title="Agent Commercial Plot",
            sale_type="New",
            property_type="Commercial",
            full_address="10 Main Rd",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            approved_at=now - timedelta(days=16),
            expires_at=now + timedelta(days=14),
        )
        # Project-tagged unit Rent listing (>= 15 days)
        self.project_unit_rent = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            builder_project=self.project,
            builder_approval_status="approved",
            listing_type="Rent",
            listing_title="Skyline Unit 402",
            sale_type="New",
            property_type="Flat",
            full_address="Skyline Residency, Patia",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            approved_at=now - timedelta(days=15, hours=2),
            expires_at=now + timedelta(days=15),
        )
        # Recent listing (< 15 days)
        self.recent_prop = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            listing_type="Sale",
            listing_title="Recent Agent Shop",
            sale_type="New",
            property_type="Shop",
            full_address="20 Market St",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            approved_at=now - timedelta(days=5),
            expires_at=now + timedelta(days=25),
        )
        # Developer (BUILDER) listing -> must be skipped by Builder Agent task
        self.builder_listing = PropertyListing.objects.create(
            user=self.builder.user_id,
            listing_type="Sale",
            listing_title="Developer Direct Unit",
            sale_type="New",
            property_type="Flat",
            full_address="Tower 1",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            approved_at=now - timedelta(days=20),
            expires_at=now + timedelta(days=10),
        )

    def test_15_day_sweep_notifies_builder_agent_properties_and_units_with_portal_routes(self):
        from Listings.tasks import check_builder_agent_listing_availability_task
        from LoginAccess.models import InAppNotification

        stats = check_builder_agent_listing_availability_task()
        self.assertEqual(stats["notifications_sent"], 2)
        self.assertEqual(stats["skipped_role"], 1)  # builder_listing skipped

        standalone_notif = InAppNotification.objects.filter(
            recipient=self.builder_agent,
            metadata__listing_id=self.standalone_sale.listing_id,
        ).first()
        self.assertIsNotNone(standalone_notif)
        self.assertEqual(standalone_notif.action_url, f"/builder-agent/properties/{self.standalone_sale.listing_id}")
        self.assertEqual(
            standalone_notif.metadata.get("response_endpoint"),
            f"/api/builder-agent/properties/{self.standalone_sale.listing_id}/availability-check-respond/",
        )

        unit_notif = InAppNotification.objects.filter(
            recipient=self.builder_agent,
            metadata__listing_id=self.project_unit_rent.listing_id,
        ).first()
        self.assertIsNotNone(unit_notif)
        self.assertEqual(unit_notif.action_url, f"/builder-agent/project-units/{self.project_unit_rent.listing_id}")

        # Recent and builder listings not notified
        self.assertFalse(
            InAppNotification.objects.filter(
                recipient=self.builder_agent,
                metadata__listing_id=self.recent_prop.listing_id,
            ).exists()
        )
        self.assertFalse(
            InAppNotification.objects.filter(
                recipient=self.builder,
                metadata__listing_id=self.builder_listing.listing_id,
            ).exists()
        )

    def test_respond_and_temporary_hold_unhold_via_builder_agent_endpoints(self):
        from Listings.tasks import check_builder_agent_listing_availability_task
        from LoginAccess.models import InAppNotification

        check_builder_agent_listing_availability_task()
        self.client.force_authenticate(user=self.builder_agent)

        # 1. Respond "no" on project unit via project-units endpoint
        resp_no = self.client.post(
            f"/api/builder-agent/project-units/{self.project_unit_rent.listing_id}/availability-check-respond/",
            {"response": "no"},
            format="json",
        )
        self.assertEqual(resp_no.status_code, status.HTTP_200_OK)
        self.project_unit_rent.refresh_from_db()
        self.assertEqual(self.project_unit_rent.availability_status, "available")
        self.assertEqual(self.project_unit_rent.unanswered_availability_checks, 0)
        self.assertTrue(self.project_unit_rent.is_active)

        # 2. Ignore standalone_sale past 3-day grace window -> Temporary Hold
        three_days_ago = timezone.now() - timedelta(days=3, hours=1)
        self.standalone_sale.last_availability_check_at = three_days_ago
        self.standalone_sale.save(update_fields=["last_availability_check_at"])
        InAppNotification.objects.filter(
            recipient=self.builder_agent,
            metadata__listing_id=self.standalone_sale.listing_id,
        ).update(created_at=three_days_ago)
        stats_hold = check_builder_agent_listing_availability_task()
        self.assertEqual(stats_hold["temporary_holds"], 1)

        self.standalone_sale.refresh_from_db()
        self.assertEqual(self.standalone_sale.availability_status, "on_hold")
        self.assertFalse(self.standalone_sale.is_active)
        self.assertIsNotNone(self.standalone_sale.availability_hold_at)

        # Verify status=on_hold filter, dashboard counts, and ?is_resolved=false inbox filter
        list_hold = self.client.get("/api/builder-agent/properties/?status=on_hold")
        self.assertEqual(list_hold.status_code, status.HTTP_200_OK)
        self.assertEqual([item["listing_id"] for item in list_hold.data], [self.standalone_sale.listing_id])

        dash = self.client.get("/api/builder-agent/dashboard/")
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(dash.data["metrics"]["properties"]["on_hold"], 1)

        inbox = self.client.get("/api/builder-agent/notifications/?is_resolved=false")
        self.assertEqual(inbox.status_code, status.HTTP_200_OK)
        self.assertTrue(
            any(n["metadata"].get("kind") == "listing_availability_hold" for n in inbox.data["notifications"])
        )

        # 3. Respond "no" to Temporary Hold notification -> unholds & reactivates
        hold_notif = InAppNotification.objects.get(
            recipient=self.builder_agent,
            metadata__kind="listing_availability_hold",
            metadata__listing_id=self.standalone_sale.listing_id,
        )
        unhold_resp = self.client.post(
            f"/api/builder-agent/properties/{self.standalone_sale.listing_id}/availability-check-respond/",
            {"response": "no", "notification_id": hold_notif.pk},
            format="json",
        )
        self.assertEqual(unhold_resp.status_code, status.HTTP_200_OK)
        self.standalone_sale.refresh_from_db()
        self.assertEqual(self.standalone_sale.availability_status, "available")
        self.assertTrue(self.standalone_sale.is_active)
        self.assertIsNone(self.standalone_sale.availability_hold_at)

        # 4. Mark sold via /api/builder-agent/properties/<id>/mark-sold/ and revert via mark-available/
        sold_resp = self.client.post(
            f"/api/builder-agent/properties/{self.standalone_sale.listing_id}/mark-sold/",
            {},
            format="json",
        )
        self.assertEqual(sold_resp.status_code, status.HTTP_200_OK)
        self.standalone_sale.refresh_from_db()
        self.assertEqual(self.standalone_sale.availability_status, "sold")
        self.assertFalse(self.standalone_sale.is_active)

        avail_resp = self.client.post(
            f"/api/builder-agent/properties/{self.standalone_sale.listing_id}/mark-available/",
            {},
            format="json",
        )
        self.assertEqual(avail_resp.status_code, status.HTTP_200_OK)
        self.standalone_sale.refresh_from_db()
        self.assertEqual(self.standalone_sale.availability_status, "available")
        self.assertTrue(self.standalone_sale.is_active)

    def test_signed_email_action_and_permissions(self):
        from Listings.models import ListingLifecycleConfig
        from Listings.tasks import check_builder_agent_listing_availability_task
        from Listings.utils import build_availability_email_action_url
        from urllib.parse import urlparse

        # Custom Builder Agent cadence in ListingLifecycleConfig
        cfg = ListingLifecycleConfig.get_config()
        cfg.builder_agent_availability_check_interval_days = 5
        cfg.builder_agent_availability_hold_grace_days = 1
        cfg.save(update_fields=[
            "builder_agent_availability_check_interval_days",
            "builder_agent_availability_hold_grace_days",
        ])

        # recent_prop (5 days old) is now due
        check_builder_agent_listing_availability_task()
        self.recent_prop.refresh_from_db()
        self.assertEqual(self.recent_prop.unanswered_availability_checks, 1)

        # Move 1+ day past grace -> Temporary Hold
        from LoginAccess.models import InAppNotification
        past_grace = timezone.now() - timedelta(days=1, hours=2)
        self.recent_prop.last_availability_check_at = past_grace
        self.recent_prop.save(update_fields=["last_availability_check_at"])
        InAppNotification.objects.filter(
            recipient=self.builder_agent,
            metadata__listing_id=self.recent_prop.listing_id,
        ).update(created_at=past_grace)
        check_builder_agent_listing_availability_task()
        self.recent_prop.refresh_from_db()
        self.assertEqual(self.recent_prop.availability_status, "on_hold")
        self.assertFalse(self.recent_prop.is_active)

        # Signed email link via /api/builder-agent/properties/<id>/availability-check-email-action/ unholds
        no_url = build_availability_email_action_url(
            self.recent_prop.listing_id,
            self.builder_agent.user_id,
            "no",
            endpoint_prefix="builder-agent",
        )
        parsed = urlparse(no_url)
        email_resp = self.client.get(f"{parsed.path}?{parsed.query}")
        self.assertEqual(email_resp.status_code, 200)
        self.assertIn("/builder-agent/properties/", email_resp.content.decode())
        self.recent_prop.refresh_from_db()
        self.assertEqual(self.recent_prop.availability_status, "available")
        self.assertTrue(self.recent_prop.is_active)

        # Other agent & CityNest Field Agent are forbidden
        self.client.force_authenticate(user=self.other_agent)
        r_other = self.client.post(
            f"/api/builder-agent/properties/{self.recent_prop.listing_id}/availability-check-respond/",
            {"response": "yes"},
            format="json",
        )
        self.assertEqual(r_other.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.field_agent)
        r_cna = self.client.post(
            f"/api/builder-agent/properties/{self.recent_prop.listing_id}/availability-check-respond/",
            {"response": "yes"},
            format="json",
        )
        self.assertEqual(r_cna.status_code, status.HTTP_403_FORBIDDEN)


