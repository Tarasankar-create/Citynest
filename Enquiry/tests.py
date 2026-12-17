from decimal import Decimal
from rest_framework import status
from rest_framework.test import APITestCase

from Enquiry.models import Enquiry, InstantCallback
from Listings.models import PropertyListing
from LoginAccess.models import Admin, UserRoles


class EnquiryRoleSeparationTests(APITestCase):
    def setUp(self):
        # 1. CityNest Field Agent
        self.field_agent = Admin.objects.create(
            user_id="CNA881001",
            name="Field Agent CNA",
            email="cna@citynest.test",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
            verification_status="VERIFIED",
        )
        self.field_agent.set_password("pass1234")
        self.field_agent.save()

        # 2. Third-Party Builder Agent
        self.builder_agent = Admin.objects.create(
            user_id="BA881002",
            name="Broker BA",
            email="ba@citynest.test",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            verification_status="VERIFIED",
        )
        self.builder_agent.set_password("pass1234")
        self.builder_agent.save()

        # 3. Another Owner
        self.other_owner = Admin.objects.create(
            user_id="OW881003",
            name="Other Owner",
            email="otherowner@test.com",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.other_owner.set_password("pass1234")
        self.other_owner.save()

        # 4. Registered Buyer
        self.buyer = Admin.objects.create(
            user_id="BY881004",
            name="Test Buyer",
            email="buyer@test.com",
            mobile_number="9876543210",
            role=UserRoles.BUYER,
            is_active=True,
        )
        self.buyer.set_password("pass1234")
        self.buyer.save()

        # Listing owned by Builder Agent
        self.ba_listing = PropertyListing.objects.create(
            listing_id="LST-BA-100",
            user=self.builder_agent.user_id,
            listing_title="Broker Luxury Apartment",
            listing_type="Sale",
            sale_type="New",
            property_type="Apartment",
            full_address="Jaydev Vihar, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("7500000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # Listing owned by Other Owner
        self.other_listing = PropertyListing.objects.create(
            listing_id="LST-OTHER-200",
            user=self.other_owner.user_id,
            listing_title="Other Owner Flat",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Apartment",
            full_address="Saheed Nagar, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("5000000.00"),
            is_active=True,
            moderation_status="approved",
        )

        # Enquiry 1 for BA listing
        self.enquiry_ba = Enquiry.objects.create(
            listing_id=self.ba_listing.listing_id,
            name="Interested Buyer 1",
            mobile="9876500001",
            email="buyer1@test.com",
            message="I am interested in this flat",
        )

        # Enquiry 2 for other listing
        self.enquiry_other = Enquiry.objects.create(
            listing_id=self.other_listing.listing_id,
            name="Interested Buyer 2",
            mobile="9876500002",
            email="buyer2@test.com",
            message="Is this still available?",
        )

        # Enquiry 3 assigned to Field Agent
        self.enquiry_cna = Enquiry.objects.create(
            listing_id=self.other_listing.listing_id,
            name="Interested Buyer 3",
            mobile="9876500003",
            email="buyer3@test.com",
            assigned_agent=self.field_agent,
            message="Needs physical verification visit",
        )

        # Enquiry 4 submitted by registered Buyer
        self.buyer_enquiry = Enquiry.objects.create(
            listing_id=self.ba_listing.listing_id,
            buyer=self.buyer,
            name="Test Buyer",
            mobile="9876543210",
            email="buyer@test.com",
            message="Looking to view this luxury apartment",
        )

    def test_builder_agent_can_fetch_enquiries_for_their_listings(self):
        """Builder Agent (broker) can fetch buyer enquiries for their owned listings without 403."""
        self.client.force_authenticate(user=self.builder_agent)

        res = self.client.get("/api/enquiry/enquiries/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # Should only see enquiry_ba, not enquiry_other or enquiry_cna
        enquiry_ids = [e["id"] for e in res.data]
        self.assertIn(self.enquiry_ba.id, enquiry_ids)
        self.assertNotIn(self.enquiry_other.id, enquiry_ids)
        self.assertNotIn(self.enquiry_cna.id, enquiry_ids)

    def test_citynest_agent_only_sees_assigned_enquiries(self):
        """CityNest Field Agent only sees enquiries assigned directly to them."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.get("/api/enquiry/enquiries/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        enquiry_ids = [e["id"] for e in res.data]
        self.assertIn(self.enquiry_cna.id, enquiry_ids)
        self.assertNotIn(self.enquiry_ba.id, enquiry_ids)
        self.assertNotIn(self.enquiry_other.id, enquiry_ids)

    def test_builder_agent_denied_platform_instant_callbacks(self):
        """Third-party Builder Agents cannot access platform instant callbacks."""
        self.client.force_authenticate(user=self.builder_agent)

        res = self.client.get("/api/enquiry/callbacks/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_citynest_field_agent_can_access_instant_callbacks(self):
        """CityNest Field Agent has access to platform instant callbacks."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.get("/api/enquiry/callbacks/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_filter_enquiries_by_specific_property(self):
        """Owner can filter enquiries for a specific property using listing_id query parameter."""
        # Create a second enquiry for other_listing
        e2 = Enquiry.objects.create(
            listing_id=self.other_listing.listing_id,
            name="Buyer For Second Listing",
            mobile="9876500099",
            message="Second inquiry",
        )
        self.client.force_authenticate(user=self.other_owner)

        # Filter by specific listing_id
        res = self.client.get(f"/api/enquiry/enquiries/?listing_id={self.other_listing.listing_id}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        for item in res.data:
            self.assertEqual(item["listing_id"], self.other_listing.listing_id)

    def test_builder_agent_receives_and_manages_builder_project_enquiries(self):
        """Builder Agent can fetch and manage enquiries for their builder projects."""
        from Builder.models import BuilderProject
        proj = BuilderProject.objects.create(
            project_id="PRJ-BA-999",
            builder=self.builder_agent,
            project_name="Skyline Luxury Towers",
            city="Bhubaneswar",
            price=Decimal("8500000.00"),
        )
        enq_proj = Enquiry.objects.create(
            listing_id=proj.project_id,
            name="Project Buyer",
            mobile="9876500888",
            message="Interested in 3 BHK penthouse unit",
            status="new",
        )

        self.client.force_authenticate(user=self.builder_agent)

        # 1. Builder Agent retrieves enquiries -> includes project enquiry
        res = self.client.get("/api/enquiry/enquiries/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        ids = [item["id"] for item in res.data]
        self.assertIn(enq_proj.id, ids)

        # 2. Builder Agent opens enquiry -> auto-marks as 'read'
        detail_res = self.client.get(f"/api/enquiry/enquiries/{enq_proj.id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data["status"], "read")

        # 3. Builder Agent updates status to 'contacted'
        patch_res = self.client.patch(
            f"/api/enquiry/enquiries/{enq_proj.id}/",
            {"status": "contacted", "notes": "Called client; shared brochure via WhatsApp"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["status"], "contacted")
        self.assertEqual(patch_res.data["buyer_status_label"], "Contacted by Owner")
        self.assertTrue(patch_res.data["whatsapp_url"].startswith("https://wa.me/"))

    def test_properties_summary_endpoint(self):
        """Owner can retrieve aggregated enquiry counters across their properties."""
        self.client.force_authenticate(user=self.other_owner)

        res = self.client.get("/api/enquiry/properties-summary/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data
        self.assertIn("total_managed_items", data)
        self.assertIn("total_enquiries", data)
        self.assertIn("properties", data)
        self.assertGreaterEqual(len(data["properties"]), 1)

        prop_entry = next((p for p in data["properties"] if p["listing_id"] == self.other_listing.listing_id), None)
        self.assertIsNotNone(prop_entry)
        self.assertEqual(prop_entry["title"], self.other_listing.listing_title)
        self.assertGreaterEqual(prop_entry["total_enquiries"], 1)

    def test_buyer_status_label_and_whatsapp_link(self):
        """Buyer retrieves friendly status labels and WhatsApp link is pre-formatted."""
        self.client.force_authenticate(user=self.builder_agent)
        res = self.client.get(f"/api/enquiry/enquiries/{self.enquiry_ba.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("buyer_status_label", res.data)
        self.assertIn("whatsapp_url", res.data)
        self.assertIn("919876500001", res.data["whatsapp_url"])

    def test_enquiry_24h_duplicate_cooldown(self):
        """Duplicate enquiry submission within 24 hours returns existing enquiry gracefully."""
        self.client.force_authenticate(user=self.buyer)
        payload = {
            "listing_id": self.other_listing.listing_id,
            "name": "Jane Buyer",
            "mobile": "9876543210",
            "message": "First inquiry message",
        }
        res1 = self.client.post("/api/enquiry/enquiries/", payload, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        # Second request with same user and property
        res2 = self.client.post("/api/enquiry/enquiries/", payload, format="json")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertTrue(res2.data.get("is_duplicate"))
        self.assertIn("already submitted an enquiry", res2.data["message"])

    def test_buyer_self_service_cancel(self):
        """Buyer can cancel (close) their own enquiry, but cannot set other statuses or change agents."""
        self.client.force_authenticate(user=self.buyer)

        # Try invalid status update (buyer cannot mark contacted)
        invalid_res = self.client.patch(
            f"/api/enquiry/enquiries/{self.buyer_enquiry.id}/",
            {"status": "contacted"},
            format="json",
        )
        self.assertEqual(invalid_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid cancel/close
        valid_res = self.client.patch(
            f"/api/enquiry/enquiries/{self.buyer_enquiry.id}/",
            {"status": "closed", "notes": "No longer looking for property in this area"},
            format="json",
        )
        self.assertEqual(valid_res.status_code, status.HTTP_200_OK)
        self.assertEqual(valid_res.data["status"], "closed")

    def test_guest_enquiry_auto_linking_by_mobile(self):
        """Guest enquiry with a mobile number matching a registered user auto-links buyer."""
        # Unauthenticated request
        self.client.force_authenticate(user=None)
        payload = {
            "listing_id": self.other_listing.listing_id,
            "name": "Guest Account Buyer",
            "mobile": self.buyer.mobile_number,  # matches self.buyer
            "message": "Guest inquiry from existing mobile user",
        }
        res = self.client.post("/api/enquiry/enquiries/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        enq = Enquiry.objects.get(pk=res.data["data"]["id"])
        self.assertEqual(enq.buyer, self.buyer)


class InstantCallbackValidationTests(APITestCase):
    def setUp(self):
        self.field_agent = Admin.objects.create(
            user_id="CNA881099",
            name="Callback Agent",
            email="cb_agent@citynest.test",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
            verification_status="VERIFIED",
        )
        self.field_agent.set_password("pass1234")
        self.field_agent.save()

    def test_instant_callback_rejects_blank_name_and_two_digit_mobile(self):
        res_both = self.client.post(
            "/api/enquiry/callbacks/",
            {"name": "", "mobile": "12"},
            format="json",
        )
        self.assertEqual(res_both.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", res_both.data)
        self.assertIn("mobile", res_both.data)

        res_missing = self.client.post("/api/enquiry/callbacks/", {}, format="json")
        self.assertEqual(res_missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", res_missing.data)
        self.assertIn("mobile", res_missing.data)

        res_short_mobile = self.client.post(
            "/api/enquiry/callbacks/",
            {"name": "Priya Verma", "mobile": "12"},
            format="json",
        )
        self.assertEqual(res_short_mobile.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("mobile", res_short_mobile.data)

        res_blank_name = self.client.post(
            "/api/enquiry/callbacks/",
            {"name": "   ", "mobile": "9812345678"},
            format="json",
        )
        self.assertEqual(res_blank_name.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", res_blank_name.data)

        self.assertEqual(InstantCallback.objects.count(), 0)

    def test_instant_callback_accepts_valid_details_and_displays_status(self):
        res = self.client.post(
            "/api/enquiry/callbacks/",
            {
                "fullName": "Priya Verma",
                "phone": "9812345678",
                "preferredTime": "Morning (9AM-12PM)",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["data"]["name"], "Priya Verma")
        self.assertEqual(res.data["data"]["mobile"], "9812345678")
        self.assertEqual(res.data["data"]["status"], "PENDING")

        self.client.force_authenticate(user=self.field_agent)
        list_res = self.client.get("/api/enquiry/callbacks/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_res.data), 1)
        self.assertEqual(list_res.data[0]["name"], "Priya Verma")
        self.assertEqual(list_res.data[0]["mobile"], "9812345678")
        self.assertEqual(list_res.data[0]["status"], "PENDING")

