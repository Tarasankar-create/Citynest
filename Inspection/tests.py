from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from AvailabilityConfig.models import AgentAvailability, AvailabilityStatus
from Inspection.models import InspectionSlot, InspectionStatus
from Inspection.services import assign_available_agent
from Listings.models import AgentCityAssignment, PropertyListing
from LoginAccess.models import UserRoles

User = get_user_model()


class InspectionAutoAssignmentTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Admin user
        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.insp@citynest.com",
            mobile_number="9876543110",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_admin=True,
            is_superuser=True,
        )

        # Buyer / Customer user
        self.buyer = User.objects.create_user(
            name="Rahul Customer",
            email="rahul.customer@gmail.com",
            mobile_number="9876543111",
            password="BuyerPassword123!",
            role=UserRoles.BUYER,
        )

        # Agent 1
        self.agent1 = User.objects.create_user(
            name="Agent One",
            email="agent1.insp@citynest.com",
            mobile_number="9876543112",
            password="AgentPassword123!",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
        )

        # Agent 2
        self.agent2 = User.objects.create_user(
            name="Agent Two",
            email="agent2.insp@citynest.com",
            mobile_number="9876543113",
            password="AgentPassword123!",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
        )

        # Property Listing in Bhubaneswar
        self.listing = PropertyListing.objects.create(
            user=self.admin.user_id,
            listing_type="Sale",
            listing_title="Luxury 3BHK Apartment",
            sale_type="New",
            property_type="Flat",
            full_address="Patia, Bhubaneswar",
            city="Bhubaneswar",
        )

    def test_customer_books_slot_and_auto_assigns_free_agent(self):
        """Customer (BUYER) books an inspection slot without specifying an agent; an available agent is auto-assigned."""
        self.client.force_authenticate(user=self.buyer)
        future_dt = timezone.now() + timedelta(days=2, hours=10)

        payload = {
            "listing_id": self.listing.listing_id,
            "scheduled_datetime": future_dt.isoformat(),
            "remarks": "Please bring floor plan copies.",
        }
        res = self.client.post("/api/inspection/slots/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIsNotNone(res.data["agent"])
        self.assertIn(res.data["agent"], [self.agent1.pk, self.agent2.pk])
        self.assertEqual(res.data["buyer_name"], "Rahul Customer")
        self.assertEqual(res.data["buyer_mobile"], "9876543111")

    def test_auto_assign_excludes_busy_agent_with_clashing_inspection(self):
        """When Agent 1 already has an inspection at 10:00 AM, booking at 10:30 AM avoids Agent 1 and picks Agent 2."""
        base_time = timezone.now() + timedelta(days=3, hours=4)
        
        # Agent 1 has an existing active inspection at base_time
        InspectionSlot.objects.create(
            listing_id=self.listing.listing_id,
            agent=self.agent1,
            buyer_name="First Buyer",
            buyer_mobile="9111111111",
            scheduled_datetime=base_time,
            status=InspectionStatus.CONFIRMED,
        )

        # Book next slot 30 minutes later (clash window)
        clash_time = base_time + timedelta(minutes=30)
        assigned = assign_available_agent(self.listing.listing_id, clash_time)

        self.assertIsNotNone(assigned)
        self.assertEqual(assigned.pk, self.agent2.pk)

    def test_auto_assign_excludes_agent_on_leave(self):
        """When Agent 1 is marked ON_LEAVE on the slot date, auto-assign assigns Agent 2."""
        slot_time = timezone.now() + timedelta(days=4, hours=5)
        slot_date = slot_time.date()

        # Agent 1 on leave
        AgentAvailability.objects.create(
            agent=self.agent1,
            date=slot_date,
            availability_status=AvailabilityStatus.ON_LEAVE,
        )

        assigned = assign_available_agent(self.listing.listing_id, slot_time)
        self.assertIsNotNone(assigned)
        self.assertEqual(assigned.pk, self.agent2.pk)

    def test_auto_assign_prioritizes_dedicated_property_agent(self):
        """If the property listing has a dedicated assigned agent who is free, that agent is prioritized."""
        self.listing.assigned_agent = self.agent2
        self.listing.save(update_fields=["assigned_agent"])

        slot_time = timezone.now() + timedelta(days=5, hours=2)
        assigned = assign_available_agent(self.listing.listing_id, slot_time)
        self.assertEqual(assigned.pk, self.agent2.pk)

    def test_auto_assign_load_balancing_picks_least_busy_agent(self):
        """When Agent 1 already has 2 inspections on that date and Agent 2 has 0, Agent 2 is picked."""
        date_base = timezone.now() + timedelta(days=6, hours=1)

        # Agent 1 has 2 inspections on this date (at different times)
        InspectionSlot.objects.create(
            listing_id=self.listing.listing_id,
            agent=self.agent1,
            buyer_name="Client A",
            buyer_mobile="9000000001",
            scheduled_datetime=date_base + timedelta(hours=3),
            status=InspectionStatus.CONFIRMED,
        )
        InspectionSlot.objects.create(
            listing_id=self.listing.listing_id,
            agent=self.agent1,
            buyer_name="Client B",
            buyer_mobile="9000000002",
            scheduled_datetime=date_base + timedelta(hours=6),
            status=InspectionStatus.CONFIRMED,
        )

        # Slot at date_base (where both are free from clashing times)
        assigned = assign_available_agent(self.listing.listing_id, date_base)
        self.assertEqual(assigned.pk, self.agent2.pk)

    def test_manual_auto_assign_endpoint(self):
        """Admin or owner can hit /api/inspection/slots/<pk>/auto-assign/ to assign an agent to an unassigned slot."""
        future_dt = timezone.now() + timedelta(days=7, hours=3)
        slot = InspectionSlot.objects.create(
            listing_id=self.listing.listing_id,
            agent=None,
            buyer_name="Pending Buyer",
            buyer_mobile="9876543000",
            scheduled_datetime=future_dt,
            status=InspectionStatus.PENDING,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/inspection/slots/{slot.pk}/auto-assign/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        slot.refresh_from_db()
        self.assertIsNotNone(slot.agent)
        self.assertIn(slot.agent.pk, [self.agent1.pk, self.agent2.pk])

    def test_slot_end_must_be_after_slot_start_validation(self):
        """Serializers should reject slot_end <= slot_start."""
        self.client.force_authenticate(user=self.admin)
        future_dt = timezone.now() + timedelta(days=2)
        payload = {
            "listing_id": self.listing.listing_id,
            "scheduled_datetime": future_dt.isoformat(),
            "slot_start": future_dt.isoformat(),
            "slot_end": (future_dt - timedelta(hours=1)).isoformat(),
            "buyer_name": "Test User",
            "buyer_mobile": "9998887776",
        }
        res = self.client.post("/api/inspection/slots/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("slot_end", res.data)

    def test_slot_hold_listing_not_found(self):
        """Hold creation for non-existent listing fails with 400."""
        future_dt = timezone.now() + timedelta(days=2)
        payload = {
            "listing_id": "NON_EXISTENT_LISTING_9999",
            "slot_start": future_dt.isoformat(),
            "slot_end": (future_dt + timedelta(hours=1)).isoformat(),
        }
        res = self.client.post("/api/inspection/slots/hold/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data.get("code"), "LISTING_NOT_FOUND")

    def test_premature_check_in_rejected_for_agent(self):
        """Agent cannot check in more than 4 hours before the scheduled slot."""
        future_dt = timezone.now() + timedelta(days=3)
        slot = InspectionSlot.objects.create(
            listing_id=self.listing.listing_id,
            agent=self.agent1,
            buyer_name="Early Client",
            buyer_mobile="9876543000",
            scheduled_datetime=future_dt,
            slot_start=future_dt,
            status=InspectionStatus.CONFIRMED,
        )
        self.client.force_authenticate(user=self.agent1)
        res = self.client.post(f"/api/inspection/slots/{slot.pk}/check-in/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data.get("code"), "PREMATURE_CHECK_IN")

    def test_complete_slot_without_check_in_sets_valid_timestamps(self):
        """Completing a slot when check-in was omitted automatically populates actual_check_in."""
        future_dt = timezone.now() + timedelta(days=1)
        slot = InspectionSlot.objects.create(
            listing_id=self.listing.listing_id,
            agent=self.agent1,
            buyer_name="Client Test",
            buyer_mobile="9876543000",
            scheduled_datetime=future_dt,
            slot_start=future_dt,
            status=InspectionStatus.CONFIRMED,
        )
        self.client.force_authenticate(user=self.agent1)
        res = self.client.post(f"/api/inspection/slots/{slot.pk}/complete/", {"decision": "passed"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        slot.refresh_from_db()
        self.assertEqual(slot.status, InspectionStatus.COMPLETED)
        self.assertIsNotNone(slot.actual_check_in)
        self.assertIsNotNone(slot.actual_check_out)
        self.assertGreaterEqual(slot.actual_check_out, slot.actual_check_in)

    def test_paginated_slots_list(self):
        """Passing page and page_size returns a paginated structure."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/inspection/slots/?page=1&page_size=2")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("results", res.data)
        self.assertIn("count", res.data)

