from decimal import Decimal
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from AgentCommission.models import CommissionDeal, DealCategory, DealStatus
from Builder.models import BuilderProject, BuilderLead, ProjectUnitConfiguration
from BuyerPortal.models import RecentlyViewedProperty
from Enquiry.models import Enquiry, RevealedContact
from Inspection.models import InspectionSlot, InspectionStatus
from Listings.models import PropertyListing
from LoginAccess.models import Admin, AgentProfile, UserRoles
from Payments.models import PaymentTransaction, PaymentPurpose, PaymentStatus
from Subscriptions.models import SubscriptionPlan, UserSubscription
from Analytics.models import DailyAnalyticsSnapshot
from Analytics.services import generate_daily_analytics_snapshot


class AgentAnalyticsDashboardTests(APITestCase):
    def setUp(self):
        # 1. Create CityNest Field Agent
        self.field_agent = Admin.objects.create(
            user_id="CNA990001",
            name="Rahul Field Agent",
            email="rahul.field@citynest.test",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
            verification_status="VERIFIED",
        )
        self.field_agent.set_password("pass1234")
        self.field_agent.save()

        # 2. Create Third-Party Builder Agent (Commercial Broker)
        self.builder_agent = Admin.objects.create(
            user_id="BA990002",
            name="Apex Broker Partner",
            email="apex.broker@realty.test",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            verification_status="VERIFIED",
        )
        self.builder_agent.set_password("pass1234")
        self.builder_agent.save()

        self.agent_profile = AgentProfile.objects.create(
            user=self.builder_agent,
            agency_name="Apex Realty Consultants",
            deals_closed=5,
            experience_years=8,
        )

        # 3. Create Admin user
        self.admin_user = Admin.objects.create(
            user_id="A990003",
            name="Super Admin",
            email="admin@citynest.test",
            role=UserRoles.ADMIN,
            is_active=True,
            is_admin=True,
        )
        self.admin_user.set_password("pass1234")
        self.admin_user.save()

        # 4. Create property listings
        self.assigned_prop_1 = PropertyListing.objects.create(
            listing_id="LST-CNA-001",
            user="OW990010",
            listing_title="Assigned Villa 1",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Villa",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("8500000.00"),
            assigned_agent=self.field_agent,
            verification_status="verified",
            is_active=True,
            views_count=150,
        )
        self.assigned_prop_2 = PropertyListing.objects.create(
            listing_id="LST-CNA-002",
            user="OW990011",
            listing_title="Assigned Flat 2",
            listing_type="Rent",
            sale_type="Resale",
            property_type="Flat",
            full_address="Saheed Nagar, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("25000.00"),
            assigned_agent=self.field_agent,
            verification_status="pending",
            is_active=False,
            views_count=80,
        )

        self.owned_prop_1 = PropertyListing.objects.create(
            listing_id="LST-BA-001",
            user=self.builder_agent.user_id,
            listing_title="Apex Luxury Apartment 1",
            listing_type="Sale",
            sale_type="New",
            property_type="Flat",
            full_address="Khandagiri, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("12000000.00"),
            is_active=True,
            views_count=450,
        )
        self.owned_prop_2 = PropertyListing.objects.create(
            listing_id="LST-BA-002",
            user=self.builder_agent.user_id,
            listing_title="Apex Commercial Office 2",
            listing_type="Rent",
            sale_type="Commercial",
            property_type="Commercial",
            full_address="Chandrasekharpur, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("75000.00"),
            is_active=True,
            views_count=320,
        )

        # 5. Inspection Slot for CityNest Field Agent
        InspectionSlot.objects.create(
            listing_id="LST-CNA-001",
            agent=self.field_agent,
            buyer_name="Client Test",
            buyer_mobile="9876543210",
            scheduled_datetime=timezone.now(),
            status=InspectionStatus.COMPLETED,
        )

        # 6. Commission Deals for Field Agent (staff payout)
        CommissionDeal.objects.create(
            deal_id="COM0101260001",
            agent=self.field_agent,
            category=DealCategory.RESIDENTIAL_SALE,
            listing_id="LST-CNA-001",
            property_title="Assigned Villa 1",
            client_name="Buyer Test",
            client_mobile="9876543210",
            deal_value=Decimal("8500000.00"),
            commission_rate=Decimal("2.00"),
            total_commission=Decimal("170000.00"),
            agent_payout=Decimal("50000.00"),
            platform_revenue=Decimal("120000.00"),
            status=DealStatus.PAID,
        )
        CommissionDeal.objects.create(
            deal_id="COM0101260002",
            agent=self.field_agent,
            category=DealCategory.RESIDENTIAL_RENT,
            listing_id="LST-CNA-002",
            property_title="Assigned Flat 2",
            client_name="Tenant Test",
            client_mobile="9876543211",
            deal_value=Decimal("25000.00"),
            commission_rate=Decimal("5.00"),
            total_commission=Decimal("1250.00"),
            agent_payout=Decimal("1000.00"),
            platform_revenue=Decimal("250.00"),
            status=DealStatus.APPROVED,
        )

        # 7. Buyer Enquiries & Revealed Contacts on Builder Agent's properties
        Enquiry.objects.create(
            listing_id="LST-BA-001",
            name="Buyer One",
            mobile="9123456780",
            message="Interested in visiting",
            status="new",
        )
        Enquiry.objects.create(
            listing_id="LST-BA-002",
            name="Buyer Two",
            mobile="9123456781",
            message="Commercial space details",
            status="contacted",
        )
        RevealedContact.objects.create(
            buyer=self.field_agent,
            listing_id="LST-BA-001",
        )

    def test_citynest_field_agent_dashboard(self):
        self.client.force_authenticate(user=self.field_agent)
        response = self.client.get("/api/analytics/agent/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.data
        self.assertEqual(data["agent_type"], "CITY_NEST_AGENT")
        self.assertEqual(data["role_display"], "CityNest Field Agent")
        self.assertEqual(data["agent_id"], "CNA990001")
        self.assertEqual(data["total_assigned_listings"], 2)
        self.assertEqual(data["active_assigned_listings"], 1)
        self.assertEqual(data["completed_verifications"], 1)
        self.assertEqual(data["pending_verifications"], 1)
        self.assertEqual(data["assigned_inspections"], 1)
        self.assertEqual(data["completed_inspections"], 1)
        self.assertEqual(data["deals_closed"], 2)
        self.assertEqual(data["total_commission_earned"], 51000.0)
        self.assertEqual(data["paid_payout"], 50000.0)
        self.assertEqual(data["pending_payout"], 1000.0)

        # Dedicated alias endpoint
        dedicated_res = self.client.get("/api/analytics/city-nest-agent/dashboard/")
        self.assertEqual(dedicated_res.status_code, status.HTTP_200_OK)
        self.assertEqual(dedicated_res.data["agent_type"], "CITY_NEST_AGENT")

    def test_third_party_builder_agent_dashboard(self):
        self.client.force_authenticate(user=self.builder_agent)
        response = self.client.get("/api/analytics/agent/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.data
        self.assertEqual(data["agent_type"], "BUILDER_AGENT")
        self.assertEqual(data["role_display"], "Third-Party Broker / Builder Agent")
        self.assertEqual(data["agent_id"], "BA990002")
        self.assertEqual(data["agency_name"], "Apex Realty Consultants")

        # total_commission_earned must NOT be present
        self.assertNotIn("total_commission_earned", data)
        self.assertNotIn("formatted_commission_earned", data)

        # Inspections must be 0 for third party broker
        self.assertEqual(data["assigned_inspections"], 0)

        # Real listing metrics from owned properties
        self.assertEqual(data["total_listings"], 2)
        self.assertEqual(data["active_listings"], 2)
        self.assertEqual(data["total_views"], 770)  # 450 + 320

        # Real lead enquiries on their properties
        self.assertEqual(data["total_enquiries"], 2)
        self.assertEqual(data["unread_enquiries"], 1)
        self.assertEqual(data["contact_reveals"], 1)

        # Profile deals closed & sales volume
        self.assertEqual(data["deals_closed"], 5)
        self.assertIn("total_sales_volume", data)
        self.assertIn("formatted_sales_volume", data)

        # Dedicated alias endpoint
        dedicated_res = self.client.get("/api/analytics/builder-agent/dashboard/")
        self.assertEqual(dedicated_res.status_code, status.HTTP_200_OK)
        self.assertEqual(dedicated_res.data["agent_type"], "BUILDER_AGENT")
        self.assertNotIn("total_commission_earned", dedicated_res.data)

    def test_admin_role_preview_switch(self):
        self.client.force_authenticate(user=self.admin_user)

        res_ba = self.client.get("/api/analytics/agent/dashboard/?role=builder_agent")
        self.assertEqual(res_ba.status_code, status.HTTP_200_OK)
        self.assertEqual(res_ba.data["agent_type"], "BUILDER_AGENT")
        self.assertNotIn("total_commission_earned", res_ba.data)

        res_cna = self.client.get("/api/analytics/agent/dashboard/?role=city_nest_agent")
        self.assertEqual(res_cna.status_code, status.HTTP_200_OK)
        self.assertEqual(res_cna.data["agent_type"], "CITY_NEST_AGENT")
        self.assertIn("total_commission_earned", res_cna.data)


class AdminAnalyticsDashboardTests(APITestCase):
    def setUp(self):
        self.admin = Admin.objects.create(
            user_id="A991001",
            name="Platform Admin",
            email="admin@citynest.io",
            role=UserRoles.ADMIN,
            is_active=True,
            is_admin=True,
        )
        self.admin.set_password("pass1234")
        self.admin.save()

        self.buyer = Admin.objects.create(
            user_id="BU991002",
            name="Regular Buyer",
            email="buyer@citynest.io",
            role=UserRoles.BUYER,
            is_active=True,
        )
        self.buyer.set_password("pass1234")
        self.buyer.save()

        # Add sample property listing
        self.prop = PropertyListing.objects.create(
            listing_id="LST-ADM-001",
            user="OW991003",
            listing_title="Admin Test Flat",
            listing_type="Sale",
            property_type="Flat",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("6000000.00"),
            is_active=True,
        )

        # Add sample Enquiry
        self.enquiry = Enquiry.objects.create(
            listing_id="LST-ADM-001",
            name="Test Lead",
            mobile="9876543299",
            status="new",
        )

        # Add sample deal
        CommissionDeal.objects.create(
            deal_id="DEAL-ADM-01",
            agent=self.admin,
            category=DealCategory.RESIDENTIAL_SALE,
            property_title="Admin Test Flat",
            client_name="Admin Test Client",
            client_mobile="9876543210",
            deal_value=Decimal("6000000.00"),
            commission_rate=Decimal("2.00"),
            total_commission=Decimal("120000.00"),
            agent_payout=Decimal("30000.00"),
            platform_revenue=Decimal("90000.00"),
            status=DealStatus.PAID,
            deal_date=timezone.localdate(),
        )

    def test_admin_dashboard_overview_real_kpis(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/analytics/admin/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data

        self.assertEqual(data["active_listings"], 1)
        self.assertEqual(data["total_listings"], 1)
        self.assertEqual(data["new_enquiries"], 1)
        self.assertEqual(data["total_enquiries"], 1)
        self.assertNotEqual(data["daily_visitors"], 1842)  # No fake 1842 visitors
        self.assertIn("enquiry_vs_sale", data)
        self.assertEqual(len(data["enquiry_vs_sale"]["months"]), 12)
        self.assertEqual(len(data["enquiry_vs_sale"]["enquiries"]), 12)
        self.assertIn("city_performance", data)
        self.assertTrue(any(c["city"] == "Bhubaneswar" for c in data["city_performance"]))

    def test_admin_revenue_page_real_metrics(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/analytics/admin/revenue/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data

        self.assertIn("kpi_metrics", data)
        self.assertIn("subscription_plans", data)
        self.assertIn("upcoming_renewals", data)
        self.assertNotIn("Sai Developers", [r["user"] for r in data["upcoming_renewals"]])

    def test_admin_revenue_charts(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/analytics/admin/revenue-charts/?months=3")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 3)

    def test_admin_city_performance(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/analytics/admin/city-performance/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(any(c["city"] == "Bhubaneswar" for c in response.data))

        # Check locality details under Bhubaneswar
        bbsr = next(c for c in response.data if c["city"] == "Bhubaneswar")
        self.assertIn("localities", bbsr)
        self.assertTrue(len(bbsr["localities"]) >= 1)
        patia = next(l for l in bbsr["localities"] if l["locality"] == "Patia")
        self.assertEqual(patia["listings_count"], 1)
        self.assertEqual(patia["active_leads"], 1)
        self.assertEqual(patia["share_pct"], 100.0)

        # Test filter by city query param
        filtered_res = self.client.get("/api/analytics/admin/city-performance/?city=Bhubaneswar")
        self.assertEqual(filtered_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(filtered_res.data), 1)
        self.assertEqual(filtered_res.data[0]["city"], "Bhubaneswar")

        # Test view=localities flat list
        loc_res = self.client.get("/api/analytics/admin/city-performance/?city=Bhubaneswar&view=localities")
        self.assertEqual(loc_res.status_code, status.HTTP_200_OK)
        self.assertTrue(any(l["locality"] == "Patia" for l in loc_res.data))

    def test_admin_data_export_utf8_bom_and_new_types(self):
        self.client.force_authenticate(user=self.admin)
        for report in ["listings", "deals", "revenue", "subscriptions", "service-providers"]:
            response = self.client.get(f"/api/analytics/admin/export/{report}/")
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertTrue(
                response.content.startswith(b"\xef\xbb\xbf"),
                f"Export {report} must start with UTF-8 BOM"
            )

        # Test date filtered export
        today_str = timezone.localdate().strftime("%Y-%m-%d")
        filtered_res = self.client.get(f"/api/analytics/admin/export/listings/?start_date={today_str}&end_date={today_str}")
        self.assertEqual(filtered_res.status_code, status.HTTP_200_OK)

    def test_admin_endpoints_forbidden_for_non_admins(self):
        self.client.force_authenticate(user=self.buyer)
        endpoints = [
            "/api/analytics/admin/dashboard/",
            "/api/analytics/admin/revenue/",
            "/api/analytics/admin/revenue-charts/",
            "/api/analytics/admin/city-performance/",
            "/api/analytics/admin/export/listings/",
        ]
        for ep in endpoints:
            res = self.client.get(ep)
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class OwnerDashboardAnalyticsTests(APITestCase):
    def setUp(self):
        self.owner = Admin.objects.create(
            user_id="OW992001",
            name="Property Owner",
            email="owner@citynest.io",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.owner.set_password("pass1234")
        self.owner.save()

        self.buyer = Admin.objects.create(
            user_id="BU992002",
            name="Buyer User",
            email="buyer2@citynest.io",
            role=UserRoles.BUYER,
            is_active=True,
        )
        self.buyer.set_password("pass1234")
        self.buyer.save()

        self.prop = PropertyListing.objects.create(
            listing_id="LST-OW-001",
            user=self.owner.user_id,
            listing_title="Owner Luxury Villa",
            listing_type="Sale",
            property_type="Villa",
            city="Bhubaneswar",
            locality="Patia",
            property_price=Decimal("15000000.00"),
            moderation_status="approved",
            is_active=True,
            views_count=200,
        )

        Enquiry.objects.create(
            listing_id=self.prop.listing_id,
            name="Enquirer 1",
            mobile="9876543210",
            status="new",
        )

    def test_owner_dashboard_success_and_kpis(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get("/api/analytics/owner/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data

        self.assertEqual(data["active_listings"], 1)
        self.assertEqual(data["total_listings"], 1)
        self.assertEqual(data["total_enquiries"], 1)
        self.assertEqual(data["total_views"], 200)
        self.assertIn("chart", data)
        self.assertEqual(len(data["chart"]["labels"]), 7)
        self.assertIn("my_properties", data)
        self.assertEqual(len(data["my_properties"]), 1)

    def test_owner_dashboard_forbidden_for_buyers(self):
        self.client.force_authenticate(user=self.buyer)
        response = self.client.get("/api/analytics/owner/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class BuyerDashboardAnalyticsTests(APITestCase):
    def setUp(self):
        self.buyer = Admin.objects.create(
            user_id="BU993001",
            name="Ananya Buyer",
            email="ananya@buyer.test",
            role=UserRoles.BUYER,
            is_active=True,
        )
        self.buyer.set_password("pass1234")
        self.buyer.save()

        self.owner = Admin.objects.create(
            user_id="OW993002",
            name="Owner Test",
            email="owner@test.io",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.owner.set_password("pass1234")
        self.owner.save()

        self.prop_1 = PropertyListing.objects.create(
            listing_id="LST-BU-001",
            user=self.owner.user_id,
            listing_title="Buyer Viewed Prop 1",
            listing_type="Sale",
            property_type="Flat",
            city="Bhubaneswar",
            property_price=Decimal("4500000.00"),
            is_active=True,
        )
        self.prop_2 = PropertyListing.objects.create(
            listing_id="LST-BU-002",
            user=self.owner.user_id,
            listing_title="Buyer Viewed Prop 2",
            listing_type="Rent",
            property_type="House",
            city="Bhubaneswar",
            property_price=Decimal("20000.00"),
            is_active=True,
        )

        RecentlyViewedProperty.objects.create(buyer=self.buyer, listing=self.prop_1)
        RecentlyViewedProperty.objects.create(buyer=self.buyer, listing=self.prop_2)

    def test_buyer_dashboard_real_properties_viewed(self):
        self.client.force_authenticate(user=self.buyer)
        response = self.client.get("/api/analytics/buyer/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Must reflect the 2 real properties viewed, NOT fake 142
        self.assertEqual(response.data["properties_viewed"], 2)

    def test_buyer_dashboard_forbidden_for_owner(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get("/api/analytics/buyer/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class BuilderDashboardAnalyticsTests(APITestCase):
    def setUp(self):
        self.builder = Admin.objects.create(
            user_id="BL994001",
            name="Utkal Builders",
            email="info@utkalbuilders.test",
            role=UserRoles.BUILDER,
            is_active=True,
        )
        self.builder.set_password("pass1234")
        self.builder.save()

        self.buyer = Admin.objects.create(
            user_id="BU994002",
            name="Buyer User",
            email="buyer@utkal.test",
            role=UserRoles.BUYER,
            is_active=True,
        )
        self.buyer.set_password("pass1234")
        self.buyer.save()

        self.project = BuilderProject.objects.create(
            builder=self.builder,
            project_name="Utkal Heights",
            project_type="Residential",
            city="Bhubaneswar",
            moderation_status="approved",
            is_active=True,
        )

        self.unit_cfg = ProjectUnitConfiguration.objects.create(
            project=self.project,
            config_name="3 BHK Luxury",
            bhk_type="3 BHK",
            starting_price=Decimal("8000000.00"),
            units_count=10,
            units_available=8,  # 2 units sold
        )

        BuilderLead.objects.create(
            project=self.project,
            name="Prospective Buyer",
            mobile="9988776655",
        )

    def test_builder_dashboard_real_inventory_and_revenue(self):
        self.client.force_authenticate(user=self.builder)
        response = self.client.get("/api/analytics/builder/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data

        self.assertEqual(data["total_projects"], 1)
        self.assertEqual(data["active_projects"], 1)
        self.assertEqual(data["total_units"], 10)
        self.assertEqual(data["active_units"], 8)
        self.assertEqual(data["unit_inventory"]["sold"], 2)
        self.assertEqual(data["total_enquiries"], 1)
        # Revenue: 2 sold * 8,000,000 = 16,000,000
        self.assertEqual(data["total_revenue"], 16000000.0)
        self.assertEqual(data["conversion_rate_percentage"], 20.0)

    def test_builder_dashboard_forbidden_for_buyers(self):
        self.client.force_authenticate(user=self.buyer)
        response = self.client.get("/api/analytics/builder/dashboard/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class DailyAnalyticsSnapshotServiceTests(APITestCase):
    def test_generate_daily_analytics_snapshot(self):
        today = timezone.localdate()
        snapshot = generate_daily_analytics_snapshot(target_date=today)
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot.date, today)
        self.assertTrue(DailyAnalyticsSnapshot.objects.filter(date=today).exists())

    def test_generate_daily_snapshot_management_command(self):
        from django.core.management import call_command
        from io import StringIO
        out = StringIO()
        call_command("generate_daily_snapshot", stdout=out)
        self.assertIn("Successfully saved snapshot", out.getvalue())



class PropertyPriceInsightsTests(APITestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def test_public_access_price_insights(self):
        """Endpoint should be public without authentication."""
        response = self.client.get("/api/analytics/price-insights/?city=Bhubaneswar")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["city"], "Bhubaneswar")
        self.assertIn("card_1_price_trend", data)
        self.assertIn("card_2_asking_price", data)
        self.assertIn("card_3_govt_registrations", data)
        self.assertIn("card_4_micromarkets", data)

    def test_city_switch_cuttack(self):
        """Switching city to Cuttack returns Cuttack data."""
        response = self.client.get("/api/analytics/price-insights/?city=Cuttack")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["city"], "Cuttack")
        self.assertTrue(len(data["available_cities"]) >= 9)

    def test_govt_registration_card_metrics(self):
        """Card 3 should have period label, transactions, gross value, and rate."""
        response = self.client.get("/api/analytics/price-insights/?city=Bhubaneswar")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        c3 = response.json()["card_3_govt_registrations"]
        self.assertIn("period_label", c3)
        self.assertGreater(c3["sales_transactions"], 0)
        self.assertGreater(c3["gross_sales_value_cr"], 0)
        self.assertGreater(c3["registered_rate_per_sqft"], 0)

    def test_unknown_city_returns_404_no_db_pollution(self):
        """Querying an unknown city should return 404 without polluting DB."""
        from Analytics.models import CityMarketInsight
        initial_count = CityMarketInsight.objects.count()
        response = self.client.get("/api/analytics/price-insights/?city=random_fake_city_xyz")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(CityMarketInsight.objects.count(), initial_count)

    def test_disclaimer_and_clickable_micromarkets_present(self):
        """API should include disclaimer and clickable micromarket items."""
        response = self.client.get("/api/analytics/price-insights/?city=Bhubaneswar")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertIn("disclaimer", data)
        self.assertTrue(len(data["disclaimer"]) > 20)
        items = data["card_4_micromarkets"]["items"]
        self.assertTrue(len(items) > 0)
        self.assertIn("slug", items[0])
        self.assertIn("search_url", items[0])
