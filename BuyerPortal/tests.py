from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from django.core.cache import cache

from LoginAccess.models import Admin, AgentProfile, UserRoles
from Listings.models import PropertyListing
from Enquiry.models import Enquiry


class BuyerTopAgentsDynamicRankingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        # Agent 1: Top agent manually marked with is_top_agent=True
        self.agent_top = Admin.objects.create_user(
            name="Rajesh Sharma",
            mobile_number="9876543210",
            email="topagent@citynest.com",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
            city="Bhubaneswar",
        )
        AgentProfile.objects.create(
            user=self.agent_top,
            agency_name="Apex Realty Solutions",
            is_top_agent=True,
            display_order=1,
            deals_closed=10,
            experience_years=8,
            operating_localities=["Patia", "Chandrasekharpur"],
        )

        # Agent 2: Normal KYC-verified agent with 3 active listings
        self.agent_verified_with_listings = Admin.objects.create_user(
            name="Priya Patnaik",
            mobile_number="9876543211",
            email="verifiedagent@citynest.com",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
            city="Bhubaneswar",
        )
        AgentProfile.objects.create(
            user=self.agent_verified_with_listings,
            agency_name="Priya Homes",
            is_top_agent=False,
            display_order=10,
            deals_closed=5,
            experience_years=4,
            operating_localities=["Patia"],
        )
        for i in range(3):
            PropertyListing.objects.create(
                listing_id=f"LST_PRIYA_{i+1}",
                user=self.agent_verified_with_listings.user_id,
                listing_type="Sale",
                listing_title=f"Luxury Flat {i+1}",
                sale_type="Resale",
                property_type="Flat",
                full_address=f"Patia Plot {i+1}",
                city="Bhubaneswar",
                is_active=True,
                moderation_status="approved",
            )

        # Agent 3: Normal verified agent with 1 listing
        self.agent_verified_low = Admin.objects.create_user(
            name="Amit Dash",
            mobile_number="9876543212",
            email="lowagent@citynest.com",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
            city="Bhubaneswar",
        )
        AgentProfile.objects.create(
            user=self.agent_verified_low,
            agency_name="Dash Properties",
            is_top_agent=False,
            display_order=20,
            deals_closed=1,
            experience_years=2,
            operating_localities=["Pahal"],
        )
        PropertyListing.objects.create(
            listing_id="LST_AMIT_1",
            user=self.agent_verified_low.user_id,
            listing_type="Sale",
            listing_title="Pahal Plot",
            sale_type="Resale",
            property_type="Plot",
            full_address="Pahal Main Rd",
            city="Bhubaneswar",
            is_active=True,
            moderation_status="approved",
        )

        # Agent 4: Unverified agent with no profile (to test auto-heal and directory filtering)
        self.agent_unverified = Admin.objects.create_user(
            name="Bikash Mohanty",
            mobile_number="9876543213",
            email="unverifiedagent@citynest.com",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=False,
            city="Cuttack",
        )

    def test_both_top_and_verified_agents_show_under_top_agents(self):
        """Verified agents must NOT be hidden just because another agent has is_top_agent=True."""
        url = reverse("buyer-top-agents")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        agents = response.data.get("agents", [])
        agent_names = [a["name"] for a in agents]

        # Both top agent and normal verified agents must appear
        self.assertIn("Rajesh Sharma", agent_names)
        self.assertIn("Priya Patnaik", agent_names)
        self.assertIn("Amit Dash", agent_names)

        # Unverified agent without top flag must NOT show under top-agents spotlight
        self.assertNotIn("Bikash Mohanty", agent_names)

    def test_dynamic_ranking_by_listings_and_closed_deals(self):
        """Top agents are prioritized first, then verified agents ranked dynamically by listings and closed deals."""
        url = reverse("buyer-top-agents")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        agents = response.data.get("agents", [])

        # Curated top agent Rajesh Sharma appears first
        self.assertEqual(agents[0]["name"], "Rajesh Sharma")
        # Between Priya (3 listings, 5 deals) and Amit (1 listing, 1 deal), Priya ranks ahead of Amit
        priya_idx = next(i for i, a in enumerate(agents) if a["name"] == "Priya Patnaik")
        amit_idx = next(i for i, a in enumerate(agents) if a["name"] == "Amit Dash")
        self.assertLess(priya_idx, amit_idx)

    def test_directory_endpoint_defaults_to_all_agents(self):
        """Calling /api/buyer/agents/ (directory) defaults to is_top_only=False and includes unverified agents."""
        url = reverse("buyer-agents-list")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        agents = response.data.get("agents", [])
        agent_names = [a["name"] for a in agents]

        # In directory list, all active agents appear
        self.assertIn("Rajesh Sharma", agent_names)
        self.assertIn("Priya Patnaik", agent_names)
        self.assertIn("Amit Dash", agent_names)
        self.assertIn("Bikash Mohanty", agent_names)

    def test_auto_heal_creates_missing_agent_profile(self):
        """Agents created without AgentProfile get automatically healed on querying."""
        self.assertFalse(AgentProfile.objects.filter(user=self.agent_unverified).exists())
        # Querying agents triggers auto-heal
        self.client.get(reverse("buyer-agents-list"))
        self.assertTrue(AgentProfile.objects.filter(user=self.agent_unverified).exists())

    def test_agent_card_serializer_badges_and_fields(self):
        """Serializers dynamically qualify top badges and strictly exclude rating/reviews/rera."""
        url = reverse("buyer-top-agents")
        response = self.client.get(url)
        agents = response.data.get("agents", [])

        for agent in agents:
            self.assertNotIn("rating", agent)
            self.assertNotIn("reviews_count", agent)
            self.assertNotIn("rera_number", agent)
            self.assertIn("agent_initials", agent)
            self.assertTrue(len(agent["agent_initials"]) >= 1)

        # Priya has 3 listings so she auto-qualifies for Top Agent badge
        priya_card = next(a for a in agents if a["name"] == "Priya Patnaik")
        self.assertIn("Top Agent", priya_card["badges"])
        self.assertIn("Verified Agent", priya_card["badges"])
        self.assertEqual(priya_card["active_listings_count"], 3)


class BuyerSavedSearchAndPreferencesTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.buyer = Admin.objects.create_user(
            name="Buyer Filter User",
            mobile_number="9876500111",
            email="buyerfilter@citynest.com",
            role=UserRoles.BUYER,
            is_active=True,
            is_verified=True,
            city="Bhubaneswar",
        )
        self.client.force_authenticate(user=self.buyer)

    def test_saved_search_persists_property_type_and_budget_summary(self):
        url = reverse("buyer-saved-searches")
        payload = {
            "name": "Patia Villas Under 1 Cr",
            "filters": {
                "city": "Bhubaneswar",
                "locality": "Patia",
                "property_type": "Villa",
                "price_min": 5000000,
                "price_max": 10000000,
            },
            "notifications_enabled": True,
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data", {})
        self.assertEqual(data["filters"]["property_type"], "Villa")
        self.assertEqual(data["filters"]["price_max"], 10000000)
        self.assertIn("Villa", data["filter_summary"])
        self.assertIn("Under ₹1.0 Cr", data["filter_summary"])
        self.assertTrue(data["notifications_enabled"])

        # Verify GET returns the persisted saved search & status
        list_resp = self.client.get(url)
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_resp.data), 1)
        self.assertEqual(list_resp.data[0]["filters"]["property_type"], "Villa")
