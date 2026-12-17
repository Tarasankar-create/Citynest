from decimal import Decimal
from datetime import timedelta
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from Listings.models import (
    PropertyListing,
    AgentCityAssignment,
    PropertyVerificationChecklist,
    PropertyVerificationPhoto,
)
from LoginAccess.models import Admin, UserRoles, InAppNotification
from Enquiry.models import Enquiry, InstantCallback
from AgentCommission.models import CommissionDeal, AgentBankProfile
from AvailabilityConfig.models import AgentAvailability, AvailabilityStatus
from Inspection.models import InspectionSlot, InspectionStatus


class AgentPortalPermissionAndScopingTests(APITestCase):
    def setUp(self):
        # 1. CityNest Field Agent
        self.field_agent = Admin.objects.create(
            user_id="CNA991001",
            name="Ramesh Field Agent",
            email="ramesh.field@citynest.test",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
            verification_status="VERIFIED",
        )
        self.field_agent.set_password("pass1234")
        self.field_agent.save()

        # 2. Another CityNest Field Agent
        self.other_field_agent = Admin.objects.create(
            user_id="CNA991002",
            name="Suresh Field Agent",
            email="suresh.field@citynest.test",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
            verification_status="VERIFIED",
        )
        self.other_field_agent.set_password("pass1234")
        self.other_field_agent.save()

        # 3. Third-party Builder Agent (Broker)
        self.builder_agent = Admin.objects.create(
            user_id="BA991003",
            name="Sunil Broker",
            email="sunil.broker@citynest.test",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            verification_status="VERIFIED",
        )
        self.builder_agent.set_password("pass1234")
        self.builder_agent.save()

        # 4. Property Owner
        self.owner = Admin.objects.create(
            user_id="OW991004",
            name="Property Owner",
            email="owner@test.com",
            mobile_number="9876543210",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.owner.set_password("pass1234")
        self.owner.save()

        # Property 1: Assigned to Ramesh
        self.prop_ramesh = PropertyListing.objects.create(
            listing_id="LST-RAMESH-01",
            user=self.owner.user_id,
            listing_title="Ramesh Assigned Flat",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Apartment",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("4500000.00"),
            assigned_agent=self.field_agent,
            verification_status="pending",
            moderation_status="approved",
        )

        # Property 2: Assigned to Suresh
        self.prop_suresh = PropertyListing.objects.create(
            listing_id="LST-SURESH-01",
            user=self.owner.user_id,
            listing_title="Suresh Assigned Flat",
            listing_type="Sale",
            sale_type="Resale",
            property_type="Apartment",
            full_address="Saheed Nagar, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("6000000.00"),
            assigned_agent=self.other_field_agent,
            verification_status="pending",
            moderation_status="approved",
        )

        # Property 3: Owned by Builder Agent
        self.prop_broker = PropertyListing.objects.create(
            listing_id="LST-BROKER-01",
            user=self.builder_agent.user_id,
            listing_title="Broker Commercial Shop",
            listing_type="Sale",
            sale_type="New",
            property_type="Commercial",
            full_address="Khandagiri, Bhubaneswar",
            city="Bhubaneswar",
            property_price=Decimal("8000000.00"),
            verification_status="pending",
        )

        # Lead assigned to Ramesh
        self.lead_ramesh = Enquiry.objects.create(
            listing_id=self.prop_ramesh.listing_id,
            assigned_agent=self.field_agent,
            name="Pooja Lead",
            mobile="9876500099",
            email="pooja@test.com",
            message="Interested in 3BHK",
            status="new",
        )

        # Unclaimed Callback in pool
        self.unclaimed_cb = InstantCallback.objects.create(
            name="Instant Caller",
            mobile="9876500088",
            preferred_time="Morning",
            status="pending",
        )

        # Commission Deal for Ramesh
        self.deal_ramesh = CommissionDeal.objects.create(
            agent=self.field_agent,
            category="Residential Sale",
            listing_id=self.prop_ramesh.listing_id,
            property_title="Ramesh Assigned Flat",
            city="Bhubaneswar",
            client_name="Pooja Lead",
            client_mobile="9876500099",
            deal_value=Decimal("4500000.00"),
            commission_rate=Decimal("2.00"),
            total_commission=Decimal("90000.00"),
            agent_payout=Decimal("45000.00"),
            platform_revenue=Decimal("45000.00"),
            status="approved",
        )

        # Bank Profile for Ramesh
        self.bank_ramesh = AgentBankProfile.objects.create(
            agent=self.field_agent,
            beneficiary_name="Ramesh Field Agent",
            bank_name="HDFC Bank",
            bank_account_number="50100234567890",
            bank_ifsc="HDFC0001234",
            upi_id="ramesh@okhdfcbank",
            pan_number="ABCDE1234F",
            is_verified=True,
        )

    def test_unauthenticated_request_rejected(self):
        """Unauthenticated requests must be rejected with 401."""
        res = self.client.get("/api/agent/properties/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_builder_agent_denied_access_to_agent_portal(self):
        """Third-party Builder Agents must receive 403 Forbidden on AgentPortal verification APIs."""
        self.client.force_authenticate(user=self.builder_agent)

        res_list = self.client.get("/api/agent/properties/")
        self.assertEqual(res_list.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("Permission denied", res_list.data.get("detail", ""))

        res_detail = self.client.get(f"/api/agent/properties/{self.prop_ramesh.listing_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_403_FORBIDDEN)

        res_start = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/start-checklist/")
        self.assertEqual(res_start.status_code, status.HTTP_403_FORBIDDEN)

        res_otp = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/send-otp/")
        self.assertEqual(res_otp.status_code, status.HTTP_403_FORBIDDEN)

        res_votp = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/verify-otp/")
        self.assertEqual(res_votp.status_code, status.HTTP_403_FORBIDDEN)

    def test_citynest_field_agent_only_sees_assigned_properties(self):
        """CityNest Field Agent sees only properties assigned to them, not other agents or personal listings."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.get("/api/agent/properties/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data.get("count"), 1)
        results = res.data.get("results", [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["listing_id"], self.prop_ramesh.listing_id)

    def test_field_agent_can_start_checklist(self):
        """CityNest Field Agent can start verification checklist for assigned property."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/start-checklist/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("success"))
        self.assertEqual(res.data.get("verification_status"), "in_progress")

    def test_agent_dashboard_endpoint(self):
        """Field agent retrieves unified operational dashboard with KPIs, schedule, and recent activity."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.get("/api/agent-portal/dashboard/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data

        self.assertIn("agent", data)
        self.assertEqual(data["agent"]["user_id"], self.field_agent.user_id)

        self.assertIn("kpis", data)
        self.assertEqual(data["kpis"]["inspections"]["total"], 1)
        self.assertEqual(data["kpis"]["leads"]["total"], 1)
        self.assertEqual(data["kpis"]["commission"]["total_deals_closed"], 1)
        self.assertEqual(data["kpis"]["commission"]["formatted_lifetime_earnings"], "₹45,000")

        self.assertIn("today_schedule", data)
        self.assertIn("recent_activity", data)

    def test_agent_my_enquiries_endpoint(self):
        """Field agent retrieves leads CRM with tab counts and property previews."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.get("/api/agent-portal/my-enquiries/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data

        self.assertIn("tab_counts", data)
        self.assertEqual(data["tab_counts"]["all"], 1)
        self.assertEqual(data["tab_counts"]["new"], 1)

        self.assertIn("enquiries", data)
        self.assertEqual(len(data["enquiries"]), 1)
        lead = data["enquiries"][0]
        self.assertEqual(lead["name"], "Pooja Lead")
        self.assertIsNotNone(lead["property"])
        self.assertEqual(lead["property"]["listing_id"], self.prop_ramesh.listing_id)

    def test_agent_can_claim_unclaimed_callback(self):
        """Field agent can claim an unassigned callback from the pool."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.post(f"/api/agent-portal/callbacks/{self.unclaimed_cb.id}/claim/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["assigned_agent"], self.field_agent.name)

        self.unclaimed_cb.refresh_from_db()
        self.assertEqual(self.unclaimed_cb.assigned_agent, self.field_agent)

    def test_agent_my_commission_endpoint(self):
        """Field agent retrieves commission financial hub with earnings, bank profile, and deals."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.get("/api/agent-portal/my-commission/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data

        self.assertIn("summary", data)
        self.assertEqual(data["summary"]["total_deals_closed"], 1)
        self.assertEqual(data["summary"]["formatted_lifetime_earnings"], "₹45,000")

        self.assertIn("banking_profile", data)
        self.assertTrue(data["banking_profile"]["has_profile"])
        self.assertEqual(data["banking_profile"]["bank_name"], "HDFC Bank")
        self.assertTrue(data["banking_profile"]["bank_account_masked"].startswith("**** ****"))

        self.assertIn("deals", data)
        self.assertEqual(len(data["deals"]), 1)
        self.assertEqual(data["deals"][0]["deal_id"], self.deal_ramesh.deal_id)

    def test_agent_availability_endpoint(self):
        """Field agent retrieves roster and updates availability (today toggle & weekly schedule)."""
        self.client.force_authenticate(user=self.field_agent)

        # 1. GET Availability
        res_get = self.client.get("/api/agent-portal/availability/")
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        data = res_get.data

        self.assertIn("agent", data)
        self.assertEqual(data["agent"]["user_id"], self.field_agent.user_id)
        self.assertIn("today", data)
        self.assertIn("upcoming_roster", data)
        self.assertEqual(len(data["upcoming_roster"]), 14)
        self.assertNotIn("working_hours_default", data)
        self.assertNotIn("working_days_default", data)
        self.assertIsNone(data["today"]["status"])
        self.assertEqual(data["today"]["shift"], "Not Set")
        self.assertIsNone(data["upcoming_roster"][0]["status"])
        self.assertEqual(data["upcoming_roster"][0]["shift"], "Not Set")

        # 2. POST Quick Today Status Toggle (Half Day)
        res_today = self.client.post("/api/agent-portal/availability/", {
            "action": "today_status",
            "status": "half_day",
            "remarks": "Morning field verification shift",
        }, format="json")
        self.assertEqual(res_today.status_code, status.HTTP_200_OK)
        self.assertEqual(res_today.data["status"], "half_day")

        # 3. POST Weekly Recurring Schedule
        res_weekly = self.client.post("/api/agent-portal/availability/", {
            "action": "weekly_schedule",
            "working_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
            "start_time": "09:30",
            "end_time": "18:30",
            "weeks_ahead": 2,
        }, format="json")
        self.assertEqual(res_weekly.status_code, status.HTTP_200_OK)
        self.assertIn("Weekly schedule successfully applied", res_weekly.data["message"])

    def test_agent_leave_preserves_personal_leaves_and_tracks_impact(self):
        """Weekly schedule preserves pre-approved leaves and leave toggling tracks impact."""
        self.client.force_authenticate(user=self.field_agent)
        today = timezone.localdate()

        # Map both agents to Bhubaneswar
        AgentCityAssignment.objects.create(agent=self.field_agent, assigned_city="Bhubaneswar")
        AgentCityAssignment.objects.create(agent=self.other_field_agent, assigned_city="Bhubaneswar")

        # 1. Pre-approve a leave 3 days from now
        leave_date = today + timedelta(days=3)
        AgentAvailability.objects.create(
            agent=self.field_agent,
            date=leave_date,
            availability_status=AvailabilityStatus.ON_LEAVE,
            remarks="Personal doctor appointment",
        )

        # 2. Run weekly_schedule with preserve_leaves=True (default)
        res = self.client.post("/api/agent-portal/availability/", {
            "action": "weekly_schedule",
            "working_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
            "weeks_ahead": 1,
            "preserve_leaves": True,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(res.data.get("preserved_leaves_count", 0), 1)

        # Confirm the pre-approved leave was NOT overwritten
        rec = AgentAvailability.objects.get(agent=self.field_agent, date=leave_date)
        self.assertEqual(rec.availability_status, AvailabilityStatus.ON_LEAVE)
        self.assertEqual(rec.remarks, "Personal doctor appointment")

        # 3. Create an inspection booked for tomorrow on field_agent
        tomorrow = today + timedelta(days=1)
        slot = InspectionSlot.objects.create(
            listing_id=self.prop_ramesh.listing_id,
            agent=self.field_agent,
            scheduled_datetime=timezone.make_aware(timezone.datetime.combine(tomorrow, timezone.datetime.min.time().replace(hour=11))),
            status=InspectionStatus.CONFIRMED,
        )

        # 4. Mark tomorrow as on_leave -> triggers automatic reassignment and returns impact summary
        res_leave = self.client.post("/api/agent-portal/availability/", {
            "action": "date_override",
            "date": tomorrow.isoformat(),
            "status": "on_leave",
            "remarks": "Urgent family event",
        }, format="json")
        self.assertEqual(res_leave.status_code, status.HTTP_200_OK)
        self.assertIn("impact_summary", res_leave.data)
        summary = res_leave.data["impact_summary"]
        self.assertIsNotNone(summary)
        self.assertEqual(summary["affected_inspections_count"], 1)

    def test_field_agent_cannot_access_unassigned_property_verification(self):
        """Field agent cannot start, save, send OTP, verify OTP, or reject checklist on property assigned to another agent."""
        self.client.force_authenticate(user=self.field_agent)
        other_listing_id = self.prop_suresh.listing_id

        # 1. Start checklist
        res_start = self.client.post(f"/api/agent/properties/{other_listing_id}/start-checklist/")
        self.assertEqual(res_start.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("assigned", res_start.data.get("detail", "").lower())

        # 2. Save checklist
        res_save = self.client.post(f"/api/agent/properties/{other_listing_id}/checklist/save/")
        self.assertEqual(res_save.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Send OTP
        res_otp = self.client.post(f"/api/agent/properties/{other_listing_id}/send-otp/")
        self.assertEqual(res_otp.status_code, status.HTTP_403_FORBIDDEN)

        # 4. Verify OTP
        res_votp = self.client.post(f"/api/agent/properties/{other_listing_id}/verify-otp/", {"otp": "123456"})
        self.assertEqual(res_votp.status_code, status.HTTP_403_FORBIDDEN)

        # 5. Reject verification
        res_reject = self.client.post(f"/api/agent/properties/{other_listing_id}/reject-verification/", {"reason": "Fake property"})
        self.assertEqual(res_reject.status_code, status.HTTP_403_FORBIDDEN)

    def test_send_otp_does_not_leak_otp_in_response(self):
        """send-otp endpoint must not return the plain-text OTP in the API JSON response."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/send-otp/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("success"))
        # Verify OTP is NOT leaked in the response payload
        self.assertNotIn("otp", res.data)

        # Verify OTP was stored on checklist and notification created for owner
        checklist = PropertyVerificationChecklist.objects.get(listing=self.prop_ramesh)
        self.assertTrue(bool(checklist.otp))
        self.assertEqual(len(checklist.otp), 6)
        notif = InAppNotification.objects.filter(recipient=self.owner).order_by("-created_at").first()
        self.assertIsNotNone(notif)
        self.assertIn("OTP", notif.title)

    def test_verify_otp_fails_if_checklist_prerequisites_missing(self):
        """verify-otp endpoint must reject verification if ownership doc, ID doc, or photos are missing."""
        self.client.force_authenticate(user=self.field_agent)

        # Generate OTP
        res_otp = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/send-otp/")
        self.assertEqual(res_otp.status_code, status.HTTP_200_OK)

        checklist = PropertyVerificationChecklist.objects.get(listing=self.prop_ramesh)
        valid_otp = checklist.otp

        # Attempt verification with missing prerequisites
        res_verify = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/verify-otp/", {
            "otp": valid_otp,
        })
        self.assertEqual(res_verify.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("incomplete", res_verify.data.get("detail", "").lower())

    def test_verify_otp_rate_limiting(self):
        """Failed OTP verification attempts must be rate limited to 5 attempts before returning 429."""
        self.client.force_authenticate(user=self.field_agent)
        cache.clear()

        # Send OTP first
        self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/send-otp/")

        # Send 5 incorrect attempts
        for attempt in range(1, 6):
            res = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/verify-otp/", {
                "otp": "000000",
            })
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("invalid", res.data.get("detail", "").lower())

        # 6th attempt should trigger 429 Too Many Requests
        res_locked = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/verify-otp/", {
            "otp": "000000",
        })
        self.assertEqual(res_locked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertIn("Maximum OTP verification attempts exceeded", res_locked.data.get("detail", ""))
        cache.clear()

    def test_verify_otp_success_auto_creates_inspection_commission_deal(self):
        """When all prerequisites are met and OTP is verified, listing becomes verified and CommissionDeal is created."""
        self.client.force_authenticate(user=self.field_agent)
        cache.clear()

        # Create checklist with prerequisites met
        pdf_file = SimpleUploadedFile("ownership.pdf", b"%PDF-1.4 dummy pdf content", content_type="application/pdf")
        id_pdf_file = SimpleUploadedFile("aadhar.pdf", b"%PDF-1.4 dummy pdf content", content_type="application/pdf")
        photo_file = SimpleUploadedFile("property.jpg", b"fake jpeg image data", content_type="image/jpeg")

        checklist, _ = PropertyVerificationChecklist.objects.update_or_create(
            listing=self.prop_ramesh,
            defaults={
                "agent": self.field_agent,
                "ownership_doc_type": "electricity_bill",
                "ownership_document": pdf_file,
                "ownership_verified": True,
                "owner_id_doc_type": "aadhar_card",
                "owner_id_document": id_pdf_file,
                "owner_id_verified": True,
                "photos_verified": True,
                "otp": "123456",
                "otp_expiry": timezone.now() + timedelta(minutes=10),
            },
        )
        PropertyVerificationPhoto.objects.create(checklist=checklist, image=photo_file)

        res_votp = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/verify-otp/", {
            "otp": "123456",
        })
        self.assertEqual(res_votp.status_code, status.HTTP_200_OK)
        self.assertTrue(res_votp.data.get("success"))
        self.assertEqual(res_votp.data.get("verification_status"), "verified")

        self.prop_ramesh.refresh_from_db()
        self.assertEqual(self.prop_ramesh.verification_status, "verified")

        # Verify CommissionDeal was auto-created with category "Inspection"
        deals = CommissionDeal.objects.filter(
            agent=self.field_agent,
            listing_id=self.prop_ramesh.listing_id,
            category="Inspection",
        )
        self.assertTrue(deals.exists())
        deal = deals.first()
        self.assertGreater(deal.agent_payout, Decimal("0.00"))

    def test_delete_checklist_photo_endpoint(self):
        """Field agent can delete checklist photos on assigned property, but not on other agent's property."""
        self.client.force_authenticate(user=self.field_agent)

        checklist, _ = PropertyVerificationChecklist.objects.get_or_create(
            listing=self.prop_ramesh,
            defaults={"agent": self.field_agent},
        )
        img_file = SimpleUploadedFile("photo1.jpg", b"fake jpeg image data", content_type="image/jpeg")
        photo = PropertyVerificationPhoto.objects.create(checklist=checklist, image=img_file)

        # Assigned agent deletes photo
        res_del = self.client.delete(f"/api/agent/properties/{self.prop_ramesh.listing_id}/photos/{photo.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        self.assertFalse(PropertyVerificationPhoto.objects.filter(id=photo.id).exists())

        # Create photo on Suresh's property
        checklist_suresh, _ = PropertyVerificationChecklist.objects.get_or_create(
            listing=self.prop_suresh,
            defaults={"agent": self.other_field_agent},
        )
        photo_suresh = PropertyVerificationPhoto.objects.create(checklist=checklist_suresh, image=img_file)

        # Ramesh attempts to delete Suresh's photo -> 403 Forbidden
        res_del_forbidden = self.client.delete(f"/api/agent/properties/{self.prop_suresh.listing_id}/photos/{photo_suresh.id}/")
        self.assertEqual(res_del_forbidden.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(PropertyVerificationPhoto.objects.filter(id=photo_suresh.id).exists())

    def test_enquiry_detail_update_endpoint(self):
        """Field agent can update enquiry status, notes, and next follow-up date."""
        self.client.force_authenticate(user=self.field_agent)

        res = self.client.patch(f"/api/agent-portal/my-enquiries/{self.lead_ramesh.id}/", {
            "status": "contacted",
            "notes": "Discussed 3BHK pricing with client.",
            "next_follow_up": "2026-10-30T10:00:00Z",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.lead_ramesh.refresh_from_db()
        self.assertEqual(self.lead_ramesh.status, "contacted")
        self.assertIn("Discussed 3BHK", self.lead_ramesh.notes or "")

        # Other agent cannot update lead
        self.client.force_authenticate(user=self.other_field_agent)
        res_forbidden = self.client.patch(f"/api/agent-portal/my-enquiries/{self.lead_ramesh.id}/", {
            "status": "closed",
        }, format="json")
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

    def test_claim_already_claimed_callback_returns_409(self):
        """Attempting to claim an already claimed callback returns 409 Conflict."""
        self.client.force_authenticate(user=self.field_agent)

        # First claim succeeds
        res_first = self.client.post(f"/api/agent-portal/callbacks/{self.unclaimed_cb.id}/claim/")
        self.assertEqual(res_first.status_code, status.HTTP_200_OK)

        # Second claim attempt by other agent fails with 409 Conflict
        self.client.force_authenticate(user=self.other_field_agent)
        res_second = self.client.post(f"/api/agent-portal/callbacks/{self.unclaimed_cb.id}/claim/")
        self.assertEqual(res_second.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("already been claimed", res_second.data.get("detail", "").lower())

    def test_reject_verification_with_active_checklist_and_slot_saves_and_displays_reason(self):
        """Rejecting verification after starting checklist succeeds (no 500), updates checklist notes, cancels slot, and displays status/reason."""
        self.client.force_authenticate(user=self.field_agent)

        # Start checklist so PropertyVerificationChecklist exists and create an active InspectionSlot
        res_start = self.client.post(f"/api/agent/properties/{self.prop_ramesh.listing_id}/start-checklist/")
        self.assertEqual(res_start.status_code, status.HTTP_200_OK)

        slot = InspectionSlot.objects.create(
            listing_id=self.prop_ramesh.listing_id,
            agent=self.field_agent,
            buyer_name=self.owner.name,
            buyer_mobile=self.owner.mobile_number,
            scheduled_datetime=timezone.now() + timedelta(hours=2),
            status=InspectionStatus.CONFIRMED,
        )

        reason = "Property address mismatch and owner refused document inspection."
        res_reject = self.client.post(
            f"/api/agent/properties/{self.prop_ramesh.listing_id}/reject-verification/",
            {"reason": reason},
            format="json",
        )
        self.assertEqual(res_reject.status_code, status.HTTP_200_OK)
        self.assertTrue(res_reject.data.get("success"))
        self.assertEqual(res_reject.data.get("verification_status"), "unverified")
        self.assertEqual(res_reject.data.get("rejection_reason"), reason)

        # Verify persisted state on listing, checklist, and inspection slot
        self.prop_ramesh.refresh_from_db()
        self.assertEqual(self.prop_ramesh.verification_status, "unverified")
        self.assertFalse(self.prop_ramesh.request_verified_tag)
        self.assertIn(reason, self.prop_ramesh.rejection_reason)

        checklist = PropertyVerificationChecklist.objects.get(listing=self.prop_ramesh)
        self.assertEqual(checklist.notes, f"Rejected: {reason}")

        slot.refresh_from_db()
        self.assertEqual(slot.status, InspectionStatus.CANCELLED)
        self.assertEqual(slot.remarks, f"Rejected: {reason}")

        # Verify detail endpoint displays the rejected status and reason
        res_detail = self.client.get(f"/api/agent/properties/{self.prop_ramesh.listing_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(res_detail.data.get("verification_status"), "unverified")
        self.assertEqual(res_detail.data.get("verification_status_label"), "Unverified")
        self.assertIn(reason, res_detail.data.get("rejection_reason", ""))
        self.assertEqual(res_detail.data["checklist"]["notes"], f"Rejected: {reason}")

        # Non-existent listing returns 404 instead of 500
        res_missing = self.client.post(
            "/api/agent/properties/LST-DOES-NOT-EXIST/reject-verification/",
            {"reason": reason},
            format="json",
        )
        self.assertEqual(res_missing.status_code, status.HTTP_404_NOT_FOUND)

