from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient
from LoginAccess.models import Admin
from .models import HotTopic, NewsArticle


class AdminContentManagementAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = Admin.objects.create(
            user_id="ADM_TEST_BASE",
            email="admin@citynest.com",
            name="Admin User",
            mobile_number="9999999999",
            role="ADMIN",
            is_admin=True,
        )
        self.client.force_authenticate(user=self.admin)

        # Create initial test topic
        self.topic = HotTopic.objects.create(
            title="Design Trends 2026",
            reads_count_label="150+ reads",
            icon_name="palette",
            description="All about modern aesthetics.",
            categories=["Property", "Trends"],
            display_order=1,
            is_active=True,
        )

        # Create initial test article with title, description, news_link
        self.article = NewsArticle.objects.create(
            title="Smart Home Architecture 2026",
            description="How IoT and AI home automation transforms modern apartments.",
            news_link="https://citynest.com/news/smart-homes-2026",
            status="published",
            is_published=True,
        )

    # --------------------------------------------------------------------------
    # News Article Tests (Streamlined CRUD: title, description, news_link)
    # --------------------------------------------------------------------------

    def test_admin_articles_list(self):
        """Test GET /api/content/admin/articles/ returns summary KPIs and results with title, description, news_link."""
        response = self.client.get("/api/content/admin/articles/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertIn("summary", data)
        self.assertIn("results", data)
        self.assertGreaterEqual(data["summary"]["totalArticles"], 1)
        self.assertEqual(data["results"][0]["title"], "Smart Home Architecture 2026")
        self.assertEqual(data["results"][0]["description"], "How IoT and AI home automation transforms modern apartments.")
        self.assertEqual(data["results"][0]["news_link"], "https://citynest.com/news/smart-homes-2026")

    def test_admin_articles_create_streamlined(self):
        """Test POST /api/content/admin/articles/ creates article using only title, description, news_link."""
        payload = {
            "title": "Bhubaneswar Metro Phase 1 Construction Accelerates",
            "description": "Government clears funding for the new Trishulia-Airport corridor.",
            "news_link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
        }
        response = self.client.post("/api/content/admin/articles/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        self.assertEqual(data["title"], payload["title"])
        self.assertEqual(data["description"], payload["description"])
        self.assertEqual(data["news_link"], payload["news_link"])
        self.assertEqual(data["link"], payload["news_link"])
        self.assertEqual(data["source_name"], "Times of India")
        self.assertEqual(data["domain"], "timesofindia.indiatimes.com")
        self.assertEqual(data["status"], "published")
        self.assertTrue(data["is_published"])

        # Check in DB
        db_obj = NewsArticle.objects.get(title="Bhubaneswar Metro Phase 1 Construction Accelerates")
        self.assertEqual(db_obj.description, payload["description"])
        self.assertEqual(db_obj.news_link, payload["news_link"])
        self.assertTrue(db_obj.is_published)

    def test_admin_articles_auto_prepends_https(self):
        """Entering news link without http/https automatically prepends https://."""
        payload = {
            "title": "Bhubaneswar Airport Expansion",
            "description": "Terminal 2 expansion plans announced.",
            "news_link": "hindustantimes.com/india-news/bhubaneswar-airport",
        }
        response = self.client.post("/api/content/admin/articles/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        self.assertEqual(data["news_link"], "https://hindustantimes.com/india-news/bhubaneswar-airport")
        self.assertEqual(data["source_name"], "Hindustan Times")
        self.assertEqual(data["domain"], "hindustantimes.com")

    def test_admin_articles_detail_edit_update_delete(self):
        """Test GET, PUT (edit), PATCH (update), and DELETE on /api/content/admin/articles/<id>/."""
        art_id = self.article.id

        # 1. GET detail
        resp_get = self.client.get(f"/api/content/admin/articles/{art_id}/")
        self.assertEqual(resp_get.status_code, status.HTTP_200_OK)
        get_data = resp_get.json()
        self.assertEqual(get_data["title"], self.article.title)
        self.assertEqual(get_data["description"], self.article.description)
        self.assertEqual(get_data["news_link"], self.article.news_link)

        # 2. PUT (Full edit)
        put_payload = {
            "title": "Smart Home Architecture Updated",
            "description": "Updated overview of IoT integration.",
            "news_link": "https://citynest.com/news/smart-homes-updated",
        }
        resp_put = self.client.put(f"/api/content/admin/articles/{art_id}/", put_payload, format="json")
        self.assertEqual(resp_put.status_code, status.HTTP_200_OK)
        self.article.refresh_from_db()
        self.assertEqual(self.article.title, "Smart Home Architecture Updated")
        self.assertEqual(self.article.description, "Updated overview of IoT integration.")
        self.assertEqual(self.article.news_link, "https://citynest.com/news/smart-homes-updated")

        # 3. PATCH (Partial update)
        patch_payload = {
            "description": "Patched description for smart homes.",
        }
        resp_patch = self.client.patch(f"/api/content/admin/articles/{art_id}/", patch_payload, format="json")
        self.assertEqual(resp_patch.status_code, status.HTTP_200_OK)
        self.article.refresh_from_db()
        self.assertEqual(self.article.description, "Patched description for smart homes.")
        self.assertEqual(self.article.title, "Smart Home Architecture Updated")

        # 4. DELETE (Verifies immediate removal from DB)
        resp_del = self.client.delete(f"/api/content/admin/articles/{art_id}/")
        self.assertEqual(resp_del.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_del.json().get("success"))
        self.assertFalse(NewsArticle.objects.filter(id=art_id).exists())

    def test_admin_delete_removes_article_from_public_immediately(self):
        """When an admin deletes a news article, it is immediately removed from the public API."""
        art = NewsArticle.objects.create(
            title="Temporary Breaking News",
            description="Short-lived update.",
            news_link="https://timesofindia.indiatimes.com/temp",
            status="published",
            is_published=True,
        )
        # Verify it shows up in public listing
        resp_before = self.client.get("/api/content/news/")
        titles_before = [item["title"] for item in resp_before.json()["results"]]
        self.assertIn("Temporary Breaking News", titles_before)

        # Admin deletes it
        del_resp = self.client.delete(f"/api/content/admin/articles/{art.id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)

        # Verify it is IMMEDIATELY removed from public listing
        resp_after = self.client.get("/api/content/news/")
        titles_after = [item["title"] for item in resp_after.json()["results"]]
        self.assertNotIn("Temporary Breaking News", titles_after)

        # Verify public detail returns 404
        resp_detail = self.client.get(f"/api/content/news/{art.slug}/")
        self.assertEqual(resp_detail.status_code, status.HTTP_404_NOT_FOUND)

    def test_public_news_list_and_detail(self):
        """Public news list and detail returns title, description, news_link, and source_name."""
        # Public listing
        resp_list = self.client.get("/api/content/news/")
        self.assertEqual(resp_list.status_code, status.HTTP_200_OK)
        list_data = resp_list.json()
        self.assertGreaterEqual(list_data["total_count"], 1)
        item = list_data["results"][0]
        self.assertIn("title", item)
        self.assertIn("description", item)
        self.assertIn("news_link", item)
        self.assertIn("link", item)
        self.assertIn("source_name", item)
        self.assertIn("domain", item)

        # Public detail
        resp_det = self.client.get(f"/api/content/news/{self.article.slug}/")
        self.assertEqual(resp_det.status_code, status.HTTP_200_OK)
        det_data = resp_det.json()
        self.assertEqual(det_data["title"], self.article.title)
        self.assertEqual(det_data["description"], self.article.description)
        self.assertEqual(det_data["news_link"], self.article.news_link)
        self.assertIn("source_name", det_data)
        self.assertIn("domain", det_data)

    def test_bold_news_notification_payload(self):
        """Verifies news article notification payload starts with bold **NEWS** header."""
        from ContentManagement.notifications.payloads import build_featured_news_payload
        payload = build_featured_news_payload(self.article)
        self.assertTrue(payload["title"].startswith("**NEWS**:"))
        self.assertTrue(payload["message"].startswith("**NEWS**:"))

    # --------------------------------------------------------------------------
    # Hot Topics Removal Verification
    # --------------------------------------------------------------------------

    def test_admin_hot_topics_endpoints_removed(self):
        """Admin hot-topics endpoints return 404 (removed from admin API)."""
        resp_list = self.client.get("/api/content/admin/hot-topics/")
        self.assertEqual(resp_list.status_code, status.HTTP_404_NOT_FOUND)

        resp_create = self.client.post("/api/content/admin/hot-topics/", {"label": "Test"}, format="json")
        self.assertEqual(resp_create.status_code, status.HTTP_404_NOT_FOUND)

    # --------------------------------------------------------------------------
    # Signal Tests
    # --------------------------------------------------------------------------

    def test_featured_news_signal_spam_prevention(self):
        """Verify that featured news signal fires on publication, but NOT on minor edits."""
        from unittest.mock import patch

        with patch("ContentManagement.signals._safe_dispatch") as mock_dispatch:
            # 1. Create a draft article (not published) -> Should NOT fire
            art = NewsArticle.objects.create(
                title="Draft Real Estate Outlook",
                category="Market",
                status="draft",
                is_featured=True,
            )
            mock_dispatch.assert_not_called()

            # 2. Publish the article -> Should fire once!
            art.status = "published"
            art.save()
            self.assertEqual(mock_dispatch.call_count, 1)
            self.assertEqual(mock_dispatch.call_args[1]["event_type"], "featured_news")

            # 3. Edit read_time on already published article -> Should NOT fire again!
            mock_dispatch.reset_mock()
            art.read_time = "10 min read"
            art.save()
            mock_dispatch.assert_not_called()

    def test_newsletter_welcome_signal(self):
        """Verify that subscribing to newsletter triggers welcome notification signal."""
        from unittest.mock import patch
        from .models import NewsletterSubscriber

        with patch("ContentManagement.signals._safe_dispatch") as mock_dispatch:
            NewsletterSubscriber.objects.create(email="newuser@example.com")
            self.assertEqual(mock_dispatch.call_count, 1)
            self.assertEqual(mock_dispatch.call_args[1]["event_type"], "newsletter_welcome")

from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from .models import BannerCampaign, BannerPlacement, BannerQueueStatus


class PriorityQueueBannerCampaignTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = Admin.objects.create(
            user_id="ADM_TEST_001",
            email="admin@citynest.com",
            name="Admin User",
            mobile_number="9999999999",
            role="ADMIN",
            is_admin=True,
        )
        self.user1 = Admin.objects.create(
            user_id="BLD_TEST_001",
            email="builder1@example.com",
            name="Orchid Builders",
            mobile_number="9876543210",
            role="BUILDER",
        )
        self.user2 = Admin.objects.create(
            user_id="AGT_TEST_001",
            email="agent1@example.com",
            name="City Realtors",
            mobile_number="9876543211",
            role="AGENT",
        )

    def test_priority_queue_caps_at_6_active_slots(self):
        """Create 10 banners; only top 6 should be ACTIVE, 4 must remain QUEUED."""
        today = timezone.localdate()
        prices = [5000, 4500, 4000, 3500, 3000, 2500, 2000, 1500, 1000, 500]

        for i, price in enumerate(prices):
            BannerCampaign.objects.create(
                title=f"Campaign {i+1} (Rs.{price})",
                advertiser_name=f"Advertiser {i+1}",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal(str(price)),
                duration_days=30,
                queue_status=BannerQueueStatus.QUEUED,
                start_date=today,
                end_date=today + timedelta(days=30),
                is_active=True,
            )

        resp = self.client.get("/api/content/banners/active/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        active_list = resp.json()

        # Maximum 6 active slots on home page
        self.assertEqual(len(active_list), 6)

        # Slot 1 must be highest plan price (5000)
        self.assertEqual(float(active_list[0]["plan_price"]), 5000.0)
        self.assertEqual(active_list[0]["queue_details"]["active_slot"], 1)

        # Verify DB states: exactly 6 ACTIVE and 4 QUEUED
        self.assertEqual(BannerCampaign.objects.filter(queue_status=BannerQueueStatus.ACTIVE).count(), 6)
        self.assertEqual(BannerCampaign.objects.filter(queue_status=BannerQueueStatus.QUEUED).count(), 4)

    def test_queued_ad_shows_accurate_position_and_estimated_live_date(self):
        """Queued ad dashboard shows exact queue position, estimated live date, and friendly message."""
        today = timezone.localdate()

        # 6 Active ads with staggered expiry dates
        expiries = [3, 5, 8, 12, 15, 20]
        for days in expiries:
            BannerCampaign.objects.create(
                title=f"Active Ad expiring in {days}d",
                advertiser_name="Active Sponsor",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal("3000.00"),
                duration_days=30,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today - timedelta(days=30 - days),
                end_date=today + timedelta(days=days),
                is_active=True,
            )

        # 2 Queued ads: User 1 (Rs. 2000, 15 days), User 2 (Rs. 1000, 7 days)
        BannerCampaign.objects.create(
            user=self.user1,
            title="Orchid Greenfield Villas",
            advertiser_name=self.user1.name,
            advertiser_email=self.user1.email,
            placement=BannerPlacement.HOMEPAGE_HERO,
            plan_price=Decimal("2000.00"),
            duration_days=15,
            queue_status=BannerQueueStatus.QUEUED,
            is_active=True,
        )
        BannerCampaign.objects.create(
            user=self.user2,
            title="Budget 2BHK Flat",
            advertiser_name=self.user2.name,
            advertiser_email=self.user2.email,
            placement=BannerPlacement.HOMEPAGE_HERO,
            plan_price=Decimal("1000.00"),
            duration_days=7,
            queue_status=BannerQueueStatus.QUEUED,
            is_active=True,
        )

        self.client.force_authenticate(user=self.user1)
        resp = self.client.get("/api/content/banners/my/?my=true")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()["results"][0]

        self.assertEqual(data["queue_status"], "QUEUED")
        qd = data["queue_details"]
        self.assertEqual(qd["status"], "QUEUED")
        self.assertEqual(qd["queue_position"], 1)  # #1 in queue because 2000 > 1000
        self.assertEqual(qd["total_in_queue"], 2)
        # Expected live date is the earliest active ad's expiry (today + 3 days)
        expected_live_date = (today + timedelta(days=3)).isoformat()
        self.assertEqual(qd["estimated_live_date"], expected_live_date)
        self.assertEqual(qd["days_until_live"], 3)
        self.assertIn("Position #1 of 2", qd["message"])
        self.assertIn("countdown has not started yet", qd["message"])

    def test_auto_graduation_when_active_ad_expires(self):
        """When an active ad expires, the #1 queued ad automatically graduates into the 6 active slots."""
        today = timezone.localdate()

        # 5 Active ads that are still valid (expiring in 10 days)
        for i in range(5):
            BannerCampaign.objects.create(
                title=f"Valid Active Ad {i+1}",
                advertiser_name="Active Sponsor",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal("2500.00"),
                duration_days=30,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today - timedelta(days=20),
                end_date=today + timedelta(days=10),
                is_active=True,
            )

        # 1 Active ad that EXPIRED yesterday
        expired_ad = BannerCampaign.objects.create(
            title="Expired Yesterday Ad",
            advertiser_name="Past Sponsor",
            placement=BannerPlacement.HOMEPAGE_HERO,
            plan_price=Decimal("2500.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today - timedelta(days=31),
            end_date=today - timedelta(days=1),
            is_active=True,
        )

        # 1 Queued ad waiting
        queued_ad = BannerCampaign.objects.create(
            user=self.user1,
            title="Waiting queued ad",
            advertiser_name=self.user1.name,
            advertiser_email=self.user1.email,
            placement=BannerPlacement.HOMEPAGE_HERO,
            plan_price=Decimal("4999.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.QUEUED,
            is_active=True,
        )

        # Call active banners endpoint to trigger sync and graduation
        resp = self.client.get("/api/content/banners/active/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        active_list = resp.json()

        # Must maintain exactly 6 active banners
        self.assertEqual(len(active_list), 6)

        # Outdated ad must now be EXPIRED
        expired_ad.refresh_from_db()
        self.assertEqual(expired_ad.queue_status, BannerQueueStatus.EXPIRED)
        self.assertFalse(expired_ad.is_active)

        # Queued ad must now be ACTIVE!
        queued_ad.refresh_from_db()
        self.assertEqual(queued_ad.queue_status, BannerQueueStatus.ACTIVE)
        self.assertEqual(queued_ad.start_date, today)
        self.assertEqual(queued_ad.end_date, today + timedelta(days=29))

        # Because queued ad has highest plan price (4999), it is in Slot 1!
        self.assertEqual(active_list[0]["id"], queued_ad.id)
        self.assertEqual(active_list[0]["queue_details"]["active_slot"], 1)

    def test_dynamic_plan_duration_in_live_notification(self):
        """Notification for live ad dynamically reflects the duration of the chosen plan rather than hardcoded 30 days."""
        from LoginAccess.models import InAppNotification
        from Subscriptions.models import SubscriptionPlan, PlanType, PlanRole
        from Listings.models import PropertyRequest

        today = timezone.localdate()

        # Create a 15-day subscription plan
        fifteen_day_plan = SubscriptionPlan.objects.create(
            name="15-Day Boost Plan",
            code="15-day-boost-plan",
            plan_type=PlanType.POST_PLAN,
            role_type=PlanRole.BUILDER,
            price=Decimal("1999.00"),
            duration_days=15,
        )

        # Create banner with 15 days duration linked to property request
        banner = BannerCampaign.objects.create(
            user=self.user1,
            title="Super Luxury Penthouse",
            advertiser_name=self.user1.name,
            advertiser_email=self.user1.email,
            placement=BannerPlacement.HOMEPAGE_HERO,
            plan_price=Decimal("1999.00"),
            duration_days=15,
            queue_status=BannerQueueStatus.QUEUED,
            is_active=True,
        )
        PropertyRequest.objects.create(
            user=self.user1,
            title="Super Luxury Penthouse",
            plan=fifteen_day_plan,
            plan_name=fifteen_day_plan.name,
            plan_price=fifteen_day_plan.price,
            banner_campaign=banner,
            is_banner_posted=True,
            status="approved",
            payment_status="paid",
        )

        # Trigger sync and promotion (since slots are vacant, it promotes immediately to active)
        from ContentManagement.queue_services import sync_and_promote_banner_queue
        sync_and_promote_banner_queue()

        banner.refresh_from_db()
        self.assertEqual(banner.queue_status, BannerQueueStatus.ACTIVE)
        self.assertEqual(banner.duration_days, 15)
        self.assertEqual(banner.end_date, today + timedelta(days=14))

        # Check in-app notification delivered to user
        notif = InAppNotification.objects.filter(recipient=self.user1, title="Your Ad is Now LIVE! 🎉").first()
        self.assertIsNotNone(notif)
        self.assertIn("for the next 15 days", notif.message)
        self.assertNotIn("next 30 days", notif.message)
        end_date_str = (today + timedelta(days=14)).strftime("%d %b %Y")
        self.assertIn(end_date_str, notif.message)

    def test_cuttack_banner_prioritization(self):
        """When querying banners for Cuttack, Cuttack-specific banners rank ahead of generic All Cities banners."""
        from ContentManagement.queue_services import sync_and_promote_banner_queue
        today = timezone.localdate()

        # Create 1 "All Cities" active banner
        generic_banner = BannerCampaign.objects.create(
            title="Generic India Property Launch",
            advertiser_name="Global Builder",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="All Cities",
            plan_price=Decimal("5000.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )

        # Create 1 "Cuttack" active banner with same price
        cuttack_banner = BannerCampaign.objects.create(
            title="Silver City Luxury CDA",
            advertiser_name="Cuttack Builders",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Cuttack",
            plan_price=Decimal("5000.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )

        # Sync and promote for Cuttack
        active_cuttack = list(sync_and_promote_banner_queue(city="Cuttack"))
        self.assertTrue(len(active_cuttack) >= 2)
        # Cuttack specific banner must rank at index 0 before All Cities
        self.assertEqual(active_cuttack[0].id, cuttack_banner.id)

    def test_public_buyer_can_view_published_ad_details(self):
        """Unauthenticated buyer can view details of an active banner ad without 403 Forbidden."""
        today = timezone.localdate()
        banner = BannerCampaign.objects.create(
            user=self.user1,
            title="Utkal Grand Heights Luxury Condos",
            advertiser_name="Utkal Builders",
            advertiser_email="sales@utkalbuilders.com",
            advertiser_phone="+919876543210",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            target_locality="Patia",
            plan_price=Decimal("12000.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
            ad_text="Ultra-luxury 3 & 4 BHK sky apartments in Patia with 0% brokerage.",
            description="Experience elevated living with 40+ world class amenities, rooftop infinity pool, and clubhouse.",
        )

        # 1. Access via /api/content/banners/<id>/
        resp = self.client.get(f"/api/content/banners/{banner.id}/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["title"], "Utkal Grand Heights Luxury Condos")
        self.assertEqual(resp.data["adText"], "Ultra-luxury 3 & 4 BHK sky apartments in Patia with 0% brokerage.")
        self.assertIn("40+ world class amenities", resp.data["description"])
        self.assertEqual(resp.data["advertiserName"], "Utkal Builders")
        self.assertEqual(resp.data["advertiserPhone"], "+919876543210")
        self.assertEqual(resp.data["advertiserEmail"], "sales@utkalbuilders.com")
        self.assertEqual(resp.data["targetCity"], "Bhubaneswar")
        self.assertEqual(resp.data["targetLocality"], "Patia")
        self.assertEqual(resp.data["targetUrl"], f"/ads/{banner.id}")
        self.assertTrue(resp.data["canEnquire"])

        # 2. Access via public alias /api/content/ads/<id>/
        resp_alias = self.client.get(f"/api/content/ads/{banner.id}/")
        self.assertEqual(resp_alias.status_code, 200)
        self.assertEqual(resp_alias.data["title"], banner.title)

        # 3. Access via root alias /api/banners/<id>/
        resp_root = self.client.get(f"/api/banners/{banner.id}/")
        self.assertEqual(resp_root.status_code, 200)
        self.assertEqual(resp_root.data["title"], banner.title)

    def test_banner_target_url_fallback_and_rich_ad_details(self):
        """Active banners endpoint provides fallback targetUrl and nested adDetails object for modal popup."""
        today = timezone.localdate()
        banner = BannerCampaign.objects.create(
            user=self.user1,
            title="Eco Village Organic Farmhouses",
            advertiser_name="Green Meadows",
            advertiser_phone="9876500000",
            advertiser_email="info@greenmeadows.com",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            plan_price=Decimal("15000.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
            ad_text="Gated community organic farmland.",
            description="Half acre farmland plots with drip irrigation and weekend cottages.",
            target_url="",  # Intentionally blank to test fallback
        )

        resp = self.client.get("/api/content/banners/active/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        matched = [b for b in data if b["id"] == banner.id]
        self.assertTrue(len(matched) > 0)
        item = matched[0]
        # Target URL must not be empty - fallback to /ads/<id>
        self.assertEqual(item["targetUrl"], f"/ads/{banner.id}")
        self.assertEqual(item["target_url"], f"/ads/{banner.id}")
        self.assertEqual(item["adDetailUrl"], f"/ads/{banner.id}")
        # Rich adDetails object for modal popup
        self.assertIn("adDetails", item)
        self.assertEqual(item["adDetails"]["title"], "Eco Village Organic Farmhouses")
        self.assertEqual(item["adDetails"]["advertiser"]["name"], "Green Meadows")
        self.assertEqual(item["adDetails"]["advertiser"]["phone"], "9876500000")
        self.assertIn("Half acre farmland", item["adDetails"]["description"])

    def test_banner_click_tracking_returns_destination_and_data(self):
        """Clicking banner increments clicks_count and returns target destination and banner details."""
        today = timezone.localdate()
        banner = BannerCampaign.objects.create(
            user=self.user1,
            title="Prime Office Tower Janpath",
            advertiser_name="DN Regalia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            plan_price=Decimal("10000.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
            target_url="https://dnregalia.com/office",
            clicks_count=5,
        )

        # POST click tracking
        resp = self.client.post(f"/api/content/banners/{banner.id}/click/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["message"], "Click tracked successfully.")
        self.assertEqual(resp.data["targetUrl"], "https://dnregalia.com/office")
        self.assertIn("banner", resp.data)
        banner.refresh_from_db()
        self.assertEqual(banner.clicks_count, 6)

        # GET click tracking
        resp_get = self.client.get(f"/api/content/banners/{banner.id}/click/")
        self.assertEqual(resp_get.status_code, 200)
        banner.refresh_from_db()
        self.assertEqual(banner.clicks_count, 7)

    def test_buyer_can_submit_enquiry_on_banner_ad(self):
        """Buyer can submit an enquiry directly on a banner ad, notifying the advertiser."""
        from Enquiry.models import Enquiry
        from LoginAccess.models import InAppNotification
        today = timezone.localdate()
        banner = BannerCampaign.objects.create(
            user=self.user1,
            title="Falcon Riverside Waterfront Apartments",
            advertiser_name="Falcon Real Estate",
            advertiser_email="contact@falcon.com",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            plan_price=Decimal("8000.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )

        payload = {
            "name": "Buyer Rajesh Mohanty",
            "mobile": "9876543210",
            "email": "rajesh@example.com",
            "message": "Hi, I saw your banner ad. Please send floor plans and price list.",
        }
        resp = self.client.post(f"/api/content/banners/{banner.id}/enquiry/", payload, format="json")
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(resp.data["success"])
        self.assertIn("enquiry_id", resp.data)

        # Verify Enquiry record was created
        enq = Enquiry.objects.filter(id=resp.data["enquiry_id"]).first()
        self.assertIsNotNone(enq)
        self.assertEqual(enq.name, "Buyer Rajesh Mohanty")
        self.assertEqual(enq.mobile, "9876543210")
        self.assertEqual(enq.listing_id, f"AD-{banner.id}")

        # Verify notification delivered to advertiser user
        notif = InAppNotification.objects.filter(recipient=self.user1, title="New Ad Enquiry Received! 📬").first()
        self.assertIsNotNone(notif)
        self.assertIn("Buyer Rajesh Mohanty", notif.message)
        self.assertIn("Falcon Riverside", notif.message)

    def test_future_new_ad_created_is_automatically_clickable_and_shows_details(self):
        """Simulates any future ad submitted via 'Advertise with Us' without custom target_url.
        Verifies it is automatically assigned a valid clickable destination and its details are fully visible."""
        from Listings.models import PropertyRequest
        from Listings.views import auto_schedule_banner_campaign
        today = timezone.localdate()

        # 1. User submits a brand new advertisement request (no external link provided)
        req = PropertyRequest.objects.create(
            request_id="PR-FUTURE-9999",
            user=self.user1,
            title="Future Green Eco Township",
            submitter_name="Sunil Mohapatra",
            submitter_email="sunil@futuregreen.com",
            submitter_phone="9876543210",
            description="A futuristic eco-friendly township with solar power and lake view villas.",
            city="Bhubaneswar",
            locality="Chandrasekharpur",
            publication_date=today,
            status="approved",
            payment_status="paid",
            plan_price=Decimal("19999.00"),
        )

        # 2. System auto-publishes / schedules the banner
        banner = auto_schedule_banner_campaign(req)
        self.assertIsNotNone(banner)
        self.assertEqual(banner.target_url, f"/ads/{banner.id}")
        self.assertEqual(banner.description, req.description)
        self.assertEqual(banner.ad_text, req.description[:280])

        # 3. Public active banners list automatically serves it with clickable destination
        resp_active = self.client.get("/api/content/banners/active/")
        self.assertEqual(resp_active.status_code, 200)
        ad_item = next((b for b in resp_active.data if b["id"] == banner.id), None)
        self.assertIsNotNone(ad_item)
        self.assertEqual(ad_item["targetUrl"], f"/ads/{banner.id}")
        self.assertEqual(ad_item["adDetailUrl"], f"/ads/{banner.id}")
        self.assertEqual(ad_item["adDetails"]["title"], "Future Green Eco Township")
        self.assertEqual(ad_item["adDetails"]["advertiser"]["name"], "Sunil Mohapatra")
        self.assertEqual(ad_item["adDetails"]["advertiser"]["phone"], "9876543210")
        self.assertIn("futuristic eco-friendly township", ad_item["adDetails"]["description"])

        # 4. When buyer clicks the banner, details load automatically via public API
        resp_detail = self.client.get(f"/api/content/banners/{banner.id}/")
        self.assertEqual(resp_detail.status_code, 200)
        self.assertEqual(resp_detail.data["title"], "Future Green Eco Township")
        self.assertEqual(resp_detail.data["targetUrl"], f"/ads/{banner.id}")
        self.assertEqual(resp_detail.data["advertiserPhone"], "9876543210")
        self.assertIn("futuristic eco-friendly township", resp_detail.data["description"])

        # 5. Tracking click works dynamically
        resp_click = self.client.post(f"/api/content/banners/{banner.id}/click/")
        self.assertEqual(resp_click.status_code, 200)
        self.assertEqual(resp_click.data["targetUrl"], f"/ads/{banner.id}")

    def test_view_and_click_count_both_in_admin_side_and_user_side(self):
        """View count and click count are visible both in admin side and the ad owner's user side."""
        from Listings.models import PropertyRequest
        today = timezone.localdate()
        banner = BannerCampaign.objects.create(
            user=self.user1,
            title="Analytics View Click Test Tower",
            advertiser_name="User One Infra",
            advertiser_email=self.user1.email,
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            plan_price=Decimal("15000.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
            impressions_count=250,
            clicks_count=15,
        )

        req = PropertyRequest.objects.create(
            user=self.user1,
            request_id="PR-ANALYTICS-001",
            title="Analytics View Click Test Tower",
            submitter_name="User One",
            submitter_email=self.user1.email,
            post_type="New Project",
            status="approved",
            payment_status="paid",
            banner_campaign=banner,
        )

        # --- A. ADMIN SIDE ---
        self.client.force_authenticate(user=self.admin)
        resp_admin = self.client.get("/api/content/admin/banners/")
        self.assertEqual(resp_admin.status_code, 200)
        self.assertIn("total_views", resp_admin.data["summary"])
        self.assertIn("total_clicks", resp_admin.data["summary"])
        self.assertGreaterEqual(resp_admin.data["summary"]["total_views"], 250)
        self.assertGreaterEqual(resp_admin.data["summary"]["total_clicks"], 15)

        admin_item = next((b for b in resp_admin.data["results"] if b["id"] == banner.id), None)
        self.assertIsNotNone(admin_item)
        self.assertEqual(admin_item["views_count"], 250)
        self.assertEqual(admin_item["viewsCount"], 250)
        self.assertEqual(admin_item["clicks_count"], 15)
        self.assertEqual(admin_item["clicksCount"], 15)
        self.assertEqual(admin_item["ctr"], 6.0)
        self.assertEqual(admin_item["ctrPercent"], "6.00%")

        # Admin detail
        resp_admin_detail = self.client.get(f"/api/content/admin/banners/{banner.id}/")
        self.assertEqual(resp_admin_detail.status_code, 200)
        self.assertEqual(resp_admin_detail.data["views_count"], 250)
        self.assertEqual(resp_admin_detail.data["clicks_count"], 15)
        self.assertEqual(resp_admin_detail.data["ctr"], 6.0)

        # --- B. USER SIDE (The particular user who posted the ad) ---
        self.client.force_authenticate(user=self.user1)

        # 1. User's banners list (/api/content/banners/my/)
        resp_user_banners = self.client.get("/api/content/banners/my/")
        self.assertEqual(resp_user_banners.status_code, 200)
        user_item = next((b for b in resp_user_banners.data["results"] if b["id"] == banner.id), None)
        self.assertIsNotNone(user_item)
        self.assertEqual(user_item["views_count"], 250)
        self.assertEqual(user_item["viewsCount"], 250)
        self.assertEqual(user_item["clicks_count"], 15)
        self.assertEqual(user_item["clicksCount"], 15)
        self.assertEqual(user_item["ctr"], 6.0)
        self.assertEqual(user_item["ctrPercent"], "6.00%")
        self.assertEqual(resp_user_banners.data["summary"]["total_views"], 250)
        self.assertEqual(resp_user_banners.data["summary"]["total_clicks"], 15)

        # 2. User's single banner detail (/api/content/banners/<id>/)
        resp_user_banner_detail = self.client.get(f"/api/content/banners/{banner.id}/")
        self.assertEqual(resp_user_banner_detail.status_code, 200)
        self.assertEqual(resp_user_banner_detail.data["views_count"], 250)
        self.assertEqual(resp_user_banner_detail.data["viewsCount"], 250)
        self.assertEqual(resp_user_banner_detail.data["clicks_count"], 15)
        self.assertEqual(resp_user_banner_detail.data["clicksCount"], 15)
        self.assertEqual(resp_user_banner_detail.data["ctr"], 6.0)

        # 3. User's Advertise with Us Property Request list (/api/listings/property-requests/)
        resp_user_reqs = self.client.get("/api/listings/property-requests/")
        self.assertEqual(resp_user_reqs.status_code, 200)
        req_results = resp_user_reqs.data.get("results") or resp_user_reqs.data.get("data") or resp_user_reqs.data
        if isinstance(req_results, dict):
            req_results = req_results.get("results", [])
        user_req_item = next((r for r in req_results if r["id"] == req.id or r.get("request_id") == "PR-ANALYTICS-001"), None)
        self.assertIsNotNone(user_req_item)
        self.assertEqual(user_req_item["views_count"], 250)
        self.assertEqual(user_req_item["viewsCount"], 250)
        self.assertEqual(user_req_item["clicks_count"], 15)
        self.assertEqual(user_req_item["clicksCount"], 15)
        self.assertEqual(user_req_item["ctr"], 6.0)
        self.assertEqual(user_req_item["banner_campaign"]["views_count"], 250)
        self.assertEqual(user_req_item["banner_campaign"]["clicks_count"], 15)

    def test_admin_slot_restriction_cannot_decrease_below_active_occupied_count(self):
        """Admin can decrease slots only up to empty slots; cannot decrease below occupied active running ads."""
        from Listings.models import ListingLifecycleConfig
        config = ListingLifecycleConfig.get_config()
        config.max_banner_slots = 6
        config.save()

        today = timezone.localdate()
        # Clean previous test banners for predictable slot occupancy
        BannerCampaign.objects.filter(queue_status=BannerQueueStatus.ACTIVE).delete()

        # Create 4 active banners (4/6 occupied, 2 empty slots)
        for i in range(4):
            BannerCampaign.objects.create(
                user=self.user1,
                title=f"Occupied Slot Ad {i+1}",
                advertiser_name="Active Builder",
                placement=BannerPlacement.HOMEPAGE_HERO,
                target_city="Bhubaneswar",
                plan_price=Decimal("10000.00"),
                duration_days=30,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today,
                end_date=today + timedelta(days=30),
                is_active=True,
            )

        self.client.force_authenticate(user=self.admin)

        # 1. Admin checks slots status
        resp_get = self.client.get("/api/content/admin/banners/slots/")
        self.assertEqual(resp_get.status_code, 200)
        self.assertEqual(resp_get.data["max_banner_slots"], 6)
        self.assertEqual(resp_get.data["occupied_slots"], 4)
        self.assertEqual(resp_get.data["empty_slots"], 2)
        self.assertEqual(resp_get.data["min_allowed_slots"], 4)
        self.assertTrue(resp_get.data["can_decrease_slots"])
        self.assertEqual(resp_get.data["max_decrease_allowed"], 2)

        # 2. Admin can increase to 8 slots
        resp_increase = self.client.patch("/api/content/admin/banners/slots/", {"max_banner_slots": 8}, format="json")
        self.assertEqual(resp_increase.status_code, 200)
        self.assertEqual(resp_increase.data["max_banner_slots"], 8)

        # 3. Admin can decrease down to 4 (since 4 are occupied)
        resp_decrease_safe = self.client.patch("/api/content/admin/banners/slots/", {"max_banner_slots": 4}, format="json")
        self.assertEqual(resp_decrease_safe.status_code, 200)
        self.assertEqual(resp_decrease_safe.data["max_banner_slots"], 4)

        # Now 4/4 occupied (0 empty slots)
        resp_get_full = self.client.get("/api/content/admin/banners/slots/")
        self.assertEqual(resp_get_full.data["occupied_slots"], 4)
        self.assertEqual(resp_get_full.data["empty_slots"], 0)
        self.assertFalse(resp_get_full.data["can_decrease_slots"])

        # 4. Admin tries to decrease to 3 when 4 are occupied -> MUST FAIL 400
        resp_decrease_fail = self.client.patch("/api/content/admin/banners/slots/", {"max_banner_slots": 3}, format="json")
        self.assertEqual(resp_decrease_fail.status_code, 400)
        self.assertIn("max_banner_slots", str(resp_decrease_fail.data))
        self.assertIn("Cannot decrease slots to 3", str(resp_decrease_fail.data))

        # 5. Also verify via Lifecycle Config endpoint (/api/listings/admin/lifecycle-config/)
        resp_lifecycle_fail = self.client.patch("/api/listings/admin/lifecycle-config/", {"max_banner_slots": 2}, format="json")
        self.assertEqual(resp_lifecycle_fail.status_code, 400)
        self.assertIn("Cannot decrease slots to 2", str(resp_lifecycle_fail.data))


class AdminAndBuyerBannerSixSlotWorkflowTests(TestCase):
    """
    Comprehensive end-to-end verification of Admin vs Buyer banner slot behavior:
    1. When Admin configures 6 slots and 6 ads are live, Buyer side returns exactly 6 ads.
    2. Query param ?limit=20 is clamped to admin max slots (cannot exceed 6).
    3. Slot 1 is always the highest plan price or pinned campaign.
    4. Ad expiry auto-graduates top queued ad into active 6 slots.
    5. Queue demotion and promotion seamlessly sync between admin slots and buyer side.
    6. Target city filtering prioritizes matching city ads and includes 'All Cities' platform ads.
    7. Multi-role advertisers (Owner, Builder, Agent, Service Provider) are all supported with impression/click tracking.
    """

    def setUp(self):
        self.client = APIClient()
        self.admin = Admin.objects.create(
            user_id="ADM_SLOT_001",
            email="admin_slots@citynest.com",
            name="Admin Slots",
            mobile_number="9999990001",
            role="ADMIN",
            is_admin=True,
        )
        self.owner = Admin.objects.create(
            user_id="OWN_SLOT_001",
            email="owner_slot@example.com",
            name="Owner Advertiser",
            mobile_number="9999990002",
            role="OWNER",
        )
        self.builder = Admin.objects.create(
            user_id="BLD_SLOT_001",
            email="builder_slot@example.com",
            name="Builder Advertiser",
            mobile_number="9999990003",
            role="BUILDER",
        )
        self.agent = Admin.objects.create(
            user_id="AGT_SLOT_001",
            email="agent_slot@example.com",
            name="Agent Advertiser",
            mobile_number="9999990004",
            role="AGENT",
        )
        self.service_provider = Admin.objects.create(
            user_id="SP_SLOT_001",
            email="sp_slot@example.com",
            name="Service Provider Advertiser",
            mobile_number="9999990005",
            role="SERVICE_PROVIDER",
        )

        from Listings.models import ListingLifecycleConfig
        self.config = ListingLifecycleConfig.get_config()
        self.config.max_banner_slots = 6
        self.config.save()

        # Clean any preexisting banners for completely deterministic test state
        BannerCampaign.objects.all().delete()

    def test_six_slots_admin_and_buyer_synchronization(self):
        """When 6 ads are live in admin side, buyer side returns exactly 6 ads in priority order."""
        today = timezone.localdate()
        prices = [15000, 12000, 10000, 8000, 6000, 4000]

        # Create 6 active banners
        for i, price in enumerate(prices):
            BannerCampaign.objects.create(
                user=self.builder,
                title=f"Active Banner {i+1} (Rs.{price})",
                advertiser_name="Galaxy Developers",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal(str(price)),
                duration_days=30,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today,
                end_date=today + timedelta(days=30),
                is_active=True,
            )

        # Create 2 queued banners
        for price in [2000, 1000]:
            BannerCampaign.objects.create(
                user=self.agent,
                title=f"Queued Banner (Rs.{price})",
                advertiser_name="City Realtors",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal(str(price)),
                duration_days=30,
                queue_status=BannerQueueStatus.QUEUED,
                start_date=today,
                end_date=today + timedelta(days=30),
                is_active=True,
            )

        # Admin checks slots endpoint
        self.client.force_authenticate(user=self.admin)
        admin_slots_resp = self.client.get("/api/content/admin/banners/slots/")
        self.assertEqual(admin_slots_resp.status_code, 200)
        self.assertEqual(admin_slots_resp.data["max_banner_slots"], 6)
        self.assertEqual(admin_slots_resp.data["occupied_slots"], 6)
        self.assertEqual(admin_slots_resp.data["empty_slots"], 0)

        # Unauthenticated buyer calls active banners endpoint
        self.client.force_authenticate(user=None)
        buyer_resp = self.client.get("/api/content/banners/active/")
        self.assertEqual(buyer_resp.status_code, 200)
        buyer_ads = buyer_resp.json()

        # Buyer receives exactly 6 ads
        self.assertEqual(len(buyer_ads), 6)

        # Slot 1 is the highest plan price (15000)
        self.assertEqual(float(buyer_ads[0]["plan_price"]), 15000.0)
        self.assertEqual(buyer_ads[0]["queue_details"]["active_slot"], 1)

        # Slot 6 is the 4000 plan price
        self.assertEqual(float(buyer_ads[5]["plan_price"]), 4000.0)
        self.assertEqual(buyer_ads[5]["queue_details"]["active_slot"], 6)

        # Queued ads (2000, 1000) are NOT visible to buyers
        ad_prices = [float(ad["plan_price"]) for ad in buyer_ads]
        self.assertNotIn(2000.0, ad_prices)
        self.assertNotIn(1000.0, ad_prices)

    def test_buyer_limit_parameter_cannot_bypass_admin_slot_cap(self):
        """Even if buyer requests ?limit=20, response is clamped to admin's configured 6 slots."""
        today = timezone.localdate()
        prices = [15000, 12000, 10000, 8000, 6000, 4000]

        for i, price in enumerate(prices):
            BannerCampaign.objects.create(
                user=self.builder,
                title=f"Active Banner {i+1}",
                advertiser_name="Active Builder",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal(str(price)),
                duration_days=30,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today,
                end_date=today + timedelta(days=30),
                is_active=True,
            )

        # 4 queued banners
        for price in [3000, 2500, 2000, 1000]:
            BannerCampaign.objects.create(
                user=self.owner,
                title=f"Queued Banner {price}",
                advertiser_name="Queued Owner",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal(str(price)),
                duration_days=30,
                queue_status=BannerQueueStatus.QUEUED,
                start_date=today,
                end_date=today + timedelta(days=30),
                is_active=True,
            )

        # Buyer tries to fetch with limit=20
        self.client.force_authenticate(user=None)
        buyer_resp = self.client.get("/api/content/banners/active/?limit=20")
        self.assertEqual(buyer_resp.status_code, 200)
        buyer_ads = buyer_resp.json()

        # MUST be clamped to 6; queued ads must NOT be leaked
        self.assertEqual(len(buyer_ads), 6)
        self.assertEqual(BannerCampaign.objects.filter(queue_status=BannerQueueStatus.ACTIVE).count(), 6)
        self.assertEqual(BannerCampaign.objects.filter(queue_status=BannerQueueStatus.QUEUED).count(), 4)

    def test_ad_expiry_auto_graduates_queued_ad_into_six_slots(self):
        """When an active ad expires, the top queued ad auto-graduates into the active 6 slots."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        today = timezone.localdate()

        # 5 active banners that remain valid
        for i in range(5):
            BannerCampaign.objects.create(
                user=self.builder,
                title=f"Active Banner {i+1}",
                advertiser_name="Active Builder",
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=Decimal("10000.00"),
                duration_days=30,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today,
                end_date=today + timedelta(days=25),
                is_active=True,
            )

        # 1 active banner that has EXPIRED (ended yesterday)
        expired_banner = BannerCampaign.objects.create(
            user=self.owner,
            title="Expired Hero Banner",
            advertiser_name="Old Advertiser",
            placement=BannerPlacement.HOMEPAGE_HERO,
            plan_price=Decimal("12000.00"),
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today - timedelta(days=35),
            end_date=today - timedelta(days=1),
            is_active=True,
        )

        # 1 queued banner eligible for promotion (with paid PropertyRequest)
        promoted_banner = BannerCampaign.objects.create(
            user=self.agent,
            title="Next in Line Banner",
            advertiser_name="Promoted Agent",
            placement=BannerPlacement.HOMEPAGE_HERO,
            plan_price=Decimal("9000.00"),
            duration_days=15,
            queue_status=BannerQueueStatus.QUEUED,
            start_date=today,
            end_date=today + timedelta(days=15),
            is_active=True,
        )
        prop_req = PropertyRequest.objects.create(
            user=self.agent,
            title="Next in Line Banner",
            post_type="Advertise with Us",
            status=PropertyRequestStatus.WAITLISTED,
            payment_status="paid",
            requires_payment=True,
            is_banner_posted=False,
            banner_campaign=promoted_banner,
        )

        # Buyer hits active banners endpoint
        self.client.force_authenticate(user=None)
        buyer_resp = self.client.get("/api/content/banners/active/")
        self.assertEqual(buyer_resp.status_code, 200)
        buyer_ads = buyer_resp.json()

        # Exactly 6 ads returned
        self.assertEqual(len(buyer_ads), 6)

        # Expired banner is marked EXPIRED in DB
        expired_banner.refresh_from_db()
        self.assertEqual(expired_banner.queue_status, BannerQueueStatus.EXPIRED)

        # Queued banner is promoted to ACTIVE in DB
        promoted_banner.refresh_from_db()
        self.assertEqual(promoted_banner.queue_status, BannerQueueStatus.ACTIVE)
        self.assertIsNotNone(promoted_banner.activated_at)

        # Linked PropertyRequest is updated to APPROVED and is_banner_posted=True
        prop_req.refresh_from_db()
        self.assertTrue(prop_req.is_banner_posted)
        self.assertEqual(prop_req.status, PropertyRequestStatus.APPROVED)

        # Buyer ads include the promoted banner
        ad_ids = [ad["id"] for ad in buyer_ads]
        self.assertIn(promoted_banner.id, ad_ids)
        self.assertNotIn(expired_banner.id, ad_ids)

    def test_city_targeting_prioritizes_city_ads_and_includes_all_cities(self):
        """Bhubaneswar buyer sees Bhubaneswar ads + All Cities ads, but excludes Mumbai ads."""
        today = timezone.localdate()

        # 2 Bhubaneswar ads
        b1 = BannerCampaign.objects.create(
            user=self.builder,
            title="Bhubaneswar Luxury Flats",
            advertiser_name="Bhubaneswar Builder",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            plan_price=Decimal("8000.00"),
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )
        b2 = BannerCampaign.objects.create(
            user=self.agent,
            title="Bhubaneswar Prime Plots",
            advertiser_name="Bhubaneswar Agent",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Bhubaneswar",
            plan_price=Decimal("6000.00"),
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )

        # 2 All Cities ads
        a1 = BannerCampaign.objects.create(
            user=self.owner,
            title="National Property Expo",
            advertiser_name="National Host",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="All Cities",
            plan_price=Decimal("12000.00"),
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )
        a2 = BannerCampaign.objects.create(
            user=self.service_provider,
            title="Pan-India Home Loans",
            advertiser_name="National Bank",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="",
            plan_price=Decimal("10000.00"),
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )

        # 2 Mumbai ads
        m1 = BannerCampaign.objects.create(
            user=self.builder,
            title="Mumbai Sea Facing Towers",
            advertiser_name="Mumbai Builder",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Mumbai",
            plan_price=Decimal("15000.00"),
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )
        m2 = BannerCampaign.objects.create(
            user=self.agent,
            title="South Mumbai Commercial Space",
            advertiser_name="Mumbai Realtor",
            placement=BannerPlacement.HOMEPAGE_HERO,
            target_city="Mumbai",
            plan_price=Decimal("14000.00"),
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=today,
            end_date=today + timedelta(days=30),
            is_active=True,
        )

        # Buyer filters by Bhubaneswar
        self.client.force_authenticate(user=None)
        resp_bb = self.client.get("/api/content/banners/active/?city=Bhubaneswar")
        self.assertEqual(resp_bb.status_code, 200)
        ads_bb = resp_bb.json()

        bb_ids = [ad["id"] for ad in ads_bb]
        # Must include Bhubaneswar ads
        self.assertIn(b1.id, bb_ids)
        self.assertIn(b2.id, bb_ids)
        # Must include All-Cities / pan-India ads
        self.assertIn(a1.id, bb_ids)
        self.assertIn(a2.id, bb_ids)
        # Must strictly EXCLUDE Mumbai ads
        self.assertNotIn(m1.id, bb_ids)
        self.assertNotIn(m2.id, bb_ids)

        # In Bhubaneswar view, city-specific ads receive city_priority boost
        self.assertEqual(ads_bb[0]["id"], b1.id)
        self.assertEqual(ads_bb[1]["id"], b2.id)

        # Buyer filters by Mumbai
        resp_mum = self.client.get("/api/content/banners/active/?city=Mumbai")
        self.assertEqual(resp_mum.status_code, 200)
        ads_mum = resp_mum.json()
        mum_ids = [ad["id"] for ad in ads_mum]
        self.assertIn(m1.id, mum_ids)
        self.assertIn(m2.id, mum_ids)
        self.assertIn(a1.id, mum_ids)
        self.assertNotIn(b1.id, mum_ids)

    def test_multi_role_advertisers_and_engagement_tracking(self):
        """Owner, Builder, Agent, and Service Provider campaigns all deliver and record impressions and clicks."""
        today = timezone.localdate()
        roles_banners = [
            (self.owner, "Owner Penthouse Ad", Decimal("9000.00")),
            (self.builder, "Builder Villa Ad", Decimal("12000.00")),
            (self.agent, "Agent Resale Portfolio", Decimal("8000.00")),
            (self.service_provider, "Interior Design Express", Decimal("7000.00")),
        ]

        created_banners = []
        for user, title, price in roles_banners:
            b = BannerCampaign.objects.create(
                user=user,
                title=title,
                advertiser_name=user.name,
                placement=BannerPlacement.HOMEPAGE_HERO,
                plan_price=price,
                queue_status=BannerQueueStatus.ACTIVE,
                start_date=today,
                end_date=today + timedelta(days=30),
                is_active=True,
            )
            created_banners.append(b)

        # Buyer fetches active banners — delivery automatically records 1 impression for each served ad
        self.client.force_authenticate(user=None)
        buyer_resp = self.client.get("/api/content/banners/active/")
        self.assertEqual(buyer_resp.status_code, 200)
        returned_ids = [ad["id"] for ad in buyer_resp.json()]

        # All 4 roles are represented
        for b in created_banners:
            self.assertIn(b.id, returned_ids)

        target_ad = created_banners[0]
        target_ad.refresh_from_db()
        # Automatically tracked 1 impression upon serving to buyer
        self.assertEqual(target_ad.impressions_count, 1)

        # Test explicit impression ping (e.g. from frontend carousel view)
        imp_resp = self.client.post(f"/api/content/banners/{target_ad.id}/impression/")
        self.assertEqual(imp_resp.status_code, 200)
        self.assertEqual(imp_resp.data["views_count"], 2)
        target_ad.refresh_from_db()
        self.assertEqual(target_ad.impressions_count, 2)

        # Test click tracking
        click_resp = self.client.post(f"/api/content/banners/{target_ad.id}/click/")
        self.assertEqual(click_resp.status_code, 200)
        target_ad.refresh_from_db()
        self.assertEqual(target_ad.clicks_count, 1)


class TermsAndConditionsAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = Admin.objects.create(
            user_id="ADM_TERMS_TEST",
            email="admin_terms@citynest.com",
            name="Terms Admin",
            mobile_number="9888888888",
            role="ADMIN",
            is_admin=True,
        )
        self.regular_user = Admin.objects.create(
            user_id="BUYER_TERMS_TEST",
            email="buyer_terms@citynest.com",
            name="Regular Buyer",
            mobile_number="9777777777",
            role="BUYER",
            is_admin=False,
        )

    def test_admin_permissions_enforced(self):
        # Unauthenticated blocked
        unauth_resp = self.client.get("/api/admin/terms-and-conditions/")
        self.assertIn(unauth_resp.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        # Non-admin user blocked
        self.client.force_authenticate(user=self.regular_user)
        user_resp = self.client.post(
            "/api/admin/terms-and-conditions/",
            {"heading": "Test", "description": "Desc"},
            format="json",
        )
        self.assertEqual(user_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_crud_toggle_and_public_filtering(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Create multiple Terms & Conditions
        r1 = self.client.post(
            "/api/admin/terms-and-conditions/",
            {
                "heading": "Eligibility & Account Accuracy",
                "description": "Users must provide accurate contact and property details.",
                "display_order": 1,
            },
            format="json",
        )
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        t1_id = r1.json()["id"]

        r2 = self.client.post(
            "/api/content/admin/terms-and-conditions/",
            {
                "heading": "Privacy & Data Consent",
                "description": "Users consent to verification checks when submitting listings.",
                "display_order": 2,
            },
            format="json",
        )
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        t2_id = r2.json()["id"]

        # Validation rejects blank heading/description
        bad = self.client.post(
            "/api/admin/terms-and-conditions/",
            {"heading": "   ", "description": "Valid"},
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. List & search & summary KPIs
        list_resp = self.client.get("/api/admin/terms-and-conditions/")
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        list_data = list_resp.json()
        self.assertEqual(list_data["summary"]["total_count"], 2)
        self.assertEqual(list_data["summary"]["active_count"], 2)
        self.assertEqual(list_data["summary"]["inactive_count"], 0)
        self.assertEqual(list_data["count"], 2)

        search_resp = self.client.get("/api/admin/terms-and-conditions/?search=Privacy")
        self.assertEqual(search_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(search_resp.json()["count"], 1)
        self.assertEqual(search_resp.json()["results"][0]["id"], t2_id)

        # 3. View single
        detail_resp = self.client.get(f"/api/admin/terms-and-conditions/{t1_id}/")
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_resp.json()["heading"], "Eligibility & Account Accuracy")

        # 4. Edit via PATCH and PUT
        patch_resp = self.client.patch(
            f"/api/admin/terms-and-conditions/{t1_id}/",
            {"heading": "Updated Eligibility"},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.json()["heading"], "Updated Eligibility")

        put_resp = self.client.put(
            f"/api/admin/terms-and-conditions/{t2_id}/",
            {
                "heading": "Privacy & Consent Policy",
                "description": "Updated privacy description.",
                "is_active": True,
                "display_order": 2,
            },
            format="json",
        )
        self.assertEqual(put_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(put_resp.json()["heading"], "Privacy & Consent Policy")

        # 5. Toggle active/inactive
        toggle_resp = self.client.post(f"/api/admin/terms-and-conditions/{t2_id}/toggle-status/")
        self.assertEqual(toggle_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(toggle_resp.json()["is_active"])

        # Filter admin list by inactive
        inactive_resp = self.client.get("/api/admin/terms-and-conditions/?status=inactive")
        self.assertEqual(inactive_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(inactive_resp.json()["count"], 1)
        self.assertEqual(inactive_resp.json()["results"][0]["id"], t2_id)

        # 6. Public endpoint (unauthenticated) only shows active terms
        self.client.force_authenticate(user=None)
        pub_resp = self.client.get("/api/terms-and-conditions/")
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        pub_data = pub_resp.json()
        self.assertEqual(pub_data["count"], 1)
        self.assertEqual(pub_data["results"][0]["id"], t1_id)
        self.assertEqual(pub_data["results"][0]["heading"], "Updated Eligibility")

        pub_alias_resp = self.client.get("/api/content/terms-and-conditions/")
        self.assertEqual(pub_alias_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_alias_resp.json()["count"], 1)

        # 7. Delete
        self.client.force_authenticate(user=self.admin)
        del_resp = self.client.delete(f"/api/admin/terms-and-conditions/{t2_id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(del_resp.json()["success"])
        self.assertEqual(del_resp.json()["deleted_id"], t2_id)

        # Confirm 404 after delete
        not_found = self.client.get(f"/api/admin/terms-and-conditions/{t2_id}/")
        self.assertEqual(not_found.status_code, status.HTTP_404_NOT_FOUND)


class PropertyGuidanceAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = Admin.objects.create(
            user_id="ADM_GUIDANCE_TEST",
            email="admin_guidance@citynest.com",
            name="Guidance Admin",
            mobile_number="9888888889",
            role="ADMIN",
            is_admin=True,
        )
        self.regular_user = Admin.objects.create(
            user_id="BUYER_GUIDANCE_TEST",
            email="buyer_guidance@citynest.com",
            name="Regular Buyer",
            mobile_number="9777777778",
            role="BUYER",
            is_admin=False,
        )

    def test_public_starts_empty_and_admin_permissions_enforced(self):
        # Public endpoint starts empty (no seed data)
        pub_resp = self.client.get("/api/property-guidance/")
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_resp.json()["count"], 0)
        self.assertEqual(pub_resp.json()["results"], [])

        # Unauthenticated blocked from admin endpoints
        unauth_resp = self.client.get("/api/admin/property-guidance/")
        self.assertIn(unauth_resp.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        # Non-admin user blocked
        self.client.force_authenticate(user=self.regular_user)
        user_resp = self.client.post(
            "/api/admin/property-guidance/",
            {
                "title": "Buying a property",
                "subtitle": "Find a home",
                "points": ["Set a budget."],
            },
            format="json",
        )
        self.assertEqual(user_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_validation_rejects_blank_fields_and_empty_points(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(
            "/api/admin/property-guidance/",
            {
                "title": "   ",
                "subtitle": "",
                "points": ["  ", ""],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        data = resp.json()
        self.assertIn("title", data)
        self.assertIn("subtitle", data)
        self.assertIn("points", data)

    def test_admin_crud_edit_toggle_delete_and_public_numbering(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Create two guides
        g1_resp = self.client.post(
            "/api/admin/property-guidance/",
            {
                "title": "Buying a property",
                "subtitle": "Find a home that fits your needs and your budget",
                "points": [
                    "Set a budget that includes registration, maintenance and other costs.",
                    "Compare locations, amenities and travel times before shortlisting.",
                ],
                "display_order": 1,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(g1_resp.status_code, status.HTTP_201_CREATED)
        g1_data = g1_resp.json()
        g1_id = g1_data["id"]
        self.assertEqual(g1_data["slug"], "buying-a-property")
        self.assertEqual(g1_data["points_heading"], "THINGS TO CONSIDER")

        g2_resp = self.client.post(
            "/api/content/admin/property-guidance/",
            {
                "title": "Renting a home",
                "subtitle": "Make your next move with the right questions in mind",
                "pointsHeading": "KEY CHECKS",
                "points": [
                    "Compare rent, deposit and maintenance charges across properties.",
                    "Read the rental agreement carefully before signing.",
                ],
                "displayOrder": 2,
                "isActive": True,
            },
            format="json",
        )
        self.assertEqual(g2_resp.status_code, status.HTTP_201_CREATED)
        g2_id = g2_resp.json()["id"]

        # 2. List with summary and search
        list_resp = self.client.get("/api/admin/property-guidance/?search=Renting")
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        list_data = list_resp.json()
        self.assertEqual(list_data["summary"]["total_count"], 2)
        self.assertEqual(list_data["summary"]["active_count"], 2)
        self.assertEqual(list_data["count"], 1)
        self.assertEqual(list_data["results"][0]["id"], g2_id)

        # 3. Partial edit (PATCH) — title update also updates auto-generated slug
        patch_resp = self.client.patch(
            f"/api/admin/property-guidance/{g1_id}/",
            {
                "title": "Buying your home",
                "points": [
                    "Set a realistic budget.",
                    {
                        "text": "Verify RERA and ownership documents.",
                        "link_text": "Check RERA Guide",
                        "link_url": "/rera-guide",
                        "is_active": True,
                    },
                    {
                        "text": "Hidden internal note.",
                        "is_active": False,
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.json()["title"], "Buying your home")
        self.assertEqual(patch_resp.json()["slug"], "buying-your-home")
        self.assertEqual(len(patch_resp.json()["points"]), 3)

        # 4. Full edit (PUT) with custom slug preserved
        put_resp = self.client.put(
            f"/api/admin/property-guidance/{g2_id}/",
            {
                "title": "Renting a home",
                "slug": "custom-rent-guide",
                "subtitle": "Updated renting subtitle.",
                "points_heading": "THINGS TO CONSIDER",
                "points": [
                    {"text": "Check utilities and neighbourhood.", "is_active": True},
                    {"text": "Archived point.", "is_active": False},
                ],
                "display_order": 2,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(put_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(put_resp.json()["subtitle"], "Updated renting subtitle.")
        self.assertEqual(put_resp.json()["slug"], "custom-rent-guide")

        # 5. Toggle g1 inactive -> g2 becomes 01 / GUIDE on public endpoint
        toggle_resp = self.client.post(f"/api/admin/property-guidance/{g1_id}/toggle-status/")
        self.assertEqual(toggle_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(toggle_resp.json()["is_active"])

        # 6. Public endpoint returns only active guides and only active points
        self.client.force_authenticate(user=None)
        pub_resp = self.client.get("/api/property-guidance/")
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        pub_data = pub_resp.json()
        self.assertEqual(pub_data["count"], 1)
        self.assertEqual(pub_data["results"][0]["id"], g2_id)
        self.assertEqual(pub_data["results"][0]["guide_number"], "01")
        self.assertEqual(pub_data["results"][0]["guide_label"], "01 / GUIDE")
        self.assertEqual(len(pub_data["results"][0]["points"]), 1)
        self.assertEqual(pub_data["results"][0]["points"][0]["text"], "Check utilities and neighbourhood.")

        pub_alias = self.client.get("/api/content/property-guidance/")
        self.assertEqual(pub_alias.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_alias.json()["count"], 1)

        # 7. Delete
        self.client.force_authenticate(user=self.admin)
        del_resp = self.client.delete(f"/api/admin/property-guidance/{g2_id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(del_resp.json()["success"])
        self.assertEqual(del_resp.json()["deleted_id"], g2_id)

        not_found = self.client.get(f"/api/admin/property-guidance/{g2_id}/")
        self.assertEqual(not_found.status_code, status.HTTP_404_NOT_FOUND)

    def test_draft_without_points_and_activation_guard(self):
        self.client.force_authenticate(user=self.admin)

        # Draft (is_active=False) is allowed with empty points
        draft_resp = self.client.post(
            "/api/admin/property-guidance/",
            {
                "title": "Selling your property",
                "subtitle": "Prepare your property and present it with confidence",
                "points": [],
                "is_active": False,
            },
            format="json",
        )
        self.assertEqual(draft_resp.status_code, status.HTTP_201_CREATED)
        draft_id = draft_resp.json()["id"]
        self.assertFalse(draft_resp.json()["is_active"])
        self.assertEqual(draft_resp.json()["points"], [])

        # Cannot activate a draft with zero active points
        activate_fail = self.client.post(f"/api/admin/property-guidance/{draft_id}/toggle-status/")
        self.assertEqual(activate_fail.status_code, status.HTTP_400_BAD_REQUEST)

        # Add a point and activate via PATCH
        patch_resp = self.client.patch(
            f"/api/admin/property-guidance/{draft_id}/",
            {
                "points": [
                    {
                        "text": "Organize property title and tax receipts.",
                        "link_text": "Checklist",
                        "link_url": "https://citynest.example.com/checklist",
                    }
                ],
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(patch_resp.json()["is_active"])
        self.assertEqual(
            patch_resp.json()["points"][0]["link_url"],
            "https://citynest.example.com/checklist",
        )





