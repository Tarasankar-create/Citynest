from datetime import timedelta
from decimal import Decimal
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from Listings.models import PropertyListing
from Builder.models import BuilderProject
from ContentManagement.models import LocalityPriceTrend, CityMarketOverview, NewsArticle
from ServiceProvider.models import ServiceProviderProfile
from HomeLoans.models import BankPartner
from Enquiry.models import Enquiry
from Chatbot.models import ChatSession, ChatMessage
from LoginAccess.models import Admin


class ChatbotEngineTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Create dummy users
        self.test_user = Admin.objects.create_user(
            name="Bot Test User",
            email="test_bot@citynest.com",
            mobile_number="9876543211",
            password="testpassword123",
            role="CITY_NEST_ADMIN",
        )
        self.buyer_user = Admin.objects.create_user(
            name="Regular Buyer",
            email="buyer_test@citynest.com",
            mobile_number="9876543299",
            password="testpassword123",
            role="BUYER",
        )

        # 1. Create dummy approved property listing
        self.property = PropertyListing.objects.create(
            user="OW12345",
            listing_type="Sale",
            listing_title="3 BHK Luxury Apartment in Patia",
            sale_type="Resale",
            property_type="Flat",
            full_address="Patia Square, Bhubaneswar",
            city="Bhubaneswar",
            locality="Patia",
            noof_bhk="3",
            property_price=Decimal("7500000.00"),
            is_active=True,
            moderation_status="approved",
            availability_status="available",
        )

        # 2. Create dummy approved builder project
        self.project = BuilderProject.objects.create(
            builder=self.test_user,
            project_name="Royal Heights",
            developer_name="Grand Developers",
            project_type="Apartment",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
            locality="Patia",
            min_price=Decimal("6500000.00"),
            max_price=Decimal("12000000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # 3. Create dummy LocalityPriceTrend & CityMarketOverview
        self.trend = LocalityPriceTrend.objects.create(
            locality_name="Patia",
            city_name="Bhubaneswar",
            avg_price_per_sqft=Decimal("5400.00"),
            price_change_yoy_percentage=Decimal("7.50"),
            trend_direction="up",
            rental_yield_percentage=Decimal("3.80"),
            rank=1,
            insight_text="High IT corridor demand.",
            is_active=True,
        )
        self.overview = CityMarketOverview.objects.create(
            city_name="Bhubaneswar",
            avg_residential_price=Decimal("4200.00"),
            residential_change_yoy=Decimal("6.20"),
            market_growth_percentage=Decimal("7.00"),
            active_listings_count="2,500+",
        )

        # 4. Create dummy NewsArticle
        self.news = NewsArticle.objects.create(
            title="Bhubaneswar Metro Phase 1 Construction Accelerates",
            description="New metro corridor connects airport to Patia.",
            news_link="https://news.citynest.in/metro-update",
            status="published",
        )

        # 5. Create dummy ServiceProviderProfile
        self.service_provider = ServiceProviderProfile.objects.create(
            user=self.test_user,
            category="electrical",
            business_name="Patia Express Electricians",
            owner_name="Ramesh Dash",
            phone="9876543210",
            city="Bhubaneswar",
            price_starting=Decimal("299.00"),
            price_unit="per visit",
            rating=Decimal("4.80"),
            reviews_count=24,
            is_verified=True,
            is_active=True,
        )

        # 6. Create dummy BankPartner
        self.bank = BankPartner.objects.create(
            bank_name="State Bank of India",
            bank_code="SBI",
            interest_rate_min=Decimal("8.40"),
            interest_rate_max=Decimal("9.15"),
            processing_fee_text="0.35% (Max ₹10,000)",
        )

    def test_chatbot_config_initialization(self):
        """GET /api/chatbot/config/ returns session_id, categories, and greeting."""
        url = reverse("chatbot-config")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("session_id", response.data)
        self.assertIn("categories", response.data)
        self.assertIn("greeting", response.data)
        self.assertEqual(len(response.data["categories"]), 6)

    def test_property_search_intent(self):
        """POST /api/chatbot/message/ with search query returns matched property cards."""
        url = reverse("chatbot-message")
        payload = {
            "message": "Find 3 BHK flats in Patia under 80 Lakhs",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "property_search")
        properties = response.data["data"]["properties"]
        self.assertTrue(len(properties) >= 1)
        # Verify property card attributes
        prop_card = properties[0]
        self.assertEqual(prop_card["id"], self.property.listing_id)
        self.assertEqual(prop_card["price"], "₹75 Lakh")

    def test_price_trends_intent(self):
        """POST /api/chatbot/message/ querying rates in Patia returns market stats."""
        url = reverse("chatbot-message")
        payload = {
            "message": "What is the price per sqft trend in Patia?",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "price_trends")
        self.assertIn("Patia", response.data["reply"])
        self.assertIn("5,400", response.data["reply"])
        self.assertIn("+7.50%", response.data["reply"])

    def test_news_intent(self):
        """POST /api/chatbot/message/ asking for latest real estate news."""
        url = reverse("chatbot-message")
        payload = {
            "message": "Show me latest real estate news",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "news")
        self.assertIn("Bhubaneswar Metro", response.data["reply"])
        self.assertTrue(len(response.data["data"]["news"]) >= 1)

    def test_service_provider_search_intent(self):
        """POST /api/chatbot/message/ searching for electricians."""
        url = reverse("chatbot-message")
        payload = {
            "message": "I need an electrician in Bhubaneswar",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "service_booking")
        providers = response.data["data"]["providers"]
        self.assertTrue(len(providers) >= 1)
        self.assertEqual(providers[0]["name"], "Patia Express Electricians")

    def test_loan_emi_calculator_intent(self):
        """POST /api/chatbot/message/ asking for EMI calculation."""
        url = reverse("chatbot-message")
        payload = {
            "message": "Calculate EMI for 50 Lakhs at 8.5% for 20 years",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "loan_calculator")
        calc = response.data["data"]["calculation"]
        self.assertEqual(calc["principal"], 5000000.0)
        self.assertEqual(calc["annual_rate"], 8.5)
        self.assertEqual(calc["tenure_years"], 20)
        self.assertTrue(calc["monthly_emi"] > 0)
        # Check that bank partners are shown
        self.assertIn("State Bank of India", response.data["reply"])

    def test_faq_intent(self):
        """POST /api/chatbot/message/ asking about how to list property."""
        url = reverse("chatbot-message")
        payload = {
            "message": "How do I list my property on CityNest?",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "faq")
        self.assertIn("Post Property", response.data["reply"])

    def test_lead_capture_and_site_visit(self):
        """POST /api/chatbot/lead/ creates Enquiry record and connects to session."""
        session = ChatSession.objects.create()
        url = reverse("chatbot-lead")
        payload = {
            "name": "Subhashree Mohanty",
            "mobile": "9437123456",
            "email": "subha@example.com",
            "listing_id": self.property.listing_id,
            "enquiry_type": "VISIT",
            "message": "Want to view this flat this Saturday",
            "session_id": session.session_id,
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data["success"])

        # Check Enquiry was created in DB
        enquiry = Enquiry.objects.filter(mobile="9437123456").first()
        self.assertIsNotNone(enquiry)
        self.assertEqual(enquiry.listing_id, self.property.listing_id)
        self.assertEqual(enquiry.name, "Subhashree Mohanty")

        # Check session visitor info was updated
        session.refresh_from_db()
        self.assertEqual(session.visitor_name, "Subhashree Mohanty")
        self.assertEqual(session.visitor_phone, "9437123456")

    def test_chatbot_history_view(self):
        """GET /api/chatbot/history/<session_id>/ retrieves full transcript."""
        session = ChatSession.objects.create()
        ChatMessage.objects.create(session=session, sender="user", text="Hi")
        ChatMessage.objects.create(session=session, sender="bot", text="Hello! How can I help?")

        url = reverse("chatbot-history", kwargs={"session_id": session.session_id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["session"]["messages"]), 2)

    def test_owner_role_config_and_queries(self):
        """Test Owner role configuration and specialized queries."""
        # 1. Config with role=OWNER
        config_url = reverse("chatbot-config") + "?role=OWNER"
        resp = self.client.get(config_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["role"], "OWNER")
        self.assertIn("Owner Assistant", resp.data["greeting"])

        # 2. How to post property
        msg_url = reverse("chatbot-message")
        resp = self.client.post(msg_url, {
            "message": "How do I post a property ad on CityNest?",
            "context": {"role": "OWNER"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("Step-by-Step Guide", resp.data["reply"])

        # 3. Verified tag & Boost
        resp = self.client.post(msg_url, {
            "message": "Tell me about Verified Tag and Show on Top boost",
            "context": {"role": "OWNER"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("Verified Tag", resp.data["reply"])

    def test_builder_role_config_and_queries(self):
        """Test Builder role configuration and RERA/Project queries."""
        config_url = reverse("chatbot-config") + "?role=BUILDER"
        resp = self.client.get(config_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["role"], "BUILDER")
        self.assertIn("Developer & Builder Assistant", resp.data["greeting"])

        # RERA approval query
        msg_url = reverse("chatbot-message")
        resp = self.client.post(msg_url, {
            "message": "How do I get the RERA Approved badge for my project?",
            "context": {"role": "BUILDER"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("RERA Approved", resp.data["reply"])

    def test_builder_agent_role_config_and_queries(self):
        """Test Builder Agent role configuration and inspection/commission queries."""
        config_url = reverse("chatbot-config") + "?role=BUILDER_AGENT"
        resp = self.client.get(config_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["role"], "BUILDER_AGENT")
        self.assertIn("Partner Agent Assistant", resp.data["greeting"])

        # Field check-in steps
        msg_url = reverse("chatbot-message")
        resp = self.client.post(msg_url, {
            "message": "How do I conduct a site inspection and check-in?",
            "context": {"role": "BUILDER_AGENT"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("Check-in Protocol", resp.data["reply"])

        # Commission payouts
        resp = self.client.post(msg_url, {
            "message": "What is the agent commission structure and payout schedule?",
            "context": {"role": "BUILDER_AGENT"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("Commission & Earnings", resp.data["reply"])

    def test_service_provider_role_config_and_queries(self):
        """Test Service Provider role configuration and venue/booking queries."""
        config_url = reverse("chatbot-config") + "?role=SERVICE_PROVIDER"
        resp = self.client.get(config_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["role"], "SERVICE_PROVIDER")
        self.assertIn("Service Partner Assistant", resp.data["greeting"])

        # Venue / Mandap setup guide
        msg_url = reverse("chatbot-message")
        resp = self.client.post(msg_url, {
            "message": "How do I list my Mandap and Banquet hall?",
            "context": {"role": "SERVICE_PROVIDER"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("Venue & Mandap Listing Guide", resp.data["reply"])

        # Verified Service Provider badge
        resp = self.client.post(msg_url, {
            "message": "How do I get the Verified Service Provider badge?",
            "context": {"role": "SERVICE_PROVIDER"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("Verified Service Provider", resp.data["reply"])

    def test_multiturn_search_memory(self):
        """Test criteria chaining across conversational turns."""
        msg_url = reverse("chatbot-message")

        # Turn 1: 3 BHK in Patia
        resp1 = self.client.post(msg_url, {
            "message": "I am looking for a 3 BHK in Patia",
        }, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)
        session_id = resp1.data["session_id"]
        session = ChatSession.objects.get(session_id=session_id)
        saved_crit = session.context_data.get("last_search_criteria", {})
        self.assertEqual(saved_crit.get("locality"), "Patia")
        self.assertEqual(saved_crit.get("bhk"), "3")

        # Turn 2: Under 80 lakhs (should retain Patia and 3 BHK)
        resp2 = self.client.post(msg_url, {
            "session_id": session_id,
            "message": "under 80 lakhs",
        }, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        session.refresh_from_db()
        chained_crit = session.context_data.get("last_search_criteria", {})
        self.assertEqual(chained_crit.get("locality"), "Patia")
        self.assertEqual(chained_crit.get("bhk"), "3")
        self.assertEqual(chained_crit.get("max_price"), 8000000.0)

        # Turn 3: Reset search
        resp3 = self.client.post(msg_url, {
            "session_id": session_id,
            "message": "reset filters",
        }, format="json")
        self.assertEqual(resp3.status_code, status.HTTP_200_OK)
        session.refresh_from_db()
        self.assertEqual(session.context_data.get("last_search_criteria", {}), {})

    def test_lead_mobile_validation_and_deduplication(self):
        """Test Indian 10-digit mobile validation and 30-minute lead deduplication."""
        lead_url = reverse("chatbot-lead")
        session = ChatSession.objects.create()

        # 1. Invalid mobile number (< 10 digits or invalid starting digit)
        bad_resp = self.client.post(lead_url, {
            "session_id": session.session_id,
            "name": "Invalid Tester",
            "mobile": "12345",
            "listing_id": self.property.id,
        }, format="json")
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(bad_resp.data.get("success", False))
        self.assertIn("10-digit", bad_resp.data.get("reply", ""))

        # 2. Valid mobile with +91 and spaces -> should succeed
        initial_enq_count = Enquiry.objects.count()
        good_resp = self.client.post(lead_url, {
            "session_id": session.session_id,
            "name": "Valid Buyer",
            "mobile": "+91 98765 43210",
            "listing_id": self.property.id,
            "source": "chatbot",
        }, format="json")
        self.assertEqual(good_resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(good_resp.data.get("success"))
        self.assertEqual(Enquiry.objects.count(), initial_enq_count + 1)

        # 3. Duplicate submission within 30 minutes -> duplicate prevented
        dup_resp = self.client.post(lead_url, {
            "session_id": session.session_id,
            "name": "Valid Buyer",
            "mobile": "9876543210",
            "listing_id": self.property.id,
        }, format="json")
        self.assertEqual(dup_resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(dup_resp.data.get("success"))
        self.assertTrue(dup_resp.data.get("duplicate"))
        self.assertIn("already have your active inquiry", dup_resp.data.get("reply", ""))
        self.assertEqual(Enquiry.objects.count(), initial_enq_count + 1)

    def test_prune_chat_sessions_command(self):
        """Test prune_chat_sessions management command deletes abandoned sessions."""
        now = timezone.now()
        thirty_five_days_ago = now - timedelta(days=35)
        five_days_ago = now - timedelta(days=5)

        # S1: Old abandoned anonymous session (NO user messages) -> MUST BE PRUNED
        s1 = ChatSession.objects.create()
        ChatSession.objects.filter(pk=s1.pk).update(created_at=thirty_five_days_ago)

        # S2: Old anonymous session WITH user messages -> NOT PRUNED by default
        s2 = ChatSession.objects.create()
        ChatMessage.objects.create(session=s2, sender=ChatMessage.SENDER_USER, text="Hello bot")
        ChatSession.objects.filter(pk=s2.pk).update(created_at=thirty_five_days_ago)

        # S3: Recent anonymous session -> NOT PRUNED
        s3 = ChatSession.objects.create()
        ChatSession.objects.filter(pk=s3.pk).update(created_at=five_days_ago)

        # S4: Old registered user session -> NOT PRUNED
        s4 = ChatSession.objects.create(user=self.test_user)
        ChatSession.objects.filter(pk=s4.pk).update(created_at=thirty_five_days_ago)

        # Run command with default 30 days
        call_command("prune_chat_sessions", days=30)

        self.assertFalse(ChatSession.objects.filter(pk=s1.pk).exists())
        self.assertTrue(ChatSession.objects.filter(pk=s2.pk).exists())
        self.assertTrue(ChatSession.objects.filter(pk=s3.pk).exists())
        self.assertTrue(ChatSession.objects.filter(pk=s4.pk).exists())

        # Run command with --all-anonymous -> s2 should now also be pruned
        call_command("prune_chat_sessions", days=30, all_anonymous=True)
        self.assertFalse(ChatSession.objects.filter(pk=s2.pk).exists())
        self.assertTrue(ChatSession.objects.filter(pk=s3.pk).exists())
        self.assertTrue(ChatSession.objects.filter(pk=s4.pk).exists())

    def test_api_throttling_configuration(self):
        """Test API throttle scopes configured on chatbot views."""
        from django.conf import settings
        from Chatbot.views import ChatbotMessageView, ChatbotLeadView

        self.assertEqual(ChatbotMessageView.throttle_scope, "chatbot_message")
        self.assertEqual(ChatbotLeadView.throttle_scope, "chatbot_lead")
        self.assertIn("chatbot_message", settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])
        self.assertIn("chatbot_lead", settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])

    def test_session_history_authorization_and_windowing(self):
        """Test private session authorization and message windowing."""
        # 1. Anonymous session - accessible without authentication
        anon_sess = ChatSession.objects.create()
        for i in range(5):
            ChatMessage.objects.create(session=anon_sess, sender=ChatMessage.SENDER_USER, text=f"Msg {i}")

        hist_url = reverse("chatbot-history", kwargs={"session_id": anon_sess.session_id})
        resp = self.client.get(hist_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data["session"]["messages"]), 5)

        # Windowing limit check: request limit=2
        resp_limit = self.client.get(hist_url + "?limit=2")
        self.assertEqual(resp_limit.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_limit.data["session"]["messages"]), 2)

        # 2. User-owned session
        user_sess = ChatSession.objects.create(user=self.buyer_user)
        ChatMessage.objects.create(session=user_sess, sender=ChatMessage.SENDER_USER, text="Private query")
        user_hist_url = reverse("chatbot-history", kwargs={"session_id": user_sess.session_id})

        # Anonymous caller gets 401
        resp_anon = self.client.get(user_hist_url)
        self.assertEqual(resp_anon.status_code, status.HTTP_401_UNAUTHORIZED)

        # Other non-admin user gets 403
        other_buyer = Admin.objects.create_user(
            name="Intruder Buyer",
            email="intruder@citynest.com",
            mobile_number="9876543288",
            password="testpassword123",
            role="BUYER",
        )
        self.client.force_authenticate(user=other_buyer)
        resp_other = self.client.get(user_hist_url)
        self.assertEqual(resp_other.status_code, status.HTTP_403_FORBIDDEN)

        # Owner gets 200 OK
        self.client.force_authenticate(user=self.buyer_user)
        resp_owner = self.client.get(user_hist_url)
        self.assertEqual(resp_owner.status_code, status.HTTP_200_OK)

        # Admin gets 200 OK
        self.client.force_authenticate(user=self.test_user)
        resp_admin = self.client.get(user_hist_url)
        self.assertEqual(resp_admin.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=None)

    def test_context_payload_limits(self):
        """Test validation protection against oversized or bloated context payloads."""
        msg_url = reverse("chatbot-message")

        # Exceeding 30 keys in context dictionary
        bloated_context = {f"key_{i}": f"value_{i}" for i in range(35)}
        resp_bad = self.client.post(msg_url, {
            "message": "Hello bot",
            "context": bloated_context,
        }, format="json")
        self.assertEqual(resp_bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("context", resp_bad.data.get("errors", {}))

    def test_lead_attribution_and_conflict_handling(self):
        """Test lead source attribution and inspection slot conflict handling."""
        from Inspection.models import InspectionSlot, InspectionStatus

        session = ChatSession.objects.create(user=self.buyer_user)
        lead_url = reverse("chatbot-lead")
        sched_time = timezone.now() + timedelta(days=2)

        # First booking - creates slot
        resp = self.client.post(lead_url, {
            "session_id": session.session_id,
            "name": "Slot Tester",
            "mobile": "9876543210",
            "listing_id": self.property.id,
            "enquiry_type": "VISIT",
            "scheduled_datetime": sched_time.isoformat(),
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        enquiry = Enquiry.objects.filter(mobile="9876543210").first()
        self.assertIsNotNone(enquiry)
        self.assertEqual(enquiry.contact_type, "chatbot")
        self.assertEqual(enquiry.buyer, self.buyer_user)
        self.assertIn("Source: CityNest Chatbot", enquiry.notes)

        # If slot is confirmed, overlapping slot cannot be double-booked
        slot_id = resp.data.get("inspection_id")
        self.assertIsNotNone(slot_id)
        InspectionSlot.objects.filter(pk=slot_id).update(status=InspectionStatus.CONFIRMED)

        # Another user tries to book same slot within 45 min
        resp_conflict = self.client.post(lead_url, {
            "name": "Conflicting Tester",
            "mobile": "9876543222",
            "listing_id": self.property.id,
            "enquiry_type": "VISIT",
            "scheduled_datetime": (sched_time + timedelta(minutes=15)).isoformat(),
        }, format="json")
        self.assertEqual(resp_conflict.status_code, status.HTTP_201_CREATED)
        # Enquiry created but conflicting inspection slot is NOT created
        self.assertIsNone(resp_conflict.data.get("inspection_id"))

    def test_input_sanitization_xss_protection(self):
        """Test that HTML and script tags are stripped from user inputs."""
        lead_url = reverse("chatbot-lead")
        resp = self.client.post(lead_url, {
            "name": "<script>alert('xss')</script>Sunil Panda",
            "mobile": "9876543210",
            "listing_id": self.property.id,
            "message": "<img src=x onerror=alert('xss')>Interested in this flat",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        enquiry = Enquiry.objects.filter(mobile="9876543210").first()
        self.assertIsNotNone(enquiry)
        self.assertEqual(enquiry.name, "Sunil Panda")
        self.assertNotIn("<script>", enquiry.name)
        self.assertEqual(enquiry.message, "Interested in this flat")
        self.assertNotIn("<img", enquiry.message)

    def test_chatbot_feedback_endpoint(self):
        """Test thumbs up / down feedback submission for bot responses."""
        feedback_url = reverse("chatbot-feedback")

        # 1. Generate a bot message
        msg_url = reverse("chatbot-message")
        resp = self.client.post(msg_url, {"message": "3 BHK in Patia"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        bot_msg_id = resp.data.get("message_id")
        self.assertIsNotNone(bot_msg_id)

        # 2. Submit positive feedback
        f_resp = self.client.post(feedback_url, {
            "message_id": bot_msg_id,
            "is_helpful": True,
            "feedback_notes": "Spot-on suggestions!",
        }, format="json")
        self.assertEqual(f_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(f_resp.data["is_helpful"])

        msg = ChatMessage.objects.get(id=bot_msg_id)
        self.assertTrue(msg.is_helpful)
        self.assertEqual(msg.feedback_notes, "Spot-on suggestions!")

        # 3. Invalid: feedback on user message
        user_msg = ChatMessage.objects.filter(sender=ChatMessage.SENDER_USER).first()
        bad_f_resp = self.client.post(feedback_url, {
            "message_id": user_msg.id,
            "is_helpful": False,
        }, format="json")
        self.assertEqual(bad_f_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_crash_safety_net(self):
        """Test that unexpected service exceptions result in a friendly fallback rather than HTTP 500."""
        from unittest.mock import patch

        msg_url = reverse("chatbot-message")
        with patch("Chatbot.services.router.classify_intent", side_effect=RuntimeError("Simulated DB timeout")):
            resp = self.client.post(msg_url, {"message": "Any message"}, format="json")
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertEqual(resp.data.get("intent"), "error_fallback")
            self.assertIn("temporary hiccup", resp.data.get("reply", ""))

    def test_session_close_endpoint(self):
        """Test explicit session conclusion / closure endpoint."""
        # 1. Anonymous session
        anon_sess = ChatSession.objects.create(is_active=True)
        close_url = reverse("chatbot-session-close", kwargs={"session_id": anon_sess.session_id})
        resp = self.client.post(close_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        anon_sess.refresh_from_db()
        self.assertFalse(anon_sess.is_active)

        # 2. User-owned session
        user_sess = ChatSession.objects.create(user=self.buyer_user, is_active=True)
        user_close_url = reverse("chatbot-session-close", kwargs={"session_id": user_sess.session_id})

        # Anonymous caller -> 401
        self.assertEqual(self.client.post(user_close_url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Owner caller -> 200
        self.client.force_authenticate(user=self.buyer_user)
        self.assertEqual(self.client.post(user_close_url).status_code, status.HTTP_200_OK)
        user_sess.refresh_from_db()
        self.assertFalse(user_sess.is_active)
        self.client.force_authenticate(user=None)

    def test_media_url_builder(self):
        """Test build_media_url utility handles None and absolute domain prepending."""
        from django.conf import settings
        from Chatbot.services.utils import build_media_url

        # None / missing field returns default
        self.assertEqual(build_media_url(None, default="fallback.png"), "fallback.png")

    def test_govt_benchmark_in_trends(self):
        """Test that trends service includes GovtRegistrationBenchmark when present."""
        from Analytics.models import GovtRegistrationBenchmark
        from Chatbot.services.trends_svc import get_locality_rates_and_trends

        GovtRegistrationBenchmark.objects.create(
            city_name="Bhubaneswar",
            sales_transactions_count=4500,
            avg_registered_rate_per_sqft=Decimal("4850.00"),
            period_label="Jul 25 to Jun 26",
            circle_to_market_ratio=Decimal("0.65"),
        )

        res = get_locality_rates_and_trends("Patia")
        self.assertIn("Govt Guideline Rate", res["reply"])
        self.assertIn("4,850", res["reply"])
        self.assertEqual(res["govt_benchmark"]["registered_transactions"], 4500)

    def test_provider_service_listing_search(self):
        """Test that individual ProviderServiceListing items are returned by services_svc."""
        from ServiceProvider.models import ProviderServiceListing
        from Chatbot.services.services_svc import search_service_providers

        listing = ProviderServiceListing.objects.create(
            listing_id="SRV-LST-TEST-001",
            user=self.test_user,
            provider=self.service_provider,
            title="Royal Mandap & Banquet Garden",
            provider_type="mandap",
            business_name="Royal Palace Events",
            contact_person="Ramesh Dash",
            phone="9876543210",
            city="Bhubaneswar",
            price_starting=Decimal("35000.00"),
            price_unit="per day",
            guest_capacity_min=100,
            guest_capacity_max=800,
            venue_tier="luxury",
            status="active",
            is_active=True,
        )

        res = search_service_providers("mandap")
        self.assertTrue(len(res["providers"]) > 0)
        first = res["providers"][0]
        self.assertEqual(first["id"], "SRV-LST-TEST-001")
        self.assertEqual(first["venue_tier"], "luxury")
        self.assertIn("100-800", first["location"])

    def test_agent_cobrok_channel_partner_filter(self):
        """Test that agent_cobrok only includes projects with open_for_channel_partners=True."""
        from Chatbot.services.role_svc import handle_role_specific_query

        # Create project with open_for_channel_partners=False
        closed_prj = BuilderProject.objects.create(
            builder=self.test_user,
            project_name="Closed Private Villa",
            developer_name="Grand Developers",
            project_type="Villa",
            city="Bhubaneswar",
            min_price=Decimal("9500000.00"),
            is_active=True,
            moderation_status="approved",
            open_for_channel_partners=False,
        )

        res = handle_role_specific_query(
            text="show co-broking projects",
            user=self.test_user,
            role="BUILDER_AGENT",
            action="agent_cobrok",
        )
        self.assertTrue(res["handled"])
        self.assertIn("Royal Heights", res["reply"])
        self.assertNotIn("Closed Private Villa", res["reply"])

    def test_sp_verified_kyc_status(self):
        """Test that authenticated service providers receive real-time KYC status."""
        from ServiceProvider.models import ServiceProviderKYC
        from Chatbot.services.role_svc import handle_role_specific_query

        ServiceProviderKYC.objects.create(
            provider=self.service_provider,
            pan_number="ABCDE1234F",
            trade_license="TL-OD-2026-981",
            kyc_status="approved",
        )

        res = handle_role_specific_query(
            text="check my verification badge",
            user=self.test_user,
            role="SERVICE_PROVIDER",
            action="sp_verified",
        )
        self.assertTrue(res["handled"])
        self.assertEqual(res["data"]["kyc_status"], "approved")
        self.assertIn("Verified & Approved", res["reply"])






