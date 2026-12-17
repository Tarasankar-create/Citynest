from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus, PlanType
from Payments.models import PaymentTransaction, PaymentPurpose, PaymentMethod, PaymentStatus
from Payments.signals import fulfill_service
from Listings.models import PropertyListing, ModerationStatus

User = get_user_model()


class PropertyListingModerationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Admin user
        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.lst@citynest.com",
            mobile_number="9999900001",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
        )

        # Verified Owner user
        self.owner = User.objects.create_user(
            name="Verified Owner",
            email="owner.lst@citynest.com",
            mobile_number="9999900002",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )

        # Free Plan for Owner
        self.free_plan = SubscriptionPlan.objects.create(
            name="Free",
            code="owner-free-test",
            role_type="OWNER",
            price=Decimal("0.00"),
            duration_days=30,
            max_listings=5,
            is_active=True,
        )

        # Active free subscription for owner
        self.owner_sub = UserSubscription.objects.create(
            user=self.owner,
            plan=self.free_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=30),
        )

    def test_verified_user_listing_requires_admin_moderation(self):
        """Verified Owner posting an ad must start as PENDING and INACTIVE until Admin approves."""
        self.client.force_authenticate(user=self.owner)

        payload = {
            "listing_type": "Sale",
            "listing_title": "Modern 2BHK Apartment",
            "sale_type": "Resale",
            "property_type": "Flat",
            "full_address": "123 Main St",
            "city": "Bhubaneswar",
            "property_price": 4500000,
        }

        res = self.client.post("/api/listings/properties/", payload, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        listing_id = res.data["listing"]["listing_id"]
        listing = PropertyListing.objects.get(listing_id=listing_id)

        # Must be PENDING and INACTIVE
        self.assertEqual(listing.moderation_status, ModerationStatus.PENDING)
        self.assertFalse(listing.is_active)
        self.assertIn("pending admin verification", res.data["message"].lower())

        # Public marketplace should NOT include pending/inactive listings
        pub_res = self.client.get("/api/listings/properties/public/")
        self.assertEqual(pub_res.status_code, status.HTTP_200_OK)
        items = pub_res.data if isinstance(pub_res.data, list) else pub_res.data.get("results", [])
        pub_ids = [l["listing_id"] for l in items]
        self.assertNotIn(listing_id, pub_ids)

        # Anonymous detail fetch should return 404 for pending listing
        anon_client = APIClient()
        detail_res = anon_client.get(f"/api/listings/properties/public/{listing_id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_404_NOT_FOUND)

        # Admin approves the listing
        self.client.force_authenticate(user=self.admin)
        patch_res = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertEqual(listing.moderation_status, ModerationStatus.APPROVED)
        self.assertTrue(listing.is_active)

        # Now public marketplace SHOULD include approved listing
        pub_res2 = anon_client.get("/api/listings/properties/public/")
        items2 = pub_res2.data if isinstance(pub_res2.data, list) else pub_res2.data.get("results", [])
        pub_ids2 = [l["listing_id"] for l in items2]
        self.assertIn(listing_id, pub_ids2)

        # Anonymous detail fetch should now succeed
        detail_res2 = anon_client.get(f"/api/listings/properties/public/{listing_id}/")
        self.assertEqual(detail_res2.status_code, status.HTTP_200_OK)

    def test_admin_posting_is_directly_approved(self):
        """Admin posting directly on behalf of the platform is approved immediately."""
        self.client.force_authenticate(user=self.admin)

        payload = {
            "listing_type": "Sale",
            "listing_title": "Admin Verified Villa",
            "sale_type": "New",
            "property_type": "Villa",
            "full_address": "456 Admin Ave",
            "city": "Bhubaneswar",
            "property_price": 8500000,
        }

        res = self.client.post("/api/listings/properties/", payload, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        listing_id = res.data["listing"]["listing_id"]
        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertEqual(listing.moderation_status, ModerationStatus.APPROVED)
        self.assertTrue(listing.is_active)


class SubscriptionFulfillmentPreservationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            name="Paid Owner",
            email="paid.owner@citynest.com",
            mobile_number="9999900003",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )

        self.free_plan = SubscriptionPlan.objects.create(
            name="Free",
            code="owner-free-cat",
            role_type="OWNER",
            price=Decimal("0.00"),
            duration_days=10,
            max_listings=1,
            is_active=True,
            display_order=0,
        )

        self.basic_plan = SubscriptionPlan.objects.create(
            name="Basic",
            code="owner-basic-cat",
            role_type="OWNER",
            price=Decimal("1000.00"),
            duration_days=15,
            max_listings=5,
            is_active=True,
            display_order=1,
        )

    def test_fulfill_service_preserves_already_active_paid_subscription(self):
        """When verify_razorpay_payment has activated the Basic plan, fulfill_service must NOT downgrade to Free."""
        link_id = "plink_TestThWaNs"

        # Simulating active subscription already activated by payment verification
        sub = UserSubscription.objects.create(
            user=self.user,
            plan=self.basic_plan,
            status=SubscriptionStatus.ACTIVE,
            payment_link_id=link_id,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=15),
        )

        txn = PaymentTransaction.objects.create(
            user=self.user,
            purpose=PaymentPurpose.SUBSCRIPTION,
            gateway_order_id=link_id,
            reference_id=link_id,
            amount=Decimal("1000.00"),
            total_amount=Decimal("1000.00"),
            status=PaymentStatus.SUCCESS,
            gateway_payment_id="pay_Test999",
            payment_method=PaymentMethod.RAZORPAY,
        )

        # Run fulfill_service
        fulfill_service(txn)

        sub.refresh_from_db()
        self.user.refresh_from_db()

        # Basic plan MUST remain ACTIVE
        self.assertEqual(sub.status, SubscriptionStatus.ACTIVE)
        self.assertEqual(sub.plan.name, "Basic")
        self.assertEqual(sub.razorpay_payment_id, "pay_Test999")

        # User must remain PAID
        self.assertEqual(self.user.plan_type, "PAID")
        self.assertEqual(self.user.payment_status, "PAID")

        # Free plan must NOT be created
        free_subs = UserSubscription.objects.filter(user=self.user, plan=self.free_plan)
        self.assertFalse(free_subs.exists())


class PropertyPosterRoleIdentificationTests(TestCase):
    def setUp(self):
        from LoginAccess.models import AgentProfile
        from Builder.models import BuilderProfile

        self.client = APIClient()

        # 1. Owner user
        self.owner = User.objects.create_user(
            name="Ramesh Owner",
            email="ramesh.owner@example.com",
            mobile_number="9876500001",
            password="Password123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )

        # 2. Builder Agent user
        self.builder_agent = User.objects.create_user(
            name="Priya Broker",
            email="priya.agent@example.com",
            mobile_number="9876500002",
            password="Password123!",
            role="BUILDER_AGENT",
            is_verified=True,
            verification_status="VERIFIED",
        )
        AgentProfile.objects.create(
            user=self.builder_agent,
            agency_name="Prime Odisha Realty",
            experience_years=5,
        )

        # 3. Builder user
        self.builder = User.objects.create_user(
            name="Anand Builder",
            email="anand.builder@example.com",
            mobile_number="9876500003",
            password="Password123!",
            role="BUILDER",
            is_verified=True,
            verification_status="VERIFIED",
        )
        BuilderProfile.objects.create(
            user=self.builder,
            company_name="Odisha Infra Developers",
            rera_number="RERA-ODI-12345",
        )

        # Listing 1: Posted by Owner (shared mobile)
        self.owner_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="Owner 2BHK Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar, Bhubaneswar",
            city="Bhubaneswar",
            property_price=3500000,
            moderation_status="approved",
            is_active=True,
            share_mobile_number=True,
        )

        # Listing 2: Posted by Builder Agent (private mobile)
        self.agent_listing = PropertyListing.objects.create(
            user=self.builder_agent.user_id,
            listing_type="Sale",
            listing_title="Agent Luxury Villa",
            sale_type="New",
            property_type="Villa",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
            property_price=9500000,
            moderation_status="approved",
            is_active=True,
            share_mobile_number=False,
        )

        # Listing 3: Posted by Builder
        self.builder_listing = PropertyListing.objects.create(
            user=self.builder.user_id,
            listing_type="Sale",
            listing_title="Builder Highrise Penthouse",
            sale_type="New",
            property_type="Flat",
            full_address="Pahal, Bhubaneswar",
            city="Bhubaneswar",
            property_price=15000000,
            moderation_status="approved",
            is_active=True,
            share_mobile_number=True,
        )

    def test_owner_property_detail_identification(self):
        """Owner listing returns posted_by='OWNER' and Owner Listed badge."""
        res = self.client.get(f"/api/listings/properties/public/{self.owner_listing.listing_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.assertEqual(res.data.get("posted_by"), "OWNER")
        self.assertEqual(res.data.get("postedBy"), "OWNER")
        self.assertEqual(res.data.get("posted_by_label"), "Owner")
        self.assertEqual(res.data.get("postedByLabel"), "Owner")

        details = res.data.get("poster_details", {})
        self.assertEqual(details.get("role"), "OWNER")
        self.assertEqual(details.get("role_label"), "Owner")
        self.assertEqual(details.get("badge"), "Owner Listed")
        self.assertTrue(details.get("is_owner"))
        self.assertFalse(details.get("is_builder_agent"))
        self.assertFalse(details.get("is_builder"))
        self.assertEqual(details.get("name"), "Ramesh Owner")
        self.assertEqual(details.get("contact_number"), "9876500001")
        self.assertEqual(details.get("contact_number_masked"), "98******01")

        details_camel = res.data.get("posterDetails", {})
        self.assertEqual(details_camel.get("role"), "OWNER")
        self.assertEqual(details_camel.get("badge"), "Owner Listed")
        self.assertTrue(details_camel.get("isOwner"))

    def test_builder_agent_property_detail_identification(self):
        """Builder Agent listing returns posted_by='BUILDER_AGENT', agency_name and privacy masked mobile."""
        res = self.client.get(f"/api/listings/properties/public/{self.agent_listing.listing_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.assertEqual(res.data.get("posted_by"), "BUILDER_AGENT")
        self.assertEqual(res.data.get("postedBy"), "BUILDER_AGENT")
        self.assertEqual(res.data.get("posted_by_label"), "Builder Agent")

        details = res.data.get("poster_details", {})
        self.assertEqual(details.get("role"), "BUILDER_AGENT")
        self.assertEqual(details.get("badge"), "Builder Agent")
        self.assertFalse(details.get("is_owner"))
        self.assertTrue(details.get("is_builder_agent"))
        self.assertEqual(details.get("agency_name"), "Prime Odisha Realty")
        # share_mobile_number is False -> contact_number must be None
        self.assertIsNone(details.get("contact_number"))
        self.assertEqual(details.get("contact_number_masked"), "98******02")

    def test_builder_property_detail_identification(self):
        """Builder listing returns posted_by='BUILDER' and company_name."""
        res = self.client.get(f"/api/listings/properties/public/{self.builder_listing.listing_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.assertEqual(res.data.get("posted_by"), "BUILDER")
        self.assertEqual(res.data.get("postedBy"), "BUILDER")
        self.assertEqual(res.data.get("posted_by_label"), "Builder")

        details = res.data.get("poster_details", {})
        self.assertEqual(details.get("role"), "BUILDER")
        self.assertEqual(details.get("badge"), "Direct Developer")
        self.assertTrue(details.get("is_builder"))
        self.assertEqual(details.get("company_name"), "Odisha Infra Developers")
        self.assertEqual(details.get("display_name"), "Odisha Infra Developers")

    def test_public_list_filtering_by_posted_by(self):
        """Public list endpoint filters accurately by ?posted_by=owner|builder_agent|builder."""
        # 1. Filter by owner
        res_owner = self.client.get("/api/listings/properties/public/?posted_by=owner")
        self.assertEqual(res_owner.status_code, status.HTTP_200_OK)
        owner_ids = [l["listing_id"] for l in res_owner.data.get("results", [])]
        self.assertIn(self.owner_listing.listing_id, owner_ids)
        self.assertNotIn(self.agent_listing.listing_id, owner_ids)
        self.assertNotIn(self.builder_listing.listing_id, owner_ids)

        # 2. Filter by builder_agent
        res_agent = self.client.get("/api/listings/properties/public/?posted_by=builder_agent")
        self.assertEqual(res_agent.status_code, status.HTTP_200_OK)
        agent_ids = [l["listing_id"] for l in res_agent.data.get("results", [])]
        self.assertIn(self.agent_listing.listing_id, agent_ids)
        self.assertNotIn(self.owner_listing.listing_id, agent_ids)
        self.assertNotIn(self.builder_listing.listing_id, agent_ids)

        # 3. Filter by builder (using camelCase ?postedBy=builder)
        res_builder = self.client.get("/api/listings/properties/public/?postedBy=builder")
        self.assertEqual(res_builder.status_code, status.HTTP_200_OK)
        builder_ids = [l["listing_id"] for l in res_builder.data.get("results", [])]
        self.assertIn(self.builder_listing.listing_id, builder_ids)
        self.assertNotIn(self.owner_listing.listing_id, builder_ids)
        self.assertNotIn(self.agent_listing.listing_id, builder_ids)


class PropertyPopularTagTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.pop@citynest.com",
            mobile_number="9999900010",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
        )

        self.owner = User.objects.create_user(
            name="Owner User",
            email="owner.pop@citynest.com",
            mobile_number="9999900011",
            password="OwnerPassword123!",
            role="OWNER",
        )

        # Listing 1: Standard Active Listing
        self.lst1 = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="Standard Flat",
            property_type="Flat",
            full_address="Saheed Nagar",
            city="Bhubaneswar",
            property_price=3000000,
            moderation_status="approved",
            is_active=True,
            views_count=10,
            is_popular=False,
        )

        # Listing 2: Popular Listing
        self.lst2 = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="Popular Luxury Villa",
            property_type="Villa",
            full_address="Patia",
            city="Bhubaneswar",
            property_price=9000000,
            moderation_status="approved",
            is_active=True,
            views_count=80,
            is_popular=True,
        )

    def test_filter_by_popular(self):
        """Public list endpoint filters by ?popular=true and ?popular=false."""
        res_pop = self.client.get("/api/listings/properties/public/?popular=true")
        self.assertEqual(res_pop.status_code, status.HTTP_200_OK)
        ids = [x["listing_id"] for x in res_pop.data.get("results", [])]
        self.assertIn(self.lst2.listing_id, ids)
        self.assertNotIn(self.lst1.listing_id, ids)

        res_non_pop = self.client.get("/api/listings/properties/public/?popular=false")
        self.assertEqual(res_non_pop.status_code, status.HTTP_200_OK)
        non_ids = [x["listing_id"] for x in res_non_pop.data.get("results", [])]
        self.assertIn(self.lst1.listing_id, non_ids)
        self.assertNotIn(self.lst2.listing_id, non_ids)

    def test_ordering_by_popular(self):
        """Ordering by ?sort=popular places popular listings ahead of non-popular."""
        res = self.client.get("/api/listings/properties/public/?sort=popular")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        items = res.data.get("results", [])
        self.assertTrue(len(items) >= 2)
        idx_pop = next(i for i, x in enumerate(items) if x["listing_id"] == self.lst2.listing_id)
        idx_std = next(i for i, x in enumerate(items) if x["listing_id"] == self.lst1.listing_id)
        self.assertLess(idx_pop, idx_std)

    def test_admin_toggle_popular_endpoint(self):
        """Admin can toggle is_popular via POST /api/listings/admin/properties/<id>/toggle-popular/."""
        # Non-admin forbidden
        self.client.force_authenticate(user=self.owner)
        res_forbidden = self.client.post(f"/api/listings/admin/properties/{self.lst1.listing_id}/toggle-popular/")
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Admin toggles lst1 to popular
        self.client.force_authenticate(user=self.admin)
        res_toggle = self.client.post(f"/api/listings/admin/properties/{self.lst1.listing_id}/toggle-popular/")
        self.assertEqual(res_toggle.status_code, status.HTTP_200_OK)
        self.assertTrue(res_toggle.data["is_popular"])
        self.assertTrue(res_toggle.data["isPopular"])

        self.lst1.refresh_from_db()
        self.assertTrue(self.lst1.is_popular)
        self.assertTrue(self.lst1.is_popular_manual)

        # Explicit payload to remove popular
        res_remove = self.client.post(
            f"/api/listings/admin/properties/{self.lst1.listing_id}/toggle-popular/",
            {"is_popular": False},
            format="json",
        )
        self.assertEqual(res_remove.status_code, status.HTTP_200_OK)
        self.assertFalse(res_remove.data["is_popular"])
        self.lst1.refresh_from_db()
        self.assertFalse(self.lst1.is_popular)

    def test_serializer_badge_fields(self):
        """Public serializer returns isPopular, is_popular, badges, and badge_text."""
        res = self.client.get(f"/api/listings/properties/public/{self.lst2.listing_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("is_popular"))
        self.assertTrue(res.data.get("isPopular"))
        self.assertEqual(res.data.get("badge_text"), "Popular")
        self.assertEqual(res.data.get("badgeText"), "Popular")

        badges = res.data.get("badges", [])
        self.assertTrue(any(b.get("key") == "POPULAR" for b in badges))

    def test_evaluate_popular_properties_command(self):
        """Command evaluate_popular_properties promotes listings exceeding threshold."""
        from Listings.management.commands.evaluate_popular_properties import evaluate_popular_properties

        self.lst1.views_count = 60
        self.lst1.save(update_fields=["views_count"])

        results = evaluate_popular_properties(threshold=50, dry_run=False)
        self.lst1.refresh_from_db()
        self.assertTrue(self.lst1.is_popular)
        self.assertGreaterEqual(results["promoted"], 1)


class PropertyAvailabilityFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.owner = User.objects.create_user(
            name="Property Owner",
            email="prop.owner@citynest.com",
            mobile_number="9876543210",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )

        self.other_user = User.objects.create_user(
            name="Other User",
            email="other.user@citynest.com",
            mobile_number="9876543211",
            password="OtherPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )

        # Plan with max_listings = 1
        self.plan_1_listing = SubscriptionPlan.objects.create(
            name="Single Post Plan",
            code="single-post-plan",
            role_type="OWNER",
            price=Decimal("499.00"),
            duration_days=30,
            max_listings=1,
            is_active=True,
        )

        self.owner_sub = UserSubscription.objects.create(
            user=self.owner,
            plan=self.plan_1_listing,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=30),
            max_listings=1,
        )

        # Active Sale Listing
        self.sale_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            user_subscription=self.owner_sub,
            listing_title="Luxury 3BHK Apartment for Sale",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Apartment",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("8500000.00"),
            moderation_status=ModerationStatus.APPROVED,
            is_active=True,
            availability_status="available",
        )

        # Active Rental Listing
        self.rent_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            user_subscription=self.owner_sub,
            listing_title="Furnished 2BHK for Rent",
            listing_type="Rent",
            sale_type="Resale",
            property_type="Flat",
            full_address="Nayapalli, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("25000.00"),
            moderation_status=ModerationStatus.APPROVED,
            is_active=True,
            availability_status="available",
        )

    def test_owner_mark_sale_property_as_sold(self):
        """Marking a sale property as sold sets status, deactivates (Option B), and displays SOLD badge."""
        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.sale_listing.listing_id}/mark-sold/"
        resp = self.client.post(url, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

        self.sale_listing.refresh_from_db()
        self.assertEqual(self.sale_listing.availability_status, "sold")
        self.assertFalse(self.sale_listing.is_active)  # Option B: deactivated from public search
        self.assertIsNotNone(self.sale_listing.sold_or_rented_at)

        # Check badges in response
        data = resp.data["data"]
        self.assertEqual(data["availability_status"], "sold")
        self.assertEqual(data["badge_text"], "Sold")
        badges = data["badges"]
        self.assertTrue(any(b["key"] == "SOLD" for b in badges))

        # Check public marketplace excludes it
        pub_resp = self.client.get("/api/listings/properties/public/")
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        ids = [item["listing_id"] for item in pub_resp.data["results"]]
        self.assertNotIn(self.sale_listing.listing_id, ids)

    def test_owner_mark_rental_property_as_rented(self):
        """Marking a rental property as rented sets status, deactivates, and displays RENTED badge."""
        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.rent_listing.listing_id}/mark-rented/"
        resp = self.client.post(url, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

        self.rent_listing.refresh_from_db()
        self.assertEqual(self.rent_listing.availability_status, "rented")
        self.assertFalse(self.rent_listing.is_active)
        self.assertIsNotNone(self.rent_listing.sold_or_rented_at)

        data = resp.data["data"]
        self.assertEqual(data["badge_text"], "Rented")
        badges = data["badges"]
        self.assertTrue(any(b["key"] == "RENTED" for b in badges))

    def test_smart_type_alignment(self):
        """Sending 'rented' on a sale listing aligns to 'sold'; sending 'sold' on rent aligns to 'rented'."""
        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.sale_listing.listing_id}/availability/"
        resp = self.client.post(url, {"status": "rented"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertEqual(self.sale_listing.availability_status, "sold")

    def test_revert_to_available(self):
        """User can mark property back as available if tenant vacates or deal cancels."""
        self.client.force_authenticate(user=self.owner)
        # First mark as sold
        self.client.post(f"/api/listings/properties/{self.sale_listing.listing_id}/mark-sold/")
        self.sale_listing.refresh_from_db()
        self.assertFalse(self.sale_listing.is_active)

        # Now mark as available
        resp = self.client.post(f"/api/listings/properties/{self.sale_listing.listing_id}/mark-available/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertEqual(self.sale_listing.availability_status, "available")
        self.assertTrue(self.sale_listing.is_active)
        self.assertIsNone(self.sale_listing.sold_or_rented_at)

    def test_quota_lock_rule(self):
        """When plan max_listings = 1 and property is sold, the quota slot is consumed and cannot be reused."""
        self.client.force_authenticate(user=self.owner)
        # Mark sale property as sold
        self.client.post(f"/api/listings/properties/{self.sale_listing.listing_id}/mark-sold/")
        self.sale_listing.refresh_from_db()
        self.assertFalse(self.sale_listing.is_active)

        # Check subscription eligibility
        elig_resp = self.client.get("/api/listings/properties/check-subscription/")
        self.assertEqual(elig_resp.status_code, status.HTTP_200_OK)
        # Quota must be exhausted because 1 post was consumed!
        self.assertTrue(elig_resp.data["requires_subscription"])
        self.assertTrue(elig_resp.data["requires_plan_selection"])
        self.assertEqual(elig_resp.data["code"], "QUOTA_EXHAUSTED")
        self.assertEqual(elig_resp.data["remaining_listings"], 0)

    def test_unauthorized_user_permission_denied(self):
        """Another user cannot mark someone else's property as sold/rented."""
        self.client.force_authenticate(user=self.other_user)
        url = f"/api/listings/properties/{self.sale_listing.listing_id}/mark-sold/"
        resp = self.client.post(url, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_public_detail_view_sold_property_returns_200_with_recommendations(self):
        """Public detail for a sold property returns 200, inquiries_closed=True, and similar properties."""
        self.client.force_authenticate(user=self.owner)
        self.client.post(f"/api/listings/properties/{self.sale_listing.listing_id}/mark-sold/")

        # Anonymous public user fetches direct URL
        self.client.logout()
        pub_url = f"/api/listings/properties/public/{self.sale_listing.listing_id}/"
        resp = self.client.get(pub_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["availability_status"], "sold")
        self.assertTrue(resp.data["inquiries_closed"])
        self.assertFalse(resp.data["can_enquire"])
        self.assertIn("similar_properties", resp.data)

    def test_prevent_recycling_core_attributes_on_approved_listing(self):
        """Owner cannot change city, full_address, property_type, or listing_type on approved listing."""
        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.sale_listing.listing_id}/"
        resp = self.client.patch(url, {"city": "Cuttack", "property_type": "Villa"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("city", resp.data)

    def test_prevent_editing_specs_while_marked_sold(self):
        """Owner cannot update property specs while marked as sold without marking available first."""
        self.client.force_authenticate(user=self.owner)
        self.client.post(f"/api/listings/properties/{self.sale_listing.listing_id}/mark-sold/")

        url = f"/api/listings/properties/{self.sale_listing.listing_id}/"
        resp = self.client.patch(url, {"property_price": 9999999}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("detail", resp.data)

    def test_revert_available_on_expired_listing_returns_requires_renewal(self):
        """Marking available on an expired listing returns requires_renewal=True and keeps is_active=False."""
        self.sale_listing.expires_at = timezone.now() - timezone.timedelta(days=5)
        self.sale_listing.save(update_fields=["expires_at"])

        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.sale_listing.listing_id}/mark-available/"
        resp = self.client.post(url, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data["is_expired"])
        self.assertTrue(resp.data["requires_renewal"])
        self.assertFalse(resp.data["is_active"])
        self.assertIn("expired", resp.data["message"].lower())

    def test_inquiry_blocked_on_sold_property(self):
        """Inquiries and contact reveals are blocked on sold properties."""
        self.client.force_authenticate(user=self.owner)
        self.client.post(f"/api/listings/properties/{self.sale_listing.listing_id}/mark-sold/")

        self.client.force_authenticate(user=self.other_user)
        # 1. Attempt to reveal contact
        rev_url = f"/api/enquiry/reveal-contact/{self.sale_listing.listing_id}/"
        rev_resp = self.client.post(rev_url, format="json")
        self.assertEqual(rev_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("sold", rev_resp.data.get("detail", "").lower())

        # 2. Attempt to submit an enquiry
        enq_url = "/api/enquiry/enquiries/"
        enq_resp = self.client.post(enq_url, {"listing_id": self.sale_listing.listing_id, "name": "Buyer", "mobile": "9876543210"}, format="json")
        self.assertEqual(enq_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("sold", str(enq_resp.data.get("listing_id", [])).lower())


class OwnerListingLifecycleTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Admin user
        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.lifecycle@citynest.com",
            mobile_number="9876500001",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
        )

        # Verified Owner user
        self.verified_owner = User.objects.create_user(
            name="Verified Owner",
            email="verified.owner@citynest.com",
            mobile_number="9876500002",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )

        # Unverified Owner user
        self.unverified_owner = User.objects.create_user(
            name="Unverified Owner",
            email="unverified.owner@citynest.com",
            mobile_number="9876500003",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=False,
            verification_status="UNVERIFIED",
        )

        # Free Trial Plan (price = 0, 10 days)
        self.free_plan = SubscriptionPlan.objects.create(
            name="Complimentary Free Trial",
            role_type="OWNER",
            plan_type=PlanType.SUBSCRIPTION,
            price=Decimal("0.00"),
            duration_days=10,
            listing_duration_days=10,
            max_listings=1,
            is_active=True,
        )

        # Paid 2-Listing Pack (price = 999, 30 days window, 30 days live per listing)
        self.paid_pack = SubscriptionPlan.objects.create(
            name="Owner Standard 2-Pack",
            role_type="OWNER",
            plan_type=PlanType.SUBSCRIPTION,
            price=Decimal("999.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=2,
            is_active=True,
        )

    def test_dynamic_kyc_gate_toggle(self):
        from Listings.models import ListingLifecycleConfig
        config = ListingLifecycleConfig.get_config()

        # 1. When require_kyc_for_listing is True: unverified owner is blocked
        config.require_kyc_for_listing = True
        config.save()

        self.client.force_authenticate(user=self.unverified_owner)
        payload = {
            "listing_title": "Cozy 2BHK Apartment",
            "listing_type": "Sale",
            "sale_type": "Resale",
            "property_type": "Flat",
            "full_address": "123 Main Road",
            "city": "Bhubaneswar",
            "property_price": 4500000,
        }
        resp = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(resp.data.get("requires_verification"))

        # 2. When admin relaxes KYC (require_kyc_for_listing = False): unverified owner can post
        config.require_kyc_for_listing = False
        config.save()

        resp2 = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp2.data["listing"]["moderation_status"], "pending")
        self.assertFalse(resp2.data["listing"]["is_active"])

    def test_verified_owner_submits_draft_without_upfront_plan_or_payment(self):
        self.client.force_authenticate(user=self.verified_owner)
        payload = {
            "listing_title": "Luxury Villa in Jaydev Vihar",
            "listing_type": "Sale",
            "sale_type": "Resale",
            "property_type": "Villa",
            "full_address": "Plot 42, Jaydev Vihar",
            "city": "Bhubaneswar",
            "property_price": 8500000,
        }
        resp = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["listing"]["moderation_status"], "pending")
        self.assertFalse(resp.data["listing"]["is_active"])
        self.assertTrue(resp.data["listing"]["requires_payment"])
        self.assertEqual(resp.data["listing"]["payment_status"], "pending")

    def test_admin_approval_triggers_notification_to_owner(self):
        from LoginAccess.models import InAppNotification
        self.client.force_authenticate(user=self.verified_owner)
        payload = {
            "listing_title": "Modern 3BHK Apartment",
            "listing_type": "Sale",
            "sale_type": "Resale",
            "property_type": "Flat",
            "full_address": "45 Khandagiri",
            "city": "Bhubaneswar",
            "property_price": 6000000,
        }
        resp = self.client.post("/api/listings/properties/", payload, format="json")
        listing_id = resp.data["listing"]["listing_id"]

        # Admin approves listing
        self.client.force_authenticate(user=self.admin)
        patch_resp = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data["listing"]["moderation_status"], "approved")
        self.assertFalse(patch_resp.data["listing"]["is_active"])

        # Check owner received InAppNotification
        notif = InAppNotification.objects.filter(recipient=self.verified_owner).first()
        self.assertIsNotNone(notif)
        self.assertIn("approved", notif.title.lower())
        self.assertIn("plan", notif.message.lower())

    def test_first_time_free_trial_activation(self):
        # Create approved listing
        listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="Approved 2BHK",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Patia",
            city="Bhubaneswar",
            property_price=4000000,
            moderation_status="approved",
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.verified_owner)
        activate_resp = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(activate_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(activate_resp.data["status"], "published")
        self.assertTrue(activate_resp.data["is_active"])

        listing.refresh_from_db()
        self.assertTrue(listing.is_active)
        self.assertFalse(listing.requires_payment)
        self.assertEqual(listing.payment_status, "not_required")
        self.assertIsNotNone(listing.expires_at)

    def test_dynamic_free_trial_enforcement_prevents_multiple_claims(self):
        from Listings.models import ListingLifecycleConfig
        config = ListingLifecycleConfig.get_config()
        config.enforce_one_time_free_trial = True
        config.max_free_trial_claims_per_user = 1
        config.save()

        # Simulate user already claimed free plan
        UserSubscription.objects.create(
            user=self.verified_owner,
            plan=self.free_plan,
            status=SubscriptionStatus.ACTIVE,
        )

        listing2 = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="Second Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar",
            city="Bhubaneswar",
            property_price=5500000,
            moderation_status="approved",
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.verified_owner)
        resp = self.client.post(
            f"/api/listings/properties/{listing2.listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already used", resp.data["detail"].lower())

    def test_approach_2_multi_listing_pack_and_non_destructive_renewal(self):
        from datetime import timedelta
        # Buy 2-pack
        sub = UserSubscription.objects.create(
            user=self.verified_owner,
            plan=self.paid_pack,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=30),
            status=SubscriptionStatus.ACTIVE,
        )

        # Listing 1 published on Day 1
        listing1 = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            user_subscription=sub,
            selected_plan=self.paid_pack,
            listing_title="Listing One",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Address 1",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            expires_at=timezone.now() + timedelta(days=7),  # 7 days remaining
        )

        # Non-destructive renewal
        self.client.force_authenticate(user=self.verified_owner)
        initial_expiry = listing1.expires_at

        renew_resp = self.client.post(
            f"/api/listings/properties/{listing1.listing_id}/renew/",
            format="json",
        )
        self.assertEqual(renew_resp.status_code, status.HTTP_200_OK)

        listing1.refresh_from_db()
        # Ensure remaining 7 days were preserved and 30 days added
        expected_expiry_date = (initial_expiry + timedelta(days=30)).date()
        self.assertEqual(listing1.expires_at.date(), expected_expiry_date)

    def test_admin_lifecycle_config_api(self):
        self.client.force_authenticate(user=self.admin)

        # GET config
        get_resp = self.client.get("/api/listings/admin/lifecycle-config/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertIn("require_kyc_for_listing", get_resp.data)
        self.assertIn("renewal_reminder_days", get_resp.data)

        # PATCH config
        patch_resp = self.client.patch(
            "/api/listings/admin/lifecycle-config/",
            {
                "require_kyc_for_listing": False,
                "renewal_reminder_days": [10, 5, 2],
                "max_free_trial_claims_per_user": 3,
            },
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_resp.data["config"]["require_kyc_for_listing"])
        self.assertEqual(patch_resp.data["config"]["renewal_reminder_days"], [10, 5, 2])
        self.assertEqual(patch_resp.data["config"]["max_free_trial_claims_per_user"], 3)

    def test_end_of_day_expiry_time_calculation(self):
        """3.H: Verify that plan activation sets expiry to 23:59:59 (end of day) in local time."""
        listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="EOD Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar",
            city="Bhubaneswar",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )
        self.client.force_authenticate(user=self.verified_owner)
        resp = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        local_expiry = timezone.localtime(listing.expires_at)
        self.assertEqual(local_expiry.hour, 23)
        self.assertEqual(local_expiry.minute, 59)
        self.assertEqual(local_expiry.second, 59)

    def test_stale_approval_window_blocks_activation_after_validity_period(self):
        """2.D: Verify that if admin approval is older than approval_validity_days, activation is blocked."""
        from datetime import timedelta
        stale_listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="Stale Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar",
            city="Bhubaneswar",
            moderation_status="approved",
            # Approved 20 days ago (validity default is 14 days)
            approved_at=timezone.now() - timedelta(days=20),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )
        self.client.force_authenticate(user=self.verified_owner)
        resp = self.client.post(
            f"/api/listings/properties/{stale_listing.listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(resp.data.get("is_approval_expired"))
        self.assertIn("expired", resp.data.get("detail", "").lower())

    def test_multi_pack_renewal_quota_consumption(self):
        """2.F: Verify that renewing under an active multi-pack consumes a quota slot."""
        from datetime import timedelta
        from Subscriptions.services import get_user_remaining_listing_slots

        # Buy 2-pack
        sub = UserSubscription.objects.create(
            user=self.verified_owner,
            plan=self.paid_pack,  # max_listings = 2
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=30),
            status=SubscriptionStatus.ACTIVE,
        )

        listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            user_subscription=sub,
            selected_plan=self.paid_pack,
            listing_title="Pack Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Address 1",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            expires_at=timezone.now() + timedelta(days=5),
        )

        # Before renewal: 1 listing used, 1 slot remaining
        quota_before = get_user_remaining_listing_slots(self.verified_owner)
        self.assertEqual(quota_before["slots_remaining"], 1)

        # Renew listing using quota
        self.client.force_authenticate(user=self.verified_owner)
        renew_resp = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/renew/",
            format="json",
        )
        self.assertEqual(renew_resp.status_code, status.HTTP_200_OK)

        # After renewal: renewal slot consumed -> 0 slots remaining!
        quota_after = get_user_remaining_listing_slots(self.verified_owner)
        self.assertEqual(quota_after["slots_remaining"], 0)
        self.assertFalse(quota_after["has_quota"])

    def test_renewal_task_notification_deduplication(self):
        """2.E: Verify that running the periodic task multiple times on the same day does not duplicate reminders."""
        from datetime import timedelta
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification

        listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="Expiring Soon Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Address 1",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            # Expiring in exactly 7 days
            expires_at=timezone.now() + timedelta(days=7),
        )

        # Run task first time
        stats1 = check_expiring_listings_and_notify_task()
        notifs_count1 = InAppNotification.objects.filter(
            recipient=self.verified_owner,
            action_url__endswith="/renew",
        ).count()
        self.assertEqual(notifs_count1, 1)

        # Run task second time immediately
        stats2 = check_expiring_listings_and_notify_task()
        notifs_count2 = InAppNotification.objects.filter(
            recipient=self.verified_owner,
            action_url__endswith="/renew",
        ).count()
        # Should remain 1 (deduplicated!)
        self.assertEqual(notifs_count2, 1)

    def test_razorpay_webhook_async_fulfillment(self):
        """1.B: Verify webhook publishes listing and activates subscription if client drops off."""
        import hmac, hashlib, json
        from django.conf import settings

        listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="Webhook Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        webhook_payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_test_webhook_123",
                        "order_id": "order_test_webhook_456",
                        "notes": {
                            "listing_id": listing.listing_id,
                            "plan_id": str(self.paid_pack.id),
                            "action": "plan_activation",
                        },
                    }
                }
            }
        }

        body_str = json.dumps(webhook_payload)
        secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
        sig = hmac.new(secret.encode("utf-8"), body_str.encode("utf-8"), hashlib.sha256).hexdigest() if secret else ""

        resp = self.client.post(
            "/api/payments/webhook/",
            data=body_str,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.payment_status, "paid")
        self.assertFalse(listing.requires_payment)
        self.assertIsNotNone(listing.expires_at)
        local_exp = timezone.localtime(listing.expires_at)
        self.assertEqual(local_exp.hour, 23)
        self.assertEqual(local_exp.minute, 59)

    def test_admin_requests_listing_revision_and_owner_sees_remarks_under_action_section(self):
        """Admin flags listing with remarks (needs_revision); owner sees remarks under action_section alongside pending listings."""
        from LoginAccess.models import InAppNotification

        # 1. Owner creates a listing
        listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="Luxury Villa in Patia",
            listing_type="Sale",
            sale_type="New",
            property_type="Villa",
            full_address="Plot 101, Patia",
            city="Bhubaneswar",
            moderation_status="pending",
            is_active=False,
            requires_payment=True,
        )

        # 2. Admin moderates using KYC-style REQUEST_REVISION with remark and field feedback
        self.client.force_authenticate(user=self.admin)
        mod_url = f"/api/listings/admin/properties/{listing.listing_id}/status/"
        remark_text = "Please update carpet area from 1500 to 1800 sq ft and upload high-res hall photos."
        feedback_dict = {"carpet_area": "Mismatch with floor plan", "photos": "Hall photo blurry"}
        mod_resp = self.client.patch(
            mod_url,
            {
                "action": "REQUEST_REVISION",
                "reason": remark_text,
                "field_feedback": feedback_dict,
            },
            format="json",
        )
        self.assertEqual(mod_resp.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertEqual(listing.moderation_status, "needs_revision")
        self.assertEqual(listing.admin_message, remark_text)
        self.assertEqual(listing.admin_feedback, feedback_dict)
        self.assertFalse(listing.is_active)
        self.assertIsNotNone(listing.revision_requested_at)

        # 3. Verify owner received in-app notification with admin remark
        notif = InAppNotification.objects.filter(
            recipient=self.verified_owner,
            action_url=f"/owner/properties/{listing.listing_id}",
        ).first()
        self.assertIsNotNone(notif)
        self.assertIn("Listing Modification Requested", notif.title)
        self.assertIn(remark_text, notif.message)

        # 4. Owner fetches their pending listings: GET /api/listings/properties/?status=pending
        self.client.force_authenticate(user=self.verified_owner)
        owner_list_resp = self.client.get("/api/listings/properties/?status=pending")
        self.assertEqual(owner_list_resp.status_code, status.HTTP_200_OK)

        # Verify the listing is returned alongside pending listings
        if isinstance(owner_list_resp.data, dict):
            items = owner_list_resp.data.get("results", [])
        else:
            items = list(owner_list_resp.data)
        matched = next((item for item in items if item.get("listing_id") == listing.listing_id), None)
        self.assertIsNotNone(matched, "Listing in needs_revision must be returned in owner's pending listings filter!")

        # 5. Verify action and action_section contain admin remarks and metadata
        action = matched.get("action_section") or matched.get("action")
        self.assertIsNotNone(action)
        self.assertEqual(action.get("type"), "REVISION_REQUESTED")
        self.assertEqual(action.get("status"), "needs_revision")
        self.assertEqual(action.get("badge_color"), "warning")
        self.assertEqual(action.get("admin_remark"), remark_text)
        self.assertEqual(action.get("remark"), remark_text)
        self.assertEqual(action.get("field_feedback"), feedback_dict)
        self.assertTrue(action.get("can_edit"))
        self.assertTrue(action.get("can_resubmit"))
        self.assertEqual(action.get("resubmit_url"), f"/api/listings/properties/{listing.listing_id}/resubmit/")

        # Verify top-level fields
        self.assertEqual(matched.get("admin_remark"), remark_text)
        self.assertEqual(matched.get("remark"), remark_text)
        self.assertEqual(matched.get("admin_message"), remark_text)
        self.assertEqual(matched.get("admin_feedback"), feedback_dict)

    def test_owner_resubmits_listing_after_revision(self):
        """Owner edits and resubmits listing via dedicated resubmit endpoint and PATCH resubmit flag; resets to pending for admin re-review."""
        from LoginAccess.models import InAppNotification

        # 1. Listing in needs_revision
        listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="Revision Villa",
            listing_type="Sale",
            sale_type="New",
            property_type="Villa",
            full_address="Plot 55, Patia",
            city="Bhubaneswar",
            moderation_status="needs_revision",
            admin_message="Update price to market standard.",
            is_active=False,
            requires_payment=True,
        )

        # 2. Owner resubmits listing via POST /api/listings/properties/<id>/resubmit/
        self.client.force_authenticate(user=self.verified_owner)
        resubmit_url = f"/api/listings/properties/{listing.listing_id}/resubmit/"
        resubmit_resp = self.client.post(resubmit_url)
        self.assertEqual(resubmit_resp.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertEqual(listing.moderation_status, "pending")
        self.assertFalse(listing.is_active)
        self.assertIsNotNone(listing.resubmitted_at)

        # 3. Verify Admin received in-app notification about resubmission
        admin_notif = InAppNotification.objects.filter(
            recipient=self.admin,
            action_url=f"/admin/properties/{listing.listing_id}",
        ).first()
        self.assertIsNotNone(admin_notif)
        self.assertIn("Listing Resubmitted for Review", admin_notif.title)

        # 4. In pending listings view, action section shows 'Resubmitted — Under Review'
        get_resp = self.client.get(f"/api/listings/properties/{listing.listing_id}/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        action_data = get_resp.data.get("action_section")
        self.assertEqual(action_data.get("type"), "PENDING_APPROVAL")
        self.assertEqual(action_data.get("label"), "Resubmitted — Under Review")
        self.assertTrue(action_data.get("is_resubmitted"))
        self.assertEqual(action_data.get("admin_remark"), "Update price to market standard.")

        # 5. Admin approves resubmitted listing
        self.client.force_authenticate(user=self.admin)
        mod_url = f"/api/listings/admin/properties/{listing.listing_id}/status/"
        appr_resp = self.client.patch(mod_url, {"action": "APPROVE"}, format="json")
        self.assertEqual(appr_resp.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertEqual(listing.moderation_status, "approved")
        self.assertIsNotNone(listing.approved_at)
        self.assertFalse(listing.is_active)
        self.assertTrue(listing.requires_payment)

    def test_approach_b_approved_listing_fully_locked_for_owner(self):
        """Approach B: Once a listing is approved by admin, the owner cannot modify any details; admin can still edit."""
        # 1. Create an approved listing
        listing = PropertyListing.objects.create(
            user=self.verified_owner.user_id,
            listing_title="Approved Penthouse",
            listing_type="Sale",
            sale_type="New",
            property_type="Apartment",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("12000000.00"),
            moderation_status="approved",
            is_active=False,
            requires_payment=True,
        )

        # 2. Owner verifies read metadata shows locked state
        self.client.force_authenticate(user=self.verified_owner)
        detail_resp = self.client.get(f"/api/listings/properties/{listing.listing_id}/")
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(detail_resp.data["can_edit"])
        self.assertTrue(detail_resp.data["is_locked"])
        self.assertFalse(detail_resp.data["action_section"]["can_edit"])
        self.assertTrue(detail_resp.data["action_section"]["is_locked"])

        # 3. Owner attempts to PATCH price or title — must be rejected with 400 Bad Request
        patch_resp = self.client.patch(
            f"/api/listings/properties/{listing.listing_id}/",
            {"property_price": 9999999, "listing_title": "Sneaky Changed Title"},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("detail", patch_resp.data)
        self.assertIn("Approved listings cannot be modified directly", str(patch_resp.data["detail"]))

        # 4. Owner attempts to PUT full update — must also be rejected
        put_resp = self.client.put(
            f"/api/listings/properties/{listing.listing_id}/",
            {
                "listing_title": "Full Overwrite Title",
                "listing_type": "Sale",
                "property_type": "Apartment",
                "city": "Bhubaneswar",
            },
            format="json",
        )
        self.assertEqual(put_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("detail", put_resp.data)
        self.assertIn("Approved listings cannot be modified directly", str(put_resp.data["detail"]))

        # 5. Admin CAN still update the approved listing
        self.client.force_authenticate(user=self.admin)
        admin_patch_resp = self.client.patch(
            f"/api/listings/admin/properties/{listing.listing_id}/",
            {"property_price": 11500000.00},
            format="json",
        )
        self.assertEqual(admin_patch_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.property_price, Decimal("11500000.00"))


class VerifiedTagListingLifecycleTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Admin user
        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.verif@citynest.com",
            mobile_number="9988770001",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
        )

        # Verified Owner user
        self.owner = User.objects.create_user(
            name="Owner Verified Tag",
            email="owner.veriftag@citynest.com",
            mobile_number="9988770002",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
            is_active=True,
        )

        # Field Agent user
        self.agent = User.objects.create_user(
            name="Agent Field Officer",
            email="agent.field@citynest.com",
            mobile_number="9988770003",
            password="AgentPassword123!",
            role="CITY_NEST_AGENT",
            is_verified=True,
            verification_status="VERIFIED",
            is_active=True,
        )

        from Listings.models import AgentCityAssignment, VerificationFeeConfig
        AgentCityAssignment.objects.create(agent=self.agent, assigned_city="Bhubaneswar")
        VerificationFeeConfig.objects.update_or_create(id=1, defaults={"fee_amount": Decimal("999.00")})

        # Free Trial Plan for Owner
        self.free_plan = SubscriptionPlan.objects.create(
            name="Owner Free Trial",
            code="owner-free-verif-test",
            role_type="OWNER",
            price=Decimal("0.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=5,
            is_active=True,
        )
        self.paid_plan = SubscriptionPlan.objects.create(
            name="Owner Standard Paid",
            code="owner-paid-verif-test",
            role_type="OWNER",
            price=Decimal("1999.00"),
            duration_days=60,
            listing_duration_days=60,
            max_listings=10,
            is_active=True,
        )
        self.override_plan = SubscriptionPlan.objects.create(
            name="Owner VIP Discount",
            code="owner-vip-verif-test",
            role_type="OWNER",
            price=Decimal("1499.00"),
            duration_days=90,
            listing_duration_days=90,
            max_listings=20,
            is_active=True,
        )

    def test_verified_tag_multi_stage_lifecycle(self):
        """
        Complete end-to-end verification of the 10-step Verified Tag lifecycle:
        1. Creation with request_verified_tag=True (no upfront fee or slot required).
        2. Admin approval sets action_section to VERIFICATION_PAYMENT_PENDING.
        3. Activate plan is blocked while verification fee is unpaid.
        4. Owner initiates payment order and confirms payment.
        5. Action transitions to BOOK_INSPECTION_SLOT; activate-plan still blocked.
        6. Owner books inspection slot; action transitions to INSPECTION_SCHEDULED.
        7. Activate plan still blocked while inspection visit is pending.
        8. Agent starts checklist, sends OTP, and verifies OTP; verification_status becomes 'verified'.
        9. Action transitions to CHOOSE_PLAN; plan activation is unlocked.
        10. Plan activated; property is published live with the Verified Tag/Badge.
        """
        # Step 1: Owner creates listing requesting the Verified Tag
        self.client.force_authenticate(user=self.owner)
        create_payload = {
            "listing_title": "Grand Luxury Villa with Verified Tag",
            "listing_type": "Sale",
            "sale_type": "New",
            "property_type": "Villa",
            "full_address": "Plot 101, Jaydev Vihar",
            "city": "Bhubaneswar",
            "property_price": 18500000,
            "request_verified_tag": True,
        }
        res_create = self.client.post("/api/listings/properties/", create_payload, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        listing_id = res_create.data["listing_id"]

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertTrue(listing.request_verified_tag)
        self.assertFalse(listing.verification_fee_paid)
        self.assertIsNone(listing.slot_booking_datetime)
        self.assertEqual(listing.moderation_status, "pending")
        self.assertFalse(listing.is_active)
        self.assertEqual(listing.verification_fee_amount, Decimal("999.00"))

        # Step 2: Admin reviews and approves the listing
        self.client.force_authenticate(user=self.admin)
        res_approve = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_approve.status_code, status.HTTP_200_OK)

        # Check Owner's action_section: should be VERIFICATION_PAYMENT_PENDING
        self.client.force_authenticate(user=self.owner)
        res_detail = self.client.get(f"/api/listings/properties/{listing_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        action = res_detail.data["action_section"]
        self.assertEqual(action["type"], "VERIFICATION_PAYMENT_PENDING")
        self.assertFalse(action["can_activate_plan"])
        self.assertEqual(action["verification_fee_amount"], 999.0)

        # Step 3: Owner attempts to activate subscription plan -> must be BLOCKED
        res_act_blocked1 = self.client.post(
            f"/api/listings/properties/{listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(res_act_blocked1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_act_blocked1.data["step_required"], "VERIFICATION_PAYMENT")

        # Step 4: Owner initiates verification payment order
        res_init_pay = self.client.post(f"/api/listings/properties/{listing_id}/initiate-verification-payment/")
        self.assertEqual(res_init_pay.status_code, status.HTTP_200_OK)
        self.assertEqual(res_init_pay.data["status"], "payment_required")
        self.assertIn("razorpay_order_id", res_init_pay.data)
        rzp_order_id = res_init_pay.data["razorpay_order_id"]

        # Confirm verification payment
        res_verify_pay = self.client.post(
            f"/api/listings/properties/{listing_id}/verify-verification-payment/",
            {"order_id": rzp_order_id, "payment_id": "pay_test_12345"},
            format="json",
        )
        self.assertEqual(res_verify_pay.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertTrue(listing.verification_fee_paid)

        # Step 5: Check action_section transitions to BOOK_INSPECTION_SLOT
        res_detail2 = self.client.get(f"/api/listings/properties/{listing_id}/")
        action2 = res_detail2.data["action_section"]
        self.assertEqual(action2["type"], "BOOK_INSPECTION_SLOT")
        self.assertFalse(action2["can_activate_plan"])

        # Attempt to activate plan before booking slot -> must be BLOCKED
        res_act_blocked2 = self.client.post(
            f"/api/listings/properties/{listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(res_act_blocked2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_act_blocked2.data["step_required"], "BOOK_INSPECTION_SLOT")

        # Step 6: Owner books physical inspection slot
        from Inspection.models import InspectionSlot, InspectionStatus
        future_slot = timezone.now() + timezone.timedelta(days=2, hours=3)
        # Create a hold slot for booking
        hold_slot = InspectionSlot.objects.create(
            listing_id=listing_id,
            scheduled_datetime=future_slot,
            slot_start=future_slot,
            slot_end=future_slot + timezone.timedelta(minutes=30),
            status=InspectionStatus.HOLD,
            hold_expires_at=timezone.now() + timezone.timedelta(minutes=15),
            agent=self.agent,
        )

        res_book = self.client.post(
            f"/api/listings/properties/{listing_id}/book-inspection-slot/",
            {
                "scheduled_datetime": future_slot.isoformat(),
                "hold_id": hold_slot.pk,
                "remarks": "On-site physical inspection",
            },
            format="json",
        )
        self.assertEqual(res_book.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertIsNotNone(listing.slot_booking_datetime)

        # Step 7: Check action_section transitions to INSPECTION_SCHEDULED; plan activation still blocked
        res_detail3 = self.client.get(f"/api/listings/properties/{listing_id}/")
        action3 = res_detail3.data["action_section"]
        self.assertEqual(action3["type"], "INSPECTION_SCHEDULED")
        self.assertFalse(action3["can_activate_plan"])

        res_act_blocked3 = self.client.post(
            f"/api/listings/properties/{listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(res_act_blocked3.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_act_blocked3.data["step_required"], "INSPECTION_PENDING")

        # Step 8: Field Agent conducts visit, fills checklist, and verifies OTP
        self.client.force_authenticate(user=self.agent)
        res_agent_start = self.client.post(f"/api/agent/properties/{listing_id}/start-checklist/")
        self.assertEqual(res_agent_start.status_code, status.HTTP_200_OK)

        res_agent_send_otp = self.client.post(f"/api/agent/properties/{listing_id}/send-otp/")
        self.assertEqual(res_agent_send_otp.status_code, status.HTTP_200_OK)

        from Listings.models import PropertyVerificationChecklist, PropertyVerificationPhoto
        checklist = PropertyVerificationChecklist.objects.get(listing=listing)
        owner_otp = checklist.otp
        self.assertTrue(bool(owner_otp))

        checklist.ownership_verified = True
        checklist.ownership_document = "test_ownership.pdf"
        checklist.owner_id_verified = True
        checklist.owner_id_document = "test_owner_id.pdf"
        checklist.photos_verified = True
        checklist.save()
        PropertyVerificationPhoto.objects.get_or_create(checklist=checklist, defaults={"image": "photo.jpg"})

        res_agent_verify = self.client.post(
            f"/api/agent/properties/{listing_id}/verify-otp/",
            {"otp": owner_otp},
            format="json",
        )
        self.assertEqual(res_agent_verify.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.verification_status, "verified")

        # Step 9: Owner action_section transitions to CHOOSE_PLAN
        self.client.force_authenticate(user=self.owner)
        res_detail4 = self.client.get(f"/api/listings/properties/{listing_id}/")
        action4 = res_detail4.data["action_section"]
        self.assertEqual(action4["type"], "CHOOSE_PLAN")
        self.assertTrue(action4["can_activate_plan"])
        self.assertTrue(action4["is_verified"])

        # Step 10: Owner activates plan -> Property is published LIVE with Verified Tag/Badge!
        res_activate = self.client.post(
            f"/api/listings/properties/{listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(res_activate.status_code, status.HTTP_200_OK)
        self.assertEqual(res_activate.data["status"], "published")
        listing.refresh_from_db()
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.verification_status, "verified")

        # Verify badges in public read response
        res_published = self.client.get(f"/api/listings/properties/{listing_id}/")
        badge_keys = [b["key"] for b in res_published.data.get("badges", [])]
        self.assertIn("VERIFIED", badge_keys)

    def test_standard_listing_without_verified_tag_flow_unaffected(self):
        """
        When request_verified_tag is False:
        - Admin approves listing.
        - Owner immediately sees CHOOSE_PLAN.
        - No verification payment or slot booking required.
        - Published as a standard listing without the VERIFIED badge.
        """
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Standard Unverified Apartment",
            "listing_type": "Sale",
            "sale_type": "Resale",
            "property_type": "Flat",
            "full_address": "456 Common Lane",
            "city": "Bhubaneswar",
            "property_price": 5000000,
            "request_verified_tag": False,
        }
        res_create = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        listing_id = res_create.data["listing_id"]

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertFalse(listing.request_verified_tag)
        self.assertEqual(listing.verification_status, "unverified")

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        res_approve = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_approve.status_code, status.HTTP_200_OK)

        # Owner immediately gets CHOOSE_PLAN
        self.client.force_authenticate(user=self.owner)
        res_detail = self.client.get(f"/api/listings/properties/{listing_id}/")
        action = res_detail.data["action_section"]
        self.assertEqual(action["type"], "CHOOSE_PLAN")
        self.assertTrue(action["can_activate_plan"])

        # Owner activates plan
        res_activate = self.client.post(
            f"/api/listings/properties/{listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(res_activate.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.verification_status, "unverified")

        # Verify badges do NOT include VERIFIED
        res_published = self.client.get(f"/api/listings/properties/{listing_id}/")
        badge_keys = [b["key"] for b in res_published.data.get("badges", [])]
        self.assertNotIn("VERIFIED", badge_keys)

    def test_active_paid_pack_quota_reuse_on_plan_activation(self):
        """
        Gap 1 Fix: If owner owns an active multi-listing subscription pack,
        activating an approved/verified listing must reuse their pack quota (₹0 additional cost)
        instead of generating a new Razorpay payment order.
        """
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from datetime import timedelta

        # Owner has an active 3-pack
        paid_plan = SubscriptionPlan.objects.create(
            name="Owner Premium 3-Pack",
            role_type="OWNER",
            price=Decimal("1499.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=3,
            is_active=True,
        )
        active_sub = UserSubscription.objects.create(
            user=self.owner,
            plan=paid_plan,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=30),
            status=SubscriptionStatus.ACTIVE,
            max_listings=3,
        )

        # Create approved listing
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Luxury Penthouse Under Active Pack",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Patia",
            city="Bhubaneswar",
            property_price=9500000,
            moderation_status="approved",
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.owner)
        resp = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/activate-plan/",
            {"plan_id": paid_plan.id},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "published")
        self.assertTrue(resp.data["used_active_pack"])
        self.assertEqual(resp.data["slots_remaining"], 2)

        listing.refresh_from_db()
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.user_subscription, active_sub)

    def test_approval_validity_clock_resets_upon_otp_verification(self):
        """
        Gap 2 Fix: If physical inspection took 20 days (exceeding the 14-day validity window),
        agent OTP verification must reset approved_at to now, unlocking plan activation.
        """
        from datetime import timedelta
        self.client.force_authenticate(user=self.owner)

        # Listing approved 20 days ago
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Farmhouse Verified After Delay",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Villa",
            full_address="Pahal",
            city="Bhubaneswar",
            property_price=12000000,
            request_verified_tag=True,
            verification_fee_paid=True,
            verification_status="in_progress",
            moderation_status="approved",
            approved_at=timezone.now() - timedelta(days=20),
            slot_booking_datetime=timezone.now(),
            assigned_agent=self.agent,
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        # Agent starts checklist, sends OTP, and verifies
        self.client.force_authenticate(user=self.agent)
        self.client.post(f"/api/agent/properties/{listing.listing_id}/start-checklist/")
        self.client.post(f"/api/agent/properties/{listing.listing_id}/send-otp/")
        from Listings.models import PropertyVerificationChecklist, PropertyVerificationPhoto
        chk = PropertyVerificationChecklist.objects.get(listing=listing)
        chk.ownership_verified = True
        chk.ownership_document = "test_ownership.pdf"
        chk.owner_id_verified = True
        chk.owner_id_document = "test_owner_id.pdf"
        chk.photos_verified = True
        chk.save()
        PropertyVerificationPhoto.objects.get_or_create(checklist=chk, defaults={"image": "photo.jpg"})

        res_verify = self.client.post(
            f"/api/agent/properties/{listing.listing_id}/verify-otp/",
            {"otp": chk.otp},
            format="json",
        )
        self.assertEqual(res_verify.status_code, status.HTTP_200_OK)

        # Owner activates plan: must succeed because clock was refreshed!
        self.client.force_authenticate(user=self.owner)
        res_act = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        self.assertEqual(res_act.data["status"], "published")

    def test_owner_can_cancel_verification_request_and_publish_standard(self):
        """
        Gap 3 Fix: Owner can opt out of verified tag inspection and proceed as standard listing.
        """
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Owner Opt-Out Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Chandrasekharpur",
            city="Bhubaneswar",
            property_price=6000000,
            request_verified_tag=True,
            verification_fee_paid=False,
            verification_status="unverified",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.owner)
        # Check action_section has cancel URL
        res_detail = self.client.get(f"/api/listings/properties/{listing.listing_id}/")
        self.assertTrue(res_detail.data["action_section"]["can_cancel_verification"])

        # Owner cancels verification request
        res_cancel = self.client.post(f"/api/listings/properties/{listing.listing_id}/cancel-verification-request/")
        self.assertEqual(res_cancel.status_code, status.HTTP_200_OK)
        self.assertFalse(res_cancel.data["request_verified_tag"])
        self.assertEqual(res_cancel.data["action_section_type"], "CHOOSE_PLAN")

        listing.refresh_from_db()
        self.assertFalse(listing.request_verified_tag)

        # Plan activation unlocks immediately
        res_act = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)
        self.assertEqual(res_act.data["status"], "published")

    def test_agent_reject_verification_flow(self):
        """
        Gap 4 Fix: Field agent can officially reject/fail on-site physical verification with reason.
        """
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            assigned_agent=self.agent,
            listing_title="Disputed Property Fails Verification",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Plot",
            full_address="Ghatikia",
            city="Bhubaneswar",
            property_price=3000000,
            request_verified_tag=True,
            verification_fee_paid=True,
            verification_status="assigned",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.agent)
        res_reject = self.client.post(
            f"/api/agent/properties/{listing.listing_id}/reject-verification/",
            {"reason": "Site address does not exist and boundaries are in dispute."},
            format="json",
        )
        self.assertEqual(res_reject.status_code, status.HTTP_200_OK)
        self.assertEqual(res_reject.data["verification_status"], "unverified")

        listing.refresh_from_db()
        self.assertEqual(listing.verification_status, "unverified")
        self.assertFalse(listing.request_verified_tag)
        self.assertIn("in dispute", listing.rejection_reason)

        # Owner can still activate as standard listing
        self.client.force_authenticate(user=self.owner)
        res_act = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/activate-plan/",
            {"plan_id": self.free_plan.id},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_200_OK)

    def test_rescheduling_past_missed_slot_allowed_but_upcoming_blocked(self):
        """
        Gap 5 Fix: 2-hour policy only restricts upcoming slots within 2 hours.
        Past unverified slots (missed by agent) can be rescheduled.
        """
        from datetime import timedelta
        from Inspection.models import InspectionSlot, InspectionStatus

        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Reschedule Test Listing",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Nayapalli",
            city="Bhubaneswar",
            property_price=5000000,
            request_verified_tag=True,
            verification_fee_paid=True,
            verification_status="pending",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        # 1. Past slot (3 hours ago) -> owner CAN reschedule
        past_slot = InspectionSlot.objects.create(
            listing_id=listing.listing_id,
            agent=self.agent,
            buyer_name=getattr(self.owner, "full_name", "Owner"),
            buyer_mobile=getattr(self.owner, "phone", "9999999999"),
            scheduled_datetime=timezone.now() - timedelta(hours=3),
            status=InspectionStatus.PENDING,
        )

        self.client.force_authenticate(user=self.owner)
        new_slot_time = timezone.now() + timedelta(days=2)
        res_resched = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/reschedule-inspection-slot/",
            {"scheduled_datetime": new_slot_time.isoformat()},
            format="json",
        )
        self.assertEqual(res_resched.status_code, status.HTTP_200_OK)

        # 2. Upcoming slot (within 1 hour) -> must be BLOCKED by 2-hour policy
        past_slot.scheduled_datetime = timezone.now() + timedelta(minutes=45)
        past_slot.save()

        res_blocked = self.client.post(
            f"/api/listings/properties/{listing.listing_id}/reschedule-inspection-slot/",
            {"scheduled_datetime": (timezone.now() + timedelta(days=3)).isoformat()},
            format="json",
        )
        self.assertEqual(res_blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("within 2 hours", res_blocked.data["detail"])

    def test_verified_tag_with_locked_plan_and_admin_override_workflow(self):
        """
        Verify the connected workflow:
        1. Owner submits listing with selected_plan=paid_plan and request_verified_tag=True.
        2. Admin approves with PLAN_OVERRIDE (override_plan=self.override_plan, override_price=1299.00).
        3. Property holds is_active=False. Action section is VERIFICATION_PAYMENT_PENDING.
        4. Owner GET /verification-payment-page/ previews the next listing plan (showing crossed-out original plan and override price).
        5. Owner pays verification fee and books inspection slot.
        6. Agent visits, uploads documents, verifies OTP -> verification_status becomes 'verified'.
        7. Owner GET /payment-page/ displays the locked payable plan with override details.
        8. Owner pays and activates listing -> is_active=True, verification_status='verified'.
        """
        self.client.force_authenticate(user=self.owner)
        create_payload = {
            "listing_title": "Penthouse with Verified Tag and Plan Override",
            "listing_type": "Sale",
            "sale_type": "New",
            "property_type": "Penthouse",
            "full_address": "Tower 1, Khandagiri",
            "city": "Bhubaneswar",
            "property_price": 25000000,
            "request_verified_tag": True,
            "selected_plan_id": self.paid_plan.id,
        }
        res_create = self.client.post("/api/listings/properties/", create_payload, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        listing_id = res_create.data["listing_id"]

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertEqual(listing.selected_plan, self.paid_plan)
        self.assertTrue(listing.request_verified_tag)

        # Admin approves with plan override
        self.client.force_authenticate(user=self.admin)
        res_approve = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/",
            {
                "action": "APPROVE",
                "override_action": "PLAN_OVERRIDE",
                "override_plan_id": self.override_plan.id,
                "override_price": "1299.00",
                "override_reason": "Special promotional launch discount",
            },
            format="json",
        )
        self.assertEqual(res_approve.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertTrue(listing.is_plan_overridden)
        self.assertEqual(listing.override_plan, self.override_plan)
        self.assertEqual(listing.override_price, Decimal("1299.00"))
        self.assertFalse(listing.is_active)

        # Owner checks action section: should be VERIFICATION_PAYMENT_PENDING with verification_payment_page_url
        self.client.force_authenticate(user=self.owner)
        res_detail = self.client.get(f"/api/listings/properties/{listing_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        action = res_detail.data["action_section"]
        self.assertEqual(action["type"], "VERIFICATION_PAYMENT_PENDING")
        self.assertTrue(action["has_override"])
        self.assertIn("verification-payment-page", action["verification_payment_page_url"])

        # Accessing listing /payment-page/ before verification is blocked and redirects to verification payment
        res_listing_pay = self.client.get(f"/api/listings/properties/{listing_id}/payment-page/")
        self.assertEqual(res_listing_pay.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res_listing_pay.data["step_required"], "VERIFICATION_PAYMENT")
        self.assertIn("verification_payment_page_url", res_listing_pay.data)

        # Owner opens GET /verification-payment-page/
        res_verif_page = self.client.get(f"/api/listings/properties/{listing_id}/verification-payment-page/")
        self.assertEqual(res_verif_page.status_code, status.HTTP_200_OK)
        self.assertIn(res_verif_page.data["verification_status"], ("pending", "unverified"))
        self.assertEqual(float(res_verif_page.data["verification_fee_amount"]), 999.0)
        self.assertIn("next_listing_plan_preview", res_verif_page.data)
        next_plan = res_verif_page.data["next_listing_plan_preview"]
        self.assertTrue(next_plan["is_plan_overridden"])
        self.assertEqual(next_plan["payable_plan"]["price"], 1299.0)
        self.assertTrue(next_plan["original_plan"]["is_crossed_out"])
        self.assertEqual(next_plan["discount_amount"], 700.0)

        # Owner pays verification fee
        res_init_pay = self.client.post(f"/api/listings/properties/{listing_id}/initiate-verification-payment/")
        self.assertEqual(res_init_pay.status_code, status.HTTP_200_OK)
        rzp_order_id = res_init_pay.data["razorpay_order_id"]

        res_verify_pay = self.client.post(
            f"/api/listings/properties/{listing_id}/verify-verification-payment/",
            {"order_id": rzp_order_id, "payment_id": "pay_test_verif_123"},
            format="json",
        )
        self.assertEqual(res_verify_pay.status_code, status.HTTP_200_OK)

        # Owner books slot
        from Inspection.models import InspectionSlot, InspectionStatus
        future_slot = timezone.now() + timezone.timedelta(days=1)
        hold_slot = InspectionSlot.objects.create(
            listing_id=listing_id,
            scheduled_datetime=future_slot,
            slot_start=future_slot,
            slot_end=future_slot + timezone.timedelta(minutes=30),
            status=InspectionStatus.HOLD,
            hold_expires_at=timezone.now() + timezone.timedelta(minutes=15),
            agent=self.agent,
        )
        res_book = self.client.post(
            f"/api/listings/properties/{listing_id}/book-inspection-slot/",
            {
                "scheduled_datetime": future_slot.isoformat(),
                "hold_id": hold_slot.pk,
            },
            format="json",
        )
        self.assertEqual(res_book.status_code, status.HTTP_200_OK)

        # Agent conducts visit and verifies OTP
        self.client.force_authenticate(user=self.agent)
        self.client.post(f"/api/agent/properties/{listing_id}/start-checklist/")
        self.client.post(f"/api/agent/properties/{listing_id}/send-otp/")
        from Listings.models import PropertyVerificationChecklist, PropertyVerificationPhoto
        chk = PropertyVerificationChecklist.objects.get(listing=listing)
        chk.ownership_verified = True
        chk.ownership_document = "test_doc.pdf"
        chk.owner_id_verified = True
        chk.owner_id_document = "test_id.pdf"
        chk.photos_verified = True
        chk.save()
        PropertyVerificationPhoto.objects.get_or_create(checklist=chk, defaults={"image": "test.jpg"})

        res_otp = self.client.post(
            f"/api/agent/properties/{listing_id}/verify-otp/",
            {"otp": chk.otp},
            format="json",
        )
        self.assertEqual(res_otp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.verification_status, "verified")
        self.assertFalse(listing.is_active)

        # Owner now visits listing /payment-page/: shows verified status and override price!
        self.client.force_authenticate(user=self.owner)
        res_list_pay = self.client.get(f"/api/listings/properties/{listing_id}/payment-page/")
        self.assertEqual(res_list_pay.status_code, status.HTTP_200_OK)
        self.assertEqual(res_list_pay.data["verification_status"], "verified")
        self.assertEqual(res_list_pay.data["payable_plan"]["price"], 1299.0)
        self.assertTrue(res_list_pay.data["is_plan_overridden"])

        # Owner initiates listing plan activation with paid override plan -> returns payment_required
        res_activate = self.client.post(
            f"/api/listings/properties/{listing_id}/activate-plan/",
            {"plan_id": self.override_plan.id},
            format="json",
        )
        self.assertEqual(res_activate.status_code, status.HTTP_200_OK)
        self.assertEqual(res_activate.data["status"], "payment_required")
        order_id = res_activate.data["razorpay_order_id"]

        # Owner completes payment verification to publish live
        res_verify_plan = self.client.post(
            f"/api/listings/properties/{listing_id}/verify-payment/",
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": "pay_mock_test_123",
                "razorpay_signature": "mock_sig",
            },
            format="json",
        )
        self.assertEqual(res_verify_plan.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.verification_status, "verified")

    def test_verified_tag_cancelled_routes_to_listing_payment_page(self):
        """
        When owner cancels verified tag request for a listing with selected_plan:
        - request_verified_tag is set to False.
        - action_section_type becomes MAKE_PAYMENT.
        - payment_page_url is returned.
        """
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Owner Cancels Verification To Standard Paid",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar",
            city="Bhubaneswar",
            property_price=7500000,
            request_verified_tag=True,
            selected_plan=self.paid_plan,
            selected_plan_name=self.paid_plan.name,
            selected_plan_price=self.paid_plan.price,
            verification_fee_paid=False,
            verification_status="unverified",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.owner)
        res_cancel = self.client.post(f"/api/listings/properties/{listing.listing_id}/cancel-verification-request/")
        self.assertEqual(res_cancel.status_code, status.HTTP_200_OK)
        self.assertFalse(res_cancel.data["request_verified_tag"])
        self.assertEqual(res_cancel.data["action_section_type"], "MAKE_PAYMENT")
        self.assertIn("payment-page", res_cancel.data["payment_page_url"])
        self.assertFalse(res_cancel.data["is_active"])

    def test_verified_tag_free_plan_auto_activates_after_agent_otp(self):
        """
        For ₹0 free plan or active subscription quota with request_verified_tag=True:
        - Admin approval holds is_active=False while physical verification is pending.
        - After agent verifies OTP, listing auto-activates immediately (is_active=True).
        """
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Free Plan Villa With Verified Badge",
            listing_type="Sale",
            sale_type="New",
            property_type="Villa",
            full_address="Patia",
            city="Bhubaneswar",
            property_price=15000000,
            request_verified_tag=True,
            selected_plan=self.free_plan,
            selected_plan_name=self.free_plan.name,
            selected_plan_price=Decimal("0.00"),
            requires_payment=False,
            payment_status="not_required",
            verification_fee_paid=True,
            verification_status="in_progress",
            moderation_status="approved",
            approved_at=timezone.now(),
            slot_booking_datetime=timezone.now(),
            assigned_agent=self.agent,
            is_active=False,
        )

        self.client.force_authenticate(user=self.agent)
        self.client.post(f"/api/agent/properties/{listing.listing_id}/start-checklist/")
        self.client.post(f"/api/agent/properties/{listing.listing_id}/send-otp/")
        from Listings.models import PropertyVerificationChecklist, PropertyVerificationPhoto
        chk = PropertyVerificationChecklist.objects.get(listing=listing)
        chk.ownership_verified = True
        chk.ownership_document = "doc.pdf"
        chk.owner_id_verified = True
        chk.owner_id_document = "id.pdf"
        chk.photos_verified = True
        chk.save()
        PropertyVerificationPhoto.objects.get_or_create(checklist=chk, defaults={"image": "photo.jpg"})

        res_otp = self.client.post(
            f"/api/agent/properties/{listing.listing_id}/verify-otp/",
            {"otp": chk.otp},
            format="json",
        )
        self.assertEqual(res_otp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.verification_status, "verified")
        self.assertIsNotNone(listing.expires_at)

    def test_zero_rupee_promotional_verification_fee_auto_fulfills(self):
        """
        Gap Fix: When verification fee is ₹0 (promotional or waived),
        initiate verification payment auto-marks verification_fee_paid=True and returns
        status='payment_not_required' without calling Razorpay.
        """
        from Listings.models import VerificationFeeConfig
        VerificationFeeConfig.objects.update_or_create(id=1, defaults={"fee_amount": Decimal("0.00")})

        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Zero Fee Promo Verified Listing",
            listing_type="Sale",
            sale_type="New",
            property_type="Villa",
            full_address="Patia",
            city="Bhubaneswar",
            property_price=10000000,
            request_verified_tag=True,
            moderation_status="approved",
            approved_at=timezone.now(),
            verification_fee_paid=False,
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.owner)
        resp = self.client.post(f"/api/listings/properties/{listing.listing_id}/initiate-verification-payment/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "payment_not_required")
        self.assertTrue(resp.data["verification_fee_paid"])
        self.assertIn("book-inspection-slot", resp.data["book_slot_url"])

        listing.refresh_from_db()
        self.assertTrue(listing.verification_fee_paid)
        self.assertEqual(listing.verification_status, "pending")

        # Reset fee config
        VerificationFeeConfig.objects.update_or_create(id=1, defaults={"fee_amount": Decimal("999.00")})

    def test_agent_record_missed_visit_allows_owner_reschedule_without_losing_badge(self):
        """
        Gap Fix: When field agent visits property but owner/caretaker is absent or premises locked,
        agent records missed-visit: cancels active slot, resets slot booking and assigned agent,
        sets verification_status to 'pending', retains request_verified_tag=True,
        and prompts the owner to reschedule without forfeiting their verified badge.
        """
        from Inspection.models import InspectionSlot, InspectionStatus

        future_slot = timezone.now() + timezone.timedelta(days=1)
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            assigned_agent=self.agent,
            listing_title="Missed Visit Reschedule Villa",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Villa",
            full_address="Khandagiri",
            city="Bhubaneswar",
            property_price=9000000,
            request_verified_tag=True,
            verification_fee_paid=True,
            verification_status="assigned",
            moderation_status="approved",
            approved_at=timezone.now(),
            slot_booking_datetime=future_slot,
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        slot = InspectionSlot.objects.create(
            listing_id=listing.listing_id,
            agent=self.agent,
            buyer_name=getattr(self.owner, "name", "Owner"),
            buyer_mobile=getattr(self.owner, "mobile_number", "9988770002"),
            scheduled_datetime=future_slot,
            status=InspectionStatus.CONFIRMED,
        )

        # Agent records missed visit
        self.client.force_authenticate(user=self.agent)
        res_missed = self.client.post(
            f"/api/agent/properties/{listing.listing_id}/missed-visit/",
            {"reason": "Premises locked, owner was unreachable on phone."},
            format="json",
        )
        self.assertEqual(res_missed.status_code, status.HTTP_200_OK)
        self.assertTrue(res_missed.data["success"])
        self.assertTrue(res_missed.data["request_verified_tag"])
        self.assertEqual(res_missed.data["verification_status"], "pending")
        self.assertIsNone(res_missed.data["slot_booking_datetime"])

        listing.refresh_from_db()
        self.assertTrue(listing.request_verified_tag)
        self.assertTrue(listing.verification_fee_paid)
        self.assertIsNone(listing.slot_booking_datetime)
        self.assertIsNone(listing.assigned_agent)
        self.assertEqual(listing.verification_status, "pending")

        slot.refresh_from_db()
        self.assertEqual(slot.status, InspectionStatus.CANCELLED)
        self.assertIn("Missed visit", slot.remarks)

        # Owner checks property detail: action section is BOOK_INSPECTION_SLOT
        self.client.force_authenticate(user=self.owner)
        res_detail = self.client.get(f"/api/listings/properties/{listing.listing_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        action = res_detail.data["action_section"]
        self.assertEqual(action["type"], "BOOK_INSPECTION_SLOT")
        self.assertFalse(action["can_activate_plan"])

    def test_subscription_quota_expired_during_inspection_switches_to_make_payment(self):
        """
        Gap Fix: If owner's subscription quota expired while physical inspection was underway,
        verification completion does not give free publication. Instead, it resets requires_payment=True,
        payment_status='pending', keeping is_active=False, prompting the owner to pay for the listing.
        """
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from datetime import timedelta

        # Expired subscription
        expired_sub = UserSubscription.objects.create(
            user=self.owner,
            plan=self.paid_plan,
            started_at=timezone.now() - timedelta(days=60),
            expires_at=timezone.now() - timedelta(days=1),
            status=SubscriptionStatus.EXPIRED,
            max_listings=5,
        )

        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Expired Quota Verified Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Chandrasekharpur",
            city="Bhubaneswar",
            property_price=6500000,
            request_verified_tag=True,
            selected_plan=self.paid_plan,
            user_subscription=expired_sub,
            verification_fee_paid=True,
            verification_status="in_progress",
            moderation_status="approved",
            approved_at=timezone.now(),
            slot_booking_datetime=timezone.now(),
            assigned_agent=self.agent,
            requires_payment=False,
            payment_status="not_required",
            is_active=False,
        )

        # Agent completes verification with OTP
        self.client.force_authenticate(user=self.agent)
        self.client.post(f"/api/agent/properties/{listing.listing_id}/start-checklist/")
        self.client.post(f"/api/agent/properties/{listing.listing_id}/send-otp/")
        from Listings.models import PropertyVerificationChecklist, PropertyVerificationPhoto
        chk = PropertyVerificationChecklist.objects.get(listing=listing)
        chk.ownership_verified = True
        chk.ownership_document = "ownership.pdf"
        chk.owner_id_verified = True
        chk.owner_id_document = "owner_id.pdf"
        chk.photos_verified = True
        chk.save()
        PropertyVerificationPhoto.objects.get_or_create(checklist=chk, defaults={"image": "photo.jpg"})

        res_otp = self.client.post(
            f"/api/agent/properties/{listing.listing_id}/verify-otp/",
            {"otp": chk.otp},
            format="json",
        )
        self.assertEqual(res_otp.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        # Property is verified, but NOT published live because quota expired
        self.assertEqual(listing.verification_status, "verified")
        self.assertFalse(listing.is_active)
        self.assertTrue(listing.requires_payment)
        self.assertEqual(listing.payment_status, "pending")

        # Owner action section routes to MAKE_PAYMENT
        self.client.force_authenticate(user=self.owner)
        res_detail = self.client.get(f"/api/listings/properties/{listing.listing_id}/")
        action = res_detail.data["action_section"]
        self.assertEqual(action["type"], "MAKE_PAYMENT")
        self.assertIn("payment-page", action["payment_page_url"])

    def test_daily_listing_lifecycle_sync_alerts_unbooked_verification_listings(self):
        """
        Gap Fix: Owner who paid verification fee but has not booked an inspection slot
        for 2+ days receives an automated in-app notification reminder.
        """
        from datetime import timedelta
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification

        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Unbooked Slot Reminder Property",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar",
            city="Bhubaneswar",
            property_price=8000000,
            request_verified_tag=True,
            verification_fee_paid=True,
            verification_status="pending",
            moderation_status="approved",
            approved_at=timezone.now() - timedelta(days=3),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
            slot_booking_datetime=None,
        )
        PropertyListing.objects.filter(pk=listing.pk).update(updated_at=timezone.now() - timedelta(days=3))

        # Run daily sync task
        check_expiring_listings_and_notify_task()

        notif = InAppNotification.objects.filter(
            recipient=self.owner,
            action_url=f"/owner/properties/{listing.listing_id}/book-inspection-slot",
        ).first()
        self.assertIsNotNone(notif)
        self.assertEqual(notif.title, "Action Required: Book Your Inspection Slot")
        self.assertIn("schedule your on-site physical inspection slot", notif.message)

    def test_admin_rejection_cancels_active_inspection_slots(self):
        """
        Gap Fix: When Admin rejects an approved listing, any active inspection slots are cancelled,
        assigned agent is notified and cleared, and agent portal blocks further verification steps.
        """
        from datetime import timedelta
        from Inspection.models import InspectionSlot, InspectionStatus

        future_slot = timezone.now() + timedelta(days=2)
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Listing To Be Rejected by Admin",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Nayapalli",
            city="Bhubaneswar",
            property_price=6000000,
            request_verified_tag=True,
            verification_fee_paid=True,
            verification_status="assigned",
            moderation_status="approved",
            approved_at=timezone.now(),
            slot_booking_datetime=future_slot,
            assigned_agent=self.agent,
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        slot = InspectionSlot.objects.create(
            listing_id=listing.listing_id,
            agent=self.agent,
            buyer_name=getattr(self.owner, "name", "Owner"),
            buyer_mobile=getattr(self.owner, "mobile_number", "9988770002"),
            scheduled_datetime=future_slot,
            status=InspectionStatus.CONFIRMED,
        )

        # Admin rejects the listing
        self.client.force_authenticate(user=self.admin)
        res_reject = self.client.patch(
            f"/api/listings/admin/properties/{listing.listing_id}/",
            {"action": "REJECT", "reason": "Fraudulent ownership documents detected."},
            format="json",
        )
        self.assertEqual(res_reject.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertEqual(listing.moderation_status, "rejected")
        self.assertIsNone(listing.slot_booking_datetime)
        self.assertIsNone(listing.assigned_agent)

        slot.refresh_from_db()
        self.assertEqual(slot.status, InspectionStatus.CANCELLED)
        self.assertIn("rejected", slot.remarks.lower())

        # Field Agent attempts to start checklist -> must be BLOCKED
        self.client.force_authenticate(user=self.agent)
        res_agent = self.client.post(f"/api/agent/properties/{listing.listing_id}/start-checklist/")
        self.assertEqual(res_agent.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Property moderation status is 'rejected'", res_agent.data["detail"])

    def test_successful_otp_verification_marks_inspection_slot_completed(self):
        """
        Gap Fix: When field agent successfully verifies OTP, the active InspectionSlot is marked COMPLETED.
        """
        from datetime import timedelta
        from Inspection.models import InspectionSlot, InspectionStatus

        future_slot = timezone.now() + timedelta(days=1)
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            assigned_agent=self.agent,
            listing_title="Property Completing Inspection",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Patia",
            city="Bhubaneswar",
            property_price=8000000,
            request_verified_tag=True,
            verification_fee_paid=True,
            verification_status="assigned",
            moderation_status="approved",
            approved_at=timezone.now(),
            slot_booking_datetime=future_slot,
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        slot = InspectionSlot.objects.create(
            listing_id=listing.listing_id,
            agent=self.agent,
            buyer_name=getattr(self.owner, "name", "Owner"),
            buyer_mobile=getattr(self.owner, "mobile_number", "9988770002"),
            scheduled_datetime=future_slot,
            status=InspectionStatus.CONFIRMED,
        )

        self.client.force_authenticate(user=self.agent)
        self.client.post(f"/api/agent/properties/{listing.listing_id}/start-checklist/")
        self.client.post(f"/api/agent/properties/{listing.listing_id}/send-otp/")
        from Listings.models import PropertyVerificationChecklist, PropertyVerificationPhoto
        chk = PropertyVerificationChecklist.objects.get(listing=listing)
        chk.ownership_verified = True
        chk.ownership_document = "doc.pdf"
        chk.owner_id_verified = True
        chk.owner_id_document = "id.pdf"
        chk.photos_verified = True
        chk.save()
        PropertyVerificationPhoto.objects.get_or_create(checklist=chk, defaults={"image": "photo.jpg"})

        res_otp = self.client.post(
            f"/api/agent/properties/{listing.listing_id}/verify-otp/",
            {"otp": chk.otp},
            format="json",
        )
        self.assertEqual(res_otp.status_code, status.HTTP_200_OK)

        slot.refresh_from_db()
        self.assertEqual(slot.status, InspectionStatus.COMPLETED)
        self.assertIn("completed", slot.remarks.lower())

    def test_owner_delete_listing_cancels_active_inspection_slots(self):
        """
        Gap Fix: Deleting a listing cancels active InspectionSlots, preventing orphaned slots.
        """
        from datetime import timedelta
        from Inspection.models import InspectionSlot, InspectionStatus

        future_slot = timezone.now() + timedelta(days=1)
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            assigned_agent=self.agent,
            listing_title="Listing To Be Deleted",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Patia",
            city="Bhubaneswar",
            property_price=5000000,
            request_verified_tag=True,
            verification_fee_paid=True,
            moderation_status="approved",
            approved_at=timezone.now(),
            slot_booking_datetime=future_slot,
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        slot = InspectionSlot.objects.create(
            listing_id=listing.listing_id,
            agent=self.agent,
            buyer_name=getattr(self.owner, "name", "Owner"),
            buyer_mobile=getattr(self.owner, "mobile_number", "9988770002"),
            scheduled_datetime=future_slot,
            status=InspectionStatus.CONFIRMED,
        )

        self.client.force_authenticate(user=self.owner)
        res_del = self.client.delete(f"/api/listings/properties/{listing.listing_id}/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)

        slot.refresh_from_db()
        self.assertEqual(slot.status, InspectionStatus.CANCELLED)

    def test_owner_can_request_verified_tag_on_existing_approved_listing(self):
        """
        Gap Fix: Owner of an existing approved listing can request a verified tag self-service.
        """
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Standard Listing Upgrades to Verified",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            full_address="Khandagiri",
            city="Bhubaneswar",
            property_price=7000000,
            request_verified_tag=False,
            verification_status="unverified",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=False,
            requires_payment=True,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.owner)
        res_req = self.client.post(f"/api/listings/properties/{listing.listing_id}/request-verified-tag/")
        self.assertEqual(res_req.status_code, status.HTTP_200_OK)
        self.assertTrue(res_req.data["success"])
        self.assertTrue(res_req.data["request_verified_tag"])
        self.assertIn("verification-payment-page", res_req.data["verification_payment_page_url"])

        listing.refresh_from_db()
        self.assertTrue(listing.request_verified_tag)
        self.assertEqual(listing.verification_status, "pending")

    def test_admin_direct_verification_status_update_and_revocation(self):
        """
        Gap Fix: Platform Admin can directly update or revoke verification status on any property.
        """
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            assigned_agent=self.agent,
            listing_title="Verified Property Faces Complaint",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Villa",
            full_address="Jaydev Vihar",
            city="Bhubaneswar",
            property_price=15000000,
            request_verified_tag=True,
            verification_status="verified",
            moderation_status="approved",
            approved_at=timezone.now(),
            is_active=True,
        )

        # Admin directly revokes verification
        self.client.force_authenticate(user=self.admin)
        res_revoke = self.client.patch(
            f"/api/listings/properties/{listing.listing_id}/verify/",
            {"verification_status": "unverified"},
            format="json",
        )
        self.assertEqual(res_revoke.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertEqual(listing.verification_status, "unverified")
        self.assertFalse(listing.request_verified_tag)


class PropertyListingRenewalTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.owner = User.objects.create_user(
            name="Property Owner",
            email="owner.renewal@citynest.com",
            mobile_number="9999900010",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )

        self.basic_plan = SubscriptionPlan.objects.create(
            name="Basic Monthly",
            code="owner-basic-test-rnw",
            role_type="OWNER",
            price=Decimal("2000.00"),
            duration_days=15,
            listing_duration_days=15,
            max_listings=1,
            is_active=True,
        )

        # Approved active listing expiring in 4 days
        now = timezone.now()
        self.listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Luxury Villa in Patia",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Villa",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("12000000.00"),
            moderation_status=ModerationStatus.APPROVED,
            is_active=True,
            availability_status="available",
            selected_plan=self.basic_plan,
            selected_plan_name=self.basic_plan.name,
            selected_plan_price=self.basic_plan.price,
            expires_at=now + timedelta(days=4),
        )

    def test_renewal_blocked_outside_7_days_window(self):
        """Listing expiring in 15 days cannot be renewed yet (must be within 7 days)."""
        self.listing.expires_at = timezone.now() + timedelta(days=15)
        self.listing.save(update_fields=["expires_at"])

        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.listing.listing_id}/renew/"
        resp = self.client.post(url, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("within 7 days", resp.data["detail"])
        self.assertFalse(resp.data.get("can_renew", True))

    def test_renewal_blocked_on_sold_property(self):
        """Property marked sold cannot be renewed."""
        self.listing.availability_status = "sold"
        self.listing.save(update_fields=["availability_status"])

        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.listing.listing_id}/renew/"
        resp = self.client.post(url, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("sold", resp.data["detail"].lower())

    def test_renewal_missing_plan_prompts_plan_selection(self):
        """Listing with null selected_plan does NOT renew for free; prompts requires_plan_selection."""
        self.listing.selected_plan = None
        self.listing.save(update_fields=["selected_plan"])

        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.listing.listing_id}/renew/"
        resp = self.client.post(url, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(resp.data.get("requires_plan_selection"))
        self.assertIn("available_plans", resp.data)

    def test_renewal_generates_razorpay_order_and_pending_ledger(self):
        """Paid renewal within 7-day window generates order and creates pending PaymentTransaction."""
        self.client.force_authenticate(user=self.owner)
        url = f"/api/listings/properties/{self.listing.listing_id}/renew/"
        resp = self.client.post(url, format="json")

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "payment_required")
        self.assertEqual(resp.data["amount"], 2000.0)
        self.assertEqual(resp.data["renewal_days"], 15)

        order_id = resp.data["order"]["razorpay_order_id"]
        txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.status, PaymentStatus.PENDING)
        self.assertEqual(txn.total_amount, Decimal("2000.00"))

    def test_renewal_verification_extends_non_destructively_and_creates_invoice(self):
        """Confirming payment marks ledger SUCCESS, issues invoice, and extends expiry non-destructively."""
        initial_expiry = self.listing.expires_at

        # Initiate renewal
        self.client.force_authenticate(user=self.owner)
        init_resp = self.client.post(f"/api/listings/properties/{self.listing.listing_id}/renew/", format="json")
        order_id = init_resp.data["order"]["razorpay_order_id"]

        # Confirm payment (simulating user attempting to tamper renewal_days=365)
        verify_url = f"/api/listings/properties/{self.listing.listing_id}/verify-renewal/"
        verify_resp = self.client.post(verify_url, {
            "razorpay_order_id": order_id,
            "razorpay_payment_id": "pay_test_renewal_123",
            "razorpay_signature": "",  # Falls back to test signature bypass if client inactive
            "renewal_days": 365,  # Tampered client param!
        }, format="json")

        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        self.listing.refresh_from_db()

        # Non-destructive: new expiry must be approximately initial_expiry + 15 days (NOT 365 days!)
        self.assertEqual(verify_resp.data["renewal_days"], 15)
        days_diff = (self.listing.expires_at.date() - initial_expiry.date()).days
        self.assertEqual(days_diff, 15)

        # Payment transaction must be SUCCESS with invoice
        txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.status, PaymentStatus.SUCCESS)
        self.assertIsNotNone(txn.invoice_number)
        self.assertEqual(verify_resp.data["invoice_number"], txn.invoice_number)

    def test_price_change_transparency_in_renewal_and_serializer(self):
        """Fix 4: Price change transparency exposes previous_price, current_price, and price_changed."""
        # Admin updates plan price from 2000.00 to 2500.00
        self.basic_plan.price = Decimal("2500.00")
        self.basic_plan.save(update_fields=["price"])

        # Check serializer representation
        from Listings.serializers import PropertyReadSerializer
        ser_data = PropertyReadSerializer(self.listing).data
        self.assertIn("renewal_info", ser_data)
        self.assertIsNotNone(ser_data["renewal_info"])
        self.assertEqual(ser_data["renewal_info"]["previous_price"], 2000.0)
        self.assertEqual(ser_data["renewal_info"]["current_price"], 2500.0)
        self.assertTrue(ser_data["renewal_info"]["price_changed"])

        # Check renewal response payload
        self.client.force_authenticate(user=self.owner)
        resp = self.client.post(f"/api/listings/properties/{self.listing.listing_id}/renew/", format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "payment_required")
        self.assertEqual(resp.data["amount"], 2500.0)
        self.assertEqual(resp.data["previous_amount"], 2000.0)
        self.assertTrue(resp.data["price_changed"])

    def test_public_property_48_hour_grace_period(self):
        """Fix 5: 48-Hour Grace Period allows public detail view with paused inquiries instead of 404."""
        now = timezone.now()
        # Listing expired 12 hours ago (within 48 hours)
        self.listing.is_active = False
        self.listing.expires_at = now - timedelta(hours=12)
        self.listing.save(update_fields=["is_active", "expires_at"])

        # Unauthenticated buyer views the expired listing directly
        public_url = f"/api/listings/properties/public/{self.listing.listing_id}/"
        resp = self.client.get(public_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("in_grace_period"))
        self.assertTrue(resp.data.get("inquiries_closed"))
        self.assertFalse(resp.data.get("can_enquire"))
        self.assertIn("grace_period_notice", resp.data)

        # Listing expired 60 hours ago (> 48 hours)
        self.listing.expires_at = now - timedelta(hours=60)
        self.listing.save(update_fields=["expires_at"])
        resp_expired = self.client.get(public_url)
        self.assertEqual(resp_expired.status_code, status.HTTP_404_NOT_FOUND)

    def test_cron_task_deactivates_and_alerts_builder_projects(self):
        """Fix 1: Background cron task deactivates expired builder projects and sends renewal alerts."""
        from Builder.models import BuilderProject
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification

        builder = User.objects.create_user(
            name="Apex Developers",
            email="apex.builder@citynest.com",
            mobile_number="9999900088",
            password="BuilderPassword123!",
            role="BUILDER",
            is_verified=True,
        )

        now = timezone.now()
        # Expired project
        expired_proj = BuilderProject.objects.create(
            builder=builder,
            project_name="Apex Green Heights",
            city="Bhubaneswar",
            locality="Patia",
            moderation_status="approved",
            is_active=True,
            expires_at=now - timedelta(hours=2),
        )

        # Expiring soon project (in 3 days)
        expiring_proj = BuilderProject.objects.create(
            builder=builder,
            project_name="Apex Silver Towers",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            moderation_status="approved",
            is_active=True,
            expires_at=now + timedelta(days=3, hours=1),
        )

        stats = check_expiring_listings_and_notify_task()
        expired_proj.refresh_from_db()

        # Check deactivation
        self.assertFalse(expired_proj.is_active)
        self.assertGreaterEqual(stats.get("expired_projects_deactivated", 0), 1)

        # Check in-app notification sent to builder
        notifs = InAppNotification.objects.filter(recipient=builder)
        self.assertTrue(notifs.filter(title="Project Expired").exists())
        self.assertTrue(notifs.filter(title__icontains="Expiring in 3 Days").exists())

    def test_owner_listing_payment_status_changes_to_paid_after_plan_payment(self):
        """When an owner pays for a plan, the listing's payment_status changes from pending to paid."""
        # Create a pending listing for self.owner
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="3BHK Luxury Villa",
            sale_type="Resale",
            property_type="House",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
            selected_plan=self.basic_plan,
            selected_plan_name=self.basic_plan.name,
            selected_plan_price=self.basic_plan.price,
            payment_status="pending",
            requires_payment=True,
            moderation_status="approved",
            is_active=False,
        )

        # Owner completes payment for the Basic plan via subscriptions verify-payment
        import hmac
        import hashlib
        from django.conf import settings
        order_id = "order_test_plan_pay_1"
        payment_id = "pay_test_plan_pay_1"
        secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        sig = hmac.new(secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

        self.client.force_authenticate(user=self.owner)
        verify_url = "/api/subscriptions/verify-payment/"
        resp = self.client.post(verify_url, {
            "plan_id": self.basic_plan.id,
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": sig,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Retrieve the owner property detail via /api/owner/properties/<listing_id>/
        detail_url = f"/api/owner/properties/{listing.listing_id}/"
        detail_resp = self.client.get(detail_url)
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_resp.data["payment_status"], "paid")
        self.assertFalse(detail_resp.data["requires_payment"])
        self.assertTrue(detail_resp.data["is_active"])
        self.assertIsNotNone(detail_resp.data["user_subscription"])

        # Check DB state
        listing.refresh_from_db()
        self.assertEqual(listing.payment_status, "paid")
        self.assertFalse(listing.requires_payment)
        self.assertTrue(listing.is_active)
        self.assertIsNotNone(listing.user_subscription)

    def test_owner_listing_with_active_subscription_self_heals_payment_status(self):
        """A listing with active subscription and payment_status='pending' dynamically self-heals to 'paid' in response."""
        now = timezone.now()
        sub = UserSubscription.objects.create(
            user=self.owner,
            plan=self.basic_plan,
            started_at=now,
            expires_at=now + timedelta(days=15),
            status=SubscriptionStatus.ACTIVE,
        )

        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="Beautiful Independent House",
            sale_type="Resale",
            property_type="Independent House",
            full_address="Near Kiit, Ward 8, Bhubaneswar, 751016",
            city="Bhubaneswar",
            selected_plan=self.basic_plan,
            selected_plan_name="Basic",
            selected_plan_price=Decimal("2000.00"),
            payment_status="pending",
            requires_payment=False,
            moderation_status="approved",
            is_active=True,
            user_subscription=sub,
            expires_at=now + timedelta(days=15),
        )

        self.client.force_authenticate(user=self.owner)
        detail_url = f"/api/owner/properties/{listing.listing_id}/"
        detail_resp = self.client.get(detail_url)

        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_resp.data["payment_status"], "paid")
        self.assertFalse(detail_resp.data["requires_payment"])
        self.assertEqual(detail_resp.data["action"]["type"], "PUBLISHED")

        listing.refresh_from_db()
        self.assertEqual(listing.payment_status, "paid")


from Listings.models import PropertyRequest, PropertyRequestStatus, ListingLifecycleConfig
from ContentManagement.models import BannerCampaign, BannerPlacement


class AdvertiseWithUsNewFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.adv@citynest.com",
            mobile_number="9999900010",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
            is_active=True,
        )
        self.owner = User.objects.create_user(
            name="Ad Owner",
            email="owner.adv@citynest.com",
            mobile_number="9999900011",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.builder = User.objects.create_user(
            name="Apex Horizon Developer",
            email="builder.adv@citynest.com",
            mobile_number="9999900012",
            password="BuilderPassword123!",
            role="BUILDER",
            is_verified=True,
            verification_status="VERIFIED",
            is_active=True,
        )
        self.ad_plan = SubscriptionPlan.objects.create(
            name="Banner 30-Day Premium",
            code="ad-banner-30-test",
            role_type="OWNER",
            plan_type=PlanType.POST_PLAN,
            price=Decimal("4999.00"),
            duration_days=30,
            is_active=True,
        )
        self.builder_plan = SubscriptionPlan.objects.create(
            name="Builder Post Plan - 60 Days",
            code="builder-post-60-test",
            role_type="BUILDER",
            plan_type=PlanType.POST_PLAN,
            price=Decimal("8999.00"),
            duration_days=60,
            is_active=True,
        )
        from Builder.models import BuilderProject
        self.builder_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Apex Grand Horizon",
            city="Bhubaneswar",
            locality="Patia",
            full_address="Plot 101, Patia, Bhubaneswar",
            developer_name="Apex Horizon Developer",
            moderation_status="approved",
            is_active=True,
        )
        self.config = ListingLifecycleConfig.get_config()
        self.config.max_banner_slots = 3
        self.config.save()

    def test_01_submit_ad_request_with_publication_date_and_location(self):
        """Owner submits Advertise with Us request with publication date, city, and locality."""
        self.client.force_authenticate(user=self.owner)
        target_date = (timezone.now().date() + timedelta(days=3)).isoformat()
        payload = {
            "post_type": "BANNER",
            "title": "Luxury Penthouse Showcase",
            "description": "Exclusive rooftop penthouses in Patia",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "publication_date": target_date,
            "plan_id": self.ad_plan.id,
            "name": "Ad Owner",
            "email": "owner.adv@citynest.com",
            "phone": "9999900011",
        }
        response = self.client.post("/api/property-requests/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        req_data = response.data.get("data") or response.data.get("request") or response.data
        self.assertEqual(req_data["status"], "pending")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(req_data["locality"], "Patia")
        self.assertEqual(str(req_data["publicationDate"]), str(target_date))
        self.assertFalse(req_data["lockedForEdit"])

    def test_02_admin_capacity_check_and_status_filtering(self):
        """Admin views banner capacity and checks dynamic slot threshold."""
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/admin/property-requests/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("banner_capacity", response.data)
        cap = response.data["banner_capacity"]
        self.assertEqual(cap["max_slots"], 3)
        self.assertFalse(cap["is_full"])

        # Fill capacity with 3 active campaigns
        for i in range(3):
            BannerCampaign.objects.create(
                title=f"Filler Ad {i}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                queue_status="ACTIVE",
                start_date=timezone.now().date(),
                end_date=timezone.now().date() + timedelta(days=10),
                is_active=True,
            )

        resp_full = self.client.get("/api/admin/property-requests/")
        self.assertTrue(resp_full.data["banner_capacity"]["is_full"])
        self.assertEqual(resp_full.data["banner_capacity"]["available_slots"], 0)

    def test_03_moderation_needs_revision_and_resubmit(self):
        """Admin can request revision with remark; owner can edit and resubmit back to pending."""
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Commercial Office Space",
            description="Office in Infocity",
            city="Bhubaneswar",
            locality="Infocity",
            status=PropertyRequestStatus.PENDING,
        )

        # 1. Admin sends REQUEST_REVISION
        self.client.force_authenticate(user=self.admin)
        resp_rev = self.client.patch(
            f"/api/admin/property-requests/{req.request_id}/status/",
            {"action": "REQUEST_REVISION", "remark": "Please upload higher resolution brochure."},
            format="json",
        )
        self.assertEqual(resp_rev.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.NEEDS_REVISION)
        self.assertEqual(req.revision_notes, "Please upload higher resolution brochure.")
        self.assertFalse(req.locked_for_edit)

        # 2. Owner can edit while in needs_revision
        self.client.force_authenticate(user=self.owner)
        resp_edit = self.client.patch(
            f"/api/property-requests/{req.request_id}/",
            {"description": "Updated high-res description and brochure added."},
            format="json",
        )
        self.assertEqual(resp_edit.status_code, status.HTTP_200_OK)

        # 3. Owner resubmits request
        resp_resubmit = self.client.post(
            f"/api/property-requests/{req.request_id}/resubmit/",
            {"notes": "Brochure fixed and description enhanced."},
            format="json",
        )
        self.assertEqual(resp_resubmit.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.PENDING)

    def test_04_moderation_waitlist_and_owner_cancel(self):
        """Admin places request on waitlist; owner can cancel if they don't want to wait."""
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Retail Space in Mall",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            status=PropertyRequestStatus.PENDING,
        )

        # 1. Admin waitlists request
        self.client.force_authenticate(user=self.admin)
        resp_wait = self.client.patch(
            f"/api/admin/property-requests/{req.request_id}/status/",
            {"action": "WAITLIST", "remark": "All active banner slots are booked until Friday."},
            format="json",
        )
        self.assertEqual(resp_wait.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.WAITLISTED)
        self.assertEqual(req.waitlist_notes, "All active banner slots are booked until Friday.")

        # 2. Owner self-cancels
        self.client.force_authenticate(user=self.owner)
        resp_cancel = self.client.post(
            f"/api/property-requests/{req.request_id}/cancel/",
            {"reason": "I cannot wait until Friday."},
            format="json",
        )
        self.assertEqual(resp_cancel.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.CANCELLED)

    def test_05_moderation_approve_locks_editing(self):
        """Admin approval locks request from future owner edits."""
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Premium Villa",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.PENDING,
        )

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        resp_app = self.client.patch(
            f"/api/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "city": "Bhubaneswar", "locality": "Patia"},
            format="json",
        )
        self.assertEqual(resp_app.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.APPROVED)
        self.assertTrue(req.locked_for_edit)

        # Owner attempts edit -> must be forbidden
        self.client.force_authenticate(user=self.owner)
        resp_forbidden_edit = self.client.patch(
            f"/api/property-requests/{req.request_id}/",
            {"title": "Sneaky Title Change"},
            format="json",
        )
        self.assertEqual(resp_forbidden_edit.status_code, status.HTTP_403_FORBIDDEN)

    def test_06_payment_page_plan_selection_and_auto_schedule_banner(self):
        """Owner accesses payment page, selects plan, verifies payment, and banner is auto-scheduled."""
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Smart Studio Apartment",
            city="Bhubaneswar",
            locality="Patia",
            publication_date=timezone.now().date(),
            status=PropertyRequestStatus.APPROVED,
            locked_for_edit=True,
            requires_payment=True,
        )

        self.client.force_authenticate(user=self.owner)

        # 1. Fetch payment page
        resp_page = self.client.get(f"/api/property-requests/{req.request_id}/payment-page/")
        self.assertEqual(resp_page.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_page.data["requires_payment"])
        self.assertGreaterEqual(len(resp_page.data["available_plans"]), 1)

        # 2. Select plan
        resp_select = self.client.post(
            f"/api/property-requests/{req.request_id}/select-plan/",
            {"plan_id": self.ad_plan.id},
            format="json",
        )
        self.assertEqual(resp_select.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.plan, self.ad_plan)

        # 3. Complete payment verification
        import hmac, hashlib
        from django.conf import settings
        order_id = "order_test_999"
        payment_id = "pay_test_999"
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "Cp2cMaMQbfpWpUt1nHWHTt4v"
        signature = hmac.new(key_secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

        resp_pay = self.client.post(
            f"/api/property-requests/{req.request_id}/verify-payment/",
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
            },
            format="json",
        )
        self.assertEqual(resp_pay.status_code, status.HTTP_200_OK, resp_pay.data)
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertFalse(req.requires_payment)

        # 4. Check auto-scheduled BannerCampaign exists with location
        campaign = req.banner_campaign or BannerCampaign.objects.filter(property_requests=req).first()
        self.assertIsNotNone(campaign)
        self.assertEqual(campaign.target_city, "Bhubaneswar")
        self.assertEqual(campaign.target_locality, "Patia")
        self.assertEqual(campaign.queue_status, "ACTIVE")

    def test_07_geo_targeted_active_banner_delivery(self):
        """Active banners endpoint delivers banners tailored to city and locality."""
        BannerCampaign.objects.create(
            title="Local Patia Apartment Promo",
            target_city="Bhubaneswar",
            target_locality="Patia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status="ACTIVE",
            start_date=timezone.now().date(),
            end_date=timezone.now().date() + timedelta(days=10),
            is_active=True,
        )

        # Query matching Bhubaneswar & Patia
        resp_match = self.client.get("/api/content/banners/active/?city=Bhubaneswar&locality=Patia")
        self.assertEqual(resp_match.status_code, status.HTTP_200_OK)
        banners = resp_match.data if isinstance(resp_match.data, list) else resp_match.data.get("results", [])
        titles = [b["title"] for b in banners]
        self.assertIn("Local Patia Apartment Promo", titles)

        # Query different city
        resp_diff = self.client.get("/api/content/banners/active/?city=Mumbai&locality=Bandra")
        self.assertEqual(resp_diff.status_code, status.HTTP_200_OK)
        diff_banners = resp_diff.data if isinstance(resp_diff.data, list) else resp_diff.data.get("results", [])
        diff_titles = [b["title"] for b in diff_banners]
        self.assertNotIn("Local Patia Apartment Promo", diff_titles)

    def test_08_token_and_substring_locality_matching(self):
        """Locality matching matches substrings or tokens like 'Patia Square' when querying 'Patia'."""
        BannerCampaign.objects.create(
            title="Patia Square Super Mart",
            target_city="Bhubaneswar",
            target_locality="Patia Square",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status="ACTIVE",
            start_date=timezone.now().date(),
            end_date=timezone.now().date() + timedelta(days=10),
            is_active=True,
        )
        resp = self.client.get("/api/content/banners/active/?city=Bhubaneswar&locality=Patia")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        banners = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        titles = [b["title"] for b in banners]
        self.assertIn("Patia Square Super Mart", titles)

    def test_09_approval_expiration_payment_timeout(self):
        """Unpaid approved request lapses after approval_validity_days."""
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Lapsed Commercial Billboard",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now() - timedelta(days=15),
            payment_status="pending",
            requires_payment=True,
            locked_for_edit=True,
        )
        self.client.force_authenticate(user=self.owner)
        resp = self.client.get(f"/api/property-requests/{req.request_id}/payment-page/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(resp.data.get("is_approval_expired"))
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.NEEDS_REVISION)
        self.assertFalse(req.locked_for_edit)

    def test_10_waitlist_auto_alert_for_admin_when_slots_open(self):
        """System alerts Platform Admins when banner slots are available and waitlisted requests exist."""
        PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Waiting Penthouse Banner",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.WAITLISTED,
        )
        from ContentManagement.queue_services import notify_admin_waitlist_slots_available
        from LoginAccess.models import InAppNotification
        from django.core.cache import cache
        cache.clear()
        notified_count = notify_admin_waitlist_slots_available(city="Bhubaneswar", available_slots=2)
        self.assertGreaterEqual(notified_count, 1)
        notif = InAppNotification.objects.filter(recipient=self.admin, action_url="/admin/property-requests?status=waitlisted").first()
        self.assertIsNotNone(notif)
        self.assertIn("Banner Slot Available", notif.title)

    def test_11_owner_cancellation_request_on_paid_ad(self):
        """Owner requesting cancellation on a paid ad sets status to cancellation_requested and notifies admin."""
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Running Paid Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            amount_paid=Decimal("4999.00"),
            locked_for_edit=True,
        )
        self.client.force_authenticate(user=self.owner)
        resp = self.client.post(
            f"/api/property-requests/{req.request_id}/cancel/",
            {"reason": "Property sold earlier than expected."},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.CANCELLATION_REQUESTED)
        self.assertEqual(req.cancellation_reason, "Property sold earlier than expected.")

    def test_12_admin_cancellation_with_prorated_refund(self):
        """Admin cancelling an active ad calculates prorated refund and creates refund ledger transaction."""
        today = timezone.now().date()
        campaign = BannerCampaign.objects.create(
            title="Active Ad to Cancel",
            target_city="Bhubaneswar",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status="ACTIVE",
            start_date=today - timedelta(days=6),
            duration_days=30,
            end_date=today + timedelta(days=24),
            is_active=True,
        )
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Active Ad to Cancel",
            city="Bhubaneswar",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            amount_paid=Decimal("3000.00"),
            banner_campaign=campaign,
            locked_for_edit=True,
        )
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(
            f"/api/admin/property-requests/{req.request_id}/cancel/",
            {"reason": "Advertiser requested immediate cancellation and refund."},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.CANCELLED)
        # 24 of 30 days remaining = 80% of 3000 = 2400.00
        self.assertEqual(req.refund_amount, Decimal("2400.00"))
        self.assertEqual(req.refund_status, "processed")
        campaign.refresh_from_db()
        self.assertFalse(campaign.is_active)
        self.assertEqual(campaign.queue_status, "EXPIRED")

        from Payments.models import PaymentTransaction, PaymentStatus
        refund_txn = PaymentTransaction.objects.filter(reference_id=f"RFD_{req.request_id}").first()
        self.assertIsNotNone(refund_txn)
        self.assertEqual(refund_txn.status, PaymentStatus.REFUNDED)
        self.assertEqual(refund_txn.amount, Decimal("2400.00"))

    def test_13_builder_submits_ad_request_with_linked_project(self):
        """Builder submits ad request linking an existing BuilderProject, auto-populating title and location."""
        self.client.force_authenticate(user=self.builder)
        target_date = (timezone.now().date() + timedelta(days=5)).isoformat()
        payload = {
            "post_type": "New Project",
            "projectId": self.builder_project.project_id,
            "publication_date": target_date,
            "description": "Exclusive pre-launch residential apartments with clubhouse.",
        }
        resp = self.client.post("/api/builder/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        req_data = resp.data.get("data") or resp.data.get("request") or resp.data
        self.assertEqual(req_data["status"], "pending")
        self.assertEqual(req_data["title"], "Apex Grand Horizon")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(req_data["locality"], "Patia")
        self.assertIsNotNone(req_data.get("builderProject"))
        self.assertEqual(req_data["builderProject"]["projectId"], self.builder_project.project_id)

    def test_14_builder_payment_page_shows_builder_post_plans(self):
        """Approved Builder ad displays Builder-specific POST_PLAN packages on the payment page."""
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Apex Grand Horizon Showcase",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            locked_for_edit=True,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.builder)
        resp = self.client.get(f"/api/builder/advertise/{req.request_id}/payment-page/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        plan_ids = [p["id"] for p in resp.data.get("available_plans", [])]
        self.assertIn(self.builder_plan.id, plan_ids)

    def test_15_builder_select_plan_with_subscription_quota_auto_publishes(self):
        """Builder with active subscription project slots can activate ad directly using quota."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        sub_plan = SubscriptionPlan.objects.create(
            name="Builder Enterprise Sub",
            code="builder-ent-sub-test",
            role_type="BUILDER",
            max_listings=10,
            duration_days=365,
            price=Decimal("29999.00"),
        )
        UserSubscription.objects.create(
            user=self.builder,
            plan=sub_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=365),
        )
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Apex Luxury Tower",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=timezone.now().date(),
            locked_for_edit=True,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.builder)
        resp = self.client.post(
            f"/api/builder/advertise/{req.request_id}/select-plan/",
            {"plan_id": self.builder_plan.id},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertTrue(resp.data.get("is_covered"))
        self.assertEqual(resp.data.get("payment_status"), "paid")
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertTrue(req.is_banner_posted)
        self.assertIsNotNone(req.banner_campaign)
        self.assertEqual(req.banner_campaign.target_url, f"/projects/{self.builder_project.project_id}")
        self.assertEqual(req.banner_campaign.cta_text, "Explore Project")

    def test_16_builder_payment_verification_creates_project_banner(self):
        """Paid Builder ad without quota completes verification and automatically schedules BannerCampaign."""
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Apex Sky Villas",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=timezone.now().date() + timedelta(days=2),
            locked_for_edit=True,
            plan=self.builder_plan,
            plan_price=self.builder_plan.price,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.builder)
        import hmac, hashlib
        from django.conf import settings
        order_id = "order_bld_test_123"
        payment_id = "pay_bld_test_123"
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
        campaign = req.banner_campaign
        self.assertIsNotNone(campaign)
        self.assertEqual(campaign.target_url, f"/projects/{self.builder_project.project_id}")
        self.assertEqual(campaign.cta_text, "Explore Project")
        self.assertEqual(campaign.target_city, "Bhubaneswar")
        self.assertEqual(campaign.target_locality, "Patia")

    def test_17_builder_self_cancellation_and_admin_refund(self):
        """Builder requests cancellation on paid ad, admin cancels with prorated refund and deactivates campaign."""
        today = timezone.now().date()
        campaign = BannerCampaign.objects.create(
            title="Apex Live Campaign",
            target_city="Bhubaneswar",
            target_locality="Patia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status="ACTIVE",
            start_date=today - timedelta(days=10),
            duration_days=60,
            end_date=today + timedelta(days=50),
            is_active=True,
        )
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Apex Live Campaign",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            amount_paid=Decimal("6000.00"),
            banner_campaign=campaign,
            locked_for_edit=True,
        )
        # 1. Builder requests cancellation
        self.client.force_authenticate(user=self.builder)
        resp_cancel = self.client.post(
            f"/api/builder/advertise/{req.request_id}/cancel/",
            {"reason": "Project phase sold out ahead of time."},
            format="json",
        )
        self.assertEqual(resp_cancel.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.CANCELLATION_REQUESTED)

        # 2. Admin directly approves cancellation with refund
        self.client.force_authenticate(user=self.admin)
        resp_admin = self.client.post(
            f"/api/admin/property-requests/{req.request_id}/cancel/",
            {"reason": "Approved builder cancellation."},
            format="json",
        )
        self.assertEqual(resp_admin.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.CANCELLED)
        # 50 of 60 days remaining = 5000.00 refund
        self.assertEqual(req.refund_amount, Decimal("5000.00"))
        self.assertEqual(req.refund_status, "processed")
        campaign.refresh_from_db()
        self.assertFalse(campaign.is_active)
        self.assertEqual(campaign.queue_status, "EXPIRED")

    def test_18_builder_project_ownership_validation_prevents_linking_others_project(self):
        """Item 1: Security/Auth - Builder cannot link another builder's project to an ad request."""
        from Builder.models import BuilderProject
        other_builder = User.objects.create_user(
            name="Other Builder",
            email="other_bld@example.com",
            mobile_number="9999900099",
            password="OtherBuilderPassword123!",
            role="BUILDER",
            is_verified=True,
            verification_status="VERIFIED",
            is_active=True,
        )
        other_project = BuilderProject.objects.create(
            builder=other_builder,
            project_name="Rival Towers",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            developer_name="Rival Group",
        )
        self.client.force_authenticate(user=self.builder)
        payload = {
            "post_type": "New Project",
            "projectId": other_project.project_id,
            "description": "Unauthorized link attempt",
        }
        resp = self.client.post("/api/builder/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("projectId", resp.data)
        self.assertIn("Permission denied", str(resp.data["projectId"]))

    def test_19_builder_subscription_quota_deducts_used_ads(self):
        """Item 2: Business Logic - Active covered ads count towards builder subscription quota."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Subscriptions.services import get_builder_remaining_project_slots
        sub_plan = SubscriptionPlan.objects.create(
            name="Builder Starter Plan",
            code="bld-starter-quota-test",
            role_type="BUILDER",
            max_listings=2,
            duration_days=30,
            price=Decimal("9999.00"),
        )
        UserSubscription.objects.create(
            user=self.builder,
            plan=sub_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=30),
        )
        slots_before = get_builder_remaining_project_slots(self.builder)
        self.assertEqual(slots_before["slots_remaining"], 2)

        PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Ad 1 Consuming Quota",
            city="Bhubaneswar",
            is_covered_by_subscription=True,
            status=PropertyRequestStatus.APPROVED,
        )
        slots_after = get_builder_remaining_project_slots(self.builder)
        self.assertEqual(slots_after["slots_remaining"], 1)

    def test_20_media_fallback_uses_project_cover_image_when_ad_has_no_media(self):
        """Item 3: Media Fallback - auto_schedule_banner_campaign falls back to project cover image."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from Listings.views import auto_schedule_banner_campaign
        dummy_img = SimpleUploadedFile("cover.jpg", b"dummy_content", content_type="image/jpeg")
        self.builder_project.cover_image = dummy_img
        self.builder_project.save()

        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Cover Image Test Ad",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            plan=self.builder_plan,
            publication_date=timezone.now().date(),
        )
        campaign = auto_schedule_banner_campaign(req)
        self.assertIsNotNone(campaign)
        self.assertTrue(bool(campaign.banner_image))
        self.assertIn("cover", str(campaign.banner_image))

    def test_21_builder_project_deactivation_pauses_banner_campaign(self):
        """Item 4: Data Integrity - Deactivating or rejecting project pauses its active BannerCampaign."""
        from ContentManagement.models import BannerQueueStatus
        today = timezone.now().date()
        campaign = BannerCampaign.objects.create(
            title="Project Ad Live",
            target_city="Bhubaneswar",
            target_locality="Patia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            duration_days=30,
            end_date=today + timedelta(days=30),
            is_active=True,
        )
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Project Ad Live",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            banner_campaign=campaign,
            is_banner_posted=True,
        )
        # Deactivate project
        self.builder_project.is_active = False
        self.builder_project.save()

        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.PAUSED)
        self.assertFalse(campaign.is_active)

        # Reactivate project
        self.builder_project.is_active = True
        self.builder_project.moderation_status = "approved"
        self.builder_project.save()

        campaign.refresh_from_db()
        self.assertEqual(campaign.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(campaign.is_active)

    def test_22_transparent_queue_messaging_and_future_density_tracking(self):
        """Item 5 & Item 6: Queue position transparent messaging and target date density calculation."""
        from ContentManagement.models import BannerQueueStatus
        from ContentManagement.queue_services import get_banner_capacity_status
        today = timezone.now().date()
        future_date = today + timedelta(days=7)

        # Create scheduled campaigns for future date
        for i in range(2):
            BannerCampaign.objects.create(
                title=f"Future Banner {i}",
                target_city="Bhubaneswar",
                target_locality="Patia",
                placement=BannerPlacement.HOMEPAGE_HERO,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=future_date - timedelta(days=1),
                duration_days=10,
                end_date=future_date + timedelta(days=9),
                is_active=True,
            )

        cap = get_banner_capacity_status(city="Bhubaneswar", locality="Patia", target_date=future_date)
        self.assertIn("target_date_density", cap)
        self.assertEqual(cap["target_date_density"]["scheduled_count"], 2)

        # Test payment page includes target_date_density for builder ad
        req = PropertyRequest.objects.create(
            user=self.builder,
            submitter_name=self.builder.name,
            submitter_email=self.builder.email,
            submitter_phone=self.builder.mobile_number,
            title="Future Launch Ad",
            city="Bhubaneswar",
            locality="Patia",
            builder_project=self.builder_project,
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=future_date,
            locked_for_edit=True,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.builder)
        resp = self.client.get(f"/api/builder/advertise/{req.request_id}/payment-page/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("target_date_density", resp.data["banner_capacity"])
        self.assertEqual(resp.data["banner_capacity"]["target_date_density"]["scheduled_count"], 2)

    def test_23_owner_with_subscription_quota_is_covered_for_ad(self):
        """Owner with remaining listing slots in active subscription gets has_quota=True and covers ad without payment."""
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        owner_sub_plan = SubscriptionPlan.objects.create(
            name="Owner Premium Plan",
            code="owner-prem-plan-test",
            role_type="OWNER",
            max_listings=5,
            duration_days=30,
            price=Decimal("1999.00"),
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.owner,
            plan=owner_sub_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=30),
        )
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Owner Villa Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=timezone.now().date(),
            locked_for_edit=True,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.owner)
        # Check payment page reports has_active_quota True
        resp = self.client.get(f"/api/advertise/{req.request_id}/payment-page/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("has_active_quota"))
        self.assertTrue(resp.data.get("is_covered_by_subscription"))

        # Select plan activates quota without payment
        resp_sel = self.client.post(
            f"/api/advertise/{req.request_id}/select-plan/",
            {"plan_id": self.builder_plan.id},
            format="json",
        )
        self.assertEqual(resp_sel.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_sel.data.get("is_covered"))
        self.assertEqual(resp_sel.data.get("payment_status"), "paid")
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertTrue(req.is_covered_by_subscription)

    def test_23b_owner_with_free_subscription_is_not_covered_for_ad_and_free_plan_not_assigned(self):
        """Owner on a free subscription (price=0) is NOT covered for ads, free plan is not auto-assigned, and payment is required."""
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        from LoginAccess.models import Admin, UserRoles
        free_owner = Admin.objects.create_user(
            name="Free Owner",
            email="free_owner@example.com",
            mobile_number="9876543999",
            password="Password123!",
            role=UserRoles.OWNER,
        )
        free_plan = SubscriptionPlan.objects.create(
            name="free",
            code="owner-free-tier-test",
            role_type="OWNER",
            max_listings=1,
            duration_days=30,
            price=Decimal("0.00"),
            is_active=True,
        )
        UserSubscription.objects.create(
            user=free_owner,
            plan=free_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=30),
        )
        # 1. Submit ad request without plan_id
        self.client.force_authenticate(user=free_owner)
        target_date = (timezone.now().date() + timedelta(days=3)).isoformat()
        payload = {
            "post_type": "BANNER",
            "title": "Free Owner Ad",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "publication_date": target_date,
        }
        create_resp = self.client.post("/api/post-property/", payload, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        ad_data = create_resp.data.get("request") or create_resp.data.get("data")
        self.assertIsNone(ad_data.get("plan"))
        self.assertFalse(ad_data.get("is_covered_by_subscription"))
        self.assertTrue(ad_data.get("requires_payment"))

        req_id = ad_data["request_id"]
        req = PropertyRequest.objects.get(request_id=req_id)
        req.status = PropertyRequestStatus.APPROVED
        req.save(update_fields=["status"])

        # 2. Check payment page output
        pay_page_resp = self.client.get(f"/api/property-requests/{req_id}/payment-page/")
        self.assertEqual(pay_page_resp.status_code, status.HTTP_200_OK)
        self.assertIsNone(pay_page_resp.data.get("selected_plan"))
        self.assertFalse(pay_page_resp.data.get("has_active_quota"))
        self.assertFalse(pay_page_resp.data.get("is_covered_by_subscription"))
        self.assertTrue(pay_page_resp.data.get("requires_payment"))

    def test_24_builder_agent_plans_view_returns_agent_plans(self):
        """Builder Agent calling /api/advertise/plans/ gets plans configured for AGENT."""
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole
        from LoginAccess.models import Admin, UserRoles
        agent_user = Admin.objects.create_user(
            name="Agent Submitter",
            email="agent_sub@example.com",
            mobile_number="9876543233",
            password="Password123!",
            role=UserRoles.BUILDER_AGENT,
        )
        agent_plan = SubscriptionPlan.objects.create(
            name="Agent Post Package",
            code="agent-post-pack-test",
            role_type=PlanRole.AGENT,
            plan_type=PlanType.POST_PLAN,
            price=Decimal("1499.00"),
            is_active=True,
        )
        self.client.force_authenticate(user=agent_user)
        resp = self.client.get("/api/advertise/plans/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        plan_ids = [p["id"] for p in resp.data]
        self.assertIn(agent_plan.id, plan_ids)

    def test_25_self_service_plan_selection_creates_and_fulfills_payment_transaction(self):
        """Selecting a plan creates a pending PaymentTransaction, and verifying payment fulfills it."""
        from Payments.models import PaymentTransaction, PaymentStatus
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Owner Paid Banner",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
            publication_date=timezone.now().date(),
            locked_for_edit=True,
            requires_payment=True,
        )
        self.client.force_authenticate(user=self.owner)
        resp_sel = self.client.post(
            f"/api/advertise/{req.request_id}/select-plan/",
            {"plan_id": self.builder_plan.id},
            format="json",
        )
        self.assertEqual(resp_sel.status_code, status.HTTP_200_OK)
        order_id = resp_sel.data.get("order_id")

        # Verify PaymentTransaction exists in PENDING
        txn = PaymentTransaction.objects.filter(reference_id=req.request_id, status=PaymentStatus.PENDING).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.amount, self.builder_plan.price)

        # Verify payment with HMAC signature
        import hmac, hashlib
        from django.conf import settings
        payment_id = "pay_test_self_service_01"
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "Cp2cMaMQbfpWpUt1nHWHTt4v"
        signature = hmac.new(key_secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()
        resp_ver = self.client.post(
            f"/api/advertise/{req.request_id}/verify-payment/",
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
            },
            format="json",
        )
        self.assertEqual(resp_ver.status_code, status.HTTP_200_OK)
        txn.refresh_from_db()
        self.assertEqual(txn.status, PaymentStatus.SUCCESS)
        self.assertTrue(txn.is_fulfilled)
        self.assertEqual(txn.gateway_payment_id, "pay_test_self_service_01")


class BuyerPublicSearchCategoryFilteringTests(TestCase):
    """
    Tests validating buyer side search and filtering across Buy and Rent/Sell categories:
    Under Buy: flat, villas, new lunch, office space, shop, Residential Plot,
               Commercial Plot, Agricultural Land, Farm Land, Industrial Plot.
    Under Rent/Sell: Flats, Houses, Builder Floors, Villas, PG, Office Space, Shops,
                     Warehousing Spac, Mandap, Convention Hall, Banquet Hall, Party Hall, Open Lawn.
    """
    def setUp(self):
        from LoginAccess.models import Admin, UserRoles
        from Listings.models import PropertyListing
        from Builder.models import BuilderProject, ProjectType, ProjectStatus

        self.user = Admin.objects.create_user(
            email="buyer_filter_test@example.com",
            mobile_number="9876599991",
            name="Search Tester",
            role=UserRoles.OWNER,
        )
        self.builder_user = Admin.objects.create_user(
            email="builder_filter_test@example.com",
            mobile_number="9876599992",
            name="Developer Co",
            role=UserRoles.BUILDER,
        )

        # 1. Create Buy Listings
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="3BHK Luxury Flat in Patia",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Flat",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("7500000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Grand Luxury Villa with Garden",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Villa",
            city="Bhubaneswar",
            locality="Pahal",
            property_price=Decimal("15000000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="New Launch Tower A Penthouse",
            listing_type="Sale",
            sale_type="New",
            possession_status="New Launch",
            property_type="Apartment",
            city="Bhubaneswar",
            locality="Sundarpada",
            property_price=Decimal("9500000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Prime IT Office Space",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Office Space",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            property_price=Decimal("6000000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Commercial Retail Shop",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Shop",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            property_price=Decimal("4500000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Gated Residential Plot",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Residential Plot",
            city="Bhubaneswar",
            locality="Ghatikia",
            property_price=Decimal("3500000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Highway Commercial Plot",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Commercial Plot",
            city="Bhubaneswar",
            locality="Pahal",
            property_price=Decimal("8500000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Fertile Agricultural Land 2 Acres",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Agricultural Land",
            city="Bhubaneswar",
            locality="Pipili",
            property_price=Decimal("5000000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Scenic Farm Land near River",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Farm Land",
            city="Bhubaneswar",
            locality="Dhauli",
            property_price=Decimal("4000000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Industrial Plot in Logistics Zone",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Industrial Plot",
            city="Bhubaneswar",
            locality="Mancheswar",
            property_price=Decimal("12000000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # 2. Create Rent Listings
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Spacious 2BHK Rental Flat",
            listing_type="Rent",
            property_type="Flat",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("18000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Luxury Rental Villa in Patia",
            listing_type="Rent",
            property_type="Villa",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("60000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Rental Office Space Commercial",
            listing_type="Rent",
            property_type="Office Space",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            property_price=Decimal("45000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Rental Retail Corner Shop",
            listing_type="Rent",
            property_type="Shop",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            property_price=Decimal("25000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Furnished House for Rent",
            listing_type="Rent",
            property_type="House",
            city="Bhubaneswar",
            locality="Nayapalli",
            property_price=Decimal("30000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Independent Builder Floor",
            listing_type="Rent",
            property_type="Builder Floor",
            city="Bhubaneswar",
            locality="Jaydev Vihar",
            property_price=Decimal("25000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Boys Luxury PG & Co-living",
            listing_type="Rent",
            property_type="PG",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("8000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="5000 Sqft Logistics Warehousing Space",
            listing_type="Rent",
            property_type="Warehousing Space",
            city="Bhubaneswar",
            locality="Rasulgarh",
            property_price=Decimal("150000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Grand Wedding Mandap with AC",
            listing_type="Rent",
            property_type="Mandap",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("100000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="City Convention Hall 1000 Capacity",
            listing_type="Rent",
            property_type="Convention Hall",
            city="Bhubaneswar",
            locality="Janpath",
            property_price=Decimal("150000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Royal Banquet Hall",
            listing_type="Rent",
            property_type="Banquet Hall",
            city="Bhubaneswar",
            locality="Nayapalli",
            property_price=Decimal("75000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Celebration Party Hall",
            listing_type="Rent",
            property_type="Party Hall",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            property_price=Decimal("40000.00"),
            is_active=True,
            moderation_status="approved",
        )
        PropertyListing.objects.create(
            user=self.user.user_id,
            listing_title="Lush Green Open Lawn for Receptions",
            listing_type="Rent",
            property_type="Open Lawn",
            city="Bhubaneswar",
            locality="Pahal",
            property_price=Decimal("90000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # 3. Create Builder Projects
        BuilderProject.objects.create(
            builder=self.builder_user,
            project_name="Royal Heights Apartments",
            project_type=ProjectType.APARTMENT,
            project_status=ProjectStatus.UNDER_CONSTRUCTION,
            city="Bhubaneswar",
            locality="Patia",
            min_price=Decimal("6500000.00"),
            is_active=True,
            moderation_status="approved",
            open_for_channel_partners=True,
        )
        BuilderProject.objects.create(
            builder=self.builder_user,
            project_name="Green Meadows Plotted Scheme",
            project_type=ProjectType.PLOTTED_SCHEME,
            project_status=ProjectStatus.NEW_LAUNCH,
            city="Bhubaneswar",
            locality="Ghatikia",
            min_price=Decimal("2500000.00"),
            is_active=True,
            moderation_status="approved",
            open_for_channel_partners=True,
        )

    def test_01_buy_categories_filter_properties(self):
        """Validates all categories under Buy return matching properties."""
        test_cases = [
            ("flat", "Flat"),
            ("villas", "Villa"),
            ("new lunch", "New Launch"),
            ("office space", "Office Space"),
            ("shop", "Shop"),
            ("Residential Plot", "Residential Plot"),
            ("Commercial Plot", "Commercial Plot"),
            ("Agricultural Land", "Agricultural Land"),
            ("Farm Land", "Farm Land"),
            ("Industrial Plot", "Industrial Plot"),
        ]
        for query_val, expected_keyword in test_cases:
            resp = self.client.get(
                f"/api/listings/properties/public/?listing_type=buy&property_type={query_val}"
            )
            self.assertEqual(resp.status_code, 200, f"Failed for category: {query_val}")
            results = resp.data.get("results", [])
            self.assertGreaterEqual(
                len(results), 1, f"Expected at least 1 result for buy filter: {query_val}"
            )
            matched_titles = " ".join([r.get("listing_title", "") + " " + r.get("property_type", "") for r in results])
            self.assertTrue(
                any(k.lower() in matched_titles.lower() for k in expected_keyword.split()),
                f"Expected '{expected_keyword}' in results for '{query_val}'. Got: {matched_titles}"
            )

    def test_02_rent_sell_categories_filter_properties(self):
        """Validates all categories under Rent/Sell return matching properties."""
        test_cases = [
            ("Flats", "Flat"),
            ("Houses", "House"),
            ("Builder Floors", "Builder Floor"),
            ("Villas", "Villa"),
            ("PG", "PG"),
            ("Office Space", "Office Space"),
            ("Shops", "Shop"),
            ("Warehousing Spac", "Warehousing Space"),
            ("Mandap", "Mandap"),
            ("Convention Hall", "Convention Hall"),
            ("Banquet Hall", "Banquet Hall"),
            ("Party Hall", "Party Hall"),
            ("Open Lawn", "Open Lawn"),
        ]
        for query_val, expected_keyword in test_cases:
            resp = self.client.get(
                f"/api/listings/properties/public/?listing_type=rent&property_type={query_val}"
            )
            self.assertEqual(resp.status_code, 200, f"Failed for category: {query_val}")
            results = resp.data.get("results", [])
            self.assertGreaterEqual(
                len(results), 1, f"Expected at least 1 result for rent filter: {query_val}"
            )

    def test_03_builder_project_category_filters(self):
        """Validates BuilderProject public API handles buyer categories like flat, new lunch, Residential Plot."""
        # 1. 'flat' queries match Apartment projects
        resp_flat = self.client.get("/api/builder/projects/public/?property_type=flat")
        self.assertEqual(resp_flat.status_code, 200)
        flat_results = resp_flat.data if isinstance(resp_flat.data, list) else resp_flat.data.get("results", [])
        self.assertGreaterEqual(len(flat_results), 1)

        # 2. 'Residential Plot' queries match Plotted Scheme projects
        resp_plot = self.client.get("/api/builder/projects/public/?property_type=Residential%20Plot")
        self.assertEqual(resp_plot.status_code, 200)
        plot_results = resp_plot.data if isinstance(resp_plot.data, list) else resp_plot.data.get("results", [])
        self.assertGreaterEqual(len(plot_results), 1)

        # 3. 'new lunch' queries match New Launch projects
        resp_nl = self.client.get("/api/builder/projects/public/?property_type=new%20lunch")
        self.assertEqual(resp_nl.status_code, 200)
        nl_results = resp_nl.data if isinstance(resp_nl.data, list) else resp_nl.data.get("results", [])
        self.assertGreaterEqual(len(nl_results), 1)

        # 4. 'listing_type=rent' returns 0 projects because builder projects are for sale
        resp_rent = self.client.get("/api/builder/projects/public/?listing_type=rent")
        self.assertEqual(resp_rent.status_code, 200)
        rent_results = resp_rent.data if isinstance(resp_rent.data, list) else resp_rent.data.get("results", [])
        self.assertEqual(len(rent_results), 0)

    def test_04_venue_federation_from_service_provider(self):
        """Validates ServiceProvider venue listings appear in public property queries when venue is searched."""
        from ServiceProvider.models import ServiceProviderProfile, ProviderServiceListing, ServiceListingStatus, ServiceCategory
        prov = ServiceProviderProfile.objects.create(
            user=self.user,
            business_name="Elite Mandap & Lawns",
            category=ServiceCategory.MANDAP,
            city="Bhubaneswar",
            is_active=True,
        )
        ProviderServiceListing.objects.create(
            user=self.user,
            provider=prov,
            listing_id="SP-VNU-001",
            title="Elite Mandap Palace",
            provider_type=ServiceCategory.MANDAP,
            business_name="Elite Mandap & Lawns",
            city="Bhubaneswar",
            price_starting=Decimal("125000.00"),
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )
        resp = self.client.get("/api/listings/properties/public/?property_type=mandap")
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", [])
        self.assertGreaterEqual(len(results), 2)  # 1 from PropertyListing + 1 from ProviderServiceListing
        sp_item = next((r for r in results if r.get("listing_id") == "SP-VNU-001"), None)
        self.assertIsNotNone(sp_item)
        self.assertEqual(sp_item.get("kind"), "venue")

    def test_05_services_filtering_separation_from_venues(self):
        """Validates that trade services (Paint, Civil, Plumbing, Electrical) filter under Services and never leak into Property Rent."""
        from ServiceProvider.models import ServiceProviderProfile, ProviderServiceListing, ServiceListingStatus, ServiceCategory

        # Create provider profile
        srv_prov = ServiceProviderProfile.objects.create(
            user=self.user,
            business_name="CityNest Home Services",
            category=ServiceCategory.CONTRACTOR,
            city="Bhubaneswar",
            is_active=True,
        )

        # 1. Create Trade Services
        ProviderServiceListing.objects.create(
            user=self.user,
            provider=srv_prov,
            listing_id="SP-SRV-PAINT",
            title="Express Wall Painting & Waterproofing",
            provider_type=ServiceCategory.PAINT,
            business_name="CityNest Home Services",
            city="Bhubaneswar",
            price_starting=Decimal("5000.00"),
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )
        ProviderServiceListing.objects.create(
            user=self.user,
            provider=srv_prov,
            listing_id="SP-SRV-PLUMB",
            title="Emergency Plumbing & Pipe Repairs",
            provider_type=ServiceCategory.PLUMBING,
            business_name="CityNest Home Services",
            city="Bhubaneswar",
            price_starting=Decimal("800.00"),
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )
        ProviderServiceListing.objects.create(
            user=self.user,
            provider=srv_prov,
            listing_id="SP-SRV-ELEC",
            title="Certified Home Electrician & Wiring",
            provider_type=ServiceCategory.ELECTRICAL,
            business_name="CityNest Home Services",
            city="Bhubaneswar",
            price_starting=Decimal("600.00"),
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )
        ProviderServiceListing.objects.create(
            user=self.user,
            provider=srv_prov,
            listing_id="SP-SRV-CIVIL",
            title="Civil Renovation & Brickwork",
            provider_type=ServiceCategory.CIVIL,
            business_name="CityNest Home Services",
            city="Bhubaneswar",
            price_starting=Decimal("15000.00"),
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )

        # 2. Verify Services directory query with category=services returns only services, excluding venues
        resp_services = self.client.get("/api/service-providers/public/service-listings/?category=services")
        self.assertEqual(resp_services.status_code, 200)
        srv_results = resp_services.data if isinstance(resp_services.data, list) else resp_services.data.get("results", [])
        srv_ids = [s.get("listing_id") for s in srv_results]
        self.assertIn("SP-SRV-PAINT", srv_ids)
        self.assertIn("SP-SRV-PLUMB", srv_ids)
        self.assertIn("SP-SRV-ELEC", srv_ids)
        self.assertIn("SP-SRV-CIVIL", srv_ids)
        # Verify venue is NOT in services
        self.assertNotIn("SP-VNU-001", srv_ids)

        # 3. Verify category aliases for specific trade services
        resp_paint = self.client.get("/api/service-providers/public/service-listings/?category=Painting%20Service")
        self.assertEqual(resp_paint.status_code, 200)
        paint_results = resp_paint.data if isinstance(resp_paint.data, list) else resp_paint.data.get("results", [])
        self.assertTrue(any(p.get("listing_id") == "SP-SRV-PAINT" for p in paint_results))

        resp_plumb = self.client.get("/api/service-providers/public/service-listings/?category=Plumber")
        self.assertEqual(resp_plumb.status_code, 200)
        plumb_results = resp_plumb.data if isinstance(resp_plumb.data, list) else resp_plumb.data.get("results", [])
        self.assertTrue(any(p.get("listing_id") == "SP-SRV-PLUMB" for p in plumb_results))

        # 4. Verify that Trade Services NEVER leak into Property Rent
        resp_prop_rent = self.client.get("/api/listings/properties/public/?listing_type=rent")
        self.assertEqual(resp_prop_rent.status_code, 200)
        prop_results = resp_prop_rent.data.get("results", [])
        prop_ids = [p.get("listing_id") for p in prop_results]
        self.assertNotIn("SP-SRV-PAINT", prop_ids)
        self.assertNotIn("SP-SRV-PLUMB", prop_ids)
        self.assertNotIn("SP-SRV-ELEC", prop_ids)
        self.assertNotIn("SP-SRV-CIVIL", prop_ids)

    def test_06_calendar_date_availability_and_card_metadata(self):
        """Validates that ?event_date= excludes booked venues, and all cards have correct price_suffix, cta_action, and kind."""
        from datetime import date
        from ServiceProvider.models import ServiceProviderProfile, ProviderServiceListing, ServiceListingStatus, ServiceBooking, BookingStatus, ServiceCategory

        # 1. Check card metadata on regular property rental
        resp_props = self.client.get("/api/listings/properties/public/?listing_type=rent&property_type=flat")
        self.assertEqual(resp_props.status_code, 200)
        p_results = resp_props.data.get("results", [])
        self.assertTrue(len(p_results) > 0)
        p_item = p_results[0]
        self.assertEqual(p_item.get("kind"), "property")
        self.assertEqual(p_item.get("price_suffix"), "/mo")
        self.assertEqual(p_item.get("cta_action"), "INQUIRE")
        self.assertTrue(str(p_item.get("action_url", "")).startswith("/properties/"))

        # 2. Setup venue and test calendar date availability
        prov, _ = ServiceProviderProfile.objects.get_or_create(
            user=self.user,
            category=ServiceCategory.MANDAP,
            defaults={
                "business_name": "Grand Heritage Palace",
                "city": "Bhubaneswar",
                "is_active": True,
            }
        )
        venue_listing = ProviderServiceListing.objects.create(
            user=self.user,
            provider=prov,
            listing_id="SP-VNU-001",
            title="Grand Heritage Mandap Palace",
            provider_type=ServiceCategory.MANDAP,
            business_name="Grand Heritage Palace",
            city="Bhubaneswar",
            price_starting=Decimal("125000.00"),
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )

        # Check venue card metadata in federated public listing
        resp_venue_card = self.client.get("/api/listings/properties/public/?listing_type=rent&property_type=Mandap")
        self.assertEqual(resp_venue_card.status_code, 200)
        v_results = resp_venue_card.data.get("results", [])
        v_card = next((r for r in v_results if r.get("listing_id") == "SP-VNU-001"), None)
        self.assertIsNotNone(v_card)
        self.assertEqual(v_card.get("kind"), "venue")
        self.assertEqual(v_card.get("price_suffix"), "/day")
        self.assertEqual(v_card.get("cta_action"), "BOOK_VENUE")
        self.assertEqual(v_card.get("cta_label"), "Book Venue")
        self.assertEqual(v_card.get("action_url"), "/services/venues/SP-VNU-001")

        # Book venue for 2026-12-25
        target_date = date(2026, 12, 25)
        ServiceBooking.objects.create(
            provider=prov,
            service_listing=venue_listing,
            customer_name="Ramesh Sharma",
            customer_mobile="9876543210",
            service_type="mandap",
            event_or_move_date=target_date,
            status=BookingStatus.CONFIRMED,
        )

        # When searching for 2026-12-25, booked venue should be excluded
        resp_booked = self.client.get("/api/listings/properties/public/?listing_type=rent&property_type=Mandap&event_date=2026-12-25")
        self.assertEqual(resp_booked.status_code, 200)
        booked_results = resp_booked.data.get("results", [])
        self.assertFalse(any(r.get("listing_id") == "SP-VNU-001" for r in booked_results))

        # When searching for 2026-12-26, venue should be available
        resp_avail = self.client.get("/api/listings/properties/public/?listing_type=rent&property_type=Mandap&event_date=2026-12-26")
        self.assertEqual(resp_avail.status_code, 200)
        avail_results = resp_avail.data.get("results", [])
        self.assertTrue(any(r.get("listing_id") == "SP-VNU-001" for r in avail_results))

        # Also verify calendar filter directly on public service listings API
        resp_sp_booked = self.client.get("/api/service-providers/public/service-listings/?category=mandap&event_date=2026-12-25")
        self.assertEqual(resp_sp_booked.status_code, 200)
        sp_booked_data = resp_sp_booked.data if isinstance(resp_sp_booked.data, list) else resp_sp_booked.data.get("results", [])
        self.assertFalse(any(s.get("listing_id") == "SP-VNU-001" for s in sp_booked_data))

        resp_sp_avail = self.client.get("/api/service-providers/public/service-listings/?category=mandap&event_date=2026-12-26")
        self.assertEqual(resp_sp_avail.status_code, 200)
        sp_avail_data = resp_sp_avail.data if isinstance(resp_sp_avail.data, list) else resp_sp_avail.data.get("results", [])
        self.assertTrue(any(s.get("listing_id") == "SP-VNU-001" for s in sp_avail_data))

    def test_07_unified_sorting_and_pagination(self):
        """Validates cross-source sorting and structured pagination metadata."""
        resp_paged = self.client.get("/api/listings/properties/public/?listing_type=rent&page=1&page_size=2")
        self.assertEqual(resp_paged.status_code, 200)
        self.assertEqual(resp_paged.data.get("page"), 1)
        self.assertEqual(resp_paged.data.get("page_size"), 2)
        self.assertGreaterEqual(resp_paged.data.get("count"), 10)
        self.assertGreaterEqual(resp_paged.data.get("total_pages"), 5)
        self.assertTrue(resp_paged.data.get("has_next"))
        self.assertEqual(len(resp_paged.data.get("results")), 2)

        # Test price_asc sorting
        resp_asc = self.client.get("/api/listings/properties/public/?listing_type=rent&sort=price_asc")
        self.assertEqual(resp_asc.status_code, 200)
        asc_prices = [float(r.get("price") or 0.0) for r in resp_asc.data.get("results", [])]
        self.assertEqual(asc_prices, sorted(asc_prices))

    def test_08_builder_project_with_media_images_in_public_search(self):
        """Validates that a BuilderProject with media images is properly aggregated into public search without error."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from Builder.models import BuilderProject, ProjectMedia, ProjectType, ProjectStatus
        from LoginAccess.models import Admin, UserRoles

        builder, _ = Admin.objects.get_or_create(
            email="builder_media_test@example.com",
            defaults={
                "mobile_number": "9876543200",
                "name": "Media Builder",
                "role": UserRoles.BUILDER,
            }
        )
        proj = BuilderProject.objects.create(
            builder=builder,
            project_name="Royal Green Heights",
            city="Bhubaneswar",
            locality="Patia",
            project_type=ProjectType.APARTMENT,
            project_status=ProjectStatus.NEW_LAUNCH,
            project_sell_type="New",
            is_active=True,
            moderation_status="approved",
            price=Decimal("8500000.00"),
        )
        dummy_img = SimpleUploadedFile("project_tower.jpg", b"fake_image_bytes", content_type="image/jpeg")
        ProjectMedia.objects.create(project=proj, image=dummy_img, is_cover=True)

        # Query public property endpoint with the exact user URL
        url = "/api/listings/properties/public/?city=Bhubaneswar&property_type=apartment&type=buy&include_projects=true&sale_type=New"
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", [])
        matched_proj = next((r for r in results if r.get("listing_id") == proj.project_id), None)
        self.assertIsNotNone(matched_proj, f"Project {proj.project_id} should be present in results.")
        self.assertEqual(matched_proj.get("kind"), "project")
        self.assertTrue(len(matched_proj.get("photos", [])) > 0)

    def test_09_venue_rentals_umbrella_filter_returns_all_venue_types_at_once(self):
        """
        Validates that searching 'Venue Rentals' automatically aggregates ALL venue types
        (Mandap, Banquet Hall, Convention Hall, Party Hall, Open Lawn) simultaneously
        without requiring any sub-dropdown selection in frontend.
        """
        from ServiceProvider.models import (
            ServiceProviderProfile,
            ProviderServiceListing,
            ServiceListingStatus,
        )

        prov, _ = ServiceProviderProfile.objects.get_or_create(
            user=self.user,
            defaults={
                "business_name": "Odisha Mega Venues Group",
                "city": "Bhubaneswar",
                "is_active": True,
            }
        )

        venue_types_to_create = [
            ("SP-VNU-MANDAP", "Swarna Vivah Mandap", "mandap"),
            ("SP-VNU-BANQUET", "Crystal AC Banquet Hall", "banquet"),
            ("SP-VNU-CONV", "Apex Convention Center", "convention"),
            ("SP-VNU-PARTY", "Fiesta Party Hall", "party_hall"),
            ("SP-VNU-LAWN", "Emerald Green Open Lawn", "open_lawn"),
        ]

        created_ids = set()
        for lid, title, ptype in venue_types_to_create:
            ProviderServiceListing.objects.update_or_create(
                listing_id=lid,
                defaults={
                    "user": self.user,
                    "provider": prov,
                    "title": title,
                    "provider_type": ptype,
                    "business_name": title,
                    "city": "Bhubaneswar",
                    "price_starting": Decimal("50000.00"),
                    "status": ServiceListingStatus.ACTIVE,
                    "is_active": True,
                }
            )
            created_ids.add(lid)

        # 1. Search with property_type='venue rentals'
        resp_vr = self.client.get("/api/listings/properties/public/?property_type=venue%20rentals")
        self.assertEqual(resp_vr.status_code, 200)
        results_vr = resp_vr.data.get("results", [])
        found_ids_vr = {r.get("listing_id") for r in results_vr}
        for expected_id in created_ids:
            self.assertIn(expected_id, found_ids_vr, f"Venue {expected_id} should be returned under Venue Rentals")

        # 2. Search with category='venue_rentals'
        resp_cat = self.client.get("/api/listings/properties/public/?category=venue_rentals")
        self.assertEqual(resp_cat.status_code, 200)
        results_cat = resp_cat.data.get("results", [])
        found_ids_cat = {r.get("listing_id") for r in results_cat}
        for expected_id in created_ids:
            self.assertIn(expected_id, found_ids_cat, f"Venue {expected_id} should be returned under category=venue_rentals")

        # 3. Direct Public Service Listings API with category='venue rentals'
        resp_sp = self.client.get("/api/service-providers/public/service-listings/?category=venue%20rentals")
        self.assertEqual(resp_sp.status_code, 200)
        sp_data = resp_sp.data if isinstance(resp_sp.data, list) else resp_sp.data.get("results", [])
        found_sp_ids = {s.get("listing_id") for s in sp_data}
        for expected_id in created_ids:
            self.assertIn(expected_id, found_sp_ids, f"Venue {expected_id} should be returned in ServiceProvider API")



class AdvertiseCalendarSlotWorkflowTests(TestCase):
    """
    Automated test suite verifying the guaranteed calendar slot-booking workflow
    across all 4 user roles (Owner, Builder, Builder Agent, Service Provider).
    """
    def setUp(self):
        from django.contrib.auth import get_user_model
        from ContentManagement.models import BannerPlacement, BannerQueueStatus
        from Listings.models import ListingLifecycleConfig
        User = get_user_model()
        self.client = APIClient()

        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.cal@citynest.com",
            mobile_number="9999900020",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
            is_active=True,
        )
        self.owner = User.objects.create_user(
            name="Owner Cal",
            email="owner.cal@citynest.com",
            mobile_number="9999900021",
            password="OwnerPassword123!",
            role="OWNER",
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.builder = User.objects.create_user(
            name="Apex Builder",
            email="builder.cal@citynest.com",
            mobile_number="9999900022",
            password="BuilderPassword123!",
            role="BUILDER",
            is_verified=True,
            verification_status="VERIFIED",
            is_active=True,
        )
        self.agent = User.objects.create_user(
            name="Agent Cal",
            email="agent.cal@citynest.com",
            mobile_number="9999900023",
            password="AgentPassword123!",
            role="BUILDER_AGENT",
            is_verified=True,
            verification_status="VERIFIED",
            is_active=True,
        )
        self.service_provider = User.objects.create_user(
            name="Plumbing Pros",
            email="sp.cal@citynest.com",
            mobile_number="9999900024",
            password="SPPassword123!",
            role="SERVICE_PROVIDER",
            is_verified=True,
            verification_status="VERIFIED",
            is_active=True,
        )

        self.config = ListingLifecycleConfig.get_config()
        self.config.max_banner_slots = 6
        self.config.save()

    def test_01_calendar_availability_grid_returns_accurate_slots(self):
        """Calendar availability returns all days of month with accurate slot counts."""
        today = timezone.localdate()
        resp = self.client.get(f"/api/advertise/calendar-availability/?year={today.year}&month={today.month}")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("max_slots"), 6)
        self.assertTrue(len(data.get("days", [])) >= 28)

        # Check today's slot data
        today_slot = next((d for d in data["days"] if d["date"] == today.isoformat()), None)
        self.assertIsNotNone(today_slot)
        self.assertEqual(today_slot["total_slots"], 6)
        self.assertEqual(today_slot["available_slots"], 6)
        self.assertFalse(today_slot["is_full"])
        self.assertTrue(today_slot["is_selectable"])

    def test_02_full_day_is_blocked_on_calendar(self):
        """When 6 ads occupy a date, that date becomes is_full=True and is_selectable=False."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        today = timezone.localdate()
        target_d = today + timedelta(days=5)

        # Create 6 active banner campaigns occupying target_d
        for i in range(6):
            BannerCampaign.objects.create(
                title=f"Campaign {i+1}",
                advertiser_name=f"Advertiser {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                start_date=target_d - timedelta(days=2),
                end_date=target_d + timedelta(days=2),
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
            )

        resp = self.client.get(f"/api/advertise/calendar-availability/?year={target_d.year}&month={target_d.month}")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()

        target_slot = next((d for d in data["days"] if d["date"] == target_d.isoformat()), None)
        self.assertIsNotNone(target_slot)
        self.assertEqual(target_slot["occupied_slots"], 6)
        self.assertEqual(target_slot["available_slots"], 0)
        self.assertTrue(target_slot["is_full"])
        self.assertFalse(target_slot["is_selectable"])
        self.assertEqual(target_slot["status"], "full")
        self.assertEqual(target_slot["badge_text"], "Fully Booked")

    def test_03_continuous_duration_validation_detects_gap(self):
        """A 30-day plan fails if Day 5 is full, and suggests the next continuous window."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from ContentManagement.queue_services import validate_continuous_slot_availability
        today = timezone.localdate()
        blocking_d = today + timedelta(days=5)

        # Fill all 6 slots on blocking_d
        for i in range(6):
            BannerCampaign.objects.create(
                title=f"Campaign Block {i+1}",
                advertiser_name=f"Advertiser Block {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                start_date=blocking_d,
                end_date=blocking_d,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
            )

        # Try to validate continuous 30-day window starting today (overlaps with blocking_d)
        res = validate_continuous_slot_availability(start_date=today, duration_days=30)
        self.assertFalse(res["is_available"])
        self.assertEqual(res["error_date"], blocking_d.isoformat())
        self.assertIn("fully booked", res["message"])
        # Should recommend starting after blocking_d
        self.assertIsNotNone(res.get("next_available_start_date"))

        # Validating starting on blocking_d + 1 should succeed
        res_ok = validate_continuous_slot_availability(start_date=blocking_d + timedelta(days=1), duration_days=30)
        self.assertTrue(res_ok["is_available"])

    def test_04_admin_slot_adjustment_instantly_updates_calendar(self):
        """Increasing max_banner_slots from 6 to 8 immediately unblocks fully booked dates."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        today = timezone.localdate()
        target_d = today + timedelta(days=7)

        for i in range(6):
            BannerCampaign.objects.create(
                title=f"Test Campaign {i+1}",
                advertiser_name=f"Advertiser {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                start_date=target_d,
                end_date=target_d,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
            )

        # Calendar with 6 slots -> Target day is full
        resp1 = self.client.get(f"/api/advertise/calendar-availability/?year={target_d.year}&month={target_d.month}")
        slot1 = next(d for d in resp1.json()["days"] if d["date"] == target_d.isoformat())
        self.assertTrue(slot1["is_full"])

        # Admin increases max_banner_slots to 8
        self.client.force_authenticate(user=self.admin)
        resp_patch = self.client.patch("/api/content/admin/banners/slots/", {"max_banner_slots": 8}, format="json")
        self.assertEqual(resp_patch.status_code, status.HTTP_200_OK)

        # Calendar immediately reflects 8 slots, target day now has 2 available slots and is unblocked!
        resp2 = self.client.get(f"/api/advertise/calendar-availability/?year={target_d.year}&month={target_d.month}")
        slot2 = next(d for d in resp2.json()["days"] if d["date"] == target_d.isoformat())
        self.assertEqual(slot2["total_slots"], 8)
        self.assertEqual(slot2["available_slots"], 2)
        self.assertFalse(slot2["is_full"])
        self.assertTrue(slot2["is_selectable"])

    def test_05_15_minute_checkout_hold_acquisition_and_release(self):
        """15-minute checkout hold prevents race conditions during user checkout."""
        from ContentManagement.queue_services import (
            acquire_slot_checkout_hold,
            release_slot_checkout_hold,
            get_active_checkout_holds_for_date,
        )
        today = timezone.localdate()
        target_d = today + timedelta(days=10)

        # Acquire hold for PR-TEST-HOLD-01
        hold = acquire_slot_checkout_hold(
            request_id="PR-TEST-HOLD-01",
            start_date=target_d,
            duration_days=7,
        )
        self.assertTrue(hold["success"])
        self.assertEqual(get_active_checkout_holds_for_date(target_d), 1)

        # Release hold
        released = release_slot_checkout_hold("PR-TEST-HOLD-01")
        self.assertTrue(released)
        self.assertEqual(get_active_checkout_holds_for_date(target_d), 0)

    def test_06_all_4_user_roles_calendar_routes(self):
        """All 4 user roles can access their respective calendar endpoints."""
        endpoints = [
            "/api/advertise/calendar-availability/",
            "/api/property-requests/calendar/",
            "/api/builder/advertise/calendar/",
            "/api/builder-agent/advertise/calendar/",
            "/api/service-providers/advertise/calendar/",
        ]
        for ep in endpoints:
            resp = self.client.get(ep)
            self.assertEqual(resp.status_code, status.HTTP_200_OK, f"Endpoint {ep} should return 200 OK")
            data = resp.json()
            self.assertTrue(data.get("success"))
            self.assertEqual(data.get("max_slots"), 6)

    def test_07_payment_page_returns_slot_availability_and_calendar_grid(self):
        """PropertyRequest payment page returns real-time slot and calendar availability grids."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Calendar Test Villa",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            publication_date=timezone.localdate() + timedelta(days=4),
        )
        self.client.force_authenticate(user=self.owner)
        resp = self.client.get(f"/api/property-requests/{req.request_id}/payment-page/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertIn("slot_availability", data)
        self.assertTrue(data.get("is_slot_available"))
        self.assertIn("calendar_availability", data)
        self.assertTrue(data["calendar_availability"].get("success"))

    def test_08_cancelling_or_expiring_ad_unblocks_calendar_date(self):
        """When an ad campaign expires or is cancelled, its occupied slot is immediately freed."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        today = timezone.localdate()
        target_d = today + timedelta(days=12)

        # Fill all 6 slots
        camps = []
        for i in range(6):
            c = BannerCampaign.objects.create(
                title=f"Camp {i+1}",
                advertiser_name=f"Adv {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                start_date=target_d,
                end_date=target_d,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
            )
            camps.append(c)

        # Full initially
        resp1 = self.client.get(f"/api/advertise/calendar-availability/?year={target_d.year}&month={target_d.month}")
        slot1 = next(d for d in resp1.json()["days"] if d["date"] == target_d.isoformat())
        self.assertTrue(slot1["is_full"])

        # Cancel one campaign
        camps[0].is_active = False
        camps[0].queue_status = BannerQueueStatus.EXPIRED
        camps[0].save()

        # Date immediately unblocks with 1 available slot!
        resp2 = self.client.get(f"/api/advertise/calendar-availability/?year={target_d.year}&month={target_d.month}")
        slot2 = next(d for d in resp2.json()["days"] if d["date"] == target_d.isoformat())
        self.assertFalse(slot2["is_full"])
        self.assertEqual(slot2["available_slots"], 1)
        self.assertTrue(slot2["is_selectable"])

    def test_09_payment_page_first_to_pay_warning_and_urgency_notice(self):
        """Payment page returns first-to-pay warning, urgency notice, and approval countdown timer."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        today = timezone.localdate()
        target_d = today + timedelta(days=5)

        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Premium Office Space",
            publication_date=target_d,
            status=PropertyRequestStatus.APPROVED,
            approved_at=timezone.now(),
        )

        self.client.force_authenticate(user=self.owner)
        resp = self.client.get(f"/api/property-requests/{req.request_id}/payment-page/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()

        self.assertTrue(data.get("first_to_pay_warning"))
        self.assertIn("payment_urgency_notice", data)
        self.assertIn("15-minute hold", data["payment_urgency_notice"])
        self.assertGreater(data.get("approval_validity_remaining_seconds", 0), 0)
        self.assertFalse(data.get("date_has_lapsed"))

    def test_10_resubmit_lapsed_publication_date_enforces_calendar_selection(self):
        """When an ad in needs_revision has a lapsed publication date, resubmission enforces choosing a new future date."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        today = timezone.localdate()
        yesterday = today - timedelta(days=2)
        future_date = today + timedelta(days=7)

        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Lapsed Ad Campaign",
            publication_date=yesterday,
            status=PropertyRequestStatus.NEEDS_REVISION,
        )

        self.client.force_authenticate(user=self.owner)
        # Attempt to resubmit without updating the lapsed date -> 400 with requires_date_update
        fail_resp = self.client.post(f"/api/property-requests/{req.request_id}/resubmit/")
        self.assertEqual(fail_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(fail_resp.json().get("requires_date_update"))
        self.assertIn("already passed", fail_resp.json().get("detail", ""))

        # Supplying a valid future publication_date succeeds and sets status back to PENDING
        ok_resp = self.client.post(
            f"/api/property-requests/{req.request_id}/resubmit/",
            {"publication_date": future_date.isoformat()},
            format="json",
        )
        self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.PENDING)
        self.assertEqual(req.publication_date, future_date)

    def test_11_geo_targeting_all_cities_concurrency_validation(self):
        """validate_continuous_slot_availability accounts for All Cities vs specific local city concurrency."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from ContentManagement.queue_services import validate_continuous_slot_availability
        today = timezone.localdate()
        target_d = today + timedelta(days=15)

        # 4 All Cities campaigns
        for i in range(4):
            BannerCampaign.objects.create(
                title=f"National Camp {i+1}",
                advertiser_name=f"National {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                target_city="All Cities",
                start_date=target_d,
                end_date=target_d + timedelta(days=10),
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
            )

        # 2 Mumbai campaigns
        for i in range(2):
            BannerCampaign.objects.create(
                title=f"Mumbai Camp {i+1}",
                advertiser_name=f"Mumbai {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                target_city="Mumbai",
                start_date=target_d,
                end_date=target_d + timedelta(days=10),
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
            )

        # In Mumbai: 4 national + 2 local = 6/6 -> Mumbai is FULL on target_d
        mumbai_check = validate_continuous_slot_availability(
            start_date=target_d,
            duration_days=7,
            city="Mumbai",
        )
        self.assertFalse(mumbai_check["is_available"])
        self.assertEqual(mumbai_check["error_date"], target_d.isoformat())

        # In Delhi: 4 national + 0 local = 4/6 -> Delhi still has 2 slots available
        delhi_check = validate_continuous_slot_availability(
            start_date=target_d,
            duration_days=7,
            city="Delhi",
        )
        self.assertTrue(delhi_check["is_available"])

    def test_12_razorpay_webhook_safety_net_auto_schedules_banner(self):
        """Razorpay webhook event payment.captured asynchronously confirms and auto-schedules PropertyRequest."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign
        from ContentManagement.queue_services import acquire_slot_checkout_hold, get_active_checkout_holds_for_date
        import json

        today = timezone.localdate()
        target_d = today + timedelta(days=4)

        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Webhook Safety Net Campaign",
            publication_date=target_d,
            status=PropertyRequestStatus.APPROVED,
            payment_status="unpaid",
            amount_requested=Decimal("2499.00"),
        )

        # Acquire checkout hold
        acquire_slot_checkout_hold(req.request_id, start_date=target_d, duration_days=30)
        self.assertEqual(get_active_checkout_holds_for_date(target_d), 1)

        # Simulate Razorpay webhook payload
        payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_test_webhook_12345",
                        "order_id": "order_test_webhook_99999",
                        "amount": 249900,
                        "notes": {
                            "request_id": req.request_id,
                        },
                    }
                }
            }
        }

        # Send webhook call
        import hmac, hashlib
        from django.conf import settings
        secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
        payload_bytes = json.dumps(payload).encode("utf-8")
        headers = {}
        if secret:
            sig = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
            headers["HTTP_X_RAZORPAY_SIGNATURE"] = sig

        resp = self.client.post(
            "/api/payments/webhook/",
            data=payload_bytes,
            content_type="application/json",
            **headers,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertEqual(req.status, PropertyRequestStatus.APPROVED)
        self.assertFalse(req.requires_payment)

        # Hold was released
        self.assertEqual(get_active_checkout_holds_for_date(target_d), 0)

        # Banner campaign was scheduled
        self.assertIsNotNone(req.banner_campaign)
        self.assertEqual(req.banner_campaign.start_date, target_d)

    def test_13_exact_inclusive_duration_dates(self):
        """Banner end_date matches exact duration inclusive (30 days = start + 29 days)."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from Listings.views import auto_schedule_banner_campaign
        from Subscriptions.models import SubscriptionPlan
        today = timezone.localdate()
        target_d = today + timedelta(days=3)

        plan = SubscriptionPlan.objects.create(
            name="30 Day Gold Plan",
            price=Decimal("1999.00"),
            duration_days=30,
            is_active=True,
        )

        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Exact Inclusive Dates Test",
            publication_date=target_d,
            plan=plan,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
        )

        banner = auto_schedule_banner_campaign(req)
        self.assertIsNotNone(banner)
        expected_end = target_d + timedelta(days=29)  # 30 days inclusive
        self.assertEqual(banner.end_date, expected_end)
        total_days = (banner.end_date - banner.start_date).days + 1
        self.assertEqual(total_days, 30)

    def test_14_paid_future_request_shows_scheduled_not_in_queue(self):
        """A paid request scheduled for a future date shows 'Scheduled', not 'In Queue'."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from Listings.views import auto_schedule_banner_campaign
        today = timezone.localdate()
        future_d = today + timedelta(days=10)

        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Future Scheduled Ad",
            publication_date=future_d,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
        )
        auto_schedule_banner_campaign(req)

        self.client.force_authenticate(user=self.owner)
        resp = self.client.get(f"/api/property-requests/{req.request_id}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()

        self.assertTrue(data.get("is_scheduled"))
        self.assertFalse(data.get("in_queue"))
        self.assertIn("Scheduled", data.get("status_display"))
        self.assertIn(future_d.strftime("%d %b %Y"), data.get("status_display"))

    def test_15_initial_submission_multi_day_continuous_duration_validation(self):
        """Initial form submission blocks if an internal day within the requested plan duration is full."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from Subscriptions.models import SubscriptionPlan
        today = timezone.localdate()
        start_d = today + timedelta(days=2)
        mid_d = start_d + timedelta(days=4)

        # 6 campaigns blocking mid_d
        for i in range(6):
            BannerCampaign.objects.create(
                title=f"Blocker {i+1}",
                advertiser_name=f"Adv {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                start_date=mid_d,
                end_date=mid_d,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
            )

        plan = SubscriptionPlan.objects.create(
            name="7 Day Launch Plan",
            price=Decimal("499.00"),
            duration_days=7,
            is_active=True,
        )

        self.client.force_authenticate(user=self.owner)
        payload = {
            "title": "Blocked Multi-day Ad",
            "publicationDate": start_d.isoformat(),
            "planId": plan.id,
            "postType": "new_project",
            "city": "Bhubaneswar",
            "locality": "Patia",
        }
        resp = self.client.post("/api/property-requests/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("publication_date", resp.json())
        err_str = str(resp.json()["publication_date"])
        self.assertIn("fully booked", err_str)
        self.assertIn("uninterrupted", err_str)

    def test_16_promotion_preserves_prebooked_calendar_dates(self):
        """sync_and_promote_banner_queue activates a queued banner without shifting pre-booked calendar dates."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from ContentManagement.queue_services import sync_and_promote_banner_queue
        today = timezone.localdate()
        target_end = today + timedelta(days=29)

        # Pre-booked banner scheduled for today to today+29
        banner = BannerCampaign.objects.create(
            title="Pre-booked Campaign",
            advertiser_name="Acme Corp",
            placement=BannerPlacement.HOMEPAGE_HERO,
            start_date=today,
            end_date=target_end,
            duration_days=30,
            queue_status=BannerQueueStatus.QUEUED,
            is_active=True,
        )

        # Run promotion engine
        active_list = sync_and_promote_banner_queue(placement=BannerPlacement.HOMEPAGE_HERO)
        banner.refresh_from_db()

        self.assertEqual(banner.queue_status, BannerQueueStatus.ACTIVE)
        self.assertEqual(banner.start_date, today)
        self.assertEqual(banner.end_date, target_end)  # Preserved! Not shifted or distorted

    def test_17_admin_patch_publication_date_syncs_banner_campaign(self):
        """Admin updating publication_date on PropertyRequest automatically synchronizes linked BannerCampaign."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from Listings.views import auto_schedule_banner_campaign
        today = timezone.localdate()
        orig_start = today + timedelta(days=5)
        new_start = today + timedelta(days=12)

        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Admin Date Sync Test",
            publication_date=orig_start,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
        )
        banner = auto_schedule_banner_campaign(req)
        self.assertEqual(banner.start_date, orig_start)

        # Admin patches publication_date
        self.client.force_authenticate(user=self.admin)
        patch_resp = self.client.patch(
            f"/api/admin/property-requests/{req.request_id}/",
            {"publication_date": new_start.isoformat()},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)

        req.refresh_from_db()
        banner.refresh_from_db()
        self.assertEqual(req.publication_date, new_start)
        self.assertEqual(banner.start_date, new_start)
        self.assertEqual(banner.end_date, new_start + timedelta(days=29))

    def test_18_razorpay_refund_cancels_request_and_deactivates_banner(self):
        """Razorpay payment.refunded webhook cancels the ad and deactivates the banner, freeing the calendar slot."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from Listings.views import auto_schedule_banner_campaign
        from Payments.models import PaymentTransaction, PaymentStatus, PaymentPurpose
        import json

        today = timezone.localdate()
        target_d = today + timedelta(days=6)

        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Refund Deactivation Test",
            publication_date=target_d,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
        )
        banner = auto_schedule_banner_campaign(req)
        self.assertTrue(banner.is_active)

        txn = PaymentTransaction.objects.create(
            user=self.owner,
            purpose=PaymentPurpose.SUBSCRIPTION,
            reference_id=req.request_id,
            gateway_order_id="order_test_ref_001",
            amount=Decimal("1999.00"),
            total_amount=Decimal("1999.00"),
            status=PaymentStatus.SUCCESS,
        )

        # Simulate Razorpay refund webhook
        payload = {
            "event": "payment.refunded",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_test_ref_001",
                        "order_id": txn.gateway_order_id,
                        "amount": 199900,
                        "notes": {
                            "request_id": req.request_id,
                        },
                    }
                }
            }
        }
        # Send webhook call with HMAC signature
        import hmac, hashlib
        from django.conf import settings
        secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
        payload_bytes = json.dumps(payload).encode("utf-8")
        headers = {}
        if secret:
            sig = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
            headers["HTTP_X_RAZORPAY_SIGNATURE"] = sig

        resp = self.client.post(
            "/api/payments/webhook/",
            data=payload_bytes,
            content_type="application/json",
            **headers,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        req.refresh_from_db()
        banner.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.CANCELLED)
        self.assertEqual(req.payment_status, "refunded")
        self.assertFalse(banner.is_active)

    def test_19_admin_slot_reduction_does_not_demote_paid_ad_to_waitlist(self):
        """When Admin decreases max_banner_slots, already paid ads retain APPROVED status rather than WAITLISTED."""
        from Listings.models import PropertyRequest, PropertyRequestStatus, ListingLifecycleConfig
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from ContentManagement.queue_services import sync_and_promote_banner_queue
        today = timezone.localdate()

        # Set max slots to 2
        cfg = ListingLifecycleConfig.get_config()
        cfg.max_banner_slots = 2
        cfg.save()

        # Create 3 active banners for today
        camps = []
        for i in range(3):
            c = BannerCampaign.objects.create(
                title=f"Cap Squeeze Ad {i+1}",
                advertiser_name=f"Adv {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal(str(1000 + i * 500)),
                duration_days=30,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today,
                end_date=today + timedelta(days=29),
                is_active=True,
            )
            camps.append(c)

        req_paid = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Cap Squeeze Paid Request",
            publication_date=today,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            banner_campaign=camps[0],  # Lowest price (1000), will be trimmed
        )

        sync_and_promote_banner_queue(placement=BannerPlacement.HOMEPAGE_HERO, max_active_slots=2)

        req_paid.refresh_from_db()
        camps[0].refresh_from_db()
        # Banner is queued due to slot squeeze
        self.assertEqual(camps[0].queue_status, BannerQueueStatus.QUEUED)
        # BUT PropertyRequest status is kept as APPROVED (NOT degraded to WAITLISTED!)
        self.assertEqual(req_paid.status, PropertyRequestStatus.APPROVED)
        self.assertFalse(req_paid.is_banner_posted)

        # Restore max slots
        cfg.max_banner_slots = 6
        cfg.save()

    def test_20_expired_campaign_sends_performance_notification(self):
        """When a campaign expires, an in-app notification with performance stats is sent to the advertiser."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from ContentManagement.queue_services import sync_and_promote_banner_queue
        from LoginAccess.models import InAppNotification
        today = timezone.localdate()

        banner = BannerCampaign.objects.create(
            user=self.owner,
            title="Performance Notification Test Campaign",
            advertiser_name=self.owner.name,
            advertiser_email=self.owner.email,
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today - timedelta(days=31),
            end_date=today - timedelta(days=1),  # Expired yesterday
            impressions_count=1500,
            clicks_count=45,
            is_active=True,
        )

        sync_and_promote_banner_queue(placement=BannerPlacement.HOMEPAGE_HERO)

        banner.refresh_from_db()
        self.assertEqual(banner.queue_status, BannerQueueStatus.EXPIRED)
        self.assertFalse(banner.is_active)

        notif = InAppNotification.objects.filter(recipient=self.owner, title__icontains="Campaign Completed").first()
        self.assertIsNotNone(notif)
        self.assertIn("1500 impressions", notif.message)
        self.assertIn("45 clicks", notif.message)
        self.assertIn("CTR", notif.message)

    def test_21_advertise_list_expires_old_ad_and_promotes_paid_queued_ad(self):
        """Hitting /api/advertise/ expires outdated ads, marks PropertyRequest expired, and promotes paid queued ads."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        today = timezone.localdate()

        # 6 active banners in Bhubaneswar, 1 of which expired yesterday
        for i in range(5):
            BannerCampaign.objects.create(
                title=f"Active BB {i+1}",
                advertiser_name="Sponsor",
                placement=BannerPlacement.HOMEPAGE_HERO,
                target_city="Bhubaneswar",
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today - timedelta(days=10),
                end_date=today + timedelta(days=10),
                is_active=True,
            )

        expired_banner = BannerCampaign.objects.create(
            user=self.owner,
            title="Expired BB Banner",
            advertiser_name=self.owner.name,
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today - timedelta(days=30),
            end_date=today - timedelta(days=1),
            is_active=True,
        )
        expired_req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Expired BB Request",
            city="Bhubaneswar",
            publication_date=today - timedelta(days=30),
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
            banner_campaign=expired_banner,
        )

        # Paid queued banner whose start_date is today
        queued_banner = BannerCampaign.objects.create(
            user=self.owner,
            title="Paid Queued BB Banner",
            advertiser_name=self.owner.name,
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            duration_days=15,
            queue_status=BannerQueueStatus.QUEUED,
            start_date=today,
            end_date=today + timedelta(days=14),
            is_active=True,
        )
        queued_req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Paid Queued BB Request",
            city="Bhubaneswar",
            publication_date=today,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            requires_payment=False,
            is_banner_posted=False,
            banner_campaign=queued_banner,
        )

        self.client.force_authenticate(user=self.owner)
        resp = self.client.get("/api/advertise/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        expired_banner.refresh_from_db()
        expired_req.refresh_from_db()
        queued_banner.refresh_from_db()
        queued_req.refresh_from_db()

        self.assertEqual(expired_banner.queue_status, BannerQueueStatus.EXPIRED)
        self.assertFalse(expired_banner.is_active)
        self.assertFalse(expired_req.is_banner_posted)
        self.assertEqual(expired_req.status, PropertyRequestStatus.EXPIRED)

        self.assertEqual(queued_banner.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(queued_req.is_banner_posted)
        self.assertEqual(queued_req.status, PropertyRequestStatus.APPROVED)

    def test_22_per_city_slot_cap_does_not_demote_other_city_ads(self):
        """6 active ads in Mumbai do not prevent a paid Bhubaneswar ad from going/staying ACTIVE."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from ContentManagement.queue_services import sync_and_promote_banner_queue
        today = timezone.localdate()

        for i in range(6):
            BannerCampaign.objects.create(
                title=f"Mumbai Ad {i+1}",
                advertiser_name="Mumbai Sponsor",
                placement=BannerPlacement.HOMEPAGE_HERO,
                target_city="Mumbai",
                plan_price=Decimal("5000.00"),
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today,
                end_date=today + timedelta(days=20),
                is_active=True,
            )

        bb_banner = BannerCampaign.objects.create(
            user=self.owner,
            title="Bhubaneswar Paid Queued",
            advertiser_name=self.owner.name,
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            plan_price=Decimal("1000.00"),
            duration_days=15,
            queue_status=BannerQueueStatus.QUEUED,
            start_date=today,
            end_date=today + timedelta(days=14),
            is_active=True,
        )
        bb_req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Bhubaneswar Paid Request",
            city="Bhubaneswar",
            publication_date=today,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            requires_payment=False,
            banner_campaign=bb_banner,
        )

        # Global sync (city=None) should promote Bhubaneswar ad without demoting it
        sync_and_promote_banner_queue(placement=BannerPlacement.HOMEPAGE_HERO, city=None)
        bb_banner.refresh_from_db()
        bb_req.refresh_from_db()
        self.assertEqual(bb_banner.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(bb_req.is_banner_posted)

    def test_23_subscription_covered_ad_caps_end_date_at_subscription_expiry(self):
        """An ad covered by an active subscription caps end_date at the subscription's expires_at date."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from Listings.views import auto_schedule_banner_campaign
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        today = timezone.localdate()

        plan = SubscriptionPlan.objects.create(
            name="30 Day Owner Plan",
            price=Decimal("999.00"),
            duration_days=30,
            is_active=True,
        )
        sub_exp = timezone.now() + timedelta(days=10)
        UserSubscription.objects.create(
            user=self.owner,
            plan=plan,
            started_at=timezone.now() - timedelta(days=20),
            expires_at=sub_exp,
            status=SubscriptionStatus.ACTIVE,
        )

        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Subscription Capped Ad",
            city="Bhubaneswar",
            publication_date=today,
            plan=plan,
            is_covered_by_subscription=True,
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
        )

        banner = auto_schedule_banner_campaign(req)
        expected_cap = timezone.localdate(sub_exp) if timezone.is_aware(sub_exp) else sub_exp.date()
        self.assertEqual(banner.end_date, expected_cap)

    def test_24_select_plan_rejects_invalid_date_and_all_cities_hold_aggregation(self):
        """select-plan returns 400 on invalid start_date, and All Cities calendar separates per-city holds."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from Subscriptions.models import SubscriptionPlan
        from ContentManagement.queue_services import acquire_slot_checkout_hold, get_calendar_month_availability, release_slot_checkout_hold
        today = timezone.localdate()
        target_d = today + timedelta(days=5)

        plan = SubscriptionPlan.objects.create(
            name="15 Day Ad Plan",
            price=Decimal("799.00"),
            duration_days=15,
            is_active=True,
        )
        req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Calendar Hold Test Ad",
            city="Bhubaneswar",
            publication_date=target_d,
            plan=plan,
            status=PropertyRequestStatus.APPROVED,
            payment_status="pending",
        )

        self.client.force_authenticate(user=self.owner)
        bad_date_resp = self.client.post(
            f"/api/advertise/{req.request_id}/select-plan/",
            {"plan_id": plan.id, "publication_date": "15/12/2026"},
            format="json",
        )
        self.assertEqual(bad_date_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # 3 holds in Mumbai + 3 holds in Pune should only occupy 3 slots (not 6) when querying All Cities
        hold_ids = []
        for idx in range(3):
            hid_m = f"HOLD-MUM-{idx}"
            hid_p = f"HOLD-PUN-{idx}"
            acquire_slot_checkout_hold(hid_m, start_date=target_d, duration_days=5, city="Mumbai")
            acquire_slot_checkout_hold(hid_p, start_date=target_d, duration_days=5, city="Pune")
            hold_ids.extend([hid_m, hid_p])

        try:
            cal = get_calendar_month_availability(year=target_d.year, month=target_d.month, city="All Cities")
            day_entry = next(d for d in cal["days"] if d["date"] == target_d.isoformat())
            self.assertEqual(day_entry["occupied_slots"], 3)
            self.assertFalse(day_entry["is_full"])
        finally:
            for hid in hold_ids:
                release_slot_checkout_hold(hid)


class ProjectBuySearchVisibilityTests(TestCase):
    """
    Verifies that active approved builder projects automatically appear under 'Buy'
    searches in the public properties endpoint, and via the buyer portal /api/buyer/projects/ endpoints.
    """
    def setUp(self):
        from django.contrib.auth import get_user_model
        from Builder.models import BuilderProject, ProjectType, ProjectStatus
        from Listings.models import PropertyListing
        from LoginAccess.models import UserRoles

        User = get_user_model()
        self.client = APIClient()

        self.builder = User.objects.create_user(
            name="Developer Group",
            email="developer.buytest@citynest.com",
            mobile_number="9876500099",
            password="Password123!",
            role=UserRoles.BUILDER,
        )

        self.owner = User.objects.create_user(
            name="Property Owner",
            email="owner.buytest@citynest.com",
            mobile_number="9876500098",
            password="Password123!",
            role=UserRoles.OWNER,
        )

        # 1. Standalone property for sale
        self.prop_sale = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Luxury 3 BHK Flat in Patia",
            property_type="Flat / Apartment",
            listing_type="Sale",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("7500000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # 2. Standalone property for rent
        self.prop_rent = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Furnished 2 BHK for Rent in Saheed Nagar",
            property_type="Flat / Apartment",
            listing_type="Rent",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            property_price=Decimal("25000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # 3. Builder project for sale (Upcoming future launch)
        self.project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Royal Grand Horizon Towers",
            project_type=ProjectType.APARTMENT,
            project_status=ProjectStatus.UNDER_CONSTRUCTION,
            project_sell_type="New",
            city="Bhubaneswar",
            locality="Patia",
            price=Decimal("8500000.00"),
            min_price=Decimal("6500000.00"),
            max_price=Decimal("12000000.00"),
            launch_date=timezone.localdate() + timedelta(days=90),  # Upcoming future launch date
            is_active=True,
            moderation_status="approved",
            open_for_channel_partners=False,  # direct builder project
        )

    def test_buy_search_automatically_includes_projects(self):
        """Querying ?type=buy or ?listing_type=Buy auto-includes both properties and projects."""
        resp = self.client.get("/api/listings/properties/public/?type=buy")
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", [])
        kinds = set(r.get("kind", "property") for r in results)
        self.assertIn("project", kinds)
        self.assertIn("property", kinds)

        proj_item = next((r for r in results if r.get("listing_id") == self.project.project_id), None)
        self.assertIsNotNone(proj_item)
        self.assertEqual(proj_item.get("listing_title"), "Royal Grand Horizon Towers")
        self.assertEqual(proj_item.get("listing_type"), "Sale")
        self.assertEqual(proj_item.get("kind"), "project")

    def test_project_type_query_returns_only_projects(self):
        """Querying ?type=project returns exclusively developer projects and no standalone properties."""
        resp = self.client.get("/api/listings/properties/public/?type=project")
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", [])
        kinds = set(r.get("kind", "property") for r in results)
        self.assertEqual(kinds, {"project"})
        proj_ids = [r.get("listing_id") for r in results]
        self.assertIn(self.project.project_id, proj_ids)

    def test_rent_search_excludes_projects(self):
        """Rental queries never include developer purchase projects."""
        resp = self.client.get("/api/listings/properties/public/?type=rent")
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", [])
        kinds = set(r.get("kind", "property") for r in results)
        self.assertNotIn("project", kinds)

    def test_buyer_portal_projects_endpoints(self):
        """Buyer portal /api/buyer/projects/ and /api/buyer/projects/<id>/ return active projects."""
        resp_list = self.client.get("/api/buyer/projects/")
        self.assertEqual(resp_list.status_code, 200)
        p_ids = [p["project_id"] for p in (resp_list.data if isinstance(resp_list.data, list) else resp_list.data.get("results", []))]
        self.assertIn(self.project.project_id, p_ids)

        resp_detail = self.client.get(f"/api/buyer/projects/{self.project.project_id}/")
        self.assertEqual(resp_detail.status_code, 200)
        self.assertEqual(resp_detail.data.get("project_name"), "Royal Grand Horizon Towers")

    def test_office_space_project_shows_under_buy_and_filters(self):
        """
        Verifies that a project posted under Office Space appears under:
        - ?category=office-space&type=buy
        - ?property_type=office-space
        - ?project_type=Office Space
        - /api/builder/projects/public/?category=office-space
        - /api/buyer/projects/public/?project_type=office-space
        """
        from Builder.models import BuilderProject, ProjectType, ProjectStatus
        from decimal import Decimal

        office_proj = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Cyber Tower IT Office Suites",
            project_type=ProjectType.OFFICE_SPACE,
            project_status=ProjectStatus.READY_TO_MOVE,
            project_sell_type="New",
            city="Bhubaneswar",
            locality="Saheed Nagar",
            price=Decimal("15000000.00"),
            min_price=Decimal("10000000.00"),
            max_price=Decimal("25000000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # 1. Search under ?category=office-space&type=buy
        resp = self.client.get("/api/listings/properties/public/?category=office-space&type=buy")
        self.assertEqual(resp.status_code, 200)
        p_ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(office_proj.project_id, p_ids)
        # Verify apartment project is not returned in office-space query
        self.assertNotIn(self.project.project_id, p_ids)

        # 2. Search under ?property_type=office-space
        resp = self.client.get("/api/listings/properties/public/?property_type=office-space")
        self.assertEqual(resp.status_code, 200)
        p_ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(office_proj.project_id, p_ids)

        # 3. Search under ?project_type=Office Space
        resp = self.client.get("/api/listings/properties/public/?project_type=Office Space")
        self.assertEqual(resp.status_code, 200)
        p_ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(office_proj.project_id, p_ids)

        # 4. Builder public endpoint ?category=office-space
        resp = self.client.get("/api/builder/projects/public/?category=office-space")
        self.assertEqual(resp.status_code, 200)
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        b_ids = [p["project_id"] for p in results]
        self.assertIn(office_proj.project_id, b_ids)

        # 5. Buyer public endpoint ?project_type=office-space
        resp = self.client.get("/api/buyer/projects/public/?project_type=office-space")
        self.assertEqual(resp.status_code, 200)
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        b_ids = [p["project_id"] for p in results]
        self.assertIn(office_proj.project_id, b_ids)

    def test_post_project_normalizes_and_canonicalizes_project_types(self):
        """
        Verifies that posting projects with slug/alias formats:
        'office-space', 'property_type', 'category', 'type'
        canonicalizes to 'Office Space' and valid ProjectType choices.
        """
        from Builder.serializers import _normalize_builder_project_payload

        # Payload sending slug 'office-space' via projectType
        p1 = _normalize_builder_project_payload({"projectName": "Test Office", "projectType": "office-space"})
        self.assertEqual(p1.get("project_type"), "Office Space")

        # Payload sending 'property_type' instead of 'project_type'
        p2 = _normalize_builder_project_payload({"projectName": "Test Office 2", "property_type": "commercial-office"})
        self.assertEqual(p2.get("project_type"), "Office Space")

        # Payload sending 'category' with 'plotted-scheme'
        p3 = _normalize_builder_project_payload({"projectName": "Green Plots", "category": "plotted-scheme"})
        self.assertEqual(p3.get("project_type"), "Plotted Scheme")

        # Payload sending 'type' with 'warehousing-space'
        p4 = _normalize_builder_project_payload({"projectName": "Logistics Park", "type": "warehousing-space"})
        self.assertEqual(p4.get("project_type"), "Warehouse")

        # Payload sending 'shop'
        p5 = _normalize_builder_project_payload({"projectName": "City Retail Mall", "project_type": "retail-shop"})
        self.assertEqual(p5.get("project_type"), "Shop")

        # Payload sending 'mixed-use'
        p6 = _normalize_builder_project_payload({"projectName": "City Center Mixed", "project_type": "mixed-use"})
        self.assertEqual(p6.get("project_type"), "Mixed Use")

        # Payload sending 'township'
        p7 = _normalize_builder_project_payload({"projectName": "Mega City Township", "project_type": "township"})
        self.assertEqual(p7.get("project_type"), "Township")

    def test_all_project_types_filter_matching(self):
        """
        Verifies all 11 ProjectTypes match their respective buyer categories:
        Residential, Commercial, Mixed Use, Township, Apartment, Villa,
        Plotted Scheme, Office Space, Shop, Warehouse, Land.
        """
        from Builder.models import BuilderProject, ProjectType, ProjectStatus
        from decimal import Decimal

        types_to_create = [
            (ProjectType.COMMERCIAL, "Commercial Plaza Hub"),
            (ProjectType.SHOP, "Prime High Street Shops"),
            (ProjectType.WAREHOUSE, "Central Logistics Hub"),
            (ProjectType.PLOTTED_SCHEME, "Sunrise Plotted Enclave"),
            (ProjectType.VILLA, "Emerald Luxury Villas"),
            (ProjectType.MIXED, "Metro Central Mixed Use"),
            (ProjectType.TOWNSHIP, "Bhubaneswar Mega Township"),
            (ProjectType.LAND, "North Industrial Land Scheme"),
            (ProjectType.RESIDENTIAL, "Greenfield Residential Enclave"),
        ]

        created = {}
        for ptype, name in types_to_create:
            proj = BuilderProject.objects.create(
                builder=self.builder,
                project_name=name,
                project_type=ptype,
                project_status=ProjectStatus.UNDER_CONSTRUCTION,
                project_sell_type="New",
                city="Bhubaneswar",
                price=Decimal("5000000.00"),
                is_active=True,
                moderation_status="approved",
            )
            created[ptype] = proj

        # Commercial query matches Commercial, Shop, Warehouse, etc.
        resp = self.client.get("/api/builder/projects/public/?category=commercial")
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        c_ids = [p["project_id"] for p in results]
        self.assertIn(created[ProjectType.COMMERCIAL].project_id, c_ids)
        self.assertIn(created[ProjectType.SHOP].project_id, c_ids)
        self.assertIn(created[ProjectType.WAREHOUSE].project_id, c_ids)

        # Shop query matches Shop
        resp = self.client.get("/api/builder/projects/public/?category=shop")
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        s_ids = [p["project_id"] for p in results]
        self.assertIn(created[ProjectType.SHOP].project_id, s_ids)

        # Warehouse query matches Warehouse
        resp = self.client.get("/api/builder/projects/public/?category=warehouse")
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        w_ids = [p["project_id"] for p in results]
        self.assertIn(created[ProjectType.WAREHOUSE].project_id, w_ids)

        # Plotted Scheme query matches Plotted Scheme
        resp = self.client.get("/api/builder/projects/public/?category=plotted-scheme")
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        p_ids = [p["project_id"] for p in results]
        self.assertIn(created[ProjectType.PLOTTED_SCHEME].project_id, p_ids)

        # Villa query matches Villa
        resp = self.client.get("/api/builder/projects/public/?category=villas")
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        v_ids = [p["project_id"] for p in results]
        self.assertIn(created[ProjectType.VILLA].project_id, v_ids)

        # Mixed Use query matches Mixed Use
        resp = self.client.get("/api/builder/projects/public/?category=mixed-use")
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        m_ids = [p["project_id"] for p in results]
        self.assertIn(created[ProjectType.MIXED].project_id, m_ids)

        # Township query matches Township
        resp = self.client.get("/api/builder/projects/public/?category=township")
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        t_ids = [p["project_id"] for p in results]
        self.assertIn(created[ProjectType.TOWNSHIP].project_id, t_ids)

    def test_upcoming_project_shows_in_buy_side(self):
        """
        Verifies that an Upcoming project (project_status='Upcoming') appears:
        1. In regular Buy search (/api/listings/properties/public/?type=buy)
        2. In New Launch filter (/api/listings/properties/public/?category=new-launch&type=buy)
        3. Under status filter (/api/listings/properties/public/?project_status=Upcoming)
        4. In the Buyer portal projects endpoints (/api/buyer/projects/ and /api/builder/projects/public/)
        """
        from Builder.models import BuilderProject, ProjectType, ProjectStatus
        from decimal import Decimal

        upcoming_proj = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Future Horizon Eco Park",
            project_type=ProjectType.APARTMENT,
            project_status=ProjectStatus.UPCOMING,
            project_sell_type="New",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            price=Decimal("9500000.00"),
            min_price=Decimal("7000000.00"),
            max_price=Decimal("15000000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # 1. Buy search
        resp = self.client.get("/api/listings/properties/public/?type=buy")
        self.assertEqual(resp.status_code, 200)
        p_ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(upcoming_proj.project_id, p_ids)

        # 2. New Launch search
        resp = self.client.get("/api/listings/properties/public/?category=new-launch&type=buy")
        self.assertEqual(resp.status_code, 200)
        p_ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(upcoming_proj.project_id, p_ids)

        # 3. Status filter project_status=Upcoming
        resp = self.client.get("/api/listings/properties/public/?project_status=Upcoming")
        self.assertEqual(resp.status_code, 200)
        p_ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(upcoming_proj.project_id, p_ids)

        # 4. Status filter possession_status=Upcoming
        resp = self.client.get("/api/listings/properties/public/?possession_status=Upcoming")
        self.assertEqual(resp.status_code, 200)
        p_ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(upcoming_proj.project_id, p_ids)

        # 5. Buyer portal projects list
        resp = self.client.get("/api/buyer/projects/")
        self.assertEqual(resp.status_code, 200)
        results = resp.data if isinstance(resp.data, list) else resp.data.get("results", [])
        b_ids = [p["project_id"] for p in results]
        self.assertIn(upcoming_proj.project_id, b_ids)

    def test_villa_filter_excludes_non_villa_residential_and_apartment_projects(self):
        """
        Regression test: filtering by Villa must NOT mix in generic 'Residential'
        or 'Apartment' builder projects (e.g. 'E2E Heights ...') regardless of type.
        """
        from Builder.models import BuilderProject, ProjectType, ProjectStatus
        from Listings.models import PropertyListing
        from decimal import Decimal

        residential_proj = BuilderProject.objects.create(
            builder=self.builder,
            project_name="E2E Heights 1796887491975",
            project_type=ProjectType.RESIDENTIAL,
            project_status=ProjectStatus.UNDER_CONSTRUCTION,
            city="Bhubaneswar",
            locality="Patia",
            price=Decimal("8000000.00"),
            description="Luxury residential tower near villa enclave.",
            is_active=True,
            moderation_status="approved",
        )
        villa_proj = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Palm Grove Villas",
            project_type=ProjectType.VILLA,
            project_status=ProjectStatus.READY_TO_MOVE,
            city="Bhubaneswar",
            locality="Pahal",
            min_price=Decimal("12000000.00"),
            max_price=Decimal("18000000.00"),
            is_active=True,
            moderation_status="approved",
        )
        villa_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Independent 4BHK Villa",
            property_type="Villa",
            listing_type="Sale",
            city="Bhubaneswar",
            locality="Pahal",
            property_price=Decimal("14000000.00"),
            is_active=True,
            moderation_status="approved",
        )

        resp = self.client.get("/api/listings/properties/public/?property_type=Villa")
        self.assertEqual(resp.status_code, 200)
        ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(villa_listing.listing_id, ids)
        self.assertIn(villa_proj.project_id, ids)
        self.assertNotIn(residential_proj.project_id, ids)
        self.assertNotIn(self.project.project_id, ids)
        self.assertNotIn(self.prop_sale.listing_id, ids)

        # Builder projects public endpoint also excludes generic Residential for Villa query
        b_resp = self.client.get("/api/builder/projects/public/?property_type=Villa")
        self.assertEqual(b_resp.status_code, 200)
        b_results = b_resp.data if isinstance(b_resp.data, list) else b_resp.data.get("results", [])
        b_ids = [p["project_id"] for p in b_results]
        self.assertIn(villa_proj.project_id, b_ids)
        self.assertNotIn(residential_proj.project_id, b_ids)
        self.assertNotIn(self.project.project_id, b_ids)

    def test_budget_filtering_across_aliases_and_project_price_fields(self):
        """
        Validates budget filtering via price_min/price_max and min_price/max_price
        for both standalone listings and builder projects (including min_price=0 defaults).
        """
        from Builder.models import BuilderProject, ProjectType, ProjectStatus
        from Listings.models import PropertyListing
        from decimal import Decimal

        budget_villa = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Budget Villa Under 1Cr",
            property_type="Villa",
            listing_type="Sale",
            city="Bhubaneswar",
            locality="Pahal",
            property_price=Decimal("9000000.00"),
            is_active=True,
            moderation_status="approved",
        )
        expensive_villa = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Ultra Luxury Villa 3Cr",
            property_type="Villa",
            listing_type="Sale",
            city="Bhubaneswar",
            locality="Pahal",
            property_price=Decimal("30000000.00"),
            is_active=True,
            moderation_status="approved",
        )
        # Project with min_price=0 default and price=25000000 (2.5 Cr)
        expensive_proj = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Royal Villa Estate 2.5Cr",
            project_type=ProjectType.VILLA,
            project_status=ProjectStatus.READY_TO_MOVE,
            city="Bhubaneswar",
            locality="Pahal",
            price=Decimal("25000000.00"),
            is_active=True,
            moderation_status="approved",
        )
        affordable_proj = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Green Villa Homes 85L",
            project_type=ProjectType.VILLA,
            project_status=ProjectStatus.READY_TO_MOVE,
            city="Bhubaneswar",
            locality="Pahal",
            price=Decimal("8500000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # Filter Villa + max budget 1 Cr via min_price/max_price alias
        resp = self.client.get(
            "/api/listings/properties/public/?property_type=Villa&min_price=5000000&max_price=10000000"
        )
        self.assertEqual(resp.status_code, 200)
        ids = [r.get("listing_id") for r in resp.data.get("results", [])]
        self.assertIn(budget_villa.listing_id, ids)
        self.assertIn(affordable_proj.project_id, ids)
        self.assertNotIn(expensive_villa.listing_id, ids)
        self.assertNotIn(expensive_proj.project_id, ids)

        # Builder public endpoint respects price_min/price_max aliases too
        b_resp = self.client.get(
            "/api/builder/projects/public/?property_type=Villa&price_min=5000000&price_max=10000000"
        )
        self.assertEqual(b_resp.status_code, 200)
        b_results = b_resp.data if isinstance(b_resp.data, list) else b_resp.data.get("results", [])
        b_ids = [p["project_id"] for p in b_results]
        self.assertIn(affordable_proj.project_id, b_ids)
        self.assertNotIn(expensive_proj.project_id, b_ids)


class OwnerLockedPlanWorkflowTests(TestCase):
    """
    Tests for the updated Owner Listing Workflow:
    1. Owner submits listing with selected_plan_id.
    2. Admin approves the listing.
    3. Action section shows type 'MAKE_PAYMENT', locked selected plan, can_change_plan=False.
    4. GET /api/listings/properties/<id>/payment-page/ returns payment page with can_change_plan=False.
    5. Attempting to change plan in POST .../activate-plan/ is blocked with 400 Bad Request.
    6. Calling POST .../activate-plan/ without plan_id automatically uses the locked selected_plan.
    """

    def setUp(self):
        self.client = APIClient()
        from unittest.mock import patch
        from LoginAccess.models import Admin, VerificationStatus
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole

        self.owner = Admin.objects.create_user(
            name="Priyanka Mohanty",
            email="priyanka@example.com",
            mobile_number="9876543210",
            password="Password123!",
            role="OWNER",
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        self.admin = Admin.objects.create_user(
            name="Admin Super",
            email="admin_wf@citynest.in",
            mobile_number="9876543211",
            password="AdminPassword123!",
            role="ADMIN",
            is_active=True,
            is_admin=True,
        )

        self.plan_standard = SubscriptionPlan.objects.create(
            name="Standard 30-Day Pack",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("499.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=1,
            is_active=True,
            features=["Post 1 property", "30-day listing"],
        )

        self.plan_premium = SubscriptionPlan.objects.create(
            name="Premium 60-Day Pack",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("999.00"),
            duration_days=60,
            listing_duration_days=60,
            max_listings=1,
            is_active=True,
            features=["Post 1 property", "60-day listing", "Top boost"],
        )

        self.plan_free = SubscriptionPlan.objects.create(
            name="Free Trial Listing Plan",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("0.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=1,
            is_active=True,
            features=["Post 1 property", "30-day listing"],
        )

    def test_owner_listing_with_locked_plan_workflow(self):
        from unittest.mock import patch
        from LoginAccess.services import RazorpayClient
        from Listings.models import PropertyListing

        # 1. Owner submits property with selected_plan_id
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Sunny 2BHK Apartment in Patia",
            "listing_type": "Sale",
            "property_category": "Residential",
            "property_type": "Flat",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "price": "4500000",
            "selected_plan_id": self.plan_standard.id,
        }
        create_resp = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED, create_resp.data)
        listing_id = create_resp.data["listing_id"]

        # Check DB state
        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertEqual(listing.selected_plan_id, self.plan_standard.id)
        self.assertEqual(listing.moderation_status, "pending")
        self.assertTrue(listing.requires_payment)
        self.assertFalse(listing.is_active)
        self.assertEqual(listing.payment_status, "pending")
        self.assertEqual(create_resp.data["listing"]["payment_status"], "pending")

        # 2. Admin reviews and approves the listing
        self.client.force_authenticate(user=self.admin)
        mod_resp = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(mod_resp.status_code, status.HTTP_200_OK, mod_resp.data)
        listing.refresh_from_db()
        self.assertEqual(listing.moderation_status, "approved")
        self.assertFalse(listing.is_active)  # Still inactive until paid
        self.assertTrue(listing.requires_payment)
        self.assertEqual(listing.payment_status, "pending")
        self.assertEqual(mod_resp.data["listing"]["payment_status"], "pending")

        # 3. Owner views listing details and inspects action_section
        self.client.force_authenticate(user=self.owner)
        detail_resp = self.client.get(f"/api/listings/properties/{listing_id}/")
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        action_sec = detail_resp.data.get("action_section") or {}
        self.assertEqual(action_sec.get("type"), "MAKE_PAYMENT")
        self.assertEqual(action_sec.get("label"), "Make Payment to Go Live")
        self.assertFalse(action_sec.get("can_change_plan"))
        self.assertTrue(action_sec.get("can_activate_plan"))
        self.assertEqual(action_sec.get("amount_due"), 499.0)
        self.assertEqual(action_sec.get("selected_plan", {}).get("id"), self.plan_standard.id)

        # 4. Owner visits the dedicated payment page
        pay_page_resp = self.client.get(f"/api/listings/properties/{listing_id}/payment-page/")
        self.assertEqual(pay_page_resp.status_code, status.HTTP_200_OK, pay_page_resp.data)
        self.assertEqual(pay_page_resp.data["listing_id"], listing_id)
        self.assertFalse(pay_page_resp.data["can_change_plan"])
        self.assertTrue(pay_page_resp.data["can_activate_plan"])
        self.assertEqual(pay_page_resp.data["amount_due"], 499.0)
        self.assertEqual(pay_page_resp.data["selected_plan"]["id"], self.plan_standard.id)
        self.assertEqual(pay_page_resp.data["selected_plan"]["name"], self.plan_standard.name)

        # 5. Owner attempts to change the plan to premium in activate-plan (MUST BE BLOCKED)
        change_attempt = self.client.post(
            f"/api/listings/properties/{listing_id}/activate-plan/",
            {"plan_id": self.plan_premium.id},
            format="json",
        )
        self.assertEqual(change_attempt.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Changing the selected plan is not permitted", change_attempt.data["detail"])
        self.assertFalse(change_attempt.data["can_change_plan"])

        # 6. Owner calls activate-plan without passing plan_id (auto-uses selected_plan and creates Razorpay order)
        with patch.object(RazorpayClient, "create_order", return_value={"id": "order_mock_test_123"}):
            activate_resp = self.client.post(
                f"/api/listings/properties/{listing_id}/activate-plan/",
                {},
                format="json",
            )
            self.assertEqual(activate_resp.status_code, status.HTTP_200_OK, activate_resp.data)
            self.assertEqual(activate_resp.data["status"], "payment_required")
            self.assertEqual(activate_resp.data["razorpay_order_id"], "order_mock_test_123")
            self.assertEqual(activate_resp.data["plan"]["id"], self.plan_standard.id)
            self.assertEqual(activate_resp.data["plan"]["price"], 499.0)

    def test_free_plan_and_quota_auto_activated_on_admin_approval(self):
        """
        If listing is on a Free Plan (price == 0) or covered by an active pack quota,
        approving it automatically activates it and publishes it live (is_active=True).
        No payment is required!
        """
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole, UserSubscription, SubscriptionStatus
        from Listings.models import PropertyListing

        # 1. Create a Free Plan (price = 0)
        free_plan = SubscriptionPlan.objects.create(
            name="Free Trial Listing",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("0.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=1,
            is_active=True,
        )

        # Owner submits property selecting the Free Plan
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Free Cozy Studio in Saheed Nagar",
            "listing_type": "Rent",
            "property_category": "Residential",
            "property_type": "Flat",
            "city": "Bhubaneswar",
            "locality": "Saheed Nagar",
            "price": "12000",
            "selected_plan_id": free_plan.id,
        }
        resp = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        listing_id = resp.data["listing_id"]

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertFalse(listing.requires_payment)
        self.assertEqual(listing.payment_status, "not_required")
        self.assertFalse(listing.is_active)  # Pending review

        # Admin approves the listing
        self.client.force_authenticate(user=self.admin)
        mod_resp = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(mod_resp.status_code, status.HTTP_200_OK, mod_resp.data)

        # Verify that listing is now automatically LIVE and published!
        listing.refresh_from_db()
        self.assertEqual(listing.moderation_status, "approved")
        self.assertTrue(listing.is_active)
        self.assertFalse(listing.requires_payment)
        self.assertIsNotNone(listing.expires_at)

        # Owner views detail - action_section must be PUBLISHED (not pending payment)
        self.client.force_authenticate(user=self.owner)
        detail_resp = self.client.get(f"/api/listings/properties/{listing_id}/")
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        action_sec = detail_resp.data.get("action_section") or {}
        self.assertEqual(action_sec.get("type"), "PUBLISHED")
        self.assertEqual(action_sec.get("label"), "Live on Marketplace")

    def test_owner_with_existing_free_subscription_and_no_verified_tag_goes_live_on_approval(self):
        """
        User scenario: Owner already has an active Free subscription.
        Submits listing without verified tag (request_verified_tag=False).
        After Admin approves, listing must go live immediately (is_active=True),
        requires_payment=False, payment_status='not_required', not stuck in 'pending'.
        """
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Listings.models import PropertyListing

        # Owner has existing active free subscription
        sub = UserSubscription.objects.create(
            user=self.owner,
            plan=self.plan_free,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=30),
            status=SubscriptionStatus.ACTIVE,
        )

        # Owner submits listing without verified tag
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Direct Free Listing Without Tag",
            "listing_type": "Sale",
            "property_category": "Residential",
            "property_type": "Flat",
            "city": "Bhubaneswar",
            "locality": "Chandrasekharpur",
            "price": "3500000",
            "request_verified_tag": False,
            "selected_plan_id": self.plan_free.id,
        }
        res = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        listing_id = res.data["listing_id"]

        l = PropertyListing.objects.get(listing_id=listing_id)
        self.assertFalse(l.requires_payment)
        self.assertEqual(l.payment_status, "not_required")
        self.assertFalse(l.is_active)  # Inactive until admin approves

        # Admin approves the listing
        self.client.force_authenticate(user=self.admin)
        mod_res = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(mod_res.status_code, status.HTTP_200_OK, mod_res.data)

        # Listing MUST be active, payment_status 'not_required', requires_payment False
        l.refresh_from_db()
        self.assertTrue(l.is_active)
        self.assertFalse(l.requires_payment)
        self.assertEqual(l.payment_status, "not_required")
        self.assertEqual(l.moderation_status, "approved")
        self.assertIsNotNone(l.expires_at)

        # Response serializer checks
        listing_data = mod_res.data["listing"]
        self.assertTrue(listing_data["is_active"])
        self.assertFalse(listing_data["requires_payment"])
        self.assertEqual(listing_data["payment_status"], "not_required")
        self.assertEqual(listing_data["action_section"]["type"], "PUBLISHED")

    def test_owner_paid_plan_after_admin_approve_shows_pending_and_correct_payment_page_amount(self):
        """
        User scenario:
        1. Owner chooses a paid plan (Standard 30-Day Pack, ₹499) while listing.
        2. Owner also has an active starter free subscription in DB (auto-assigned).
        3. Admin approves the listing.
        4. Listing must NOT be auto-activated:
           - moderation_status == 'approved'
           - is_active == False
           - requires_payment == True
           - payment_status == 'pending' (NOT 'not_required'!)
        5. GET /api/listings/properties/<id>/payment-page/ must return:
           - amount_due == 499.0 (NOT 0.0!)
           - payment_status == 'pending'
           - requires_payment == True
           - is_active == False
           - already_paid != True
        """
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Listings.models import PropertyListing

        # Ensure owner has an active starter free subscription in DB
        UserSubscription.objects.create(
            user=self.owner,
            plan=self.plan_free,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=30),
            status=SubscriptionStatus.ACTIVE,
        )

        # 1. Owner submits property with paid plan
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Lakeview 3BHK Penthouse",
            "listing_type": "Sale",
            "property_category": "Residential",
            "property_type": "Flat",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "price": "8500000",
            "selected_plan_id": self.plan_standard.id,
        }
        create_resp = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED, create_resp.data)
        listing_id = create_resp.data["listing_id"]

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertEqual(listing.moderation_status, "pending")
        self.assertTrue(listing.requires_payment)
        self.assertEqual(listing.payment_status, "pending")
        self.assertFalse(listing.is_active)

        # 2. Admin approves the listing
        self.client.force_authenticate(user=self.admin)
        mod_resp = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(mod_resp.status_code, status.HTTP_200_OK, mod_resp.data)

        # Listing must remain pending payment and inactive
        listing.refresh_from_db()
        self.assertEqual(listing.moderation_status, "approved")
        self.assertFalse(listing.is_active)
        self.assertTrue(listing.requires_payment)
        self.assertEqual(listing.payment_status, "pending")

        # Response payload check
        mod_listing = mod_resp.data["listing"]
        self.assertFalse(mod_listing["is_active"])
        self.assertTrue(mod_listing["requires_payment"])
        self.assertEqual(mod_listing["payment_status"], "pending")
        self.assertEqual(mod_listing["action_section"]["type"], "MAKE_PAYMENT")
        self.assertEqual(mod_listing["action_section"]["amount_due"], 499.0)

        # 3. Owner accesses payment page: amount_due must be 499.0, NOT 0.0
        self.client.force_authenticate(user=self.owner)
        pay_page_resp = self.client.get(f"/api/listings/properties/{listing_id}/payment-page/")
        self.assertEqual(pay_page_resp.status_code, status.HTTP_200_OK, pay_page_resp.data)
        self.assertEqual(pay_page_resp.data["amount_due"], 499.0)
        self.assertEqual(pay_page_resp.data["payment_status"], "pending")
        self.assertTrue(pay_page_resp.data["requires_payment"])
        self.assertFalse(pay_page_resp.data["is_active"])
        self.assertFalse(pay_page_resp.data.get("already_paid", False))
        self.assertTrue(pay_page_resp.data["can_activate_plan"])

    def test_admin_override_price_below_one_rupee_rejected(self):
        """
        Admin override price between 0.00 and 1.00 (e.g. 0.50) must be rejected with 400,
        because Razorpay gateway minimum transaction amount is 1.00 INR.
        """
        from Listings.models import PropertyListing
        listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Test Unit for Override Validation",
            property_type="Flat",
            listing_type="Sale",
            city="Bhubaneswar",
            property_price=4000000,
            selected_plan=self.plan_standard,
            moderation_status="pending",
            requires_payment=True,
            payment_status="pending",
        )
        self.client.force_authenticate(user=self.admin)
        res = self.client.patch(
            f"/api/listings/admin/properties/{listing.listing_id}/status/",
            {"action": "APPROVE", "override_price": "0.50"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("1.00 INR", str(res.data))

    def test_fulfill_service_only_activates_targeted_listing(self):
        """
        When owner has multiple approved pending listings, paying for Listing A
        must ONLY activate Listing A, leaving Listing B in pending payment state.
        """
        from Listings.models import PropertyListing
        from Payments.models import PaymentTransaction, PaymentPurpose, PaymentStatus
        from Payments.signals import fulfill_service

        l1 = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Listing 1 Target",
            property_type="Flat",
            listing_type="Sale",
            city="Bhubaneswar",
            property_price=4000000,
            selected_plan=self.plan_standard,
            moderation_status="approved",
            requires_payment=True,
            payment_status="pending",
            is_active=False,
        )
        l2 = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Listing 2 Other",
            property_type="Flat",
            listing_type="Sale",
            city="Bhubaneswar",
            property_price=5000000,
            selected_plan=self.plan_standard,
            moderation_status="approved",
            requires_payment=True,
            payment_status="pending",
            is_active=False,
        )

        txn = PaymentTransaction.objects.create(
            user=self.owner,
            purpose=PaymentPurpose.SUBSCRIPTION,
            reference_id=f"LST_{l1.listing_id}_{self.plan_standard.id}",
            amount=self.plan_standard.price,
            total_amount=self.plan_standard.price,
            status=PaymentStatus.SUCCESS,
            gateway_order_id="order_target_test_123",
            gateway_payment_id="pay_target_test_123",
        )
        fulfill_service(txn)

        l1.refresh_from_db()
        l2.refresh_from_db()

        # Listing 1 must be active and paid
        self.assertTrue(l1.is_active)
        self.assertEqual(l1.payment_status, "paid")
        self.assertFalse(l1.requires_payment)

        # Listing 2 must remain pending and NOT activated for free!
        self.assertFalse(l2.is_active)
        self.assertEqual(l2.payment_status, "pending")
        self.assertTrue(l2.requires_payment)

    def test_admin_plan_and_price_override_workflow(self):
        """
        Tests the Admin Plan & Price Override functionality:
        1. Owner submits listing with Standard Plan (₹499).
        2. Admin approves with override_price='299.00' and override_reason='Negotiated deal'.
        3. Payment page displays original_plan crossed out, payable_plan at ₹299, discount info.
        4. activate-plan generates Razorpay order for the exact override amount (29900 paise).
        """
        from unittest.mock import patch
        from LoginAccess.services import RazorpayClient
        from Listings.models import PropertyListing

        # 1. Owner submits property with Standard Plan (₹499)
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Modern 3BHK Duplex in Khandagiri",
            "listing_type": "Sale",
            "property_category": "Residential",
            "property_type": "House",
            "city": "Bhubaneswar",
            "locality": "Khandagiri",
            "price": "7500000",
            "selected_plan_id": self.plan_standard.id,
        }
        create_resp = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED, create_resp.data)
        listing_id = create_resp.data["listing_id"]

        # 2. Admin reviews and approves WITH PRICE OVERRIDE
        self.client.force_authenticate(user=self.admin)
        mod_resp = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {
                "action": "APPROVE",
                "override_price": "299.00",
                "override_reason": "Telesales negotiated special offer",
            },
            format="json",
        )
        self.assertEqual(mod_resp.status_code, status.HTTP_200_OK, mod_resp.data)

        # Verify DB state has override fields
        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertTrue(listing.is_plan_overridden)
        self.assertEqual(listing.override_price, Decimal("299.00"))
        self.assertEqual(listing.override_reason, "Telesales negotiated special offer")
        self.assertEqual(listing.moderation_status, "approved")

        # 3. Owner views payment page
        self.client.force_authenticate(user=self.owner)
        pay_page_resp = self.client.get(f"/api/listings/properties/{listing_id}/payment-page/")
        self.assertEqual(pay_page_resp.status_code, status.HTTP_200_OK, pay_page_resp.data)

        data = pay_page_resp.data
        self.assertTrue(data["has_override"])
        self.assertTrue(data["is_plan_overridden"])
        self.assertEqual(data["amount_due"], 299.0)
        self.assertEqual(data["discount_amount"], 200.0)
        self.assertAlmostEqual(data["discount_percentage"], 40.1, places=1)
        self.assertEqual(data["override_reason"], "Telesales negotiated special offer")

        # Original plan is crossed out
        self.assertEqual(data["original_plan"]["price"], 499.0)
        self.assertTrue(data["original_plan"]["is_crossed_out"])

        # Payable plan is highlighted
        self.assertEqual(data["payable_plan"]["price"], 299.0)
        self.assertTrue(data["payable_plan"]["is_override"])
        self.assertFalse(data["payable_plan"]["is_crossed_out"])

        # 4. Owner activates plan (Razorpay order generated for 29900 paise = ₹299.00)
        with patch.object(RazorpayClient, "create_order", return_value={"id": "order_override_mock_999"}):
            activate_resp = self.client.post(
                f"/api/listings/properties/{listing_id}/activate-plan/",
                {},
                format="json",
            )
            self.assertEqual(activate_resp.status_code, status.HTTP_200_OK, activate_resp.data)
            self.assertEqual(activate_resp.data["status"], "payment_required")
            self.assertEqual(activate_resp.data["amount"], 29900)  # Exactly ₹299.00 in paise
            self.assertEqual(activate_resp.data["plan_price"], 299.0)
            self.assertTrue(activate_resp.data["has_override"])

    def test_unselected_plan_does_not_auto_activate_as_free_on_admin_approval(self):
        """Listing created without any plan selection does NOT auto-activate as free when admin approves."""
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Property Without Plan",
            "property_type": "Apartment",
            "listing_type": "Sell",
            "property_price": 5000000,
            "city": "Bhubaneswar",
            "locality": "Patia",
        }
        create_resp = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED, create_resp.data)
        listing_id = create_resp.data["listing_id"]

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertIsNone(listing.selected_plan)
        self.assertTrue(listing.requires_payment)

        # Admin approves without assigning an override plan
        self.client.force_authenticate(user=self.admin)
        mod_resp = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(mod_resp.status_code, status.HTTP_200_OK, mod_resp.data)

        # Verify listing does NOT auto-activate as free
        listing.refresh_from_db()
        self.assertFalse(listing.is_active)
        self.assertTrue(listing.requires_payment)
        self.assertEqual(listing.payment_status, "pending")

    def test_verify_plan_payment_records_override_price(self):
        """Verify payment correctly records the discounted override price in selected_plan_price."""
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Override Pricing Verification Property",
            "property_type": "Apartment",
            "listing_type": "Sell",
            "property_price": 6500000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_standard.id,
        }
        create_resp = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED, create_resp.data)
        listing_id = create_resp.data["listing_id"]

        # Admin approves with override price = ₹299.00 (from ₹499.00)
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {
                "moderation_status": "approved",
                "override_price": "299.00",
                "override_reason": "Agreed discount",
            },
            format="json",
        )

        # Owner verifies payment
        self.client.force_authenticate(user=self.owner)
        from unittest.mock import patch
        from LoginAccess.services import RazorpayClient
        with patch.object(RazorpayClient, "verify_signature", return_value=True):
            verify_resp = self.client.post(
                f"/api/listings/properties/{listing_id}/verify-plan-payment/",
                {
                    "razorpay_order_id": "order_mock_test_123",
                    "razorpay_payment_id": "pay_mock_test_456",
                    "razorpay_signature": "sig_mock_test_789",
                },
                format="json",
            )
            self.assertEqual(verify_resp.status_code, status.HTTP_200_OK, verify_resp.data)

        listing = PropertyListing.objects.get(listing_id=listing_id)
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.payment_status, "paid")
        self.assertEqual(listing.selected_plan_price, Decimal("299.00"))  # Must be override price, not 499!

    def test_free_trial_one_time_limit_enforced_on_admin_approval(self):
        """First free trial auto-activates and creates UserSubscription; second free trial is rejected."""
        self.client.force_authenticate(user=self.owner)
        payload1 = {
            "listing_title": "Free Listing 1",
            "property_type": "Apartment",
            "listing_type": "Rent",
            "property_price": 15000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_free.id,
        }
        res1 = self.client.post("/api/listings/properties/", payload1, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        listing1_id = res1.data["listing_id"]

        # Admin approves first listing -> Auto-activates and creates UserSubscription
        self.client.force_authenticate(user=self.admin)
        mod1 = self.client.patch(
            f"/api/listings/admin/properties/{listing1_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(mod1.status_code, status.HTTP_200_OK)
        l1 = PropertyListing.objects.get(listing_id=listing1_id)
        self.assertTrue(l1.is_active)
        self.assertFalse(l1.requires_payment)
        self.assertIsNotNone(l1.user_subscription)

        # Owner tries to post a second listing under Free Plan
        self.client.force_authenticate(user=self.owner)
        payload2 = {
            "listing_title": "Free Listing 2 (Duplicate Free Trial Attempt)",
            "property_type": "Apartment",
            "listing_type": "Rent",
            "property_price": 18000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_free.id,
        }
        res2 = self.client.post("/api/listings/properties/", payload2, format="json")
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        listing2_id = res2.data["listing_id"]

        # Admin approves second listing -> Must NOT auto-activate because free trial is already used!
        self.client.force_authenticate(user=self.admin)
        mod2 = self.client.patch(
            f"/api/listings/admin/properties/{listing2_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )
        self.assertEqual(mod2.status_code, status.HTTP_200_OK)
        l2 = PropertyListing.objects.get(listing_id=listing2_id)
        self.assertFalse(l2.is_active)
        self.assertTrue(l2.requires_payment)
        self.assertEqual(l2.payment_status, "pending")

    def test_admin_override_negative_price_rejected(self):
        """Admin entering negative override price is rejected with HTTP 400."""
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Negative Price Test Property",
            "property_type": "Apartment",
            "listing_type": "Sell",
            "property_price": 4000000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_standard.id,
        }
        res = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        listing_id = res.data["listing_id"]

        # Admin tries to pass negative override price
        self.client.force_authenticate(user=self.admin)
        mod_res = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {
                "moderation_status": "approved",
                "override_price": "-100.00",
            },
            format="json",
        )
        self.assertEqual(mod_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("override_price", mod_res.data)

    def test_already_paid_listing_blocks_duplicate_payment(self):
        """Once listing is paid and live, payment-page and activate-plan return already_paid=True."""
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Already Paid Test Property",
            "property_type": "Apartment",
            "listing_type": "Sell",
            "property_price": 4500000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_standard.id,
        }
        res = self.client.post("/api/listings/properties/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        listing_id = res.data["listing_id"]

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )

        # Mark paid
        from Listings.models import PropertyListing
        listing = PropertyListing.objects.get(listing_id=listing_id)
        listing.payment_status = "paid"
        listing.requires_payment = False
        listing.is_active = True
        listing.save()

        # Owner visits payment page
        self.client.force_authenticate(user=self.owner)
        pay_page_res = self.client.get(f"/api/listings/properties/{listing_id}/payment-page/")
        self.assertEqual(pay_page_res.status_code, status.HTTP_200_OK)
        self.assertTrue(pay_page_res.data.get("already_paid"))
        self.assertEqual(pay_page_res.data.get("amount_due"), 0.0)

        # Owner attempts to activate plan again
        act_res = self.client.post(f"/api/listings/properties/{listing_id}/activate-plan/", {}, format="json")
        self.assertEqual(act_res.status_code, status.HTTP_200_OK)
        self.assertTrue(act_res.data.get("already_paid"))
        self.assertEqual(act_res.data.get("status"), "already_active")

    def test_payment_transaction_ledger_flow_and_idempotency(self):
        """PaymentTransaction created on activate-plan and fulfilled on verify-plan-payment without duplicate subscriptions."""
        from unittest.mock import patch
        from LoginAccess.services import RazorpayClient
        from Payments.models import PaymentTransaction, PaymentStatus
        from Subscriptions.models import UserSubscription
        from Listings.models import PropertyListing

        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Ledger Flow Property",
            "property_type": "Apartment",
            "listing_type": "Sell",
            "property_price": 5500000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_standard.id,
        }
        res = self.client.post("/api/listings/properties/", payload, format="json")
        listing_id = res.data["listing_id"]

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )

        # Owner calls activate-plan
        self.client.force_authenticate(user=self.owner)
        order_id = "order_ledger_flow_999"
        with patch.object(RazorpayClient, "create_order", return_value={"id": order_id}):
            act_res = self.client.post(f"/api/listings/properties/{listing_id}/activate-plan/", {}, format="json")
            self.assertEqual(act_res.status_code, status.HTTP_200_OK)

        # Verify PaymentTransaction exists in PENDING status
        txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.status, PaymentStatus.PENDING)
        self.assertEqual(txn.amount, Decimal("499.00"))

        # Owner calls verify-plan-payment
        with patch.object(RazorpayClient, "verify_signature", return_value=True):
            verify_res = self.client.post(
                f"/api/listings/properties/{listing_id}/verify-plan-payment/",
                {
                    "razorpay_order_id": order_id,
                    "razorpay_payment_id": "pay_ledger_flow_888",
                    "razorpay_signature": "sig_valid_123",
                },
                format="json",
            )
            self.assertEqual(verify_res.status_code, status.HTTP_200_OK)

        # Verify PaymentTransaction is now SUCCESS and fulfilled
        txn.refresh_from_db()
        self.assertEqual(txn.status, PaymentStatus.SUCCESS)
        self.assertTrue(txn.is_fulfilled)
        self.assertEqual(txn.gateway_payment_id, "pay_ledger_flow_888")

        # Verify UserSubscription count for this order_id is exactly 1
        subs_count = UserSubscription.objects.filter(razorpay_order_id=order_id).count()
        self.assertEqual(subs_count, 1)

        # Call verify-plan-payment again with same order (idempotency check)
        with patch.object(RazorpayClient, "verify_signature", return_value=True):
            verify_res2 = self.client.post(
                f"/api/listings/properties/{listing_id}/verify-plan-payment/",
                {
                    "razorpay_order_id": order_id,
                    "razorpay_payment_id": "pay_ledger_flow_888",
                    "razorpay_signature": "sig_valid_123",
                },
                format="json",
            )
            self.assertEqual(verify_res2.status_code, status.HTTP_200_OK)

        # Verify UserSubscription was NOT duplicated
        subs_count2 = UserSubscription.objects.filter(razorpay_order_id=order_id).count()
        self.assertEqual(subs_count2, 1)

    def test_admin_cannot_override_already_paid_listing(self):
        """Admin is forbidden from modifying plan/price override once listing is already paid."""
        from Listings.models import PropertyListing

        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Paid Listing Override Guard",
            "property_type": "Apartment",
            "listing_type": "Sell",
            "property_price": 7000000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_standard.id,
        }
        res = self.client.post("/api/listings/properties/", payload, format="json")
        listing_id = res.data["listing_id"]

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )

        # Mark paid
        listing = PropertyListing.objects.get(listing_id=listing_id)
        listing.payment_status = "paid"
        listing.save()

        # Admin attempts to apply price override to paid listing
        override_res = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"override_price": "199.00"},
            format="json",
        )
        self.assertEqual(override_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been paid", override_res.data["detail"])

    def test_admin_cannot_assign_targeted_custom_plan_of_different_user(self):
        """Admin cannot assign another user's personalized custom plan to a listing."""
        from LoginAccess.models import Admin, VerificationStatus
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole

        other_owner = Admin.objects.create_user(
            name="Different Owner",
            email="other_owner@citynest.in",
            mobile_number="9876543999",
            password="Password123!",
            role="OWNER",
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        custom_plan_other = SubscriptionPlan.objects.create(
            name="Exclusive VIP Plan For Other Owner",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("199.00"),
            duration_days=60,
            is_custom=True,
            target_user=other_owner,
            is_active=True,
        )

        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Targeted Plan Guard Property",
            "property_type": "Apartment",
            "listing_type": "Sell",
            "property_price": 5000000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_standard.id,
        }
        res = self.client.post("/api/listings/properties/", payload, format="json")
        listing_id = res.data["listing_id"]

        # Admin attempts to assign custom_plan_other to this owner's listing
        self.client.force_authenticate(user=self.admin)
        mod_res = self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {
                "moderation_status": "approved",
                "override_plan_id": custom_plan_other.id,
            },
            format="json",
        )
        self.assertEqual(mod_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("designated for a different user", mod_res.data["detail"])

    def test_admin_fee_waiver_succeeds_even_if_free_trial_already_claimed(self):
        """Admin discretionary ₹0 fee waiver bypasses self-serve free trial restriction."""
        from Listings.models import PropertyListing

        # Owner claims first free trial
        self.client.force_authenticate(user=self.owner)
        res1 = self.client.post(
            "/api/listings/properties/",
            {
                "listing_title": "First Free Property",
                "property_type": "Apartment",
                "listing_type": "Rent",
                "property_price": 10000,
                "city": "Bhubaneswar",
                "locality": "Patia",
                "selected_plan_id": self.plan_free.id,
            },
            format="json",
        )
        listing1_id = res1.data["listing_id"]

        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/listings/admin/properties/{listing1_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )

        # Owner posts second listing with standard plan
        self.client.force_authenticate(user=self.owner)
        res2 = self.client.post(
            "/api/listings/properties/",
            {
                "listing_title": "Second Property with Admin Fee Waiver",
                "property_type": "Apartment",
                "listing_type": "Sell",
                "property_price": 6000000,
                "city": "Bhubaneswar",
                "locality": "Patia",
                "selected_plan_id": self.plan_standard.id,
            },
            format="json",
        )
        listing2_id = res2.data["listing_id"]

        # Admin grants discretionary fee waiver (override_price = 0.00)
        self.client.force_authenticate(user=self.admin)
        mod_res2 = self.client.patch(
            f"/api/listings/admin/properties/{listing2_id}/status/",
            {
                "moderation_status": "approved",
                "override_price": "0.00",
                "override_reason": "VIP client promo - 100% waiver by Director",
            },
            format="json",
        )
        self.assertEqual(mod_res2.status_code, status.HTTP_200_OK)

        l2 = PropertyListing.objects.get(listing_id=listing2_id)
        self.assertTrue(l2.is_active)
        self.assertFalse(l2.requires_payment)
        self.assertEqual(l2.payment_status, "not_required")
        self.assertTrue(l2.is_plan_overridden)

    def test_listing_renewal_clears_override_state(self):
        """Listing renewal clears is_plan_overridden, override_plan, override_price."""
        from Listings.models import PropertyListing
        from unittest.mock import patch
        from LoginAccess.services import RazorpayClient

        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            "/api/listings/properties/",
            {
                "listing_title": "Renewal Clear Override Property",
                "property_type": "Apartment",
                "listing_type": "Sell",
                "property_price": 5000000,
                "city": "Bhubaneswar",
                "locality": "Patia",
                "selected_plan_id": self.plan_standard.id,
            },
            format="json",
        )
        listing_id = res.data["listing_id"]

        # Admin approves with override price
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {
                "moderation_status": "approved",
                "override_price": "299.00",
                "override_reason": "First month promo",
            },
            format="json",
        )

        listing = PropertyListing.objects.get(listing_id=listing_id)
        listing.payment_status = "paid"
        listing.requires_payment = False
        listing.is_active = True
        listing.save()

        # Verify override is set
        self.assertTrue(listing.is_plan_overridden)
        self.assertEqual(listing.override_price, Decimal("299.00"))

        # Admin (or owner at expiry) initiates renewal
        self.client.force_authenticate(user=self.admin)
        with patch.object(RazorpayClient, "verify_signature", return_value=True):
            renew_verify_res = self.client.post(
                f"/api/listings/properties/{listing_id}/verify-renewal/",
                {
                    "razorpay_order_id": "order_renew_clear_777",
                    "razorpay_payment_id": "pay_renew_clear_888",
                    "razorpay_signature": "sig_renew_valid",
                    "plan_id": self.plan_standard.id,
                },
                format="json",
            )
            self.assertEqual(renew_verify_res.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertFalse(listing.is_plan_overridden)
        self.assertIsNone(listing.override_plan)
        self.assertIsNone(listing.override_price)
        self.assertEqual(listing.override_reason, "")

    def test_payment_page_with_attached_media_files(self):
        """Visiting payment page with PropertyMedia attached returns 200 without AttributeError."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from Listings.models import PropertyListing, PropertyMedia

        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Media Attached Property",
            "property_type": "Apartment",
            "listing_type": "Sell",
            "property_price": 5000000,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.plan_standard.id,
        }
        res = self.client.post("/api/listings/properties/", payload, format="json")
        listing_id = res.data["listing_id"]
        listing = PropertyListing.objects.get(listing_id=listing_id)

        # Attach test PropertyMedia
        dummy_img = SimpleUploadedFile("test_pic.jpg", b"\x47\x49\x46\x38\x39\x61", content_type="image/jpeg")
        PropertyMedia.objects.create(listing=listing, image=dummy_img)

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/listings/admin/properties/{listing_id}/status/",
            {"moderation_status": "approved"},
            format="json",
        )

        # Owner visits /api/listings/properties/<id>/payment-page/
        self.client.force_authenticate(user=self.owner)
        resp1 = self.client.get(f"/api/listings/properties/{listing_id}/payment-page/")
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)
        self.assertIn("test_pic", resp1.data.get("cover_image", ""))

        # Owner visits /api/owner/properties/<id>/payment-page/
        resp2 = self.client.get(f"/api/owner/properties/{listing_id}/payment-page/")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertIn("test_pic", resp2.data.get("cover_image", ""))


class PropertyRequestLockedPlanWorkflowTests(TestCase):
    """
    Tests for Advertise with Us (PropertyRequest) Locked Plan & Override Workflow:
    1. Owner submits ad request with selected_plan_id.
    2. Admin moderates and approves request with optional override_price, override_plan_id, and override_reason.
    3. Cross-user custom plan security: blocks applying another user's targeted custom plan.
    4. Dedicated payment page returns can_change_plan=False, crossed-out original plan, highlighted payable override plan, and savings metrics.
    5. Owner blocked from changing plan during select-plan/checkout.
    6. Select-plan charges exact override amount, generates Razorpay order, and creates pending PaymentTransaction with PaymentPurpose.BANNER_AD.
    7. Payment verification fulfills PaymentTransaction with SUCCESS and marks ad request as paid.
    8. Idempotency guard: payment-page and select-plan return already_paid=True when request is already paid.
    9. Admin blocked from overriding already-paid ad requests.
    10. Admin discretionary ₹0 fee waiver bypasses payment and auto-activates/confirms calendar slots.
    """

    def setUp(self):
        self.client = APIClient()
        from LoginAccess.models import Admin, VerificationStatus
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole

        self.owner = Admin.objects.create_user(
            name="Ad Submitter",
            email="ad_owner@example.com",
            mobile_number="9876543220",
            password="Password123!",
            role="OWNER",
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        self.other_user = Admin.objects.create_user(
            name="Other User",
            email="other_ad_user@example.com",
            mobile_number="9876543221",
            password="Password123!",
            role="OWNER",
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        self.admin = Admin.objects.create_user(
            name="Admin Ad Moderator",
            email="admin_ad@citynest.in",
            mobile_number="9876543222",
            password="AdminPassword123!",
            role="ADMIN",
            is_active=True,
            is_admin=True,
        )

        self.ad_plan_standard = SubscriptionPlan.objects.create(
            name="Standard Ad Package (30 Days)",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("4999.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=1,
            is_active=True,
            features=["Homepage Hero Banner", "30-Day Visibility"],
        )

        self.ad_plan_premium = SubscriptionPlan.objects.create(
            name="Premium Ad Package (60 Days)",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("8999.00"),
            duration_days=60,
            listing_duration_days=60,
            max_listings=1,
            is_active=True,
            features=["Homepage & Category Banner", "60-Day Visibility"],
        )

        self.targeted_plan_other = SubscriptionPlan.objects.create(
            name="Targeted Plan For Other User",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("1999.00"),
            duration_days=30,
            is_custom=True,
            target_user=self.other_user,
            is_active=True,
        )

    def _create_ad_request(self, selected_plan=None):
        from Listings.models import PropertyRequest, PropertyRequestStatus
        plan = selected_plan or self.ad_plan_standard
        return PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Premium Villa Ad Campaign",
            post_type="New Project",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.PENDING,
            plan=plan,
            plan_name=plan.name,
            plan_price=plan.price,
            amount_requested=plan.price,
            requires_payment=True,
        )

    def test_ad_request_submission_with_selected_plan_id(self):
        from Listings.models import PropertyRequest
        self.client.force_authenticate(user=self.owner)
        payload = {
            "title": "Commercial Tech Park Ad",
            "post_type": "New Project",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.ad_plan_standard.id,
            "agree_to_terms": True,
        }
        res = self.client.post("/api/listings/property-requests/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        req_id = res.data.get("request_id") or res.data.get("data", {}).get("request_id")
        req = PropertyRequest.objects.get(request_id=req_id)
        self.assertEqual(req.plan, self.ad_plan_standard)
        self.assertEqual(req.plan_price, Decimal("4999.00"))
        self.assertEqual(req.amount_requested, Decimal("4999.00"))
        self.assertTrue(req.requires_payment)

        # Verify serializer exposes selected_plan
        req_data = res.data.get("data") or res.data
        self.assertIn("selected_plan", req_data)
        self.assertEqual(req_data["selected_plan"]["id"], self.ad_plan_standard.id)
        self.assertEqual(req_data["selected_plan"]["price"], 4999.0)

    def test_admin_approves_with_price_override_and_reason(self):
        req = self._create_ad_request()

        self.client.force_authenticate(user=self.admin)
        mod_res = self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {
                "action": "APPROVE",
                "override_price": "2999.00",
                "override_reason": "Offline phone deal with marketing manager",
            },
            format="json",
        )
        self.assertEqual(mod_res.status_code, status.HTTP_200_OK, mod_res.data)
        req.refresh_from_db()
        self.assertEqual(req.status, "approved")
        self.assertTrue(req.is_plan_overridden)
        self.assertEqual(req.override_price, Decimal("2999.00"))
        self.assertEqual(req.override_reason, "Offline phone deal with marketing manager")

        # Check detail representation exposes override and savings metrics
        self.client.force_authenticate(user=self.owner)
        detail_res = self.client.get(f"/api/listings/property-requests/{req.request_id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertTrue(detail_res.data.get("has_override"))
        self.assertEqual(detail_res.data.get("override_price"), 2999.0)
        self.assertEqual(detail_res.data.get("payable_price"), 2999.0)
        self.assertEqual(detail_res.data.get("discount_amount"), 2000.0)
        self.assertEqual(detail_res.data.get("discount_percentage"), 40.0)

    def test_payment_page_shows_locked_plan_and_crossed_out_original(self):
        req = self._create_ad_request()

        # Admin approves with override
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {
                "action": "APPROVE",
                "override_price": "2999.00",
                "override_reason": "Offline corporate deal",
            },
            format="json",
        )

        # Owner visits payment page
        self.client.force_authenticate(user=self.owner)
        pay_res = self.client.get(f"/api/listings/property-requests/{req.request_id}/payment-page/")
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK, pay_res.data)
        self.assertFalse(pay_res.data["can_change_plan"])
        self.assertFalse(pay_res.data["canChangePlan"])
        self.assertTrue(pay_res.data["has_override"])
        self.assertEqual(pay_res.data["amount_due"], 2999.0)
        self.assertEqual(pay_res.data["discount_amount"], 2000.0)
        self.assertEqual(pay_res.data["override_reason"], "Offline corporate deal")

        # Original plan should be crossed out
        orig_plan = pay_res.data.get("original_plan")
        self.assertIsNotNone(orig_plan)
        self.assertEqual(orig_plan["price"], 4999.0)
        self.assertTrue(orig_plan["is_crossed_out"])

        # Payable plan should be active override
        pay_plan = pay_res.data.get("payable_plan")
        self.assertIsNotNone(pay_plan)
        self.assertEqual(pay_plan["price"], 2999.0)
        self.assertTrue(pay_plan["is_override"])
        self.assertFalse(pay_plan["is_crossed_out"])

    def test_owner_blocked_from_changing_plan_during_checkout(self):
        req = self._create_ad_request()

        # Admin approves with override
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_price": "2999.00"},
            format="json",
        )

        # Owner tries to change plan to premium on select-plan
        self.client.force_authenticate(user=self.owner)
        change_res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/select-plan/",
            {"plan_id": self.ad_plan_premium.id},
            format="json",
        )
        self.assertEqual(change_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Changing the selected advertisement plan is not permitted", change_res.data.get("detail", ""))
        self.assertFalse(change_res.data.get("can_change_plan"))

    def test_checkout_and_verify_payment_workflow(self):
        from Payments.models import PaymentTransaction, PaymentStatus, PaymentPurpose
        import hmac, hashlib
        from django.conf import settings

        req = self._create_ad_request()

        # Admin approves with override price ₹2999
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_price": "2999.00", "override_reason": "Special discount"},
            format="json",
        )

        # Owner calls select-plan (without plan_id - auto resolves approved plan)
        self.client.force_authenticate(user=self.owner)
        select_res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/select-plan/",
            {},
            format="json",
        )
        self.assertEqual(select_res.status_code, status.HTTP_200_OK, select_res.data)
        self.assertEqual(select_res.data["amount"], 2999.0)
        self.assertEqual(select_res.data["amount_paise"], 299900)
        self.assertTrue(select_res.data["has_override"])
        order_id = select_res.data["order_id"]
        self.assertTrue(bool(order_id))

        # Check pending PaymentTransaction ledger entry
        txn = PaymentTransaction.objects.filter(reference_id=req.request_id, status=PaymentStatus.PENDING).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.amount, Decimal("2999.00"))
        self.assertEqual(txn.total_amount, Decimal("2999.00"))
        self.assertEqual(txn.purpose, PaymentPurpose.BANNER_AD)

        # Owner completes payment verification
        payment_id = "pay_adv_test_456"
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "Cp2cMaMQbfpWpUt1nHWHTt4v"
        signature = hmac.new(key_secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

        verify_res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/verify-payment/",
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
            },
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK, verify_res.data)

        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertFalse(req.requires_payment)
        self.assertEqual(req.amount_paid, Decimal("2999.00"))
        self.assertEqual(req.plan_price, Decimal("2999.00"))

        # Verify PaymentTransaction in ledger is fulfilled
        txn.refresh_from_db()
        self.assertEqual(txn.status, PaymentStatus.SUCCESS)
        self.assertTrue(txn.is_fulfilled)
        self.assertEqual(txn.amount, Decimal("2999.00"))
        self.assertEqual(txn.gateway_payment_id, payment_id)

    def test_already_paid_idempotency_guard(self):
        req = self._create_ad_request()
        req.status = "approved"
        req.payment_status = "paid"
        req.requires_payment = False
        req.amount_paid = Decimal("2999.00")
        req.save()

        self.client.force_authenticate(user=self.owner)

        # Payment page returns already_paid=True
        pay_res = self.client.get(f"/api/listings/property-requests/{req.request_id}/payment-page/")
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK)
        self.assertTrue(pay_res.data["already_paid"])
        self.assertEqual(pay_res.data["amount_due"], 0.0)

        # Select-plan returns already_paid=True
        sel_res = self.client.post(f"/api/listings/property-requests/{req.request_id}/select-plan/", {}, format="json")
        self.assertEqual(sel_res.status_code, status.HTTP_200_OK)
        self.assertTrue(sel_res.data["already_paid"])
        self.assertEqual(sel_res.data["status"], "already_active")

    def test_admin_cannot_override_already_paid_ad_request(self):
        req = self._create_ad_request()
        req.status = "approved"
        req.payment_status = "paid"
        req.requires_payment = False
        req.amount_paid = Decimal("2999.00")
        req.save()

        self.client.force_authenticate(user=self.admin)

        # Status endpoint override attempt blocked
        res1 = self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_price": "1999.00"},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been paid and activated", res1.data.get("detail", ""))

        # Detail PATCH override attempt blocked
        res2 = self.client.patch(
            f"/api/listings/admin/property-requests/{req.request_id}/",
            {"override_price": "1999.00"},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been paid and activated", res2.data.get("detail", ""))

    def test_cross_user_targeted_custom_plan_protection(self):
        req = self._create_ad_request()

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {
                "action": "APPROVE",
                "override_plan_id": self.targeted_plan_other.id,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("designated for a different user", res.data.get("detail", ""))

    def test_admin_discretionary_zero_fee_waiver(self):
        req = self._create_ad_request()

        # Admin approves with ₹0 override waiver
        self.client.force_authenticate(user=self.admin)
        app_res = self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {
                "action": "APPROVE",
                "override_price": "0.00",
                "override_reason": "Full executive sponsor fee waiver",
            },
            format="json",
        )
        self.assertEqual(app_res.status_code, status.HTTP_200_OK, app_res.data)
        req.refresh_from_db()
        self.assertFalse(req.requires_payment)
        self.assertEqual(req.payment_status, "not_required")
        self.assertTrue(req.is_plan_overridden)
        self.assertEqual(req.override_price, Decimal("0.00"))

        # Payment page returns already_paid=True with amount_due=0.0
        self.client.force_authenticate(user=self.owner)
        pay_res = self.client.get(f"/api/listings/property-requests/{req.request_id}/payment-page/")
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pay_res.data["amount_due"], 0.0)
        self.assertTrue(pay_res.data["already_paid"])
        self.assertFalse(pay_res.data["requires_payment"])

        # Select plan returns already_active / already_paid without Razorpay order
        sel_res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/select-plan/",
            {},
            format="json",
        )
        self.assertEqual(sel_res.status_code, status.HTTP_200_OK, sel_res.data)
        self.assertTrue(sel_res.data["already_paid"])
        self.assertEqual(sel_res.data["status"], "already_active")
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "not_required")
        self.assertFalse(req.requires_payment)

    def test_admin_patch_persists_override_fields(self):
        req = self._create_ad_request()

        self.client.force_authenticate(user=self.admin)
        patch_res = self.client.patch(
            f"/api/listings/admin/property-requests/{req.request_id}/",
            {
                "override_price": "3499.00",
                "override_reason": "Director special phone deal",
            },
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK, patch_res.data)
        req.refresh_from_db()
        self.assertTrue(req.is_plan_overridden)
        self.assertEqual(req.override_price, Decimal("3499.00"))
        self.assertEqual(req.override_reason, "Director special phone deal")

    def test_admin_create_banner_allows_zero_fee_waiver(self):
        req = self._create_ad_request()

        # Admin approves with ₹0 fee waiver
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_price": "0.00"},
            format="json",
        )
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "not_required")

        # Admin views create-banner page
        cb_get = self.client.get(f"/api/listings/admin/property-requests/{req.request_id}/create-banner/")
        self.assertEqual(cb_get.status_code, status.HTTP_200_OK)
        self.assertTrue(cb_get.data["can_post_banner"])

        # Admin posts banner directly
        from django.core.files.uploadedfile import SimpleUploadedFile
        dummy_banner_img = SimpleUploadedFile("banner.jpg", b"\x47\x49\x46\x38\x39\x61", content_type="image/jpeg")
        cb_post = self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/create-banner/",
            {"title": "Free Waiver Live Banner", "placement": "HOMEPAGE_HERO", "banner_image": dummy_banner_img},
            format="multipart",
        )
        self.assertEqual(cb_post.status_code, status.HTTP_201_CREATED, cb_post.data)
        req.refresh_from_db()
        self.assertTrue(req.is_banner_posted)

    def test_single_use_custom_plan_redemption_and_deactivation(self):
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole
        import hmac, hashlib
        from django.conf import settings

        # Create targeted single-use custom plan for owner
        custom_plan = SubscriptionPlan.objects.create(
            name="Single-Use Promo Plan",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("1500.00"),
            duration_days=30,
            is_custom=True,
            single_use=True,
            max_redemptions=1,
            redemption_count=0,
            target_user=self.owner,
            is_active=True,
        )

        req = self._create_ad_request()

        # Admin approves with custom plan
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_plan_id": custom_plan.id},
            format="json",
        )

        # Owner checkout & verify payment
        self.client.force_authenticate(user=self.owner)
        sel_res = self.client.post(f"/api/listings/property-requests/{req.request_id}/select-plan/", {}, format="json")
        order_id = sel_res.data["order_id"]

        payment_id = "pay_custom_plan_single_999"
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "Cp2cMaMQbfpWpUt1nHWHTt4v"
        signature = hmac.new(key_secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

        ver_res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/verify-payment/",
            {"razorpay_order_id": order_id, "razorpay_payment_id": payment_id, "razorpay_signature": signature},
            format="json",
        )
        self.assertEqual(ver_res.status_code, status.HTTP_200_OK)

        custom_plan.refresh_from_db()
        self.assertEqual(custom_plan.redemption_count, 1)
        self.assertFalse(custom_plan.is_active)

    def test_approval_expiration_guard_on_select_plan(self):
        from datetime import timedelta
        req = self._create_ad_request()

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        req.refresh_from_db()

        # Artificially expire the approval window
        from Listings.models import ListingLifecycleConfig
        cfg = ListingLifecycleConfig.get_config()
        req.approved_at = timezone.now() - timedelta(days=cfg.approval_validity_days + 1)
        req.save(update_fields=["approved_at"])

        # Owner calls select-plan directly
        self.client.force_authenticate(user=self.owner)
        sel_res = self.client.post(f"/api/listings/property-requests/{req.request_id}/select-plan/", {}, format="json")
        self.assertEqual(sel_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(sel_res.data.get("is_approval_expired"))
        req.refresh_from_db()
        self.assertEqual(req.status, "needs_revision")

    def test_verify_payment_idempotency_guard(self):
        req = self._create_ad_request()
        req.status = "approved"
        req.payment_status = "paid"
        req.requires_payment = False
        req.amount_paid = Decimal("2999.00")
        req.save()

        self.client.force_authenticate(user=self.owner)
        ver_res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/verify-payment/",
            {"razorpay_order_id": "order_already_paid", "razorpay_payment_id": "pay_already_paid"},
            format="json",
        )
        self.assertEqual(ver_res.status_code, status.HTTP_200_OK)
        self.assertTrue(ver_res.data["already_paid"])
        self.assertEqual(ver_res.data["status"], "already_paid")

    def test_admin_send_payment_view_honors_override_and_banner_purpose(self):
        from Payments.models import PaymentPurpose
        req = self._create_ad_request()

        # Admin approves with override price
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_price": "2500.00"},
            format="json",
        )

        # Admin GET /send-payment-request/
        sp_get = self.client.get(f"/api/listings/admin/property-requests/{req.request_id}/send-payment-request/")
        self.assertEqual(sp_get.status_code, status.HTTP_200_OK)
        self.assertEqual(sp_get.data["total_amount"], 2500.0)
        self.assertTrue(sp_get.data["has_override"])

        # Admin POST /send-payment-request/
        sp_post = self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/send-payment-request/",
            {"note": "Payment request with corporate price"},
            format="json",
        )
        self.assertEqual(sp_post.status_code, status.HTTP_200_OK, sp_post.data)
        req.refresh_from_db()
        self.assertEqual(req.amount_requested, Decimal("2500.00"))

        # Verify PaymentTransaction purpose is BANNER_AD
        from Payments.models import PaymentTransaction
        txn = PaymentTransaction.objects.filter(reference_id=req.request_id).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.purpose, PaymentPurpose.BANNER_AD)

    def test_action_section_in_representation(self):
        req = self._create_ad_request()

        # 1. When approved with payment required, action_section is MAKE_PAYMENT
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_price": "2999.00"},
            format="json",
        )

        self.client.force_authenticate(user=self.owner)
        detail_res1 = self.client.get(f"/api/listings/property-requests/{req.request_id}/")
        self.assertEqual(detail_res1.status_code, status.HTTP_200_OK)
        act1 = detail_res1.data.get("action_section")
        self.assertIsNotNone(act1)
        self.assertEqual(act1["type"], "MAKE_PAYMENT")
        self.assertFalse(act1["can_change_plan"])
        self.assertEqual(act1["amount_due"], 2999.0)
        self.assertTrue(act1["has_override"])

        # 2. When waived, action_section is CONFIRMED
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_price": "0.00"},
            format="json",
        )
        detail_res2 = self.client.get(f"/api/listings/property-requests/{req.request_id}/")
        act2 = detail_res2.data.get("action_section")
        self.assertIsNotNone(act2)
        self.assertEqual(act2["type"], "CONFIRMED")
        self.assertEqual(act2["amount_due"], 0.0)

    def test_ad_submission_blocks_cross_user_targeted_plan(self):
        self.client.force_authenticate(user=self.owner)
        payload = {
            "title": "Commercial Tech Park Ad",
            "post_type": "New Project",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "selected_plan_id": self.targeted_plan_other.id,
            "agree_to_terms": True,
        }
        res = self.client.post("/api/listings/property-requests/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("plan_id", str(res.data))

    def test_ad_submission_blocks_inactive_or_non_post_plan(self):
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole
        inactive_plan = SubscriptionPlan.objects.create(
            name="Archived Ad Plan",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("1000.00"),
            is_active=False,
        )
        sub_plan = SubscriptionPlan.objects.create(
            name="Standard Subscription Plan",
            plan_type=PlanType.SUBSCRIPTION,
            role_type=PlanRole.OWNER,
            price=Decimal("1500.00"),
            is_active=True,
        )

        self.client.force_authenticate(user=self.owner)
        # Attempt inactive plan
        res1 = self.client.post(
            "/api/listings/property-requests/",
            {"title": "Ad 1", "selected_plan_id": inactive_plan.id, "agree_to_terms": True},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_400_BAD_REQUEST)

        # Attempt non-POST plan
        res2 = self.client.post(
            "/api/listings/property-requests/",
            {"title": "Ad 2", "selected_plan_id": sub_plan.id, "agree_to_terms": True},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)

    def test_payment_verification_blocks_underpayment(self):
        import hmac
        import hashlib
        from django.conf import settings
        req = self._create_ad_request()
        # Admin approves with 4999.00
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )

        order_id = "order_mock_test_123"
        payment_id = "pay_mock_test_123"
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "Cp2cMaMQbfpWpUt1nHWHTt4v"
        signature = hmac.new(key_secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/verify-payment/",
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
                "amount": "1.00",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Payment amount", str(res.data.get("detail", "")))

    def test_payment_verification_blocks_expired_approval(self):
        from datetime import timedelta
        from django.utils import timezone
        from Listings.models import ListingLifecycleConfig
        cfg = ListingLifecycleConfig.get_config()
        req = self._create_ad_request()

        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE"},
            format="json",
        )
        req.refresh_from_db()
        req.approved_at = timezone.now() - timedelta(days=cfg.approval_validity_days + 2)
        req.save(update_fields=["approved_at"])
        self.assertTrue(req.is_approval_expired)

        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/verify-payment/",
            {
                "razorpay_order_id": "order_mock_test_expired",
                "razorpay_payment_id": "pay_mock_test_expired",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expired", str(res.data.get("detail", "")))

    def test_resubmission_resets_prior_overrides(self):
        from Listings.models import PropertyRequestStatus
        req = self._create_ad_request()
        # Admin approves with override
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "APPROVE", "override_price": "2500.00", "override_reason": "Special offer"},
            format="json",
        )
        req.refresh_from_db()
        self.assertTrue(req.is_plan_overridden)

        # Admin requests revision
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "REQUEST_REVISION", "revision_notes": "Please fix title"},
            format="json",
        )
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.NEEDS_REVISION)

        # Owner resubmits
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/resubmit/",
            {"title": "Updated Villa Ad Campaign Title"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.PENDING)
        self.assertTrue(req.locked_for_edit)
        self.assertFalse(req.is_plan_overridden)
        self.assertIsNone(req.override_price)
        self.assertEqual(req.override_reason, "")

    def test_owner_can_upload_media_during_needs_revision(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from Listings.models import PropertyRequestStatus
        req = self._create_ad_request()

        # Admin requests revision
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "REQUEST_REVISION", "revision_notes": "Please upload higher resolution banner image."},
            format="json",
        )
        req.refresh_from_db()
        self.assertEqual(req.status, PropertyRequestStatus.NEEDS_REVISION)
        self.assertFalse(req.locked_for_edit)

        # 1. Other unauthorized user blocked
        self.client.force_authenticate(user=self.other_user)
        dummy_img1 = SimpleUploadedFile("other.jpg", b"\x47\x49\x46\x38\x39\x61", content_type="image/jpeg")
        fail_res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/media/",
            {"images": [dummy_img1]},
            format="multipart",
        )
        self.assertEqual(fail_res.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Owner successfully uploads revised media file
        self.client.force_authenticate(user=self.owner)
        dummy_img2 = SimpleUploadedFile("revised_banner.jpg", b"\x47\x49\x46\x38\x39\x61", content_type="image/jpeg")
        upload_res = self.client.post(
            f"/api/listings/property-requests/{req.request_id}/media/",
            {"images": [dummy_img2]},
            format="multipart",
        )
        self.assertEqual(upload_res.status_code, status.HTTP_200_OK, upload_res.data)
        self.assertEqual(req.media_files.count(), 1)
        self.assertEqual(req.media_files.first().original_name, "revised_banner.jpg")

    def test_revision_pauses_live_banner_campaign(self):
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from Listings.models import PropertyRequestStatus
        req = self._create_ad_request()

        # Create active banner linked to request
        campaign = BannerCampaign.objects.create(
            title=req.title,
            placement=BannerPlacement.HOMEPAGE_HERO,
            user=req.user,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            start_date=timezone.localdate(),
            end_date=timezone.localdate(),
        )
        req.banner_campaign = campaign
        req.is_banner_posted = True
        req.status = PropertyRequestStatus.APPROVED
        req.payment_status = "paid"
        req.save(update_fields=["banner_campaign", "is_banner_posted", "status", "payment_status"])

        # Admin requests revision
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {"action": "REQUEST_REVISION", "revision_notes": "Ad text violation. Please revise."},
            format="json",
        )
        req.refresh_from_db()
        campaign.refresh_from_db()

        self.assertEqual(req.status, PropertyRequestStatus.NEEDS_REVISION)
        self.assertFalse(req.is_banner_posted)
        self.assertFalse(campaign.is_active)


class SeamlessStagingEditRequestWorkflowTests(TestCase):
    """
    Tests for Approach B: Seamless Staging Change Requests for Live Listings & Advertisements:
    1. Owner submits edit request for live property listing; live listing remains active with zero downtime.
    2. Admin reviews comparison diff and approves; live listing updates immediately under existing plan.
    3. Admin rejects edit request; live listing remains completely intact and active.
    4. Admin requests revision on edit request; owner revises and resubmits while live listing stays uninterrupted.
    5. Owner submits edit request for live banner ad; admin approval automatically synchronizes linked BannerCampaign.
    6. Non-owner blocked from submitting change request.
    """

    def setUp(self):
        self.client = APIClient()
        from LoginAccess.models import Admin, VerificationStatus
        from Listings.models import PropertyListing
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole

        self.owner = Admin.objects.create_user(
            name="Property Owner Live",
            email="owner_live@citynest.in",
            mobile_number="9876543290",
            password="Password123!",
            role="OWNER",
            is_active=True,
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
        )

        self.other_user = Admin.objects.create_user(
            name="Other Hacker User",
            email="hacker_live@citynest.in",
            mobile_number="9876543291",
            password="Password123!",
            role="OWNER",
            is_active=True,
            is_verified=True,
        )

        self.admin = Admin.objects.create_user(
            name="Super Admin Moderator",
            email="admin_staging@citynest.in",
            mobile_number="9876543292",
            password="AdminPassword123!",
            role="ADMIN",
            is_active=True,
            is_admin=True,
        )

        self.live_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Luxury 3BHK Apartment in Patia",
            description="Spacious flat near Infocity.",
            property_type="Apartment",
            listing_type="Sell",
            property_price=Decimal("5000000.00"),
            city="Bhubaneswar",
            locality="Patia",
            moderation_status="approved",
            is_active=True,
            payment_status="paid",
            requires_payment=False,
        )

    def test_owner_submits_property_listing_edit_request_zero_downtime(self):
        self.client.force_authenticate(user=self.owner)
        payload = {
            "listing_title": "Grand Luxury 3BHK Penthouse in Patia",
            "property_price": "5500000.00",
            "description": "Upgraded modular kitchen and panoramic views.",
            "owner_notes": "Added modular kitchen furnishings, updated price accordingly.",
        }
        res = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            payload,
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        data = res.data.get("edit_request", {})
        self.assertEqual(data.get("status"), "PENDING")
        self.assertIn("diff", data)
        self.assertEqual(data["diff"]["property_price"]["current"], 5000000.0)
        self.assertEqual(data["diff"]["property_price"]["proposed"], "5500000.00")

        # Verify live listing is completely untouched and still live!
        self.live_listing.refresh_from_db()
        self.assertTrue(self.live_listing.is_active, "Live listing must remain active with zero downtime!")
        self.assertEqual(self.live_listing.property_price, Decimal("5000000.00"), "Price must not change before admin approval!")
        self.assertEqual(self.live_listing.listing_title, "Luxury 3BHK Apartment in Patia")

    def test_admin_approves_property_listing_edit_request(self):
        # Owner submits
        self.client.force_authenticate(user=self.owner)
        res_sub = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5800000.00", "listing_title": "Revised Luxury Title"},
            format="json",
        )
        change_id = res_sub.data["edit_request"]["change_id"]

        # Admin reviews and approves
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE", "reason": "Verified renovation receipts."},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK, res_app.data)
        self.assertEqual(res_app.data["edit_request"]["status"], "APPROVED")

        # Verify live listing has seamlessly adopted the approved changes!
        self.live_listing.refresh_from_db()
        self.assertTrue(self.live_listing.is_active)
        self.assertEqual(self.live_listing.property_price, Decimal("5800000.00"))
        self.assertEqual(self.live_listing.listing_title, "Revised Luxury Title")

    def test_admin_rejects_property_listing_edit_request_keeps_live_intact(self):
        # Owner submits
        self.client.force_authenticate(user=self.owner)
        res_sub = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "99000000.00"},
            format="json",
        )
        change_id = res_sub.data["edit_request"]["change_id"]

        # Admin rejects
        self.client.force_authenticate(user=self.admin)
        res_rej = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "REJECT", "reason": "Unrealistic price for locality."},
            format="json",
        )
        self.assertEqual(res_rej.status_code, status.HTTP_200_OK, res_rej.data)
        self.assertEqual(res_rej.data["edit_request"]["status"], "REJECTED")

        # Live listing remains active with original price!
        self.live_listing.refresh_from_db()
        self.assertTrue(self.live_listing.is_active)
        self.assertEqual(self.live_listing.property_price, Decimal("5000000.00"))

    def test_admin_requests_revision_on_edit_request_and_owner_updates(self):
        # Owner submits
        self.client.force_authenticate(user=self.owner)
        res_sub = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "7000000.00"},
            format="json",
        )
        change_id = res_sub.data["edit_request"]["change_id"]

        # Admin requests revision
        self.client.force_authenticate(user=self.admin)
        res_rev = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "REQUEST_REVISION", "revision_notes": "Please provide realistic valuation below 60L."},
            format="json",
        )
        self.assertEqual(res_rev.status_code, status.HTTP_200_OK)
        self.assertEqual(res_rev.data["edit_request"]["status"], "NEEDS_REVISION")

        # Live listing remains active as usual
        self.live_listing.refresh_from_db()
        self.assertTrue(self.live_listing.is_active)
        self.assertEqual(self.live_listing.property_price, Decimal("5000000.00"))

        # Owner updates the edit request with revised price
        self.client.force_authenticate(user=self.owner)
        res_upd = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5600000.00", "owner_notes": "Adjusted to 56L."},
            format="json",
        )
        self.assertEqual(res_upd.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_upd.data["edit_request"]["status"], "PENDING")
        self.assertEqual(res_upd.data["edit_request"]["proposed_changes"]["property_price"], "5600000.00")

    def test_advertisement_edit_request_syncs_banner_campaign_on_approval(self):
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from Listings.models import PropertyRequest, PropertyRequestStatus

        ad_req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Winter Mega Property Fest",
            post_type="New Project",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
            publication_date=timezone.localdate(),
        )

        campaign = BannerCampaign.objects.create(
            title=ad_req.title,
            placement=BannerPlacement.HOMEPAGE_HERO,
            user=self.owner,
            target_city="Bhubaneswar",
            target_locality="Patia",
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            start_date=timezone.localdate(),
            end_date=timezone.localdate(),
        )
        ad_req.banner_campaign = campaign
        ad_req.save(update_fields=["banner_campaign"])

        # Advertiser submits edit request for live ad
        self.client.force_authenticate(user=self.owner)
        res_sub = self.client.post(
            f"/api/listings/property-requests/{ad_req.request_id}/edit-request/",
            {"title": "Spring Mega Property Expo 2026", "city": "Cuttack"},
            format="json",
        )
        self.assertEqual(res_sub.status_code, status.HTTP_201_CREATED, res_sub.data)
        change_id = res_sub.data["edit_request"]["change_id"]

        # Live banner stays completely live during review!
        campaign.refresh_from_db()
        self.assertTrue(campaign.is_active)
        self.assertEqual(campaign.title, "Winter Mega Property Fest")

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Verify PropertyRequest and BannerCampaign synced seamlessly
        ad_req.refresh_from_db()
        campaign.refresh_from_db()
        self.assertEqual(ad_req.title, "Spring Mega Property Expo 2026")
        self.assertEqual(campaign.title, "Spring Mega Property Expo 2026")
        self.assertEqual(campaign.target_city, "Cuttack")
        self.assertTrue(campaign.is_active)

    def test_non_owner_blocked_from_submitting_edit_request(self):
        self.client.force_authenticate(user=self.other_user)
        res = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "1000.00"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_can_only_submit_edit_request_once_for_property_listing(self):
        """Owner can only submit an edit request once per listing (while pending and after approval)."""
        self.client.force_authenticate(user=self.owner)

        # Pre-check: fresh approved listing allows 1 edit request
        get_res = self.client.get(f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/")
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertTrue(get_res.data.get("can_submit_edit_request"))
        self.assertFalse(get_res.data.get("has_used_edit_request"))

        # Owner submits first edit request -> 201 Created
        res1 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5500000.00", "owner_notes": "First edit request"},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        change_id = res1.data["edit_request"]["change_id"]

        # GET confirms cannot submit another and request is active
        get_res2 = self.client.get(f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/")
        self.assertFalse(get_res2.data.get("can_submit_edit_request"))
        self.assertTrue(get_res2.data.get("has_active_request"))
        self.assertTrue(get_res2.data.get("has_used_edit_request"))

        # Owner attempts to submit a 2nd edit request while #1 is PENDING -> 400 Bad Request
        res2 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5600000.00", "owner_notes": "Second edit attempt"},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been submitted", res2.data.get("detail", ""))

        # Admin approves the edit request
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Owner attempts to submit a 2nd edit request after approval -> 400 Bad Request
        self.client.force_authenticate(user=self.owner)
        res3 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5700000.00"},
            format="json",
        )
        self.assertEqual(res3.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Only one edit request is permitted per listing", res3.data.get("detail", ""))

    def test_owner_can_only_submit_edit_request_once_even_after_rejection(self):
        """Owner cannot submit a second edit request even if the first was rejected."""
        self.client.force_authenticate(user=self.owner)

        # Owner submits first edit request
        res1 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "9000000.00"},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        change_id = res1.data["edit_request"]["change_id"]

        # Admin rejects
        self.client.force_authenticate(user=self.admin)
        res_rej = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "REJECT", "reason": "Gross overvaluation."},
            format="json",
        )
        self.assertEqual(res_rej.status_code, status.HTTP_200_OK)

        # Owner attempts another edit request -> 400 Bad Request
        self.client.force_authenticate(user=self.owner)
        res2 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5200000.00"},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Only one edit request is permitted per listing", res2.data.get("detail", ""))

    def test_owner_can_only_submit_edit_request_once_for_advertisement(self):
        """Advertiser can only submit an edit request once per advertisement."""
        from Listings.models import PropertyRequest, PropertyRequestStatus

        ad_req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Single Use Ad Fest",
            post_type="New Project",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
            publication_date=timezone.localdate(),
        )

        self.client.force_authenticate(user=self.owner)

        # Pre-check: fresh approved ad allows 1 edit request
        get_res = self.client.get(f"/api/listings/property-requests/{ad_req.request_id}/edit-request/")
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertTrue(get_res.data.get("can_submit_edit_request"))

        # Submit first edit request
        res1 = self.client.post(
            f"/api/listings/property-requests/{ad_req.request_id}/edit-request/",
            {"title": "Revised Ad Fest 2026"},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        change_id = res1.data["edit_request"]["change_id"]

        # Attempt second while pending -> 400
        res2 = self.client.post(
            f"/api/listings/property-requests/{ad_req.request_id}/edit-request/",
            {"title": "Another Ad Fest Title"},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been submitted", res2.data.get("detail", ""))

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Attempt another after approval -> 400
        self.client.force_authenticate(user=self.owner)
        res3 = self.client.post(
            f"/api/listings/property-requests/{ad_req.request_id}/edit-request/",
            {"title": "Post Approval Attempt"},
            format="json",
        )
        self.assertEqual(res3.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Only one edit request is permitted per advertisement", res3.data.get("detail", ""))

    def test_can_submit_edit_request_serializer_flags(self):
        """PropertyReadSerializer and PropertyRequestSerializer expose accurate can_submit_edit_request flags."""
        from Listings.serializers import PropertyReadSerializer, PropertyRequestSerializer
        from Listings.models import PropertyRequest, PropertyRequestStatus

        # Fresh approved listing -> can_submit_edit_request = True
        s1 = PropertyReadSerializer(self.live_listing).data
        self.assertTrue(s1.get("can_submit_edit_request"))
        self.assertFalse(s1.get("has_used_edit_request"))

        # Submit edit request
        self.client.force_authenticate(user=self.owner)
        self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5500000.00"},
            format="json",
        )

        # Now pending -> can_submit_edit_request = False, has_used_edit_request = True
        self.live_listing.refresh_from_db()
        s2 = PropertyReadSerializer(self.live_listing).data
        self.assertFalse(s2.get("can_submit_edit_request"))
        self.assertTrue(s2.get("has_used_edit_request"))

    def test_sensitive_fields_rejected_by_edit_request_validator(self):
        """Mass-assignment guard: attempting to modify payment_status, is_featured, or expires_at is rejected."""
        self.client.force_authenticate(user=self.owner)
        payload = {
            "property_price": "5500000.00",
            "is_featured": True,
            "payment_status": "paid",
            "expires_at": "2030-01-01T00:00:00Z",
        }
        res = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            payload,
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Unauthorized system fields cannot be modified", res.data.get("detail", ""))

    def test_negative_price_rejected_by_edit_request_validator(self):
        """Data integrity: negative price is rejected with HTTP 400."""
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "-1000.00"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Property price cannot be negative", res.data.get("detail", ""))

    def test_owner_can_cancel_pending_edit_request_and_restore_quota(self):
        """Owner can cancel an in-flight pending request and re-submit a new one."""
        self.client.force_authenticate(user=self.owner)

        # Submit request 1
        res1 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5500000.00"},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        # Owner cancels the request
        res_cancel = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/cancel/",
            {},
            format="json",
        )
        self.assertEqual(res_cancel.status_code, status.HTTP_200_OK)
        self.assertTrue(res_cancel.data.get("can_submit_edit_request"))

        # Owner can now submit a corrected request!
        res2 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5600000.00", "owner_notes": "Corrected submission after cancellation"},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res2.data["edit_request"]["status"], "PENDING")

    def test_admin_can_reset_edit_request_quota_after_rejection(self):
        """Admin can call RESET_QUOTA to re-enable an owner's edit privileges after a mistake."""
        self.client.force_authenticate(user=self.owner)
        res1 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "99000000.00"},
            format="json",
        )
        change_id = res1.data["edit_request"]["change_id"]

        # Admin rejects
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "REJECT"},
            format="json",
        )

        # Owner is locked out
        self.client.force_authenticate(user=self.owner)
        res_blocked = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5200000.00"},
            format="json",
        )
        self.assertEqual(res_blocked.status_code, status.HTTP_400_BAD_REQUEST)

        # Admin resets quota via RESET_QUOTA
        self.client.force_authenticate(user=self.admin)
        res_reset = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "RESET_QUOTA", "reason": "Customer service verified price correction."},
            format="json",
        )
        self.assertEqual(res_reset.status_code, status.HTTP_200_OK)

        # Owner is now unlocked to submit!
        self.client.force_authenticate(user=self.owner)
        res_unlocked = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5200000.00"},
            format="json",
        )
        self.assertEqual(res_unlocked.status_code, status.HTTP_201_CREATED)

    def test_banner_campaign_duration_recalculated_on_publication_date_change(self):
        """Updating publication_date recalculates end_date = start_date + duration_days."""
        from datetime import date, timedelta
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from Listings.models import PropertyRequest, PropertyRequestStatus

        start_d = timezone.localdate() + timedelta(days=2)
        end_d = start_d + timedelta(days=30)

        ad_req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Date Sync Campaign",
            post_type="New Project",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
            publication_date=start_d,
        )

        campaign = BannerCampaign.objects.create(
            title=ad_req.title,
            placement=BannerPlacement.HOMEPAGE_HERO,
            user=self.owner,
            target_city="Bhubaneswar",
            target_locality="Patia",
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            duration_days=30,
            start_date=start_d,
            end_date=end_d,
        )
        ad_req.banner_campaign = campaign
        ad_req.save(update_fields=["banner_campaign"])

        # Submitter postpones publication date by 10 days
        new_start = start_d + timedelta(days=10)
        self.client.force_authenticate(user=self.owner)
        res_sub = self.client.post(
            f"/api/listings/property-requests/{ad_req.request_id}/edit-request/",
            {"publication_date": str(new_start)},
            format="json",
        )
        self.assertEqual(res_sub.status_code, status.HTTP_201_CREATED)
        change_id = res_sub.data["edit_request"]["change_id"]

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Verify campaign dates synced and end_date preserved 30-day inclusive duration!
        campaign.refresh_from_db()
        self.assertEqual(campaign.start_date, new_start)
        self.assertEqual(campaign.end_date, new_start + timedelta(days=29))

    def test_banner_campaign_image_synced_on_edit_request_approval(self):
        """Updating proposed_photos on advertisement syncs banner_image on BannerCampaign."""
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from Listings.models import PropertyRequest, PropertyRequestStatus

        ad_req = PropertyRequest.objects.create(
            user=self.owner,
            submitter_name=self.owner.name,
            submitter_email=self.owner.email,
            submitter_phone=self.owner.mobile_number,
            title="Artwork Campaign",
            post_type="New Project",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            publication_date=timezone.localdate(),
        )

        campaign = BannerCampaign.objects.create(
            title=ad_req.title,
            placement=BannerPlacement.HOMEPAGE_HERO,
            user=self.owner,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            banner_image="content/banners/old_banner.jpg",
        )
        ad_req.banner_campaign = campaign
        ad_req.save(update_fields=["banner_campaign"])

        # Submitter submits new banner graphic
        new_banner_url = "https://citynest-bucket.s3.amazonaws.com/banners/new_hero_creative_2026.png"
        self.client.force_authenticate(user=self.owner)
        res_sub = self.client.post(
            f"/api/listings/property-requests/{ad_req.request_id}/edit-request/",
            {
                "title": "Artwork Campaign V2",
                "proposed_photos": [new_banner_url],
            },
            format="json",
        )
        self.assertEqual(res_sub.status_code, status.HTTP_201_CREATED)
        change_id = res_sub.data["edit_request"]["change_id"]

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Verify campaign graphic updated seamlessly!
        campaign.refresh_from_db()
        self.assertEqual(campaign.banner_image, new_banner_url)

    def test_admin_cannot_double_action_already_finalized_edit_request(self):
        """Concurrency guard: Admin cannot re-execute APPROVE or REJECT on a finalized request."""
        self.client.force_authenticate(user=self.owner)
        res1 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5500000.00"},
            format="json",
        )
        change_id = res1.data["edit_request"]["change_id"]

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Second admin attempt on same approved request -> 400 Bad Request
        res_double = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "REJECT"},
            format="json",
        )
        self.assertEqual(res_double.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been finalized", res_double.data.get("detail", ""))

    def test_proposed_documents_saved_on_approval(self):
        """Approving edit request with proposed_documents attaches PropertyDocument records."""
        from Listings.models import PropertyDocument
        self.client.force_authenticate(user=self.owner)
        doc_url = "https://citynest-bucket.s3.amazonaws.com/docs/mutation_deed_signed.pdf"
        res1 = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {
                "property_price": "5500000.00",
                "proposed_documents": [doc_url],
            },
            format="json",
        )
        change_id = res1.data["edit_request"]["change_id"]

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Verify PropertyDocument created for the listing
        docs = PropertyDocument.objects.filter(listing=self.live_listing)
        self.assertTrue(docs.exists())
        self.assertEqual(docs.first().file.name, doc_url)

    def test_edit_request_notifications_dispatched_on_submit_and_approve(self):
        """Verify full notification pipeline triggers on submit, approval, and rejection."""
        from LoginAccess.models import InAppNotification, NotificationType

        # Clear existing notifications
        InAppNotification.objects.all().delete()

        # 1. Owner submits edit request
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            f"/api/listings/properties/{self.live_listing.listing_id}/edit-request/",
            {"property_price": "5200000.00"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        change_id = res.data["edit_request"]["change_id"]

        # Verify admin received submission broadcast
        admin_notifs = InAppNotification.objects.filter(recipient=self.admin)
        self.assertTrue(admin_notifs.exists())
        self.assertIn("Edit Request Submitted", admin_notifs.first().title)

        # 2. Admin approves
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f"/api/listings/admin/edit-requests/{change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Verify owner received approval notification
        owner_notifs = InAppNotification.objects.filter(recipient=self.owner)
        self.assertTrue(owner_notifs.exists())
        app_notif = owner_notifs.filter(title__icontains="Changes Approved").first()
        self.assertIsNotNone(app_notif)
        self.assertEqual(app_notif.notification_type, NotificationType.APPROVAL)
        self.assertIn(str(self.live_listing.listing_id), app_notif.action_url)

    def test_edit_request_dispatch_service_all_events(self):
        """Test dispatch_edit_request_notification handles all supported event types."""
        from Listings.models import ListingEditRequest, EditRequestTargetType, EditRequestStatus
        from Listings.notifications.service import dispatch_edit_request_notification
        from LoginAccess.models import InAppNotification, NotificationType

        edit_req = ListingEditRequest.objects.create(
            target_type=EditRequestTargetType.LISTING,
            property_listing=self.live_listing,
            user=self.owner,
            status=EditRequestStatus.PENDING,
            proposed_changes={"property_price": "5300000.00"},
            current_snapshot={"property_price": "5000000.00"},
        )

        # Test rejected event
        InAppNotification.objects.all().delete()
        dispatch_edit_request_notification(edit_req.pk, "rejected", {"reason": "Overpriced"})
        notif = InAppNotification.objects.filter(recipient=self.owner).first()
        self.assertIsNotNone(notif)
        self.assertIn("Not Approved", notif.title)
        self.assertEqual(notif.notification_type, NotificationType.APPROVAL)

        # Test needs_revision event
        InAppNotification.objects.all().delete()
        dispatch_edit_request_notification(edit_req.pk, "needs_revision", {"revision_notes": "Update photos"})
        notif = InAppNotification.objects.filter(recipient=self.owner).first()
        self.assertIsNotNone(notif)
        self.assertIn("Revision Requested", notif.title)
        self.assertEqual(notif.notification_type, NotificationType.PROPERTY)

        # Test reset_quota event
        InAppNotification.objects.all().delete()
        dispatch_edit_request_notification(edit_req.pk, "reset_quota", {"reason": "Support override"})
        notif = InAppNotification.objects.filter(recipient=self.owner).first()
        self.assertIsNotNone(notif)
        self.assertIn("Quota Reset", notif.title)
        self.assertEqual(notif.notification_type, NotificationType.SYSTEM)

        # Test cancelled event
        InAppNotification.objects.all().delete()
        dispatch_edit_request_notification(edit_req.pk, "cancelled")
        notif = InAppNotification.objects.filter(recipient=self.owner).first()
        self.assertIsNotNone(notif)
        self.assertIn("Cancelled", notif.title)
        self.assertEqual(notif.notification_type, NotificationType.SYSTEM)

    def test_edit_request_payload_builders(self):
        """Test snake_case keys and structure of edit request payload builders."""
        from Listings.models import ListingEditRequest, EditRequestTargetType, EditRequestStatus
        from Listings.notifications.payloads import (
            build_edit_request_submitted_payload,
            build_edit_request_approved_payload,
            build_edit_request_rejected_payload,
            build_edit_request_revision_payload,
            build_edit_request_quota_reset_payload,
            build_edit_request_cancelled_payload,
        )

        edit_req = ListingEditRequest.objects.create(
            target_type=EditRequestTargetType.LISTING,
            property_listing=self.live_listing,
            user=self.owner,
            status=EditRequestStatus.PENDING,
            proposed_changes={"property_price": "5100000.00"},
            current_snapshot={"property_price": "5000000.00"},
        )

        p_sub = build_edit_request_submitted_payload(edit_req)
        self.assertEqual(p_sub["notification_type"], "edit_request_submitted")
        self.assertEqual(p_sub["change_id"], edit_req.change_id)
        self.assertEqual(p_sub["target_type"], "LISTING")

        p_app = build_edit_request_approved_payload(edit_req)
        self.assertEqual(p_app["notification_type"], "edit_request_approved")
        self.assertIn("Approved", p_app["title"])

        p_rej = build_edit_request_rejected_payload(edit_req, reason="Violates rules")
        self.assertEqual(p_rej["notification_type"], "edit_request_rejected")
        self.assertEqual(p_rej["reason"], "Violates rules")

        p_rev = build_edit_request_revision_payload(edit_req, revision_notes="Change title")
        self.assertEqual(p_rev["notification_type"], "edit_request_revision")
        self.assertEqual(p_rev["revision_notes"], "Change title")

        p_reset = build_edit_request_quota_reset_payload(edit_req, reason="Quota reset")
        self.assertEqual(p_reset["notification_type"], "edit_request_quota_reset")
        self.assertEqual(p_reset["reason"], "Quota reset")

        p_cancel = build_edit_request_cancelled_payload(edit_req)
        self.assertEqual(p_cancel["notification_type"], "edit_request_cancelled")


class AdvertiseMultiRolePlanAndDateSlotTests(TestCase):
    def setUp(self):
        from rest_framework.test import APIClient
        self.client = APIClient()
        from LoginAccess.models import Admin
        from Subscriptions.models import SubscriptionPlan, PlanType
        from Builder.models import BuilderProject
        from ServiceProvider.models import ServiceProviderProfile, ProviderServiceListing
        from Listings.models import PropertyListing

        self.owner = Admin.objects.create(
            user_id="owner_plan_slot_01",
            name="Test Owner",
            email="owner_plan_slot_01@example.com",
            mobile_number="9876543210",
            role="OWNER",
        )
        self.builder = Admin.objects.create(
            user_id="builder_plan_slot_01",
            name="Test Builder",
            email="builder_plan_slot_01@example.com",
            mobile_number="9876543211",
            role="BUILDER",
        )
        self.agent = Admin.objects.create(
            user_id="agent_plan_slot_01",
            name="Test Agent",
            email="agent_plan_slot_01@example.com",
            mobile_number="9876543212",
            role="AGENT",
        )
        self.sp_user = Admin.objects.create(
            user_id="sp_plan_slot_01",
            name="Test SP",
            email="sp_plan_slot_01@example.com",
            mobile_number="9876543213",
            role="SERVICE_PROVIDER",
        )

        self.owner_plan = SubscriptionPlan.objects.create(
            name="Owner Test Post Pack",
            price=Decimal("499.00"),
            duration_days=30,
            plan_type=PlanType.POST_PLAN,
            role_type="OWNER",
            is_active=True,
        )
        self.builder_plan = SubscriptionPlan.objects.create(
            name="Builder Project Ad Pack",
            price=Decimal("4999.00"),
            duration_days=60,
            plan_type=PlanType.POST_PLAN,
            role_type="BUILDER",
            is_active=True,
        )
        self.agent_plan = SubscriptionPlan.objects.create(
            name="Agent Growth Ad Pack",
            price=Decimal("1999.00"),
            duration_days=45,
            plan_type=PlanType.POST_PLAN,
            role_type="AGENT",
            is_active=True,
        )
        self.sp_plan = SubscriptionPlan.objects.create(
            name="SP Service Promo Pack",
            price=Decimal("299.00"),
            duration_days=15,
            plan_type=PlanType.POST_PLAN,
            role_type="SERVICE_PROVIDER",
            is_active=True,
        )

        self.property_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="Owner 2BHK Apartment",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("5000000.00"),
            moderation_status="approved",
            is_active=True,
        )
        self.builder_project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Royal Heights Project",
            city="Bhubaneswar",
            locality="Khandagiri",
            moderation_status="approved",
            is_active=True,
        )
        self.sp_profile = ServiceProviderProfile.objects.create(
            user=self.sp_user,
            business_name="Fast Packers & Movers",
            city="Bhubaneswar",
        )
        self.service_listing = ProviderServiceListing.objects.create(
            provider=self.sp_profile,
            user=self.sp_user,
            title="Fast Packers City Service",
            provider_type="packers_movers",
            city="Bhubaneswar",
            price_starting=Decimal("999.00"),
            status="active",
            is_active=True,
        )

    def test_01_owner_advertise_post_get_patch(self):
        self.client.force_authenticate(user=self.owner)
        target_date = (timezone.localdate() + timedelta(days=5)).isoformat()

        # POST with plan as dict
        payload = {
            "title": "Luxury 3 BHK Flat in Patia",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "publication_date": target_date,
            "plan": {"id": self.owner_plan.id},
            "listing_id": self.property_listing.id,
            "description": "Prime location property",
        }
        resp = self.client.post("/api/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data")
        self.assertEqual(data["publication_date"], target_date)
        self.assertIsNotNone(data.get("slot_details"))
        self.assertEqual(data["slot_details"]["publication_date"], target_date)
        self.assertIn(data["slot_details"]["slot_status"], ("reserved", "scheduled"))
        self.assertIsNotNone(data.get("plan"))
        self.assertEqual(data["plan"]["id"], self.owner_plan.id)
        self.assertEqual(data["plan"]["duration_days"], 30)
        self.assertEqual(data["plan"]["name"], "Owner Test Post Pack")
        self.assertEqual(data["plan_price"], 499.0)
        req_id = data["request_id"]

        # GET detail
        get_resp = self.client.get(f"/api/advertise/{req_id}/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp.data["publication_date"], target_date)
        self.assertEqual(get_resp.data["plan"]["id"], self.owner_plan.id)
        self.assertEqual(get_resp.data["plan"]["duration_days"], 30)
        self.assertEqual(get_resp.data["slot_details"]["publication_date"], target_date)

        # PATCH update publication_date
        new_date = (timezone.localdate() + timedelta(days=10)).isoformat()
        patch_resp = self.client.patch(f"/api/advertise/{req_id}/", {"publication_date": new_date}, format="json")
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        patch_data = patch_resp.data.get("data")
        self.assertEqual(patch_data["publication_date"], new_date)
        self.assertEqual(patch_data["slot_details"]["publication_date"], new_date)
        self.assertEqual(patch_data["plan"]["id"], self.owner_plan.id)
        self.assertEqual(patch_data["plan"]["duration_days"], 30)

    def test_02_builder_advertise_post_get_patch(self):
        self.client.force_authenticate(user=self.builder)
        target_date = (timezone.localdate() + timedelta(days=7)).isoformat()

        # POST with builder plan as int ID and project_id
        payload = {
            "title": "Royal Heights Launch Campaign",
            "city": "Bhubaneswar",
            "locality": "Khandagiri",
            "publication_date": target_date,
            "plan_id": self.builder_plan.id,
            "project_id": self.builder_project.project_id,
            "description": "Luxury high-rise apartments",
        }
        resp = self.client.post("/api/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data")
        self.assertEqual(data["publication_date"], target_date)
        self.assertIsNotNone(data.get("slot_details"))
        self.assertEqual(data["slot_details"]["publication_date"], target_date)
        self.assertIsNotNone(data.get("plan"))
        self.assertEqual(data["plan"]["id"], self.builder_plan.id)
        self.assertEqual(data["plan"]["duration_days"], 60)
        self.assertEqual(data["plan_price"], 4999.0)
        self.assertEqual(data["builder_project"]["project_name"], "Royal Heights Project")

        # GET detail
        req_id = data["request_id"]
        get_resp = self.client.get(f"/api/advertise/{req_id}/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp.data["plan"]["id"], self.builder_plan.id)
        self.assertEqual(get_resp.data["plan"]["duration_days"], 60)
        self.assertEqual(get_resp.data["slot_details"]["publication_date"], target_date)

    def test_03_agent_advertise_post_get_patch(self):
        self.client.force_authenticate(user=self.agent)
        target_date = (timezone.localdate() + timedelta(days=4)).isoformat()

        # POST with agent plan as selected_plan object
        payload = {
            "title": "Agent Exclusive Promo",
            "city": "Bhubaneswar",
            "locality": "Patia",
            "publication_date": target_date,
            "selected_plan": {"id": self.agent_plan.id},
            "description": "Verified residential listings",
        }
        resp = self.client.post("/api/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data")
        self.assertEqual(data["publication_date"], target_date)
        self.assertEqual(data["slot_details"]["publication_date"], target_date)
        self.assertEqual(data["plan"]["id"], self.agent_plan.id)
        self.assertEqual(data["plan"]["duration_days"], 45)
        self.assertEqual(data["plan_price"], 1999.0)

    def test_04_service_provider_advertise_post_get_patch(self):
        self.client.force_authenticate(user=self.sp_user)
        target_date = (timezone.localdate() + timedelta(days=6)).isoformat()

        # POST with SP plan and service_listing_id
        payload = {
            "title": "Movers Special Discount Week",
            "city": "Bhubaneswar",
            "locality": "All",
            "publication_date": target_date,
            "plan": self.sp_plan.id,
            "service_listing_id": self.service_listing.id,
            "description": "Professional packing and moving services",
        }
        resp = self.client.post("/api/advertise/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data")
        self.assertEqual(data["publication_date"], target_date)
        self.assertEqual(data["slot_details"]["publication_date"], target_date)
        self.assertEqual(data["plan"]["id"], self.sp_plan.id)
        self.assertEqual(data["plan"]["duration_days"], 15)
        self.assertEqual(data["plan_price"], 299.0)
        self.assertEqual(data["service_listing"]["title"], "Fast Packers City Service")

        # GET detail
        req_id = data["request_id"]
        get_resp = self.client.get(f"/api/advertise/{req_id}/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp.data["plan"]["id"], self.sp_plan.id)
        self.assertEqual(get_resp.data["plan"]["duration_days"], 15)
        self.assertEqual(get_resp.data["slot_details"]["publication_date"], target_date)


class PropertyBoostPlanGstTest(TestCase):
    """Verify GET /api/listings/boost-plans/ includes GST breakdown fields."""

    def setUp(self):
        self.client = APIClient()

    def test_boost_plans_include_gst_fields(self):
        from Subscriptions.models import SubscriptionPlan, PlanType

        SubscriptionPlan.objects.create(
            name="Owner 7 Days Boost",
            code="OWNER_BOOST_7_GST",
            plan_type=PlanType.SHOW_ON_TOP,
            role_type="OWNER",
            duration_days=7,
            price=Decimal("1000.00"),
            gst_percentage=Decimal("18.00"),
            is_active=True,
        )

        resp = self.client.get(
            "/api/listings/boost-plans/",
            {
                "plan_type": "SHOW_ON_TOP",
                "is_active": "true",
                "role": "OWNER",
                "role_type": "OWNER",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)
        item = resp.data[0]
        self.assertEqual(item["price"], 1000.0)
        self.assertEqual(item["base_price"], 1000.0)
        self.assertEqual(item["basePrice"], 1000.0)
        self.assertEqual(item["gst_percentage"], 18.0)
        self.assertEqual(item["gstPercentage"], 18.0)
        self.assertEqual(item["gst_amount"], 180.0)
        self.assertEqual(item["gstAmount"], 180.0)
        self.assertEqual(item["total_price"], 1180.0)
        self.assertEqual(item["totalPrice"], 1180.0)


class OwnerAvailabilityCheckNotificationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            email="avail_owner@test.com",
            password="pass1234",
            name="Avail Owner",
            role="OWNER",
            mobile_number="9876543299",
        )
        self.other_user = User.objects.create_user(
            email="avail_other@test.com",
            password="pass1234",
            name="Other User",
            role="OWNER",
            mobile_number="9876543298",
        )

        now = timezone.now()
        self.sale_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="3BHK Sale Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="123 Main St",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            approved_at=now - timedelta(days=16),
            expires_at=now + timedelta(days=14),
        )
        self.rent_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Rent",
            listing_title="2BHK Rent Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="456 Park Ave",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            approved_at=now - timedelta(days=15, hours=1),
            expires_at=now + timedelta(days=15),
        )
        self.recent_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="Brand New Listing",
            sale_type="New",
            property_type="Flat",
            full_address="789 New Rd",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            approved_at=now - timedelta(days=10),
            expires_at=now + timedelta(days=20),
        )

    def test_15_day_task_sends_interactive_notifications_without_duplicates(self):
        from Listings.tasks import check_owner_listing_availability_task
        from LoginAccess.models import InAppNotification

        stats = check_owner_listing_availability_task()
        self.assertEqual(stats["checked"], 2)
        self.assertEqual(stats["notifications_sent"], 2)
        self.assertEqual(stats["temporary_holds"], 0)

        sale_notif = InAppNotification.objects.filter(
            recipient=self.owner,
            metadata__listing_id=self.sale_listing.listing_id,
        ).first()
        self.assertIsNotNone(sale_notif)
        self.assertEqual(sale_notif.metadata.get("kind"), "listing_availability_check")
        self.assertEqual(sale_notif.metadata.get("target_status"), "sold")
        self.assertEqual(len(sale_notif.metadata.get("options", [])), 2)
        self.assertEqual(sale_notif.metadata["options"][0]["key"], "yes")
        self.assertEqual(sale_notif.metadata["options"][1]["key"], "no")

        rent_notif = InAppNotification.objects.filter(
            recipient=self.owner,
            metadata__listing_id=self.rent_listing.listing_id,
        ).first()
        self.assertIsNotNone(rent_notif)
        self.assertEqual(rent_notif.metadata.get("target_status"), "rented")

        # Recent (< 15 days) listing should not be notified
        self.assertFalse(
            InAppNotification.objects.filter(
                recipient=self.owner,
                metadata__listing_id=self.recent_listing.listing_id,
            ).exists()
        )

        # Running immediately again should not re-notify or hold before grace period
        stats2 = check_owner_listing_availability_task()
        self.assertEqual(stats2["notifications_sent"], 0)
        self.assertEqual(stats2["temporary_holds"], 0)

    def test_respond_no_keeps_listing_available_and_yes_marks_sold_or_rented(self):
        from Listings.tasks import check_owner_listing_availability_task
        from LoginAccess.models import InAppNotification

        check_owner_listing_availability_task()
        self.client.force_authenticate(user=self.owner)

        # 1. Respond "no" on sale_listing
        resp_no = self.client.post(
            f"/api/listings/properties/{self.sale_listing.listing_id}/availability-check-respond/",
            {"response": "no"},
            format="json",
        )
        self.assertEqual(resp_no.status_code, status.HTTP_200_OK)
        self.assertIn("15 days", resp_no.data["message"])
        self.sale_listing.refresh_from_db()
        self.assertEqual(self.sale_listing.availability_status, "available")
        self.assertEqual(self.sale_listing.unanswered_availability_checks, 0)
        self.assertTrue(self.sale_listing.is_active)

        sale_notif = InAppNotification.objects.get(
            recipient=self.owner,
            metadata__listing_id=self.sale_listing.listing_id,
        )
        self.assertTrue(sale_notif.is_resolved)
        self.assertEqual(sale_notif.metadata.get("responded_choice"), "no")

        # 2. Respond "yes" on sale_listing -> marked sold + deactivated
        resp_yes_sale = self.client.post(
            f"/api/listings/properties/{self.sale_listing.listing_id}/availability-check-respond/",
            {"response": "yes"},
            format="json",
        )
        self.assertEqual(resp_yes_sale.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertEqual(self.sale_listing.availability_status, "sold")
        self.assertFalse(self.sale_listing.is_active)
        self.assertIsNotNone(self.sale_listing.sold_or_rented_at)

        # 3. Respond "yes" on rent_listing -> marked rented + deactivated
        resp_yes_rent = self.client.post(
            f"/api/listings/properties/{self.rent_listing.listing_id}/availability-check-respond/",
            {"response": "yes"},
            format="json",
        )
        self.assertEqual(resp_yes_rent.status_code, status.HTTP_200_OK)
        self.rent_listing.refresh_from_db()
        self.assertEqual(self.rent_listing.availability_status, "rented")
        self.assertFalse(self.rent_listing.is_active)

        # 4. Non-owner cannot respond
        self.client.force_authenticate(user=self.other_user)
        resp_forbidden = self.client.post(
            f"/api/listings/properties/{self.recent_listing.listing_id}/availability-check-respond/",
            {"response": "yes"},
            format="json",
        )
        self.assertEqual(resp_forbidden.status_code, status.HTTP_403_FORBIDDEN)

    def test_role_filter_same_day_dedup_and_temporary_hold_then_unhold(self):
        from Listings.tasks import check_owner_listing_availability_task
        from LoginAccess.models import InAppNotification, NotificationType

        now = timezone.now()
        builder_user = User.objects.create_user(
            email="avail_builder@test.com",
            password="pass1234",
            name="Avail Builder",
            role="BUILDER",
            mobile_number="9876543297",
        )
        builder_listing = PropertyListing.objects.create(
            user=builder_user.user_id,
            listing_type="Sale",
            listing_title="Builder Unit",
            sale_type="New",
            property_type="Flat",
            full_address="100 Builder Plaza",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            availability_status="available",
            approved_at=now - timedelta(days=18),
            expires_at=now + timedelta(days=20),
        )

        # Same-day notification already exists for rent_listing -> should be skipped
        InAppNotification.send_notification(
            recipient=self.owner,
            title="Listing Expiring in 7 Days",
            message="Renewal reminder",
            notification_type=NotificationType.PROPERTY,
            action_url=f"/owner/properties/{self.rent_listing.listing_id}/renew",
        )

        # Simulate sale_listing already received check-in 3 days ago and owner ignored it -> Temporary Hold
        checkin_notif = InAppNotification.send_notification(
            recipient=self.owner,
            title="Is '3BHK Sale Flat' sold?",
            message="Initial check-in",
            notification_type=NotificationType.PROPERTY,
            action_url=f"/owner/properties/{self.sale_listing.listing_id}",
            metadata={
                "kind": "listing_availability_check",
                "listing_id": self.sale_listing.listing_id,
            },
        )
        InAppNotification.objects.filter(pk=checkin_notif.pk).update(
            created_at=now - timedelta(days=3, hours=1)
        )
        self.sale_listing.unanswered_availability_checks = 1
        self.sale_listing.last_availability_check_at = now - timedelta(days=3, hours=1)
        self.sale_listing.save(update_fields=["unanswered_availability_checks", "last_availability_check_at"])

        stats = check_owner_listing_availability_task()
        self.assertEqual(stats["skipped_role"], 1)
        self.assertEqual(stats["skipped_same_day"], 1)
        self.assertEqual(stats["temporary_holds"], 1)
        self.assertEqual(stats["notifications_sent"], 0)

        self.sale_listing.refresh_from_db()
        self.assertFalse(self.sale_listing.is_active)
        self.assertEqual(self.sale_listing.availability_status, "on_hold")
        self.assertIsNotNone(self.sale_listing.availability_hold_at)
        self.assertFalse(
            InAppNotification.objects.filter(
                recipient=builder_user,
                metadata__listing_id=builder_listing.listing_id,
            ).exists()
        )

        hold_notif = InAppNotification.objects.filter(
            recipient=self.owner,
            metadata__kind="listing_availability_hold",
            metadata__listing_id=self.sale_listing.listing_id,
        ).first()
        self.assertIsNotNone(hold_notif)
        self.assertEqual(len(hold_notif.metadata.get("options", [])), 2)

        # Responding "no" to the Temporary Hold notification unholds & reactivates the listing
        self.client.force_authenticate(user=self.owner)
        resp_unhold = self.client.post(
            f"/api/listings/properties/{self.sale_listing.listing_id}/availability-check-respond/",
            {"response": "no", "notification_id": hold_notif.pk},
            format="json",
        )
        self.assertEqual(resp_unhold.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertTrue(self.sale_listing.is_active)
        self.assertEqual(self.sale_listing.availability_status, "available")
        self.assertIsNone(self.sale_listing.availability_hold_at)
        self.assertEqual(self.sale_listing.unanswered_availability_checks, 0)
    def test_on_hold_receives_renewal_and_single_expiry_alert_and_blocks_expired_toggle(self):
        from Listings.serializers import PropertyReadSerializer
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification

        now = timezone.now()
        # Expiring in 3 days while on_hold -> can_renew=True and receives renewal alert
        self.sale_listing.availability_status = "on_hold"
        self.sale_listing.is_active = False
        self.sale_listing.expires_at = now + timedelta(days=3)
        self.sale_listing.save(update_fields=["availability_status", "is_active", "expires_at"])

        ser_data = PropertyReadSerializer(self.sale_listing).data
        self.assertTrue(ser_data["can_renew"])
        self.assertEqual(ser_data["badge_text"], "Temporary Hold")

        stats = check_expiring_listings_and_notify_task()
        self.assertGreaterEqual(stats["renewal_reminders_sent"], 1)
        self.assertTrue(
            InAppNotification.objects.filter(
                recipient=self.owner,
                action_url=f"/owner/properties/{self.sale_listing.listing_id}/renew",
                title="Listing Expiring in 3 Days",
            ).exists()
        )

        # Now expire the on_hold listing -> single Listing Expired alert & toggle-status blocked
        self.sale_listing.expires_at = now - timedelta(hours=2)
        self.sale_listing.save(update_fields=["expires_at"])

        check_expiring_listings_and_notify_task()
        check_expiring_listings_and_notify_task()
        expired_alerts = InAppNotification.objects.filter(
            recipient=self.owner,
            action_url=f"/owner/properties/{self.sale_listing.listing_id}/renew",
            title="Listing Expired",
        ).count()
        self.assertEqual(expired_alerts, 1)

        self.client.force_authenticate(user=self.owner)
        resp_toggle = self.client.post(
            f"/api/listings/properties/{self.sale_listing.listing_id}/toggle-status/",
            {},
            format="json",
        )
        self.assertEqual(resp_toggle.status_code, status.HTTP_400_BAD_REQUEST)

    def test_muted_in_app_preference_still_tracks_hold_and_signed_email_action_unholds(self):
        from Listings.models import ListingLifecycleConfig
        from Listings.tasks import check_owner_listing_availability_task
        from Listings.utils import build_availability_email_action_url
        from LoginAccess.models import InAppNotification, UserNotificationPreference

        # Dynamic config test (10 days interval, 2 days grace)
        cfg = ListingLifecycleConfig.get_config()
        cfg.availability_check_interval_days = 10
        cfg.availability_hold_grace_days = 2
        cfg.save(update_fields=["availability_check_interval_days", "availability_hold_grace_days"])

        # Mute in-app notifications for owner
        UserNotificationPreference.objects.create(user=self.owner, in_app_enabled=False)

        # recent_listing was approved 10 days ago -> now due under dynamic 10-day config,
        # and tracking still advances even though InAppNotification is suppressed.
        check_owner_listing_availability_task()
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.unanswered_availability_checks, 1)
        self.assertIsNotNone(self.recent_listing.last_availability_check_at)
        self.assertFalse(
            InAppNotification.objects.filter(
                recipient=self.owner,
                metadata__listing_id=self.recent_listing.listing_id,
            ).exists()
        )

        # Advance 2+ days past grace window -> listing transitions to on_hold
        self.recent_listing.last_availability_check_at = timezone.now() - timedelta(days=2, hours=1)
        self.recent_listing.save(update_fields=["last_availability_check_at"])
        stats_hold = check_owner_listing_availability_task()
        self.assertGreaterEqual(stats_hold["temporary_holds"], 1)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "on_hold")
        self.assertFalse(self.recent_listing.is_active)

        # Tampered token rejected
        bad_resp = self.client.get(
            f"/api/listings/properties/{self.recent_listing.listing_id}/availability-check-email-action/?token=tampered"
        )
        self.assertEqual(bad_resp.status_code, 400)

        # One-click signed "no" email link unholds & reactivates without requiring login
        no_url = build_availability_email_action_url(self.recent_listing.listing_id, self.owner.user_id, "no")
        from urllib.parse import urlparse
        parsed = urlparse(no_url)
        ok_resp = self.client.get(f"{parsed.path}?{parsed.query}")
        self.assertEqual(ok_resp.status_code, 200)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "available")
        self.assertTrue(self.recent_listing.is_active)
        self.assertIsNone(self.recent_listing.availability_hold_at)

        # One-click signed "yes" email link marks sold & deactivates
        yes_url = build_availability_email_action_url(self.recent_listing.listing_id, self.owner.user_id, "yes")
        parsed_yes = urlparse(yes_url)
        yes_resp = self.client.get(f"{parsed_yes.path}?{parsed_yes.query}")
        self.assertEqual(yes_resp.status_code, 200)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "sold")
        self.assertFalse(self.recent_listing.is_active)

    def test_inbox_is_resolved_filter_and_patch_unhold_skips_quota_for_paid_listing(self):
        from LoginAccess.models import InAppNotification, NotificationType
        from Subscriptions.models import SubscriptionPlan, UserSubscription

        now = timezone.now()
        InAppNotification.send_notification(
            recipient=self.owner,
            title="Resolved Notice",
            message="Done",
            notification_type=NotificationType.PROPERTY,
            is_resolved=True,
        )
        InAppNotification.send_notification(
            recipient=self.owner,
            title="Open Hold Notice",
            message="Please confirm",
            notification_type=NotificationType.PROPERTY,
            is_resolved=False,
        )

        self.client.force_authenticate(user=self.owner)
        res = self.client.get("/api/notifications/?is_resolved=false")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        titles = [item["title"] for item in res.data["results"]]
        self.assertIn("Open Hold Notice", titles)
        self.assertNotIn("Resolved Notice", titles)

        # Even if user has max_listings=1 and another active listing, PATCH is_active=true unholds unexpired on_hold listing
        plan = SubscriptionPlan.objects.create(
            name="Single Slot Plan",
            price=Decimal("499.00"),
            duration_days=30,
            max_listings=1,
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.owner,
            plan=plan,
            status="ACTIVE",
            expires_at=now + timedelta(days=30),
        )
        self.sale_listing.availability_status = "on_hold"
        self.sale_listing.is_active = False
        self.sale_listing.availability_hold_at = now
        self.sale_listing.expires_at = now + timedelta(days=10)
        self.sale_listing.save(update_fields=["availability_status", "is_active", "availability_hold_at", "expires_at"])

        patch_resp = self.client.patch(
            f"/api/listings/properties/{self.sale_listing.listing_id}/",
            {"is_active": True},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertTrue(self.sale_listing.is_active)
        self.assertEqual(self.sale_listing.availability_status, "available")
        self.assertIsNone(self.sale_listing.availability_hold_at)

        # Both the original check-in notification and the hold notification are resolved
        unresolved_count = InAppNotification.objects.filter(
            recipient=self.owner,
            metadata__listing_id=self.sale_listing.listing_id,
            is_resolved=False,
        ).count()
        self.assertEqual(unresolved_count, 0)

    def test_mark_available_and_toggle_status_release_temporary_hold(self):
        now = timezone.now()
        self.sale_listing.availability_status = "on_hold"
        self.sale_listing.is_active = False
        self.sale_listing.availability_hold_at = now - timedelta(days=1)
        self.sale_listing.unanswered_availability_checks = 1
        self.sale_listing.save(update_fields=[
            "availability_status",
            "is_active",
            "availability_hold_at",
            "unanswered_availability_checks",
        ])

        self.client.force_authenticate(user=self.owner)
        resp = self.client.post(
            f"/api/listings/properties/{self.sale_listing.listing_id}/mark-available/",
            {},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertTrue(self.sale_listing.is_active)
        self.assertEqual(self.sale_listing.availability_status, "available")
        self.assertIsNone(self.sale_listing.availability_hold_at)
        self.assertEqual(self.sale_listing.unanswered_availability_checks, 0)
    def test_on_hold_receives_renewal_and_single_expiry_alert_and_blocks_expired_toggle(self):
        from Listings.serializers import PropertyReadSerializer
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification

        now = timezone.now()
        # Expiring in 3 days while on_hold -> can_renew=True and receives renewal alert
        self.sale_listing.availability_status = "on_hold"
        self.sale_listing.is_active = False
        self.sale_listing.expires_at = now + timedelta(days=3)
        self.sale_listing.save(update_fields=["availability_status", "is_active", "expires_at"])

        ser_data = PropertyReadSerializer(self.sale_listing).data
        self.assertTrue(ser_data["can_renew"])
        self.assertEqual(ser_data["badge_text"], "Temporary Hold")

        stats = check_expiring_listings_and_notify_task()
        self.assertGreaterEqual(stats["renewal_reminders_sent"], 1)
        self.assertTrue(
            InAppNotification.objects.filter(
                recipient=self.owner,
                action_url=f"/owner/properties/{self.sale_listing.listing_id}/renew",
                title="Listing Expiring in 3 Days",
            ).exists()
        )

        # Now expire the on_hold listing -> single Listing Expired alert & toggle-status blocked
        self.sale_listing.expires_at = now - timedelta(hours=2)
        self.sale_listing.save(update_fields=["expires_at"])

        check_expiring_listings_and_notify_task()
        check_expiring_listings_and_notify_task()
        expired_alerts = InAppNotification.objects.filter(
            recipient=self.owner,
            action_url=f"/owner/properties/{self.sale_listing.listing_id}/renew",
            title="Listing Expired",
        ).count()
        self.assertEqual(expired_alerts, 1)

        self.client.force_authenticate(user=self.owner)
        resp_toggle = self.client.post(
            f"/api/listings/properties/{self.sale_listing.listing_id}/toggle-status/",
            {},
            format="json",
        )
        self.assertEqual(resp_toggle.status_code, status.HTTP_400_BAD_REQUEST)

    def test_muted_in_app_preference_still_tracks_hold_and_signed_email_action_unholds(self):
        from Listings.models import ListingLifecycleConfig
        from Listings.tasks import check_owner_listing_availability_task
        from Listings.utils import build_availability_email_action_url
        from LoginAccess.models import InAppNotification, UserNotificationPreference

        # Dynamic config test (10 days interval, 2 days grace)
        cfg = ListingLifecycleConfig.get_config()
        cfg.availability_check_interval_days = 10
        cfg.availability_hold_grace_days = 2
        cfg.save(update_fields=["availability_check_interval_days", "availability_hold_grace_days"])

        # Mute in-app notifications for owner
        UserNotificationPreference.objects.create(user=self.owner, in_app_enabled=False)

        # recent_listing was approved 10 days ago -> now due under dynamic 10-day config,
        # and tracking still advances even though InAppNotification is suppressed.
        check_owner_listing_availability_task()
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.unanswered_availability_checks, 1)
        self.assertIsNotNone(self.recent_listing.last_availability_check_at)
        self.assertFalse(
            InAppNotification.objects.filter(
                recipient=self.owner,
                metadata__listing_id=self.recent_listing.listing_id,
            ).exists()
        )

        # Advance 2+ days past grace window -> listing transitions to on_hold
        self.recent_listing.last_availability_check_at = timezone.now() - timedelta(days=2, hours=1)
        self.recent_listing.save(update_fields=["last_availability_check_at"])
        stats_hold = check_owner_listing_availability_task()
        self.assertGreaterEqual(stats_hold["temporary_holds"], 1)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "on_hold")
        self.assertFalse(self.recent_listing.is_active)

        # Tampered token rejected
        bad_resp = self.client.get(
            f"/api/listings/properties/{self.recent_listing.listing_id}/availability-check-email-action/?token=tampered"
        )
        self.assertEqual(bad_resp.status_code, 400)

        # One-click signed "no" email link unholds & reactivates without requiring login
        no_url = build_availability_email_action_url(self.recent_listing.listing_id, self.owner.user_id, "no")
        from urllib.parse import urlparse
        parsed = urlparse(no_url)
        ok_resp = self.client.get(f"{parsed.path}?{parsed.query}")
        self.assertEqual(ok_resp.status_code, 200)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "available")
        self.assertTrue(self.recent_listing.is_active)
        self.assertIsNone(self.recent_listing.availability_hold_at)

        # One-click signed "yes" email link marks sold & deactivates
        yes_url = build_availability_email_action_url(self.recent_listing.listing_id, self.owner.user_id, "yes")
        parsed_yes = urlparse(yes_url)
        yes_resp = self.client.get(f"{parsed_yes.path}?{parsed_yes.query}")
        self.assertEqual(yes_resp.status_code, 200)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "sold")
        self.assertFalse(self.recent_listing.is_active)

    def test_inbox_is_resolved_filter_and_patch_unhold_skips_quota_for_paid_listing(self):
        from LoginAccess.models import InAppNotification, NotificationType
        from Subscriptions.models import SubscriptionPlan, UserSubscription

        now = timezone.now()
        InAppNotification.send_notification(
            recipient=self.owner,
            title="Resolved Notice",
            message="Done",
            notification_type=NotificationType.PROPERTY,
            is_resolved=True,
        )
        InAppNotification.send_notification(
            recipient=self.owner,
            title="Open Hold Notice",
            message="Please confirm",
            notification_type=NotificationType.PROPERTY,
            is_resolved=False,
        )

        self.client.force_authenticate(user=self.owner)
        res = self.client.get("/api/notifications/?is_resolved=false")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        titles = [item["title"] for item in res.data["results"]]
        self.assertIn("Open Hold Notice", titles)
        self.assertNotIn("Resolved Notice", titles)

        # Even if user has max_listings=1 and another active listing, PATCH is_active=true unholds unexpired on_hold listing
        plan = SubscriptionPlan.objects.create(
            name="Single Slot Plan",
            price=Decimal("499.00"),
            duration_days=30,
            max_listings=1,
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.owner,
            plan=plan,
            status="ACTIVE",
            expires_at=now + timedelta(days=30),
        )
        self.sale_listing.availability_status = "on_hold"
        self.sale_listing.is_active = False
        self.sale_listing.availability_hold_at = now
        self.sale_listing.expires_at = now + timedelta(days=10)
        self.sale_listing.save(update_fields=["availability_status", "is_active", "availability_hold_at", "expires_at"])

        patch_resp = self.client.patch(
            f"/api/listings/properties/{self.sale_listing.listing_id}/",
            {"is_active": True},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertTrue(self.sale_listing.is_active)
        self.assertEqual(self.sale_listing.availability_status, "available")
        self.assertIsNone(self.sale_listing.availability_hold_at)

        # Re-hold and verify toggle-status also unholds cleanly
        self.sale_listing.availability_status = "on_hold"
        self.sale_listing.is_active = False
        self.sale_listing.availability_hold_at = now
        self.sale_listing.unanswered_availability_checks = 1
        self.sale_listing.save(update_fields=[
            "availability_status",
            "is_active",
            "availability_hold_at",
            "unanswered_availability_checks",
        ])
        resp_toggle = self.client.post(
            f"/api/listings/properties/{self.sale_listing.listing_id}/toggle-status/",
            {},
            format="json",
        )
        self.assertEqual(resp_toggle.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertTrue(self.sale_listing.is_active)
        self.assertEqual(self.sale_listing.availability_status, "available")
        self.assertIsNone(self.sale_listing.availability_hold_at)
        self.assertEqual(self.sale_listing.unanswered_availability_checks, 0)

    def test_on_hold_receives_renewal_and_single_expiry_alert_and_blocks_expired_toggle(self):
        from Listings.serializers import PropertyReadSerializer
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification

        now = timezone.now()
        # Expiring in 3 days while on_hold -> can_renew=True and receives renewal alert
        self.sale_listing.availability_status = "on_hold"
        self.sale_listing.is_active = False
        self.sale_listing.expires_at = now + timedelta(days=3)
        self.sale_listing.save(update_fields=["availability_status", "is_active", "expires_at"])

        ser_data = PropertyReadSerializer(self.sale_listing).data
        self.assertTrue(ser_data["can_renew"])
        self.assertEqual(ser_data["badge_text"], "Temporary Hold")

        stats = check_expiring_listings_and_notify_task()
        self.assertGreaterEqual(stats["renewal_reminders_sent"], 1)
        self.assertTrue(
            InAppNotification.objects.filter(
                recipient=self.owner,
                action_url=f"/owner/properties/{self.sale_listing.listing_id}/renew",
                title="Listing Expiring in 3 Days",
            ).exists()
        )

        # Now expire the on_hold listing -> single Listing Expired alert & toggle-status blocked
        self.sale_listing.expires_at = now - timedelta(hours=2)
        self.sale_listing.save(update_fields=["expires_at"])

        check_expiring_listings_and_notify_task()
        check_expiring_listings_and_notify_task()
        expired_alerts = InAppNotification.objects.filter(
            recipient=self.owner,
            action_url=f"/owner/properties/{self.sale_listing.listing_id}/renew",
            title="Listing Expired",
        ).count()
        self.assertEqual(expired_alerts, 1)

        self.client.force_authenticate(user=self.owner)
        resp_toggle = self.client.post(
            f"/api/listings/properties/{self.sale_listing.listing_id}/toggle-status/",
            {},
            format="json",
        )
        self.assertEqual(resp_toggle.status_code, status.HTTP_400_BAD_REQUEST)

    def test_muted_in_app_preference_still_tracks_hold_and_signed_email_action_unholds(self):
        from Listings.models import ListingLifecycleConfig
        from Listings.tasks import check_owner_listing_availability_task
        from Listings.utils import build_availability_email_action_url
        from LoginAccess.models import InAppNotification, UserNotificationPreference

        # Dynamic config test (10 days interval, 2 days grace)
        cfg = ListingLifecycleConfig.get_config()
        cfg.availability_check_interval_days = 10
        cfg.availability_hold_grace_days = 2
        cfg.save(update_fields=["availability_check_interval_days", "availability_hold_grace_days"])

        # Mute in-app notifications for owner
        UserNotificationPreference.objects.create(user=self.owner, in_app_enabled=False)

        # recent_listing was approved 10 days ago -> now due under dynamic 10-day config,
        # and tracking still advances even though InAppNotification is suppressed.
        check_owner_listing_availability_task()
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.unanswered_availability_checks, 1)
        self.assertIsNotNone(self.recent_listing.last_availability_check_at)
        self.assertFalse(
            InAppNotification.objects.filter(
                recipient=self.owner,
                metadata__listing_id=self.recent_listing.listing_id,
            ).exists()
        )

        # Advance 2+ days past grace window -> listing transitions to on_hold
        self.recent_listing.last_availability_check_at = timezone.now() - timedelta(days=2, hours=1)
        self.recent_listing.save(update_fields=["last_availability_check_at"])
        stats_hold = check_owner_listing_availability_task()
        self.assertGreaterEqual(stats_hold["temporary_holds"], 1)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "on_hold")
        self.assertFalse(self.recent_listing.is_active)

        # Tampered token rejected
        bad_resp = self.client.get(
            f"/api/listings/properties/{self.recent_listing.listing_id}/availability-check-email-action/?token=tampered"
        )
        self.assertEqual(bad_resp.status_code, 400)

        # One-click signed "no" email link unholds & reactivates without requiring login
        no_url = build_availability_email_action_url(self.recent_listing.listing_id, self.owner.user_id, "no")
        from urllib.parse import urlparse
        parsed = urlparse(no_url)
        ok_resp = self.client.get(f"{parsed.path}?{parsed.query}")
        self.assertEqual(ok_resp.status_code, 200)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "available")
        self.assertTrue(self.recent_listing.is_active)
        self.assertIsNone(self.recent_listing.availability_hold_at)

        # One-click signed "yes" email link marks sold & deactivates
        yes_url = build_availability_email_action_url(self.recent_listing.listing_id, self.owner.user_id, "yes")
        parsed_yes = urlparse(yes_url)
        yes_resp = self.client.get(f"{parsed_yes.path}?{parsed_yes.query}")
        self.assertEqual(yes_resp.status_code, 200)
        self.recent_listing.refresh_from_db()
        self.assertEqual(self.recent_listing.availability_status, "sold")
        self.assertFalse(self.recent_listing.is_active)

    def test_inbox_is_resolved_filter_and_patch_unhold_skips_quota_for_paid_listing(self):
        from LoginAccess.models import InAppNotification, NotificationType
        from Subscriptions.models import SubscriptionPlan, UserSubscription

        now = timezone.now()
        InAppNotification.send_notification(
            recipient=self.owner,
            title="Resolved Notice",
            message="Done",
            notification_type=NotificationType.PROPERTY,
            is_resolved=True,
        )
        InAppNotification.send_notification(
            recipient=self.owner,
            title="Open Hold Notice",
            message="Please confirm",
            notification_type=NotificationType.PROPERTY,
            is_resolved=False,
        )

        self.client.force_authenticate(user=self.owner)
        res = self.client.get("/api/notifications/?is_resolved=false")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        titles = [item["title"] for item in res.data["results"]]
        self.assertIn("Open Hold Notice", titles)
        self.assertNotIn("Resolved Notice", titles)

        # Even if user has max_listings=1 and another active listing, PATCH is_active=true unholds unexpired on_hold listing
        plan = SubscriptionPlan.objects.create(
            name="Single Slot Plan",
            price=Decimal("499.00"),
            duration_days=30,
            max_listings=1,
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.owner,
            plan=plan,
            status="ACTIVE",
            expires_at=now + timedelta(days=30),
        )
        self.sale_listing.availability_status = "on_hold"
        self.sale_listing.is_active = False
        self.sale_listing.availability_hold_at = now
        self.sale_listing.expires_at = now + timedelta(days=10)
        self.sale_listing.save(update_fields=["availability_status", "is_active", "availability_hold_at", "expires_at"])

        patch_resp = self.client.patch(
            f"/api/listings/properties/{self.sale_listing.listing_id}/",
            {"is_active": True},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.sale_listing.refresh_from_db()
        self.assertTrue(self.sale_listing.is_active)
        self.assertEqual(self.sale_listing.availability_status, "available")
        self.assertIsNone(self.sale_listing.availability_hold_at)













from django.test import override_settings


class PaymentGateAndBoostPlanTests(TestCase):
    """Verify default boost plans exist and paid listing actions cannot activate before payment."""

    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            email="pg_owner@test.com",
            password="pass1234",
            name="PG Owner",
            role="OWNER",
            mobile_number="9876543111",
        )
        self.other_owner = User.objects.create_user(
            email="pg_other@test.com",
            password="pass1234",
            name="PG Other",
            role="OWNER",
            mobile_number="9876543112",
        )
        from Subscriptions.models import PlanRole, PlanType, SubscriptionPlan

        self.paid_plan = SubscriptionPlan.objects.create(
            name="Owner Paid Post Plan",
            code="owner-paid-post-pg",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.OWNER,
            price=Decimal("499.00"),
            duration_days=30,
            listing_duration_days=30,
            is_active=True,
        )
        self.unpaid_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="Unpaid Approved Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="100 Test Road",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=False,
            requires_payment=True,
            payment_status="pending",
            selected_plan=self.paid_plan,
            selected_plan_name=self.paid_plan.name,
            selected_plan_price=self.paid_plan.price,
            request_verified_tag=True,
            verification_fee_paid=False,
        )
        self.active_listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_type="Sale",
            listing_title="Active Paid Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="200 Test Road",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            requires_payment=False,
            payment_status="paid",
            selected_plan=self.paid_plan,
            expires_at=timezone.now() + timedelta(days=20),
        )

    def test_only_admin_configured_boost_plans_are_returned(self):
        """Without admin-configured SHOW_ON_TOP plans, boost endpoints return [] and block initiation."""
        from Subscriptions.models import PlanRole, PlanType, SubscriptionPlan

        resp_prop_empty = self.client.get("/api/listings/boost-plans/?role=OWNER")
        self.assertEqual(resp_prop_empty.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_prop_empty.data, [])

        resp_sp_empty = self.client.get("/api/service-providers/boost-plans/")
        self.assertEqual(resp_sp_empty.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_sp_empty.data, [])

        self.client.force_authenticate(user=self.owner)
        init_blocked = self.client.post(
            f"/api/listings/properties/{self.active_listing.listing_id}/boost/",
            {"duration_days": 7},
            format="json",
        )
        self.assertEqual(init_blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(init_blocked.data.get("code"), "PLAN_REQUIRED")

        admin_sp_plan = SubscriptionPlan.objects.create(
            name="Admin SP 15d Boost",
            code="admin-sp-15d-boost",
            plan_type=PlanType.SHOW_ON_TOP,
            role_type=PlanRole.SERVICE_PROVIDER,
            price=Decimal("899.00"),
            gst_percentage=Decimal("18.00"),
            duration_days=15,
            is_active=True,
        )
        resp_sp = self.client.get("/api/service-providers/boost-plans/")
        self.assertEqual(resp_sp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_sp.data), 1)
        self.assertEqual(resp_sp.data[0]["id"], admin_sp_plan.id)
        self.assertEqual(resp_sp.data[0]["total_price"], 1060.82)

    def test_unpaid_property_cannot_activate_via_toggle_or_availability(self):
        """Toggle-status and availability endpoints must keep unpaid listings inactive."""
        self.client.force_authenticate(user=self.owner)

        toggle_resp = self.client.post(
            f"/api/listings/properties/{self.unpaid_listing.listing_id}/toggle-status/",
            {},
            format="json",
        )
        self.assertEqual(toggle_resp.status_code, status.HTTP_402_PAYMENT_REQUIRED)
        self.assertEqual(toggle_resp.data.get("code"), "PAYMENT_REQUIRED")
        self.unpaid_listing.refresh_from_db()
        self.assertFalse(self.unpaid_listing.is_active)

        avail_resp = self.client.post(
            f"/api/listings/properties/{self.unpaid_listing.listing_id}/availability/",
            {"status": "available"},
            format="json",
        )
        self.assertEqual(avail_resp.status_code, status.HTTP_200_OK)
        self.unpaid_listing.refresh_from_db()
        self.assertFalse(self.unpaid_listing.is_active)

    def test_unpaid_service_listing_cannot_activate_via_toggle(self):
        """Approved unpaid service listing cannot be activated via toggle-active."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus, ServiceProviderProfile

        sp_user = User.objects.create_user(
            email="pg_sp@test.com",
            password="pass1234",
            name="PG SP",
            role="SERVICE_PROVIDER",
            mobile_number="9876543113",
        )
        profile = ServiceProviderProfile.objects.create(
            user=sp_user,
            business_name="PG Plumbing",
            city="Bhubaneswar",
        )
        srv = ProviderServiceListing.objects.create(
            user=sp_user,
            provider=profile,
            title="Unpaid Service",
            provider_type="plumbing",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            is_active=False,
            requires_payment=True,
            payment_status="unpaid",
        )
        self.client.force_authenticate(user=sp_user)
        resp = self.client.post(
            f"/api/service-providers/service-listings/{srv.listing_id}/toggle-active/",
            {},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_402_PAYMENT_REQUIRED)
        srv.refresh_from_db()
        self.assertFalse(srv.is_active)

    @override_settings(RAZORPAY_KEY_ID="rzp_live_RealKey123", RAZORPAY_KEY_SECRET="real_secret_xyz", TESTING=False)
    def test_production_mode_rejects_missing_or_mock_signatures(self):
        """When not in test-runner/mock mode, missing or mock signatures cannot activate paid actions."""
        import hashlib
        import hmac
        from unittest.mock import patch
        from Payments.models import PaymentStatus, PaymentTransaction

        self.client.force_authenticate(user=self.owner)
        with patch("LoginAccess.services._is_test_runner", return_value=False):
            # 1. Missing signature on verify-plan-payment
            resp_empty = self.client.post(
                f"/api/listings/properties/{self.unpaid_listing.listing_id}/verify-plan-payment/",
                {},
                format="json",
            )
            self.assertEqual(resp_empty.status_code, status.HTTP_400_BAD_REQUEST)
            self.unpaid_listing.refresh_from_db()
            self.assertFalse(self.unpaid_listing.is_active)
            self.assertEqual(self.unpaid_listing.payment_status, "pending")

            # 2. Mock prefixes rejected on verify-plan-payment & verify-verification-payment
            resp_mock = self.client.post(
                f"/api/listings/properties/{self.unpaid_listing.listing_id}/verify-plan-payment/",
                {
                    "razorpay_order_id": "order_mock_fake_1",
                    "razorpay_payment_id": "pay_mock_fake_1",
                    "razorpay_signature": "mock_sig_fake",
                },
                format="json",
            )
            self.assertEqual(resp_mock.status_code, status.HTTP_400_BAD_REQUEST)
            self.unpaid_listing.refresh_from_db()
            self.assertFalse(self.unpaid_listing.is_active)

            resp_verif_mock = self.client.post(
                f"/api/listings/properties/{self.unpaid_listing.listing_id}/verify-verification-payment/",
                {
                    "order_id": "order_verif_fake_1",
                    "payment_id": "pay_test_fake_1",
                },
                format="json",
            )
            self.assertEqual(resp_verif_mock.status_code, status.HTTP_400_BAD_REQUEST)
            self.unpaid_listing.refresh_from_db()
            self.assertFalse(self.unpaid_listing.verification_fee_paid)

            # 3. Boost verification requires valid HMAC + matching PaymentTransaction
            PaymentTransaction.objects.create(
                user=self.owner,
                purpose="PROPERTY_BOOST",
                plan_type="SHOW_ON_TOP",
                reference_id=f"BOOST_{self.active_listing.listing_id}",
                amount=Decimal("499.00"),
                total_amount=Decimal("499.00"),
                status=PaymentStatus.PENDING,
                gateway_order_id="order_live_boost_1",
                gateway_response={"listing_id": self.active_listing.listing_id, "duration_days": 7},
            )
            bad_boost = self.client.post(
                f"/api/listings/properties/{self.active_listing.listing_id}/boost/verify/",
                {
                    "razorpay_order_id": "order_live_boost_1",
                    "razorpay_payment_id": "pay_live_boost_1",
                    "razorpay_signature": "mock_sig_bypass",
                },
                format="json",
            )
            self.assertEqual(bad_boost.status_code, status.HTTP_400_BAD_REQUEST)
            self.active_listing.refresh_from_db()
            self.assertFalse(self.active_listing.is_featured)

            valid_sig = hmac.new(
                b"real_secret_xyz",
                b"order_live_boost_1|pay_live_boost_1",
                hashlib.sha256,
            ).hexdigest()
            with patch("razorpay.Client") as mock_rzp_cls:
                mock_rzp_cls.return_value.utility.verify_payment_signature.return_value = None
                good_boost = self.client.post(
                    f"/api/listings/properties/{self.active_listing.listing_id}/boost/verify/",
                    {
                        "razorpay_order_id": "order_live_boost_1",
                        "razorpay_payment_id": "pay_live_boost_1",
                        "razorpay_signature": valid_sig,
                    },
                    format="json",
                )
            self.assertEqual(good_boost.status_code, status.HTTP_200_OK, good_boost.data)
            self.active_listing.refresh_from_db()
            self.assertTrue(self.active_listing.is_featured)
            self.assertEqual(self.active_listing.featured_fee_paid, Decimal("499.00"))

    def test_boost_initiate_ignores_client_amount_tamper_and_verify_prevents_order_replay(self):
        """Boost initiation uses server-side plan price and boost verify rejects mismatched orders."""
        from unittest.mock import patch
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole

        plan_7d = SubscriptionPlan.objects.create(
            name="Owner 7 Days Boost",
            code="owner-7d-boost-pg",
            plan_type=PlanType.SHOW_ON_TOP,
            role_type=PlanRole.OWNER,
            price=Decimal("499.00"),
            duration_days=7,
            is_active=True,
        )

        self.client.force_authenticate(user=self.owner)
        with patch("razorpay.Client") as mock_rzp_cls:
            mock_rzp_cls.return_value.order.create.return_value = {"id": "order_mock_srvprice_1"}
            init_resp = self.client.post(
                f"/api/listings/properties/{self.active_listing.listing_id}/boost/",
                {"plan_id": plan_7d.id, "amount": 1},
                format="json",
            )
        self.assertEqual(init_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(init_resp.data["base_amount"], float(plan_7d.price))

        # Other user cannot replay owner's boost order against another listing
        other_listing = PropertyListing.objects.create(
            user=self.other_owner.user_id,
            listing_type="Sale",
            listing_title="Other Flat",
            sale_type="Resale",
            property_type="Flat",
            full_address="300 Test Road",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
            expires_at=timezone.now() + timedelta(days=20),
        )
        self.client.force_authenticate(user=self.other_owner)
        replay_resp = self.client.post(
            f"/api/listings/properties/{other_listing.listing_id}/boost/verify/",
            {
                "razorpay_order_id": "order_mock_srvprice_1",
                "razorpay_payment_id": "pay_mock_replay_1",
                "razorpay_signature": "mock_sig",
            },
            format="json",
        )
        self.assertEqual(replay_resp.status_code, status.HTTP_403_FORBIDDEN)
        other_listing.refresh_from_db()
        self.assertFalse(other_listing.is_featured)
