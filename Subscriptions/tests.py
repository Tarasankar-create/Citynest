from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework import status

from .models import (
    BillingCycle,
    PlanRole,
    PlanType,
    ServiceProviderType,
    SubscriptionPlan,
)

User = get_user_model()


class SubscriptionPlanAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Admin user
        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.sub@citynest.com",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
        )

        # Regular user
        self.regular_user = User.objects.create_user(
            name="Owner User",
            email="owner.sub@citynest.com",
            password="OwnerPassword123!",
            role="OWNER",
        )

    def test_create_owner_plan_camel_case(self):
        """Test creating an Owner plan using frontend camelCase payload."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "planName": "Owner Gold Plan",
            "planType": "Owner",
            "price": 1999,
            "billingCycle": "Monthly",
            "maxListings": 10,
            "contactReveals": 25,
            "listingDuration": 30,
            "features": ["10 Listings", "10 Verified Listings"],
            "displayOrder": 1,
            "popularBadge": False,
            "status": True,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["planName"], "Owner Gold Plan")
        self.assertEqual(res.data["planType"], "Owner")
        self.assertEqual(res.data["role_type"], PlanRole.OWNER)
        self.assertEqual(res.data["billingCycle"], "Monthly")
        self.assertEqual(res.data["billing_cycle"], BillingCycle.MONTHLY)
        self.assertEqual(res.data["maxListings"], 10)
        self.assertEqual(res.data["contactReveals"], 25)
        self.assertEqual(res.data["listingDuration"], 30)
        self.assertEqual(res.data["displayOrder"], 1)
        self.assertFalse(res.data["popularBadge"])
        self.assertTrue(res.data["status"])
        self.assertTrue(len(res.data["code"]) > 0)

    def test_create_agent_plan(self):
        """Test creating an Agent plan."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "planName": "Agent Pro Monthly",
            "planType": "Agent",
            "price": 4999,
            "billingCycle": "Quarterly",
            "maxListings": 50,
            "contactReveals": 100,
            "listingDuration": 90,
            "features": ["50 Listings"],
            "displayOrder": 2,
            "popularBadge": True,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["role_type"], PlanRole.AGENT)
        self.assertEqual(res.data["planType"], "Agent")
        self.assertEqual(res.data["billing_cycle"], BillingCycle.QUARTERLY)
        self.assertEqual(res.data["duration_days"], 90)

    def test_create_builder_plan(self):
        """Test creating a Builder plan with unlimited limits."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "planName": "Builder Enterprise",
            "planType": "Builder",
            "price": 9999,
            "billingCycle": "Yearly",
            "maxListings": 999,
            "contactReveals": 999,
            "listingDuration": 365,
            "features": ["Unlimited Listings", "Unlimited Verified Listings"],
            "displayOrder": 3,
            "popularBadge": True,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["role_type"], PlanRole.BUILDER)
        self.assertEqual(res.data["planType"], "Builder")
        self.assertEqual(res.data["maxListings"], 999)
        self.assertEqual(res.data["contactReveals"], 999)

    def test_create_service_provider_plan_success(self):
        """Test creating a Service Provider plan with a valid service category."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "planName": "Pro Designer Plan",
            "planType": "Service Provider",
            "serviceProviderType": "Interior Designer",
            "price": 1499,
            "billingCycle": "Monthly",
            "maxListings": 20,
            "contactReveals": 50,
            "listingDuration": 60,
            "features": ["30 Listings", "10 Verified Listings"],
            "displayOrder": 1,
            "popularBadge": True,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["role_type"], PlanRole.SERVICE_PROVIDER)
        self.assertEqual(res.data["planType"], "Service Provider")
        self.assertEqual(res.data["serviceProviderType"], "Interior Designer")
        self.assertEqual(res.data["service_provider_type"], "Interior Designer")

    def test_all_six_service_provider_types_accepted(self):
        """Test all 6 service provider types are accepted."""
        self.client.force_authenticate(user=self.admin)
        types = [
            "Interior Designer",
            "Painting Service",
            "Civil Contractor",
            "Plumbing Service",
            "Electrical Service",
            "Venue / Hall Rental",
        ]
        for idx, p_type in enumerate(types, start=1):
            payload = {
                "planName": f"Plan for {p_type}",
                "planType": "Service Provider",
                "serviceProviderType": p_type,
                "price": 999 + idx,
                "billingCycle": "Monthly",
                "maxListings": 10,
                "contactReveals": 20,
                "listingDuration": 30,
                "features": ["10 Listings"],
                "displayOrder": idx,
            }
            res = self.client.post("/api/subscriptions/plans/", payload, format="json")
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, f"Failed for {p_type}")
            self.assertEqual(res.data["serviceProviderType"], p_type)

    def test_service_provider_missing_type_allowed_as_universal(self):
        """Test that Service Provider without serviceProviderType succeeds as universal (null category)."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "planName": "Universal SP Plan",
            "planType": "Service Provider",
            "serviceProviderType": "",
            "price": 999,
            "billingCycle": "Monthly",
            "maxListings": 10,
            "contactReveals": 20,
            "listingDuration": 30,
            "features": ["10 Listings"],
            "displayOrder": 1,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["role_type"], PlanRole.SERVICE_PROVIDER)
        self.assertEqual(res.data["serviceProviderType"], "")
        self.assertIsNone(res.data["service_provider_type"])

    def test_service_provider_invalid_type_fails(self):
        """Test that an unknown serviceProviderType returns 400."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "planName": "Invalid Type Plan",
            "planType": "Service Provider",
            "serviceProviderType": "Astronaut Services",
            "price": 999,
            "billingCycle": "Monthly",
            "maxListings": 10,
            "contactReveals": 20,
            "listingDuration": 30,
            "features": ["10 Listings"],
            "displayOrder": 1,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("serviceProviderType", res.data)

    def test_non_service_provider_clears_service_provider_type(self):
        """Test that if role is Owner or Agent, serviceProviderType is saved as null."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "planName": "Owner With Stray SP Type",
            "planType": "Owner",
            "serviceProviderType": "Interior Designer",
            "price": 999,
            "billingCycle": "Monthly",
            "maxListings": 5,
            "contactReveals": 10,
            "listingDuration": 30,
            "features": ["10 Listings"],
            "displayOrder": 1,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["serviceProviderType"], "")
        self.assertIsNone(res.data["service_provider_type"])

    def test_list_and_search_plans(self):
        """Test searching and filtering plans via GET /api/subscriptions/plans/."""
        self.client.force_authenticate(user=self.admin)
        SubscriptionPlan.objects.create(
            name="Searchable Alpha",
            role_type=PlanRole.OWNER,
            price=Decimal("500.00"),
            features=["10 Listings"],
            display_order=1,
        )
        SubscriptionPlan.objects.create(
            name="Plumbing Special",
            role_type=PlanRole.SERVICE_PROVIDER,
            service_provider_type=ServiceProviderType.PLUMBING_SERVICE,
            price=Decimal("1200.00"),
            features=["20 Listings"],
            display_order=2,
        )

        # Search by name
        res = self.client.get("/api/subscriptions/plans/?search=Alpha")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["planName"], "Searchable Alpha")

        # Filter by service provider type
        res = self.client.get("/api/subscriptions/plans/?service_provider_type=Plumbing Service")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["serviceProviderType"], "Plumbing Service")

        # Filter by role
        res = self.client.get("/api/subscriptions/plans/?role=Service Provider")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(all(p["planType"] == "Service Provider" for p in res.data))

    def test_toggle_plan_status(self):
        """Test toggling plan active status via /api/subscriptions/plans/<pk>/toggle-status/."""
        self.client.force_authenticate(user=self.admin)
        plan = SubscriptionPlan.objects.create(
            name="Toggle Me Plan",
            role_type=PlanRole.OWNER,
            price=Decimal("999.00"),
            features=["10 Listings"],
            is_active=True,
        )
        # Deactivate
        res = self.client.post(f"/api/subscriptions/plans/{plan.pk}/toggle-status/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data["status"])
        self.assertFalse(res.data["is_active"])
        plan.refresh_from_db()
        self.assertFalse(plan.is_active)

        # Reactivate
        res = self.client.post(f"/api/subscriptions/plans/{plan.pk}/toggle-status/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data["status"])
        self.assertTrue(res.data["is_active"])
        plan.refresh_from_db()
        self.assertTrue(plan.is_active)

    def test_update_and_delete_plan(self):
        """Test updating and deleting a plan."""
        self.client.force_authenticate(user=self.admin)
        plan = SubscriptionPlan.objects.create(
            name="Original Plan",
            role_type=PlanRole.OWNER,
            price=Decimal("1000.00"),
            features=["10 Listings"],
        )

        # Update
        update_payload = {"planName": "Updated Plan Name", "price": 1250}
        res = self.client.patch(f"/api/subscriptions/plans/{plan.pk}/", update_payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["planName"], "Updated Plan Name")
        self.assertEqual(Decimal(str(res.data["price"])), Decimal("1250.00"))

        # Delete
        del_res = self.client.delete(f"/api/subscriptions/plans/{plan.pk}/")
        self.assertEqual(del_res.status_code, status.HTTP_200_OK)
        self.assertFalse(SubscriptionPlan.objects.filter(pk=plan.pk).exists())

    def test_permissions_enforced_for_non_admin(self):
        """Test non-admin user cannot create or delete plans."""
        self.client.force_authenticate(user=self.regular_user)
        payload = {
            "planName": "Hacker Plan",
            "planType": "Owner",
            "price": 0,
            "billingCycle": "Monthly",
            "maxListings": 100,
            "contactReveals": 100,
            "listingDuration": 30,
            "features": ["100 Listings"],
            "displayOrder": 1,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_notification_payloads_contain_role_and_service_provider_type(self):
        """Test that user and admin notification payloads include role_type and service_provider_type."""
        from Subscriptions.models import UserSubscription
        from Subscriptions.notifications.payloads import (
            build_subscription_activated_payload,
            build_admin_subscription_alert_payload,
            build_subscription_expiry_alert_payload,
            build_plan_catalog_payload,
        )

        plan = SubscriptionPlan.objects.create(
            name="Elite Painting Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            service_provider_type=ServiceProviderType.PAINTING_SERVICE,
            price=Decimal("1999.00"),
            features=["20 Listings"],
            display_order=1,
        )

        user_sub = UserSubscription.objects.create(
            user=self.regular_user,
            plan=plan,
        )

        # 1. User activated payload
        user_payload = build_subscription_activated_payload(user_sub)
        self.assertEqual(user_payload["role_type"], PlanRole.SERVICE_PROVIDER)
        self.assertEqual(user_payload["service_provider_type"], "Painting Service")
        self.assertIn("Painting Service", user_payload["message"])

        # 2. Admin alert payload
        admin_payload = build_admin_subscription_alert_payload(user_sub)
        self.assertEqual(admin_payload["role_type"], PlanRole.SERVICE_PROVIDER)
        self.assertEqual(admin_payload["service_provider_type"], "Painting Service")
        self.assertIn("Painting Service", admin_payload["message"])

        # 3. Expiry alert payload
        expiry_payload = build_subscription_expiry_alert_payload(user_sub)
        self.assertEqual(expiry_payload["role_type"], PlanRole.SERVICE_PROVIDER)
        self.assertEqual(expiry_payload["service_provider_type"], "Painting Service")

        # 4. Catalog payload
        catalog_payload = build_plan_catalog_payload(plan, "plan_created")
        self.assertEqual(catalog_payload["notification_type"], "plan_created")
        self.assertEqual(catalog_payload["role_type"], PlanRole.SERVICE_PROVIDER)
        self.assertEqual(catalog_payload["service_provider_type"], "Painting Service")
        self.assertIn("Painting Service", catalog_payload["message"])

    def test_patch_service_provider_plan_partial_and_slug(self):
        """Test partial PATCH updates on a Service Provider plan without requiring re-sending category."""
        self.client.force_authenticate(user=self.admin)
        plan = SubscriptionPlan.objects.create(
            name="Original SP Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            service_provider_type=ServiceProviderType.PLUMBING_SERVICE,
            price=Decimal("1500.00"),
            features=["15 Listings"],
            display_order=1,
        )

        # 1. Partial update with only price (serviceProviderType omitted)
        res = self.client.patch(f"/api/subscriptions/plans/{plan.id}/", {"price": 1750}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(str(res.data["price"])), Decimal("1750.00"))
        self.assertEqual(res.data["serviceProviderType"], "Plumbing Service")

        # 2. Partial update with blank serviceProviderType (frontend form default) preserves existing
        res2 = self.client.patch(f"/api/subscriptions/plans/{plan.id}/", {"price": 1800, "serviceProviderType": ""}, format="json")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(str(res2.data["price"])), Decimal("1800.00"))
        self.assertEqual(res2.data["serviceProviderType"], "Plumbing Service")

        # 3. Update with slug format
        res3 = self.client.patch(f"/api/subscriptions/plans/{plan.id}/", {"serviceProviderType": "electrical_service"}, format="json")
        self.assertEqual(res3.status_code, status.HTTP_200_OK)
        self.assertEqual(res3.data["serviceProviderType"], "Electrical Service")

    def test_create_and_verify_all_four_plan_types_and_metadata(self):
        """
        Verify creation of all 4 plan types across roles and platforms:
        1. SUBSCRIPTION (Monthly/Quarterly/Yearly/Lifetime recurring membership)
        2. POST_PLAN (Pay-per-post / Ad pack for property listings)
        3. SHOW_ON_TOP (Top-slot search boost / featured promotion)
        4. VERIFIED_TAG (Physical field verification - Pay Once / One-Time)
        Ensures slug de-duplication, correct filtering, and metadata endpoints.
        """
        self.client.force_authenticate(user=self.admin)

        # 1. SUBSCRIPTION
        res_sub = self.client.post("/api/subscriptions/plans/", {
            "planName": "Owner Platinum Membership",
            "planCategory": "Subscription Plan",
            "roleType": "Owner",
            "price": 2499,
            "billingCycle": "Monthly",
            "maxListings": 20,
            "contactReveals": 50,
            "listingDuration": 60,
            "features": ["20 Listings", "50 Reveals"],
            "displayOrder": 1,
            "popularBadge": True,
            "status": True,
        }, format="json")
        self.assertEqual(res_sub.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_sub.data["plan_type"], PlanType.SUBSCRIPTION)
        self.assertEqual(res_sub.data["role_type"], PlanRole.OWNER)
        self.assertEqual(res_sub.data["maxListings"], 20)
        self.assertEqual(res_sub.data["contactReveals"], 50)
        self.assertFalse(res_sub.data.get("is_one_time", False))

        # 2. POST_PLAN
        res_post = self.client.post("/api/subscriptions/plans/", {
            "planName": "Agent 10-Property Post Pack",
            "planCategory": "Post Plan",
            "roleType": "Agent",
            "price": 1999,
            "maxListings": 10,
            "listingDuration": 60,
            "features": ["10 Property Listings"],
            "status": True,
        }, format="json")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_post.data["plan_type"], PlanType.POST_PLAN)
        self.assertEqual(res_post.data["role_type"], PlanRole.AGENT)
        self.assertEqual(res_post.data["maxListings"], 10)

        # 3. SHOW_ON_TOP
        res_boost = self.client.post("/api/subscriptions/plans/", {
            "planName": "Builder 15-Day Top Boost",
            "planCategory": "Show on Top",
            "roleType": "Builder",
            "price": 799,
            "durationDays": 15,
            "features": ["15 Days Top Slot", "Gold Featured Star"],
            "status": True,
        }, format="json")
        self.assertEqual(res_boost.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_boost.data["plan_type"], PlanType.SHOW_ON_TOP)
        self.assertEqual(res_boost.data["role_type"], PlanRole.BUILDER)
        self.assertEqual(res_boost.data["duration_days"], 15)

        # 4. VERIFIED_TAG
        res_tag = self.client.post("/api/subscriptions/plans/", {
            "planCategory": "Verified Tag",
            "roleType": "Owner",
            "price": 999,
            # Pass extraneous subscription fields to ensure serializer cleans them
            "billingCycle": "Monthly",
            "maxListings": 5,
            "durationDays": 30,
            "status": True,
        }, format="json")
        self.assertEqual(res_tag.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_tag.data["plan_type"], PlanType.VERIFIED_TAG)
        self.assertEqual(res_tag.data["role_type"], PlanRole.OWNER)
        self.assertTrue(res_tag.data.get("is_one_time"))
        self.assertEqual(res_tag.data.get("payment_type"), "ONE_TIME")
        self.assertNotIn("billing_cycle", res_tag.data)
        self.assertNotIn("max_listings", res_tag.data)
        self.assertNotIn("duration_days", res_tag.data)

        # 5. Collision test: create duplicate named plan
        res_dup = self.client.post("/api/subscriptions/plans/", {
            "planName": "Owner Platinum Membership",
            "planCategory": "Subscription Plan",
            "roleType": "Owner",
            "price": 2999,
            "billingCycle": "Monthly",
        }, format="json")
        self.assertEqual(res_dup.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(res_sub.data["code"], res_dup.data["code"])

        # 6. Verify GET filter isolation for all 4 types
        for pt in [PlanType.SUBSCRIPTION, PlanType.POST_PLAN, PlanType.SHOW_ON_TOP, PlanType.VERIFIED_TAG]:
            res_filt = self.client.get(f"/api/subscriptions/plans/?plan_type={pt}&all=true")
            self.assertEqual(res_filt.status_code, status.HTTP_200_OK)
            self.assertTrue(all(p["plan_type"] == pt for p in res_filt.data))

        # 7. Metadata endpoint check
        res_meta = self.client.get("/api/subscriptions/plan-types/")
        self.assertEqual(res_meta.status_code, status.HTTP_200_OK)
        meta_types = [p["value"] for p in res_meta.data]
        self.assertIn(PlanType.SUBSCRIPTION, meta_types)
        self.assertIn(PlanType.POST_PLAN, meta_types)
        self.assertIn(PlanType.SHOW_ON_TOP, meta_types)
        self.assertIn(PlanType.VERIFIED_TAG, meta_types)



class SubscriptionRenewalSweepAndAlertTests(TestCase):
    def setUp(self):
        from django.utils import timezone
        from datetime import timedelta
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from LoginAccess.models import InAppNotification

        self.now = timezone.now()

        # 1. Agent
        self.agent = User.objects.create_user(
            name="Agent Sub User",
            email="agent.sub.test@example.com",
            mobile_number="9871100001",
            password="Password123!",
            role="BUILDER_AGENT",
            is_active=True,
        )
        self.agent_plan = SubscriptionPlan.objects.create(
            name="Agent Pro Plan",
            role_type=PlanRole.AGENT,
            price=Decimal("2999.00"),
            duration_days=30,
        )
        self.agent_sub = UserSubscription.objects.create(
            user=self.agent,
            plan=self.agent_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=self.now - timedelta(days=23),
            expires_at=self.now + timedelta(days=7),  # 7-day milestone
        )

        # 2. Builder / Developer
        self.builder = User.objects.create_user(
            name="Builder Sub User",
            email="builder.sub.test@example.com",
            mobile_number="9871100002",
            password="Password123!",
            role="BUILDER",
            is_active=True,
        )
        self.builder_plan = SubscriptionPlan.objects.create(
            name="Developer Enterprise Plan",
            role_type=PlanRole.BUILDER,
            price=Decimal("9999.00"),
            duration_days=30,
        )
        self.builder_sub = UserSubscription.objects.create(
            user=self.builder,
            plan=self.builder_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=self.now - timedelta(days=27),
            expires_at=self.now + timedelta(days=3),  # 3-day milestone
        )

        # 3. Service Provider
        self.provider = User.objects.create_user(
            name="Plumbing Provider User",
            email="provider.sub.test@example.com",
            mobile_number="9871100003",
            password="Password123!",
            role="SERVICE_PROVIDER",
            is_active=True,
        )
        self.provider_plan = SubscriptionPlan.objects.create(
            name="Provider Standard Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            service_provider_type=ServiceProviderType.PLUMBING_SERVICE,
            price=Decimal("1499.00"),
            duration_days=30,
        )
        self.provider_sub = UserSubscription.objects.create(
            user=self.provider,
            plan=self.provider_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=self.now - timedelta(days=29),
            expires_at=self.now + timedelta(days=1),  # 1-day milestone
        )

        # 4. Past-due Owner
        self.owner = User.objects.create_user(
            name="Expired Owner User",
            email="owner.sub.test@example.com",
            mobile_number="9871100004",
            password="Password123!",
            role="OWNER",
            is_active=True,
        )
        self.owner_plan = SubscriptionPlan.objects.create(
            name="Owner Premium Plan",
            role_type=PlanRole.OWNER,
            price=Decimal("999.00"),
            duration_days=30,
        )
        self.owner_sub = UserSubscription.objects.create(
            user=self.owner,
            plan=self.owner_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=self.now - timedelta(days=31),
            expires_at=self.now - timedelta(hours=2),  # Past-due
        )

    def test_sweep_dispatches_multistage_renewal_alerts(self):
        """Sweep task triggers 7d, 3d, 1d reminders and marks past-due as expired."""
        from Subscriptions.tasks import sweep_subscription_expiries_and_reminders_task
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from LoginAccess.models import InAppNotification

        summary = sweep_subscription_expiries_and_reminders_task()

        # 1. Past-due owner sub transitioned to EXPIRED
        self.assertEqual(summary["expired_count"], 1)
        self.owner_sub.refresh_from_db()
        self.assertEqual(self.owner_sub.status, SubscriptionStatus.EXPIRED)

        # 2. Reminders sent for Agent (7d), Builder (3d), Provider (1d)
        self.assertEqual(summary["reminders_sent"], 3)
        by_role = summary.get("reminders_by_role", {})
        self.assertEqual(by_role.get("AGENT"), 1)
        self.assertEqual(by_role.get("BUILDER"), 1)
        self.assertEqual(by_role.get("SERVICE_PROVIDER"), 1)

        # 3. Verify Agent received InAppNotification with role action_url
        agent_notifs = InAppNotification.objects.filter(recipient=self.agent)
        self.assertTrue(agent_notifs.exists())
        agent_n = agent_notifs.first()
        self.assertIn("Renewal Advisory", agent_n.title)
        self.assertEqual(agent_n.action_url, "/agent/subscription")

        # 4. Verify Builder received Urgent warning with role action_url
        builder_notifs = InAppNotification.objects.filter(recipient=self.builder)
        self.assertTrue(builder_notifs.exists())
        builder_n = builder_notifs.first()
        self.assertIn("Urgent", builder_n.title)
        self.assertEqual(builder_n.action_url, "/builder/subscription")

        # 5. Verify Service Provider received Final Notice with role action_url
        provider_notifs = InAppNotification.objects.filter(recipient=self.provider)
        self.assertTrue(provider_notifs.exists())
        provider_n = provider_notifs.first()
        self.assertIn("Final Notice", provider_n.title)
        self.assertEqual(provider_n.action_url, "/service-provider/subscription")

        # 6. Verify Deduplication prevents sending duplicate alerts on same day
        summary_repeat = sweep_subscription_expiries_and_reminders_task()
        self.assertEqual(summary_repeat["reminders_sent"], 0)


class UserPersonalizedDiscountPlanTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Platform Admin
        self.admin = User.objects.create_user(
            name="Admin Officer",
            email="admin.personalized@citynest.com",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
        )

        # Target Owner User (User A)
        self.owner_a = User.objects.create_user(
            name="Owner Alice",
            email="alice.owner@citynest.com",
            password="AlicePassword123!",
            role="OWNER",
        )

        # Another Owner User (User B)
        self.owner_b = User.objects.create_user(
            name="Owner Bob",
            email="bob.owner@citynest.com",
            password="BobPassword123!",
            role="OWNER",
        )

        # Standard public owner plan
        self.public_plan = SubscriptionPlan.objects.create(
            name="Owner Standard Public Plan",
            role_type=PlanRole.OWNER,
            price=Decimal("1999.00"),
            billing_cycle=BillingCycle.MONTHLY,
            duration_days=30,
            max_listings=5,
            is_active=True,
            is_custom=False,
            target_user=None,
        )

    def test_admin_can_create_custom_discounted_plan_for_specific_user(self):
        """Admin can create a private, discounted plan targeted to a user by their user_id."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "planName": "Alice Special VIP Plan",
            "roleType": "Owner",
            "targetUserId": self.owner_a.user_id,
            "originalPrice": 2999,
            "price": 999,
            "discountLabel": "67% Special Discount",
            "billingCycle": "Monthly",
            "maxListings": 15,
            "contactReveals": 50,
            "listingDuration": 60,
            "features": ["15 Listings", "Special Rate"],
            "status": True,
        }
        res = self.client.post("/api/subscriptions/plans/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["planName"], "Alice Special VIP Plan")
        self.assertTrue(res.data["is_custom"])
        self.assertTrue(res.data["isCustom"])
        self.assertEqual(res.data["target_user_id"], self.owner_a.user_id)
        self.assertEqual(res.data["targetUserId"], self.owner_a.user_id)
        self.assertEqual(res.data["original_price"], 2999.0)
        self.assertEqual(res.data["price"], "999.00")
        self.assertEqual(res.data["discount_label"], "67% Special Discount")
        self.assertTrue(res.data["has_discount"])
        self.assertEqual(res.data["discount_percentage"], 67)

        # Verify in-app notification sent to Alice
        from LoginAccess.models import InAppNotification
        notifs = InAppNotification.objects.filter(recipient=self.owner_a).order_by("-created_at")
        self.assertTrue(notifs.exists())
        self.assertIn("Special Offer", notifs.first().title)

    def test_custom_plan_isolation_between_users(self):
        """Custom plan is visible to target user, but completely hidden from other users of the same role."""
        # 1. Admin creates custom discounted plan for Alice
        custom_plan = SubscriptionPlan.objects.create(
            name="Alice Exclusive Offer",
            role_type=PlanRole.OWNER,
            target_user=self.owner_a,
            is_custom=True,
            original_price=Decimal("2500.00"),
            price=Decimal("799.00"),
            discount_label="Super Saver",
            billing_cycle=BillingCycle.MONTHLY,
            duration_days=30,
            max_listings=10,
            is_active=True,
        )

        # 2. Target user Alice checks available plans: Alice MUST see her custom plan
        self.client.force_authenticate(user=self.owner_a)
        res_a = self.client.get("/api/subscriptions/plans/available/")
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        alice_plan_names = [p.get("planName") or p.get("name") for p in res_a.data]
        self.assertIn("Alice Exclusive Offer", alice_plan_names)
        self.assertIn("Owner Standard Public Plan", alice_plan_names)

        # Alice's custom plan has discount metadata
        alice_custom_item = next(p for p in res_a.data if (p.get("planName") or p.get("name")) == "Alice Exclusive Offer")
        self.assertTrue(alice_custom_item["is_custom"])
        self.assertEqual(alice_custom_item["original_price"], 2500.0)
        self.assertEqual(float(alice_custom_item["price"]), 799.0)
        self.assertEqual(alice_custom_item["discount_percentage"], 68)
        self.assertTrue(alice_custom_item["has_discount"])

        # 3. Bob (another Owner) checks available plans: Bob must NOT see Alice's custom plan!
        self.client.force_authenticate(user=self.owner_b)
        res_b = self.client.get("/api/subscriptions/plans/available/")
        self.assertEqual(res_b.status_code, status.HTTP_200_OK)
        bob_plan_names = [p.get("planName") or p.get("name") for p in res_b.data]
        self.assertNotIn("Alice Exclusive Offer", bob_plan_names)
        self.assertIn("Owner Standard Public Plan", bob_plan_names)

        # 4. Public unauthenticated user checks /api/subscriptions/plans/: Must NOT see custom plan
        self.client.logout()
        res_pub = self.client.get("/api/subscriptions/plans/?role=Owner")
        self.assertEqual(res_pub.status_code, status.HTTP_200_OK)
        pub_plan_names = [p["planName"] for p in res_pub.data]
        self.assertNotIn("Alice Exclusive Offer", pub_plan_names)
        self.assertIn("Owner Standard Public Plan", pub_plan_names)

    def test_admin_filters_for_custom_plans(self):
        """Admin can filter plans by target user and is_custom flag."""
        SubscriptionPlan.objects.create(
            name="Alice Exclusive Offer",
            role_type=PlanRole.OWNER,
            target_user=self.owner_a,
            is_custom=True,
            price=Decimal("799.00"),
            is_active=True,
        )

        self.client.force_authenticate(user=self.admin)
        # Filter by target_user
        res_target = self.client.get(f"/api/subscriptions/plans/?target_user={self.owner_a.user_id}")
        self.assertEqual(res_target.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_target.data), 1)
        self.assertEqual(res_target.data[0]["planName"], "Alice Exclusive Offer")

        # Filter by is_custom=true
        res_custom = self.client.get("/api/subscriptions/plans/?is_custom=true")
        self.assertEqual(res_custom.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_custom.data), 1)

    def test_admin_assign_plan_endpoint_activate_now(self):
        """Admin can directly assign and activate a plan for a user with discount overrides."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "user_id": self.owner_a.user_id,
            "plan_id": self.public_plan.id,
            "discounted_price": 499.00,
            "original_price": 1999.00,
            "discount_label": "Special 75% Off Offer",
            "duration_days": 45,
            "action": "activate_now",
            "notes": "Approved by senior management",
        }
        res = self.client.post("/api/subscriptions/admin/assign-plan/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res.data["success"])
        self.assertEqual(res.data["user"]["user_id"], self.owner_a.user_id)
        self.assertEqual(res.data["subscription"]["status"], "ACTIVE")

        # Verify owner_a status and subscription
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        active_sub = UserSubscription.objects.filter(user=self.owner_a, status=SubscriptionStatus.ACTIVE).first()
        self.assertIsNotNone(active_sub)
        self.assertEqual(active_sub.plan.price, Decimal("499.00"))
        self.assertEqual(active_sub.plan.original_price, Decimal("1999.00"))
        self.assertEqual(active_sub.plan.target_user, self.owner_a)
        self.assertTrue(active_sub.plan.is_custom)

        self.owner_a.refresh_from_db()
        self.assertEqual(self.owner_a.plan_type, "PAID")
        self.assertEqual(self.owner_a.payment_status, "PAID")

        # Verify invoice & PaymentTransaction were generated for the discounted assignment
        self.assertIsNotNone(res.data["invoice"])
        self.assertTrue(res.data["invoice_number"].startswith("INV-"))
        self.assertEqual(res.data["invoice"]["total_amount"], 499.0)
        res_adm_inv = self.client.get("/api/payments/admin/invoices/")
        self.assertEqual(res_adm_inv.status_code, status.HTTP_200_OK)
        self.assertEqual(res_adm_inv.data["total_invoices"], 1)
        self.assertEqual(res_adm_inv.data["invoices"][0]["invoice_number"], res.data["invoice_number"])
        res_pdf = self.client.get(res.data["invoice_download_url"])
        self.assertEqual(res_pdf.status_code, status.HTTP_200_OK)
        self.assertTrue(res_pdf.content.startswith(b"%PDF-1.4"))

    def test_admin_assign_plan_all_types(self):
        """Admin can assign and activate POST_PLAN, SHOW_ON_TOP, and VERIFIED_TAG."""
        from Subscriptions.models import PlanType, UserSubscription, SubscriptionStatus
        from Listings.models import PropertyListing

        self.client.force_authenticate(user=self.admin)

        # 1. Assign Post Pack (POST_PLAN)
        res_post = self.client.post("/api/subscriptions/admin/assign-plan/", {
            "user_id": self.owner_a.user_id,
            "name": "Custom 10-Post Pack",
            "plan_type": PlanType.POST_PLAN,
            "role_type": "OWNER",
            "price": 299.00,
            "max_listings": 10,
            "action": "activate_now",
        }, format="json")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        self.assertIsNotNone(res_post.data["invoice"])
        self.assertEqual(res_post.data["invoice"]["plan_type"], PlanType.POST_PLAN)
        self.assertTrue(UserSubscription.objects.filter(
            user=self.owner_a, plan__plan_type=PlanType.POST_PLAN, status=SubscriptionStatus.ACTIVE
        ).exists())

        # 2. Assign Verified Tag (VERIFIED_TAG)
        res_verif = self.client.post("/api/subscriptions/admin/assign-plan/", {
            "user_id": self.owner_a.user_id,
            "name": "Custom Physical Verification",
            "plan_type": PlanType.VERIFIED_TAG,
            "role_type": "OWNER",
            "price": 0.00,
            "action": "activate_now",
        }, format="json")
        self.assertEqual(res_verif.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(res_verif.data["invoice"])
        self.owner_a.refresh_from_db()
        self.assertTrue(self.owner_a.is_verified)
        self.assertEqual(self.owner_a.verification_status, "VERIFIED")

    def test_non_admin_cannot_assign_plan(self):
        """Non-admin user receives 403 Forbidden on assign-plan endpoint."""
        self.client.force_authenticate(user=self.owner_a)
        res = self.client.post("/api/subscriptions/admin/assign-plan/", {
            "user_id": self.owner_b.user_id,
            "plan_id": self.public_plan.id,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_single_use_plan_auto_deactivates_on_payment_verification(self):
        """A single-use personalized plan increments redemption count and auto-deactivates upon successful checkout."""
        import hmac, hashlib
        from django.conf import settings
        from Subscriptions.models import SubscriptionPlan, PlanRole

        custom_plan = SubscriptionPlan.objects.create(
            name="Single Use VIP Discount",
            role_type=PlanRole.OWNER,
            price=Decimal("199.00"),
            original_price=Decimal("999.00"),
            target_user=self.owner_a,
            is_custom=True,
            single_use=True,
            max_redemptions=1,
            redemption_count=0,
            is_active=True,
        )

        secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        order_id = "order_mock_test_single_use"
        payment_id = "pay_mock_test_single_use"
        sig = hmac.new(secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

        self.client.force_authenticate(user=self.owner_a)
        res = self.client.post("/api/subscriptions/plans/verify-payment/", {
            "plan_id": custom_plan.id,
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": sig,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        custom_plan.refresh_from_db()
        self.assertEqual(custom_plan.redemption_count, 1)
        self.assertFalse(custom_plan.is_active)
        self.assertFalse(custom_plan.is_offer_valid)

        # Attempting to use the deactivated / exhausted plan again must be rejected
        order_id_2 = "order_mock_test_single_use_2"
        payment_id_2 = "pay_mock_test_single_use_2"
        sig_2 = hmac.new(secret.encode("utf-8"), f"{order_id_2}|{payment_id_2}".encode("utf-8"), hashlib.sha256).hexdigest()
        res_retry = self.client.post("/api/subscriptions/plans/verify-payment/", {
            "plan_id": custom_plan.id,
            "razorpay_order_id": order_id_2,
            "razorpay_payment_id": payment_id_2,
            "razorpay_signature": sig_2,
        }, format="json")
        self.assertEqual(res_retry.status_code, status.HTTP_400_BAD_REQUEST)

    def test_expired_offer_is_hidden_and_rejected_at_checkout(self):
        """Plans past their offer_expires_at deadline are hidden from available plans and rejected at checkout."""
        from Subscriptions.models import SubscriptionPlan, PlanRole
        from django.utils import timezone
        from datetime import timedelta

        expired_plan = SubscriptionPlan.objects.create(
            name="Expired Flash Deal",
            role_type=PlanRole.OWNER,
            price=Decimal("99.00"),
            target_user=self.owner_a,
            is_custom=True,
            offer_expires_at=timezone.now() - timedelta(hours=2),
            is_active=True,
        )

        self.client.force_authenticate(user=self.owner_a)

        # 1. Hidden from /api/subscriptions/plans/available/
        res_avail = self.client.get("/api/subscriptions/plans/available/")
        self.assertEqual(res_avail.status_code, status.HTTP_200_OK)
        avail_ids = [p.get("id") or p.get("plan_id") for p in res_avail.data]
        self.assertNotIn(expired_plan.id, avail_ids)

        # 2. Rejected at initiate
        res_init = self.client.post("/api/subscriptions/plans/initiate/", {"plan_id": expired_plan.id}, format="json")
        self.assertEqual(res_init.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Rejected at select
        res_sel = self.client.post("/api/subscriptions/plans/select/", {"plan_id": expired_plan.id}, format="json")
        self.assertEqual(res_sel.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Rejected at verify-payment
        res_verif = self.client.post("/api/subscriptions/plans/verify-payment/", {
            "plan_id": expired_plan.id,
            "razorpay_order_id": "order_mock_exp",
            "razorpay_payment_id": "pay_mock_exp",
        }, format="json")
        self.assertEqual(res_verif.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_plan_tabs_filter(self):
        """Admin can filter plans using ?tab=standard, ?tab=custom, or ?tab=vip."""
        from Subscriptions.models import SubscriptionPlan, PlanRole
        SubscriptionPlan.objects.create(
            name="Custom VIP Plan for Filter Test",
            role_type=PlanRole.OWNER,
            price=Decimal("150.00"),
            target_user=self.owner_a,
            is_custom=True,
            is_active=True,
        )

        self.client.force_authenticate(user=self.admin)

        # tab=standard should return standard plans and omit custom plans
        res_std = self.client.get("/api/subscriptions/plans/?tab=standard")
        self.assertEqual(res_std.status_code, status.HTTP_200_OK)
        for p in res_std.data:
            self.assertFalse(p.get("is_custom") or p.get("isCustom"))

        # tab=custom should return only custom plans
        res_cust = self.client.get("/api/subscriptions/plans/?tab=custom")
        self.assertEqual(res_cust.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res_cust.data), 1)
        for p in res_cust.data:
            self.assertTrue(p.get("is_custom") or p.get("isCustom"))

    def test_user_cannot_checkout_another_users_plan(self):
        """A user attempting to initiate or select another user's personalized plan is rejected with 403 Forbidden."""
        from Subscriptions.models import SubscriptionPlan, PlanRole
        custom_plan = SubscriptionPlan.objects.create(
            name="Private Plan for Owner A",
            role_type=PlanRole.OWNER,
            price=Decimal("199.00"),
            target_user=self.owner_a,
            is_custom=True,
            is_active=True,
        )

        # Owner B tries to initiate checkout for Owner A's plan
        self.client.force_authenticate(user=self.owner_b)
        res_init = self.client.post("/api/subscriptions/plans/initiate/", {"plan_id": custom_plan.id}, format="json")
        self.assertEqual(res_init.status_code, status.HTTP_403_FORBIDDEN)

        # Owner B tries to select Owner A's plan
        res_sel = self.client.post("/api/subscriptions/plans/select/", {"plan_id": custom_plan.id}, format="json")
        self.assertEqual(res_sel.status_code, status.HTTP_403_FORBIDDEN)

        # Owner B tries to verify payment for Owner A's plan
        res_ver = self.client.post("/api/subscriptions/plans/verify-payment/", {
            "plan_id": custom_plan.id,
            "razorpay_order_id": "order_mock_hacker",
            "razorpay_payment_id": "pay_mock_hacker",
        }, format="json")
        self.assertEqual(res_ver.status_code, status.HTTP_403_FORBIDDEN)


@override_settings(RAZORPAY_KEY_ID="rzp_test_CityNestMock", RAZORPAY_KEY_SECRET="mock_secret")
class SubscriptionAndOverrideGSTTests(TestCase):
    """Verify configurable GST % across all 4 SubscriptionPlan types and all 4 Plan Override flows."""

    def setUp(self):
        from rest_framework.test import APIClient
        from LoginAccess.models import Admin

        self.client = APIClient()
        self.admin = Admin.objects.create_user(
            email="gst_admin@example.com",
            password="pass",
            name="GST Admin",
            role="ADMIN",
            is_admin=True,
        )
        self.owner = Admin.objects.create_user(
            email="gst_owner@example.com",
            password="pass",
            name="GST Owner",
            role="OWNER",
        )
        self.builder = Admin.objects.create_user(
            email="gst_builder@example.com",
            password="pass",
            name="GST Builder",
            role="BUILDER",
        )
        self.provider_user = Admin.objects.create_user(
            email="gst_sp@example.com",
            password="pass",
            name="GST SP",
            role="SERVICE_PROVIDER",
        )

    def test_all_four_plan_types_with_configurable_gst(self):
        """Admin creates all 4 plan types with custom GST % and backend auto-calculates gst_amount & total_price."""
        self.client.force_authenticate(user=self.admin)
        cases = [
            ("SUBSCRIPTION", "1000.00", "18.00", 180.0, 1180.0),
            ("POST_PLAN", "500.00", "12.00", 60.0, 560.0),
            ("SHOW_ON_TOP", "299.00", "5.00", 14.95, 313.95),
            ("VERIFIED_TAG", "199.00", "28.00", 55.72, 254.72),
        ]
        for idx, (ptype, price, gst_pct, expected_gst, expected_total) in enumerate(cases):
            res = self.client.post("/api/subscriptions/plans/", {
                "planName": f"GST {ptype} {idx}",
                "planCategory": ptype,
                "roleType": "OWNER",
                "price": price,
                "gstPercentage": gst_pct,
            }, format="json")
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
            self.assertEqual(res.data["gst_percentage"], float(gst_pct))
            self.assertEqual(res.data["gstPercentage"], float(gst_pct))
            self.assertEqual(res.data["gst_amount"], expected_gst)
            self.assertEqual(res.data["gstAmount"], expected_gst)
            self.assertEqual(res.data["total_price"], expected_total)
            self.assertEqual(res.data["totalPrice"], expected_total)

    def test_gst_percentage_validation(self):
        """Rejects negative or >100 gst_percentage."""
        self.client.force_authenticate(user=self.admin)
        res_neg = self.client.post("/api/subscriptions/plans/", {
            "name": "Bad GST Neg",
            "role_type": "OWNER",
            "price": "100.00",
            "gst_percentage": "-5.00",
        }, format="json")
        self.assertEqual(res_neg.status_code, status.HTTP_400_BAD_REQUEST)

        res_high = self.client.post("/api/subscriptions/plans/", {
            "name": "Bad GST High",
            "role_type": "OWNER",
            "price": "100.00",
            "gst_percentage": "105.00",
        }, format="json")
        self.assertEqual(res_high.status_code, status.HTTP_400_BAD_REQUEST)

    def test_plan_types_metadata_includes_gst_percentage(self):
        """GET /api/subscriptions/plan-types/ includes gstPercentage in applicable_fields for all 4 types."""
        res = self.client.get("/api/subscriptions/plan-types/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 4)
        for item in res.data:
            self.assertIn("gstPercentage", item["applicable_fields"])

    def test_subscription_checkout_charges_total_price_with_gst(self):
        """UserSelectPlanView and InitiateSubscribeView charge price + gst_amount in amount_paise."""
        plan = SubscriptionPlan.objects.create(
            name="Owner Pro GST",
            role_type=PlanRole.OWNER,
            price=Decimal("1000.00"),
            gst_percentage=Decimal("18.00"),
            is_active=True,
        )
        self.client.force_authenticate(user=self.owner)

        res_init = self.client.post("/api/subscriptions/subscribe/", {"plan_id": plan.id}, format="json")
        self.assertEqual(res_init.status_code, status.HTTP_200_OK)
        self.assertEqual(res_init.data["base_price"], 1000.0)
        self.assertEqual(res_init.data["gst_percentage"], 18.0)
        self.assertEqual(res_init.data["gst_amount"], 180.0)
        self.assertEqual(res_init.data["total_price"], 1180.0)
        self.assertEqual(res_init.data["amount"], 1180.0)
        self.assertEqual(res_init.data["amount_paise"], 118000)

        res_sel = self.client.post("/api/subscriptions/select-plan/", {"plan_id": plan.id}, format="json")
        self.assertEqual(res_sel.status_code, status.HTTP_200_OK)
        self.assertEqual(res_sel.data["total_price"], 1180.0)
        self.assertEqual(res_sel.data["amount_paise"], 118000)

    def test_admin_assign_plan_clones_and_overrides_gst(self):
        """AdminAssignPlanToUserView supports overriding gst_percentage on personalized plans."""
        base_plan = SubscriptionPlan.objects.create(
            name="Base Plan",
            role_type=PlanRole.OWNER,
            price=Decimal("2000.00"),
            gst_percentage=Decimal("18.00"),
            is_active=True,
        )
        self.client.force_authenticate(user=self.admin)
        res = self.client.post("/api/subscriptions/admin/assign-plan/", {
            "user_id": self.owner.user_id,
            "plan_id": base_plan.id,
            "discounted_price": "1000.00",
            "gst_percentage": "12.00",
            "action": "activate_now",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["plan"]["gst_percentage"], 12.0)
        self.assertEqual(res.data["plan"]["gst_amount"], 120.0)
        self.assertEqual(res.data["plan"]["total_price"], 1120.0)
        self.assertIsNotNone(res.data["invoice"])
        self.assertEqual(res.data["invoice"]["base_amount"], 1000.0)
        self.assertEqual(res.data["invoice"]["gst_percentage"], 12.0)
        self.assertEqual(res.data["invoice"]["gst_amount"], 120.0)
        self.assertEqual(res.data["invoice"]["total_amount"], 1120.0)

    def test_property_listing_plan_override_with_gst(self):
        """PropertyListing admin plan override sets override_gst_percentage and checkout charges total with GST."""
        from Listings.models import PropertyListing

        plan = SubscriptionPlan.objects.create(
            name="Owner Listing GST",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("2000.00"),
            gst_percentage=Decimal("18.00"),
            is_active=True,
        )
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="GST Test Flat",
            property_type="Apartment",
            listing_type="Sell",
            city="Pune",
            moderation_status="pending",
            selected_plan=plan,
            selected_plan_name=plan.name,
            selected_plan_price=plan.price,
        )

        self.client.force_authenticate(user=self.admin)
        res_mod = self.client.patch(f"/api/listings/admin/properties/{listing.listing_id}/status/", {
            "action": "APPROVE",
            "override_price": "1000.00",
            "override_gst_percentage": "12.00",
            "override_reason": "Special 12% GST offer",
        }, format="json")
        self.assertEqual(res_mod.status_code, status.HTTP_200_OK, res_mod.data)
        listing.refresh_from_db()
        self.assertTrue(listing.is_plan_overridden)
        self.assertEqual(listing.override_price, Decimal("1000.00"))
        self.assertEqual(listing.override_gst_percentage, Decimal("12.00"))

        self.client.force_authenticate(user=self.owner)
        res_opt = self.client.get(f"/api/listings/properties/{listing.listing_id}/payment-page/")
        self.assertEqual(res_opt.status_code, status.HTTP_200_OK)
        self.assertEqual(res_opt.data["base_amount"], 1000.0)
        self.assertEqual(res_opt.data["gst_percentage"], 12.0)
        self.assertEqual(res_opt.data["gst_amount"], 120.0)
        self.assertEqual(res_opt.data["amount_due"], 1120.0)

        res_act = self.client.post(f"/api/listings/properties/{listing.listing_id}/activate-plan/", {}, format="json")
        self.assertEqual(res_act.status_code, status.HTTP_200_OK, res_act.data)
        self.assertEqual(res_act.data["amount_paise"], 112000)
        self.assertEqual(res_act.data["gst_amount"], 120.0)
        self.assertEqual(res_act.data["total_price"], 1120.0)

    def test_builder_project_plan_override_with_gst(self):
        """BuilderProject admin plan override calculates GST and charges total in activate-plan."""
        from Builder.models import BuilderProject

        plan = SubscriptionPlan.objects.create(
            name="Builder Project GST",
            plan_type=PlanType.SUBSCRIPTION,
            role_type=PlanRole.BUILDER,
            price=Decimal("5000.00"),
            gst_percentage=Decimal("18.00"),
            is_active=True,
        )
        project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="GST Heights",
            city="Mumbai",
            moderation_status="pending",
            selected_plan=plan,
            selected_plan_name=plan.name,
            selected_plan_price=plan.price,
        )

        self.client.force_authenticate(user=self.admin)
        res_mod = self.client.patch(f"/api/builder/admin/projects/{project.project_id}/status/", {
            "action": "approve",
            "override_price": "3000.00",
            "override_gst_percentage": "18.00",
        }, format="json")
        self.assertEqual(res_mod.status_code, status.HTTP_200_OK, res_mod.data)
        project.refresh_from_db()
        self.assertEqual(project.override_gst_percentage, Decimal("18.00"))

        self.client.force_authenticate(user=self.builder)
        res_opt = self.client.get(f"/api/builder/projects/{project.project_id}/payment-page/")
        self.assertEqual(res_opt.status_code, status.HTTP_200_OK)
        self.assertEqual(res_opt.data["base_amount"], 3000.0)
        self.assertEqual(res_opt.data["gst_amount"], 540.0)
        self.assertEqual(res_opt.data["amount_due"], 3540.0)

        res_act = self.client.post(f"/api/builder/projects/{project.project_id}/activate-plan/", {}, format="json")
        self.assertEqual(res_act.status_code, status.HTTP_200_OK, res_act.data)
        self.assertEqual(res_act.data["amount_paise"], 354000)
        self.assertEqual(res_act.data["total_price"], 3540.0)

    def test_service_provider_plan_override_with_gst(self):
        """ProviderServiceListing admin plan override calculates GST and charges total in activate-plan."""
        from ServiceProvider.models import ServiceProviderProfile, ProviderServiceListing

        profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="GST Decor",
            city="Delhi",
        )
        plan = SubscriptionPlan.objects.create(
            name="SP Plan GST",
            plan_type=PlanType.SUBSCRIPTION,
            role_type=PlanRole.SERVICE_PROVIDER,
            price=Decimal("2000.00"),
            gst_percentage=Decimal("18.00"),
            is_active=True,
        )
        srv = ProviderServiceListing.objects.create(
            provider=profile,
            user=self.provider_user,
            title="GST Interior Service",
            provider_type="Interior Designer",
            city="Delhi",
            selected_plan=plan,
            selected_plan_name=plan.name,
            selected_plan_price=plan.price,
        )

        self.client.force_authenticate(user=self.admin)
        res_mod = self.client.post(f"/api/service-providers/admin/service-listings/{srv.listing_id}/approval/", {
            "action": "approve",
            "override_price": "1500.00",
            "override_gst_percentage": "10.00",
        }, format="json")
        self.assertEqual(res_mod.status_code, status.HTTP_200_OK, res_mod.data)
        srv.refresh_from_db()
        self.assertEqual(srv.override_gst_percentage, Decimal("10.00"))

        self.client.force_authenticate(user=self.provider_user)
        res_opt = self.client.get(f"/api/service-providers/service-listings/{srv.listing_id}/payment-page/")
        self.assertEqual(res_opt.status_code, status.HTTP_200_OK)
        self.assertEqual(res_opt.data["base_amount"], 1500.0)
        self.assertEqual(res_opt.data["gst_amount"], 150.0)
        self.assertEqual(res_opt.data["amount_due"], 1650.0)

        res_act = self.client.post(f"/api/service-providers/service-listings/{srv.listing_id}/activate-plan/", {}, format="json")
        self.assertEqual(res_act.status_code, status.HTTP_200_OK, res_act.data)
        self.assertEqual(res_act.data["amount_paise"], 165000)
        self.assertEqual(res_act.data["gst_amount"], 150.0)
        self.assertEqual(res_act.data["total_price"], 1650.0)

    def test_advertise_with_us_plan_override_with_gst(self):
        """AdvertisementRequest (Advertise With Us) admin plan override calculates GST and total_amount."""
        from Listings.models import AdvertisementRequest

        plan = SubscriptionPlan.objects.create(
            name="Ad Banner GST",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("4000.00"),
            gst_percentage=Decimal("18.00"),
            is_active=True,
        )
        ad_req = AdvertisementRequest.objects.create(
            user=self.owner,
            plan=plan,
            plan_name=plan.name,
            plan_price=plan.price,
            title="GST Ad Banner",
            city="Pune",
        )

        self.client.force_authenticate(user=self.admin)
        res_mod = self.client.post(f"/api/listings/admin/property-requests/{ad_req.request_id}/status/", {
            "action": "APPROVE",
            "override_price": "2000.00",
            "override_gst_percentage": "18.00",
        }, format="json")
        self.assertEqual(res_mod.status_code, status.HTTP_200_OK, res_mod.data)
        ad_req.refresh_from_db()
        self.assertEqual(ad_req.override_gst_percentage, Decimal("18.00"))

        res_bill = self.client.get(f"/api/listings/admin/property-requests/{ad_req.request_id}/send-payment-request/")
        self.assertEqual(res_bill.status_code, status.HTTP_200_OK)
        self.assertEqual(res_bill.data["base_amount"], 2000.0)
        self.assertEqual(res_bill.data["gst_percentage"], 18.0)
        self.assertEqual(res_bill.data["gst_amount"], 360.0)
        self.assertEqual(res_bill.data["total_amount"], 2360.0)




