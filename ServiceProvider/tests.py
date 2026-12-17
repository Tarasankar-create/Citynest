import datetime
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from LoginAccess.models import Admin, UserRoles
from ServiceProvider.models import (
    ServiceProviderProfile,
    ServiceProviderKYC,
    ProviderServiceListing,
    VenueHallSpace,
    ServiceListingStatus,
    ListingPaymentStatus,
)


class ServiceProviderAadhaarPanTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        # Create active subscription plan for Service Provider so registration passes subscription check
        self.plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="civil",
            name="SP Contractor Plan",
            price=0,
            duration_days=30,
            is_active=True,
        )

        self.user = Admin.objects.create_user(
            name="Contractor User",
            email="contractor@example.com",
            mobile_number="9111111111",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=False,
        )
        UserSubscription.objects.create(
            user=self.user,
            plan=self.plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.admin = Admin.objects.create_superuser(
            name="Admin User",
            email="admin_sp@example.com",
            mobile_number="9222222222",
            password="AdminPassword123!",
        )

    def _file(self, name, content):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def test_service_provider_register_and_get_profile_returns_pan_and_aadhar(self):
        self.client.force_authenticate(user=self.user)

        # 1. Registration via ServiceProviderRegisterView (Profile only, no documents)
        reg_resp = self.client.post(
            reverse("sp-register"),
            {
                "category": "civil",
                "business_name": "Royal Builders & Contractors",
                "owner_name": "Ramesh Kumar",
                "phone": "9111111111",
                "email": "contractor@example.com",
                "city": "Bhubaneswar",
            },
            format="json",
        )
        self.assertEqual(reg_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(reg_resp.data["verification_status"], "UNVERIFIED")
        self.assertFalse(reg_resp.data["is_verified"])

        # 2. Submit KYC verification documents via dedicated endpoint
        doc_resp = self.client.post(
            reverse("sp-submit-verification"),
            {
                "pan_number": "ABCDE5555F",
                "aadhar_number": "999988887777",
                "pan_card": self._file("pan.pdf", b"%PDF-1.4 PAN"),
                "adharcard": self._file("aadhar.pdf", b"%PDF-1.4 AADHAR"),
            },
            format="multipart",
        )
        self.assertEqual(doc_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(doc_resp.data["verification_status"], "VERIFIED")

        # 2. GET /api/service-providers/profile/my/
        my_prof_resp = self.client.get(reverse("sp-my-profile"))
        self.assertEqual(my_prof_resp.status_code, status.HTTP_200_OK)
        prof_data = my_prof_resp.data
        self.assertEqual(prof_data["pan_number"], "ABCDE5555F")
        self.assertEqual(prof_data["aadhar_number"], "999988887777")
        self.assertTrue(prof_data["pan_card"])
        self.assertTrue(prof_data["aadhar_card"])
        self.assertNotIn("panNumber", prof_data)
        self.assertNotIn("aadharNumber", prof_data)
        self.assertNotIn("panCard", prof_data)
        self.assertNotIn("aadharCard", prof_data)
        self.assertNotIn("adharCard", prof_data)
        self.assertNotIn("adharcard", prof_data)

        # 3. GET /api/service-providers/admin/<identifier>/ as Admin
        self.client.force_authenticate(user=self.admin)
        admin_sp_resp = self.client.get(reverse("admin-sp-detail", kwargs={"identifier": self.user.user_id}))
        self.assertEqual(admin_sp_resp.status_code, status.HTTP_200_OK)
        admin_sp_data = admin_sp_resp.data
        self.assertEqual(admin_sp_data["pan_number"], "ABCDE5555F")
        self.assertEqual(admin_sp_data["aadhar_number"], "999988887777")
        self.assertTrue(admin_sp_data["pan_card"])
        self.assertTrue(admin_sp_data["aadhar_card"])
        self.assertNotIn("panNumber", admin_sp_data)
        self.assertNotIn("aadharNumber", admin_sp_data)
        self.assertNotIn("panCard", admin_sp_data)
        self.assertNotIn("aadharCard", admin_sp_data)
        self.assertNotIn("adharCard", admin_sp_data)
        self.assertNotIn("adharcard", admin_sp_data)


class ServiceProviderBusinessHoursAndSlotsTests(APITestCase):
    def setUp(self):
        import datetime
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        self.user = Admin.objects.create_user(
            name="Plumbing Specialist",
            email="plumber@example.com",
            mobile_number="9888888888",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=False,
        )

        self.profile = ServiceProviderProfile.objects.create(
            user=self.user,
            category="plumbing",
            business_name="FastFix Plumbing",
            owner_name="Subrat Das",
            phone="9888888888",
            email="plumber@example.com",
            city="Bhubaneswar",
            business_start_time=datetime.time(9, 0),
            business_end_time=datetime.time(17, 0),
            working_hours="09:00 AM - 05:00 PM",
            is_active=True,
        )

        self.listing = ProviderServiceListing.objects.create(
            provider=self.profile,
            user=self.user,
            title="Complete Bathroom Pipe & Tap Repair",
            provider_type="plumbing",
            business_name="FastFix Plumbing",
            contact_person="Subrat Das",
            phone="9888888888",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
        )

    def test_dynamic_slot_generation_utility(self):
        from ServiceProvider.utils import generate_time_slots

        # Test integer 9 to 17 (e.g. 9 to 5 PM)
        data = generate_time_slots(9, 17)
        expected_short = ["9-10", "10-11", "11-12", "12-1", "1-2", "2-3", "3-4", "4-5"]
        self.assertEqual(data["time_slots_short"], expected_short)
        self.assertEqual(data["working_hours"], "09:00 AM - 05:00 PM")
        self.assertEqual(data["time_slots"][0], "09:00 AM - 10:00 AM")
        self.assertEqual(data["time_slots"][-1], "04:00 PM - 05:00 PM")

        # Test shorthand string parsing ("9" and "5")
        data_short = generate_time_slots("9", "5")
        self.assertEqual(data_short["time_slots_short"], expected_short)
        self.assertEqual(data_short["working_hours"], "09:00 AM - 05:00 PM")

    def test_provider_profile_business_hours_and_time_slots(self):
        self.client.force_authenticate(user=self.user)

        # GET my profile exposes dynamic slots
        resp = self.client.get(reverse("sp-my-profile"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("9-10", resp.data["time_slots_short"])
        self.assertEqual(resp.data["working_hours"], "09:00 AM - 05:00 PM")
        self.assertNotIn("working_days", resp.data)
        self.assertNotIn("slot_duration_minutes", resp.data)

        # Update business hours via PUT /api/service-providers/profile/my/
        update_resp = self.client.put(
            reverse("sp-my-profile"),
            {
                "businessStartTime": "10:00",
                "businessEndTime": "16:00",
            },
            format="json",
        )
        self.assertEqual(update_resp.status_code, status.HTTP_200_OK)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.business_start_time.strftime("%H:%M"), "10:00")
        self.assertEqual(self.profile.business_end_time.strftime("%H:%M"), "16:00")
        self.assertEqual(self.profile.working_hours, "10:00 AM - 04:00 PM")
        self.assertIn("10-11", update_resp.data["time_slots_short"])
        self.assertNotIn("9-10", update_resp.data["time_slots_short"])

        # Once profile is verified, edits are locked
        self.profile.is_verified = True
        self.profile.save()
        self.user.is_verified = True
        self.user.verification_status = "VERIFIED"
        self.user.save()

        locked_resp = self.client.put(
            reverse("sp-my-profile"),
            {"business_name": "Altered Business"},
            format="json",
        )
        self.assertEqual(locked_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(locked_resp.data["code"], "PROFILE_LOCKED_VERIFIED")

    def test_schedule_visit_booking_and_time_slot_availability(self):
        import datetime
        from ServiceProvider.models import ServiceBooking

        # 1. Fetch time slots for listing via GET /api/service-providers/time-slots/
        slots_resp = self.client.get(reverse("sp-time-slots"), {"service_id": self.listing.id, "date": "2026-10-05"})
        self.assertEqual(slots_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(slots_resp.data["service_listing_id"], self.listing.id)
        self.assertIn("9-10", slots_resp.data["time_slots_short"])
        self.assertNotIn("working_days", slots_resp.data)
        self.assertNotIn("slot_duration_minutes", slots_resp.data)

        slot_item = next(s for s in slots_resp.data["slots"] if s["short_label"] == "9-10")
        self.assertTrue(slot_item["is_available"])
        self.assertFalse(slot_item["is_booked"])

        # 2. Schedule a visit selecting preferredTimeSlot = "9-10"
        book_resp = self.client.post(
            reverse("sp-schedule-visit"),
            {
                "service_id": self.listing.id,
                "preferredTimeSlot": "9-10",
                "preferredDate": "2026-10-05",
                "customerName": "Deepak Jena",
                "customerMobile": "9777777777",
                "customerEmail": "deepak@example.com",
                "projectDetails": "Leakage under kitchen sink needing urgent repair",
            },
            format="json",
        )
        self.assertEqual(book_resp.status_code, status.HTTP_201_CREATED)
        booking = ServiceBooking.objects.filter(customer_mobile="9777777777").latest("id")
        self.assertEqual(booking.preferred_time_slot, "9-10")
        self.assertEqual(booking.preferred_date, datetime.date(2026, 10, 5))
        self.assertEqual(booking.service_listing, self.listing)
        self.assertEqual(booking.provider, self.profile)

        # 3. Check time slots endpoint again for that date: "9-10" is now booked
        slots_after_resp = self.client.get(reverse("sp-time-slots"), {"service_id": self.listing.id, "date": "2026-10-05"})
        self.assertEqual(slots_after_resp.status_code, status.HTTP_200_OK)
        slot_item_after = next(s for s in slots_after_resp.data["slots"] if s["short_label"] == "9-10")
        self.assertTrue(slot_item_after["is_booked"])
        self.assertFalse(slot_item_after["is_available"])

        # Another slot remains available
        slot_item_next = next(s for s in slots_after_resp.data["slots"] if s["short_label"] == "10-11")
        self.assertFalse(slot_item_next["is_booked"])
        self.assertTrue(slot_item_next["is_available"])


class ServiceProviderVerificationAndPlanAssignmentTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan

        # Create active Free plan for Service Provider with price = 0
        self.free_plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            name="Service Partner Free Tier",
            price=0,
            duration_days=30,
            max_listings=2,
            is_active=True,
        )

        # Unverified user initially
        self.sp_user = Admin.objects.create_user(
            name="New Vendor",
            email="vendor@example.com",
            mobile_number="9333333333",
            password="VendorPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=False,
            verification_status="UNVERIFIED",
        )

        self.admin = Admin.objects.create_superuser(
            name="Super Admin",
            email="super_admin@example.com",
            mobile_number="9444444444",
            password="AdminPassword123!",
        )

    def _file(self, name, content):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def test_complete_verification_revision_and_free_plan_lifecycle(self):
        # 1. Unverified provider checks subscription: prompt to verify profile with popup_required=True
        self.client.force_authenticate(user=self.sp_user)
        check_resp = self.client.get(reverse("sp-check-subscription"))
        self.assertEqual(check_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(check_resp.data["can_post"])
        self.assertTrue(check_resp.data["requires_verification"])
        self.assertTrue(check_resp.data["popup_required"])
        self.assertEqual(check_resp.data["code"], "VERIFICATION_REQUIRED")

        # 2. Attempting to post a service listing while unverified is blocked (403)
        post_resp = self.client.post(
            reverse("sp-listing-list-create"),
            {"title": "Unverified Painting Job", "provider_type": "paint"},
            format="json",
        )
        self.assertEqual(post_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(post_resp.data["code"], "VERIFICATION_REQUIRED")

        # 3. Provider registers basic profile (with operational business hours, NO document uploads)
        reg_resp = self.client.post(
            reverse("sp-register"),
            {
                "business_name": "New Vendor Services",
                "city": "Cuttack",
                "phone": "9876543210",
                "business_start_time": "08:00",
                "business_end_time": "18:00",
            },
            format="json",
        )
        self.assertEqual(reg_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(reg_resp.data["data"]["working_hours"], "08:00 AM - 06:00 PM")
        self.sp_user.refresh_from_db()
        self.assertEqual(self.sp_user.verification_status, "UNVERIFIED")
        self.assertFalse(self.sp_user.is_verified)
        self.assertEqual(self.sp_user.service_provider_profile.business_start_time.strftime("%H:%M"), "08:00")
        self.assertEqual(self.sp_user.service_provider_profile.business_end_time.strftime("%H:%M"), "18:00")

        # Unverified provider CAN edit their profile details
        pre_verify_edit = self.client.put(
            reverse("sp-my-profile"),
            {"about": "Updated about section while unverified"},
            format="json",
        )
        self.assertEqual(pre_verify_edit.status_code, status.HTTP_200_OK)
        self.assertEqual(pre_verify_edit.data["about"], "Updated about section while unverified")

        # Provider submits verification details via Option A (Instant Registry Verification)
        doc_resp = self.client.post(
            reverse("sp-submit-verification"),
            {
                "pan_number": "ABCDE1234F",
                "aadhar_number": "123456789012",
            },
            format="json",
        )
        self.assertEqual(doc_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(doc_resp.data["verification_status"], "VERIFIED")
        self.assertTrue(doc_resp.data["is_verified"])
        self.sp_user.refresh_from_db()
        self.assertEqual(self.sp_user.verification_status, "VERIFIED")
        self.assertTrue(self.sp_user.is_verified)

        # Status check now indicates account is verified
        v_status_resp = self.client.get(reverse("sp-verification-status"))
        self.assertEqual(v_status_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(v_status_resp.data["verification_status"], "VERIFIED")
        self.assertFalse(v_status_resp.data["popup_required"])

        # Check that user's free subscription is automatically activated
        from Subscriptions.models import UserSubscription
        user_sub = UserSubscription.objects.filter(user=self.sp_user, status="ACTIVE").first()
        self.assertIsNotNone(user_sub)
        self.assertEqual(user_sub.plan, self.free_plan)

        # 7.1. Verified provider CANNOT edit their profile (locked against edits)
        self.client.force_authenticate(user=self.sp_user)
        locked_edit_resp = self.client.put(
            reverse("sp-my-profile"),
            {"business_name": "Tampered Name Post Verification"},
            format="json",
        )
        self.assertEqual(locked_edit_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(locked_edit_resp.data["code"], "PROFILE_LOCKED_VERIFIED")

        # 8. Verified provider checks subscription -> can_post is now True!
        self.client.force_authenticate(user=self.sp_user)
        approved_check = self.client.get(reverse("sp-check-subscription"))
        self.assertTrue(approved_check.data["can_post"])
        self.assertEqual(approved_check.data["max_allowed"], 2)

        # 9. Provider can now successfully post a service listing
        create_listing_resp = self.client.post(
            reverse("sp-listing-list-create"),
            {
                "title": "Complete Home Deep Cleaning Package",
                "provider_type": "interior",
                "description": "Professional 3BHK deep cleaning",
                "price_starting": 2500,
            },
            format="json",
        )
        self.assertEqual(create_listing_resp.status_code, status.HTTP_201_CREATED)


class VenueTierListingPostingTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        from ServiceProvider.models import ServiceProviderProfile

        self.plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="banquet",
            name="SP Venue Plan",
            price=0,
            duration_days=365,
            is_active=True,
            max_listings=10,
        )

        self.provider_user = Admin.objects.create_user(
            name="Grand Palace Venue Owner",
            email="venueowner@example.com",
            mobile_number="9876500001",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="The Grand Palace",
            owner_name="Grand Palace Venue Owner",
            phone="9876500001",
            email="venueowner@example.com",
            city="Bhubaneswar",
            category="banquet",
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.provider_user,
            plan=self.plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.admin = Admin.objects.create_superuser(
            name="Super Admin",
            email="admin_venue@example.com",
            mobile_number="9876500002",
            password="AdminPassword123!",
        )

    def test_venue_price_calculation_api(self):
        # 1. GET single calculation for large luxury convention (20,000 sqft * 5.5 = 110,000)
        resp = self.client.get(reverse("sp-venue-calculate-price"), {"tier": "luxury", "area_sqft": 20000})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(float(resp.data["calculated_price"]), 110000.0)
        self.assertEqual(float(resp.data["suggested_listing_fee"]), 110000.0)
        self.assertEqual(float(resp.data["rate_per_sqft"]), 5.50)
        self.assertEqual(resp.data["tier"], "luxury")

        # 2. Minimum floor enforcement (500 sqft in luxury = 2,750, min floor is 75,000)
        resp_min = self.client.get(reverse("sp-venue-calculate-price"), {"tier": "luxury", "area_sqft": 500})
        self.assertEqual(float(resp_min.data["calculated_price"]), 75000.0)
        self.assertEqual(float(resp_min.data["suggested_listing_fee"]), 75000.0)

        # 3. POST batch spaces calculation
        batch_payload = {
            "tier": "premium",
            "spaces": [
                {"name": "Royal Ballroom", "area_sqft": 20000, "tier": "luxury"},   # 20,000 * 5.5 = 110,000
                {"name": "Crystal Hall", "area_sqft": 15000, "tier": "premium"},     # 15,000 * 3.0 = 45,000
                {"name": "Garden Lawn", "area_sqft": 15000, "tier": "budget"},      # 15,000 * 1.5 = 22,500
            ],
        }
        batch_resp = self.client.post(reverse("sp-venue-calculate-price"), batch_payload, format="json")
        self.assertEqual(batch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(batch_resp.data["spaces"]), 3)
        self.assertEqual(batch_resp.data["total_calculated_price"], 177500.0)
        self.assertEqual(batch_resp.data["total_suggested_listing_fee"], 177500.0)

    def test_create_venue_listing_with_tier_and_spaces(self):
        self.client.force_authenticate(user=self.provider_user)

        listing_payload = {
            "title": "Grand Imperial Mandap & Convention",
            "provider_type": "mandap",
            "venue_tier": "luxury",
            "business_name": "Grand Imperial",
            "contact_person": "Mr. Sharma",
            "phone": "9876500001",
            "city": "Bhubaneswar",
            "description": "5-star luxury mandap with multiple hall options",
            "spaces": [
                {
                    "name": "Main Darbar Hall",
                    "space_type": "hall",
                    "area_sqft": 5000,
                    "price": 75000,
                    "time_slot": "morning",
                    "start_time": "08:00:00",
                    "end_time": "14:00:00",
                    "guest_capacity_min": 200,
                    "guest_capacity_max": 800,
                },
                {
                    "name": "Open Sky Lawn",
                    "space_type": "lawn",
                    "area_sqft": 8000,
                    "price": 350000,
                    "time_slot": "evening",
                    "start_time": "17:00:00",
                    "end_time": "23:30:00",
                    "guest_capacity_min": 400,
                    "guest_capacity_max": 1500,
                },
            ],
        }

        resp = self.client.post(reverse("sp-listing-list-create"), listing_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data["data"]
        self.assertEqual(data["venue_tier"], "luxury")
        self.assertEqual(data["payment_status"], "unpaid")
        self.assertNotIn("venueTier", data)
        self.assertNotIn("paymentStatus", data)
        self.assertEqual(len(data["spaces"]), 2)

        # Space 1 baseline price
        darbar_hall = next(s for s in data["spaces"] if s["name"] == "Main Darbar Hall")
        self.assertEqual(float(darbar_hall["price"]), 75000.0)
        self.assertEqual(darbar_hall["time_slot"], "morning")

        # Platform fees removed -> listing_fee_amount is 0.0
        self.assertEqual(float(data["listing_fee_amount"]), 0.0)
        self.assertEqual(darbar_hall["time_slot"], "morning")

        # Space 2 explicit price
        lawn = next(s for s in data["spaces"] if s["name"] == "Open Sky Lawn")
        self.assertEqual(float(lawn["price"]), 350000.0)
        self.assertEqual(lawn["time_slot"], "evening")

    def test_paid_venue_listing_hall_inventory_lock(self):
        from ServiceProvider.models import ProviderServiceListing, VenueHallSpace, ListingPaymentStatus, ServiceListingStatus

        # 1. Create a paid active listing with 2 approved halls
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Mayfair Luxury Convention",
            provider_type="convention",
            venue_tier="luxury",
            business_name="Mayfair Lagoon",
            contact_person="Ramesh",
            phone="9876500001",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
            payment_status=ListingPaymentStatus.PAID,
            listing_fee_amount=15000.00,
            listing_duration_days=90,
        )
        h1 = VenueHallSpace.objects.create(
            listing=listing,
            name="Crystal Hall",
            space_type="hall",
            area_sqft=5000,
            price=275000,
            time_slot="Morning",
            guest_capacity_min=100,
            guest_capacity_max=600,
        )
        h2 = VenueHallSpace.objects.create(
            listing=listing,
            name="Mandap Lawn",
            space_type="lawn",
            area_sqft=8000,
            price=350000,
            time_slot="Evening",
            guest_capacity_min=200,
            guest_capacity_max=1200,
        )

        self.client.force_authenticate(user=self.provider_user)
        detail_url = reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id})

        # 2. Updating operational details of the existing 2 halls succeeds
        update_valid_payload = {
            "spaces": [
                {
                    "id": h1.id,
                    "name": "Crystal Hall (AC Renovated)",
                    "area_sqft": 5000,
                    "time_slot": "Morning (8 AM - 2 PM)",
                    "start_time": "08:00:00",
                    "end_time": "14:00:00",
                    "guest_capacity_min": 150,
                    "guest_capacity_max": 700,
                    "price": 280000,
                },
                {
                    "id": h2.id,
                    "name": "Mandap Lawn (Evening Shift)",
                    "area_sqft": 8000,
                    "time_slot": "Evening (5 PM - 11:30 PM)",
                    "start_time": "17:00:00",
                    "end_time": "23:30:00",
                    "guest_capacity_min": 250,
                    "guest_capacity_max": 1500,
                    "price": 360000,
                },
            ]
        }
        resp_update = self.client.patch(detail_url, update_valid_payload, format="json")
        self.assertEqual(resp_update.status_code, status.HTTP_200_OK)
        h1.refresh_from_db()
        self.assertEqual(h1.name, "Crystal Hall (AC Renovated)")
        self.assertEqual(h1.guest_capacity_max, 700)
        self.assertEqual(float(h1.price), 280000.0)

        # 3. Provider attempts to add an unauthorized 3rd hall to this paid listing -> BLOCKED by serializer
        update_illegal_payload = {
            "spaces": [
                {"id": h1.id, "name": "Crystal Hall", "area_sqft": 5000, "price": 280000},
                {"id": h2.id, "name": "Mandap Lawn", "area_sqft": 8000, "price": 360000},
                {"name": "Sneaked In Open Garden 3", "area_sqft": 10000, "price": 400000},
            ]
        }
        resp_illegal = self.client.patch(detail_url, update_illegal_payload, format="json")
        self.assertEqual(resp_illegal.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("spaces", resp_illegal.data)
        self.assertIn("Cannot add additional halls to an active paid listing", str(resp_illegal.data["spaces"]))

        # 4. Once listing is active or approved, provider cannot modify ANY field -> 403 Forbidden (LOCKED_AFTER_APPROVAL)
        listing.status = ServiceListingStatus.ACTIVE
        listing.save()
        resp_locked = self.client.patch(detail_url, {"description": "New description"}, format="json")
        self.assertEqual(resp_locked.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(resp_locked.data["code"], "LOCKED_AFTER_APPROVAL")

    def test_admin_generate_payment_link_and_sync_flow(self):
        from ServiceProvider.models import ProviderServiceListing, ListingPaymentStatus, ServiceListingStatus
        from Payments.models import PaymentTransaction, PaymentStatus
        from datetime import timedelta
        from django.utils import timezone

        # 1. Create a venue listing in pending_approval state
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Royal Orchid Banquet",
            provider_type="banquet",
            venue_tier="premium",
            business_name="Royal Orchid",
            contact_person="Ramesh",
            phone="9876500001",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
            payment_status=ListingPaymentStatus.UNPAID,
            listing_duration_days=60,
        )

        # 2. Admin generates payment link with custom fee amount and custom duration
        self.client.force_authenticate(user=self.admin)
        gen_url = reverse("admin-sp-listing-generate-payment", kwargs={"identifier": listing.listing_id})
        gen_resp = self.client.post(
            gen_url,
            {
                "amount": 3500.00,  # Custom fee chosen by Admin
                "listing_duration_days": 90,  # 90 days validity
                "note": "Approved listing with 90 days promotional plan",
            },
            format="json",
        )
        self.assertEqual(gen_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()

        self.assertEqual(listing.payment_status, ListingPaymentStatus.PENDING_PAYMENT)
        self.assertEqual(float(listing.listing_fee_amount), 3500.00)
        self.assertEqual(listing.listing_duration_days, 90)
        self.assertTrue(listing.payment_link_id)

        # Verify PaymentTransaction was recorded
        tx = PaymentTransaction.objects.filter(reference_id=listing.listing_id).first()
        self.assertIsNotNone(tx)
        self.assertEqual(float(tx.amount), 3500.00)
        self.assertEqual(tx.status, PaymentStatus.PENDING)

        # 3. Provider synchronizes payment confirmation
        self.client.force_authenticate(user=self.provider_user)
        sync_url = reverse("sp-listing-sync-payment", kwargs={"identifier": listing.listing_id})
        sync_resp = self.client.post(
            sync_url,
            {
                "razorpay_payment_id": "pay_test_razorpay_998877",
                "confirm_payment": True,
            },
            format="json",
        )
        self.assertEqual(sync_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(sync_resp.data["is_paid"])
        self.assertEqual(sync_resp.data["payment_status"], "paid")
        self.assertFalse(sync_resp.data["is_live"])
        self.assertEqual(sync_resp.data["status"], "draft")

        listing.refresh_from_db()
        self.assertEqual(listing.payment_status, ListingPaymentStatus.PAID)
        self.assertEqual(listing.status, ServiceListingStatus.DRAFT)
        self.assertFalse(listing.is_live)

        # 4. Provider configures halls and posts listing
        post_url = reverse("sp-listing-publish", kwargs={"identifier": listing.listing_id})
        post_resp = self.client.post(
            post_url,
            {
                "spaces": [
                    {
                        "name": "Orchid Grand Hall",
                        "area_sqft": 6000,
                        "price": 85000.0,
                        "guest_capacity_min": 100,
                        "guest_capacity_max": 500,
                        "shifting_time": "6pm-11pm",
                    }
                ],
                "services_offered": ["AC", "Catering"],
            },
            format="json",
        )
        self.assertEqual(post_resp.status_code, status.HTTP_200_OK, post_resp.data)
        self.assertTrue(post_resp.data["is_live"])
        self.assertEqual(post_resp.data["status"], "active")

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_live)
        self.assertIsNotNone(listing.approved_at)
        self.assertIsNotNone(listing.expires_at)

        # Verify expires_at is approx 90 days from now
        expected_expiry = listing.approved_at + timedelta(days=90)
        self.assertAlmostEqual(listing.expires_at.timestamp(), expected_expiry.timestamp(), delta=10)

        # Verify PaymentTransaction updated to SUCCESS
        tx.refresh_from_db()
        self.assertEqual(tx.status, PaymentStatus.SUCCESS)
        self.assertEqual(tx.gateway_payment_id, "pay_test_razorpay_998877")

    def test_listing_duration_and_expiry_filter(self):
        from ServiceProvider.models import ProviderServiceListing, ListingPaymentStatus, ServiceListingStatus
        from datetime import timedelta
        from django.utils import timezone

        # Listing that expired yesterday
        past_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Expired Convention Hall",
            provider_type="convention",
            venue_tier="budget",
            business_name="Old Convention",
            contact_person="Ramesh",
            phone="9876500001",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
            approved_at=timezone.now() - timedelta(days=61),
            expires_at=timezone.now() - timedelta(days=1),
            listing_duration_days=60,
        )

        # Listing that is active with 30 days remaining
        active_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Active Convention Hall",
            provider_type="convention",
            venue_tier="budget",
            business_name="New Convention",
            contact_person="Ramesh",
            phone="9876500001",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
            approved_at=timezone.now() - timedelta(days=10),
            expires_at=timezone.now() + timedelta(days=50),
            listing_duration_days=60,
        )

        # is_live property check
        self.assertFalse(past_listing.is_live)
        self.assertTrue(active_listing.is_live)

        # Public listing list view should exclude expired listings
        resp = self.client.get(reverse("public-sp-listings"), {"category": "convention"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        returned_ids = [item["listing_id"] for item in resp.data]
        self.assertIn(active_listing.listing_id, returned_ids)
        self.assertNotIn(past_listing.listing_id, returned_ids)

    def test_venue_hall_shifting_time_formatting_and_parsing(self):
        from ServiceProvider.utils import (
            format_shift_time_short,
            parse_shift_time_range,
            STANDARD_VENUE_SHIFT_PRESETS,
        )
        import datetime

        # 1. Test utils directly with various user inputs
        # Exact format requested by user: 10am-1pm
        self.assertEqual(
            format_shift_time_short(datetime.time(10, 0), datetime.time(13, 0)),
            "10am-1pm",
        )
        self.assertEqual(
            format_shift_time_short(datetime.time(13, 0), datetime.time(17, 0)),
            "1pm-5pm",
        )
        self.assertEqual(
            format_shift_time_short(datetime.time(18, 0), datetime.time(23, 0)),
            "6pm-11pm",
        )
        self.assertEqual(
            format_shift_time_short(datetime.time(10, 0), datetime.time(23, 0)),
            "10am-11pm",
        )

        # Test string parsing
        st1, et1, short1, disp1 = parse_shift_time_range("10am-1pm")
        self.assertEqual(st1, datetime.time(10, 0))
        self.assertEqual(et1, datetime.time(13, 0))
        self.assertEqual(short1, "10am-1pm")

        st2, et2, short2, _ = parse_shift_time_range("10:00 AM - 01:00 PM")
        self.assertEqual(st2, datetime.time(10, 0))
        self.assertEqual(et2, datetime.time(13, 0))
        self.assertEqual(short2, "10am-1pm")

        st3, et3, short3, _ = parse_shift_time_range("Morning (10am-1pm)")
        self.assertEqual(st3, datetime.time(10, 0))
        self.assertEqual(et3, datetime.time(13, 0))
        self.assertEqual(short3, "10am-1pm")

        st4, et4, short4, _ = parse_shift_time_range("morning")
        self.assertEqual(st4, datetime.time(10, 0))
        self.assertEqual(et4, datetime.time(13, 0))
        self.assertEqual(short4, "10am-1pm")

        st5, et5, short5, _ = parse_shift_time_range("evening")
        self.assertEqual(st5, datetime.time(18, 0))
        self.assertEqual(et5, datetime.time(23, 0))
        self.assertEqual(short5, "6pm-11pm")

        # 2. Test VenuePriceCalculationView batch endpoint with shifting_time
        calc_url = reverse("sp-venue-calculate-price")
        calc_resp = self.client.post(
            calc_url,
            {
                "tier": "luxury",
                "spaces": [
                    {
                        "name": "Emerald Hall",
                        "area_sqft": 4000,
                        "shifting_time": "10am-1pm",
                    },
                    {
                        "name": "Diamond Ballroom",
                        "area_sqft": 6000,
                        "shifting_time": "6pm-11pm",
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(calc_resp.status_code, status.HTTP_200_OK)
        spaces_calc = calc_resp.data["spaces"]
        self.assertEqual(spaces_calc[0]["shifting_time"], "10am-1pm")
        self.assertEqual(spaces_calc[0]["start_time"], "10:00")
        self.assertEqual(spaces_calc[0]["end_time"], "13:00")
        self.assertEqual(spaces_calc[1]["shifting_time"], "6pm-11pm")
        self.assertEqual(spaces_calc[1]["start_time"], "18:00")
        self.assertEqual(spaces_calc[1]["end_time"], "23:00")
        self.assertIn("standard_shifts", calc_resp.data)
        self.assertTrue(len(calc_resp.data["standard_shifts"]) >= 4)

        # 3. Test listing creation with shifting_time
        self.client.force_authenticate(user=self.provider_user)
        create_url = reverse("sp-listing-list-create")
        payload = {
            "title": "Mayfair Lagoon Banquet & Lawn",
            "provider_type": "banquet",
            "venue_tier": "luxury",
            "business_name": "Mayfair Lagoon",
            "contact_person": "Ashok",
            "phone": "9876543210",
            "city": "Bhubaneswar",
            "spaces": [
                {
                    "name": "Grand Ballroom (Morning Shift)",
                    "space_type": "hall",
                    "area_sqft": 5000,
                    "price": 95000.0,
                    "shifting_time": "10am-1pm",
                    "guest_capacity_min": 100,
                    "guest_capacity_max": 600,
                },
                {
                    "name": "Open Lawn (Evening Shift)",
                    "space_type": "lawn",
                    "area_sqft": 8000,
                    "price": 150000.0,
                    "shifting_time": "6pm-11pm",
                    "guest_capacity_min": 200,
                    "guest_capacity_max": 1200,
                },
            ],
        }
        resp = self.client.post(create_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        listing_data = resp.data.get("data") or resp.data
        spaces = listing_data["spaces"]
        self.assertEqual(len(spaces), 2)

        hall1 = next(s for s in spaces if "Grand Ballroom" in s["name"])
        self.assertEqual(hall1["shifting_time"], "10am-1pm")
        self.assertNotIn("shiftingTime", hall1)
        self.assertEqual(hall1["shift_time_short"], "10am-1pm")
        self.assertEqual(hall1["time_slot"], "10am-1pm")

        lawn1 = next(s for s in spaces if "Open Lawn" in s["name"])
        self.assertEqual(lawn1["shifting_time"], "6pm-11pm")
        self.assertNotIn("shiftingTime", lawn1)
        self.assertEqual(lawn1["shift_time_short"], "6pm-11pm")
        self.assertEqual(lawn1["time_slot"], "6pm-11pm")

        # 4. Verify Time Slots API returns standard_shifts and venue_spaces
        slots_url = reverse("sp-time-slots")
        listing_id = listing_data["id"]
        slots_resp = self.client.get(slots_url, {"listing_id": listing_id})
        self.assertEqual(slots_resp.status_code, status.HTTP_200_OK)
        self.assertIn("standard_shifts", slots_resp.data)
        self.assertIn("venue_spaces", slots_resp.data)
        venue_spaces = slots_resp.data["venue_spaces"]
        self.assertEqual(len(venue_spaces), 2)
        self.assertEqual(venue_spaces[0]["shifting_time"], "10am-1pm")
        self.assertEqual(venue_spaces[1]["shifting_time"], "6pm-11pm")

    def test_create_listing_with_multiple_halls_and_custom_time_slot_aliases(self):
        """Verify POST listing with multiple halls having custom operational time_slots stored as aliases."""
        self.client.force_authenticate(user=self.provider_user)
        create_url = reverse("sp-listing-list-create")

        payload = {
            "provider_type": "mandap",
            "title": "Mandap Services in Bhubaneswar",
            "city": "Bhubaneswar",
            "venue_tier": "premium",
            "spaces": [
                {
                    "name": "Main Mandap",
                    "space_type": "mandap",
                    "area_sqft": 3000,
                    "price": 75000,
                    "time_slots": ["10-9", "9-12"],
                    "guest_capacity_min": 50,
                    "guest_capacity_max": 500,
                },
                {
                    "name": "Open Lawn",
                    "space_type": "open_lawn",
                    "area_sqft": 5000,
                    "time_slots": ["10-1", "1-5", "6-11", "10-11"],
                    "guest_capacity_min": 100,
                    "guest_capacity_max": 1000,
                },
            ],
        }

        resp = self.client.post(create_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data") or resp.data
        spaces = data["spaces"]
        self.assertEqual(len(spaces), 2)

        main_mandap = next(s for s in spaces if s["name"] == "Main Mandap")
        self.assertEqual(main_mandap["time_slots"], ["10-9", "9-12"])
        self.assertEqual(main_mandap["time_slots_formatted"], ["10am-9pm", "9am-12pm"])
        self.assertEqual(main_mandap["time_slot"], "10-9, 9-12")
        self.assertEqual(len(main_mandap["available_shifts"]), 2)
        shift1 = main_mandap["available_shifts"][0]
        self.assertEqual(shift1["alias"], "10-9")
        self.assertEqual(shift1["start_time"], "10:00")
        self.assertEqual(shift1["end_time"], "21:00")
        self.assertEqual(shift1["display"], "10:00 AM - 09:00 PM")

        shift2 = main_mandap["available_shifts"][1]
        self.assertEqual(shift2["alias"], "9-12")
        self.assertEqual(shift2["start_time"], "09:00")
        self.assertEqual(shift2["end_time"], "12:00")
        self.assertEqual(shift2["display"], "09:00 AM - 12:00 PM")

        open_lawn = next(s for s in spaces if s["name"] == "Open Lawn")
        self.assertEqual(open_lawn["time_slots"], ["10-1", "1-5", "6-11", "10-11"])
        self.assertEqual(len(open_lawn["available_shifts"]), 4)

    def test_flexible_input_time_formats_normalize_to_aliases(self):
        """Verify inputs in 12-hour AM/PM format normalize to clean aliases."""
        self.client.force_authenticate(user=self.provider_user)
        create_url = reverse("sp-listing-list-create")

        payload = {
            "provider_type": "banquet",
            "title": "Royal Banquet Hall",
            "city": "Bhubaneswar",
            "venue_tier": "premium",
            "spaces": [
                {
                    "name": "Grand Hall",
                    "space_type": "banquet",
                    "area_sqft": 4000,
                    "price": 90000,
                    "time_slots": ["10:00 AM - 09:00 PM", "9am - 12pm", "6pm-11pm"],
                    "guest_capacity_min": 100,
                    "guest_capacity_max": 600,
                }
            ],
        }

        resp = self.client.post(create_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data.get("data") or resp.data
        hall = data["spaces"][0]
        self.assertEqual(hall["time_slots"], ["10-9", "9-12", "6-11"])
        self.assertEqual(hall["time_slots_formatted"], ["10am-9pm", "9am-12pm", "6pm-11pm"])

    def test_batch_price_calculation_with_custom_time_slots(self):
        """Verify POST calculate-price accepts and returns time_slots and available_shifts."""
        calc_url = reverse("sp-venue-calculate-price")
        calc_payload = {
            "tier": "premium",
            "spaces": [
                {
                    "name": "Main Mandap",
                    "area_sqft": 3000,
                    "time_slots": ["10-9", "9-12"],
                },
                {
                    "name": "Open Lawn",
                    "area_sqft": 5000,
                    "time_slots": ["10-1", "6-11"],
                },
            ],
        }

        resp = self.client.post(calc_url, calc_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        calc_spaces = resp.data["spaces"]
        self.assertEqual(len(calc_spaces), 2)
        self.assertEqual(calc_spaces[0]["time_slots"], ["10-9", "9-12"])
        self.assertEqual(len(calc_spaces[0]["available_shifts"]), 2)
        self.assertEqual(calc_spaces[1]["time_slots"], ["10-1", "6-11"])


class VenueBuyerWalkthroughExperienceTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        from ServiceProvider.models import (
            ProviderServiceListing,
            ServiceListingStatus,
            ListingPaymentStatus,
            VenueHallSpace,
            ServiceBooking,
        )

        # 1. Create Venue Manager user and active subscription
        self.manager_user = Admin.objects.create_user(
            name="Venue Manager Ashok",
            email="manager_venue@example.com",
            mobile_number="9876543210",
            password="ManagerPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="banquet",
            name="Venue Plan",
            price=0,
            duration_days=90,
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.manager_user,
            plan=self.plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.provider_profile = ServiceProviderProfile.objects.create(
            user=self.manager_user,
            business_name="Mayfair Lagoon Convention & Luxury Resort",
            owner_name="Ashok",
            phone="9876543210",
            email="manager_venue@example.com",
            city="Bhubaneswar",
            address="Jaydev Vihar, Bhubaneswar, Odisha",
            category="banquet",
            is_verified=True,
            is_active=True,
        )

        # 2. Create Active Venue Service Listing with 2 spaces
        self.listing = ProviderServiceListing.objects.create(
            user=self.manager_user,
            provider=self.provider_profile,
            title="Mayfair Lagoon Luxury Banquet",
            business_name="Mayfair Lagoon",
            provider_type="banquet",
            venue_tier="luxury",
            contact_person="Ashok Manager",
            phone="9876543210",
            email="manager_venue@example.com",
            city="Bhubaneswar",
            address="Jaydev Vihar, Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
        )

        self.space_morning = VenueHallSpace.objects.create(
            listing=self.listing,
            name="Crystal Ballroom (Morning)",
            space_type="hall",
            area_sqft=4000,
            price=75000.0,
            shifting_time="10am-1pm",
            guest_capacity_min=100,
            guest_capacity_max=400,
            is_active=True,
        )

        self.space_evening = VenueHallSpace.objects.create(
            listing=self.listing,
            name="Grand Royal Lawn (Evening)",
            space_type="lawn",
            area_sqft=8000,
            price=150000.0,
            shifting_time="6pm-11pm",
            guest_capacity_min=200,
            guest_capacity_max=1000,
            is_active=True,
        )

        # 3. Create Buyer / Event Host user
        self.buyer_user = Admin.objects.create_user(
            name="Rohan Verma",
            email="rohan.buyer@example.com",
            mobile_number="9988776655",
            password="BuyerPassword123!",
            role=UserRoles.BUYER,
            is_active=True,
        )

    def test_buyer_views_venue_spaces_and_shifts(self):
        url = reverse("sp-venue-spaces-list", kwargs={"identifier": self.listing.listing_id})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["listing_id"], self.listing.listing_id)
        self.assertEqual(resp.data["venue_tier"], "luxury")
        self.assertEqual(resp.data["spaces_count"], 2)
        self.assertIn("standard_shifts", resp.data)

        spaces = resp.data["spaces"]
        self.assertEqual(spaces[0]["name"], "Crystal Ballroom (Morning)")
        self.assertEqual(spaces[0]["shifting_time"], "10am-1pm")
        self.assertEqual(spaces[1]["name"], "Grand Royal Lawn (Evening)")
        self.assertEqual(spaces[1]["shifting_time"], "6pm-11pm")

    def test_buyer_schedules_free_walkthrough_and_gets_digital_pass(self):
        self.client.force_authenticate(user=self.buyer_user)
        schedule_url = reverse("sp-venue-schedule-visit")

        payload = {
            "listing_id": self.listing.listing_id,
            "space_id": self.space_evening.id,
            "event_date": "2026-12-10",
            "preferred_time_slot": "6pm-11pm",
            "event_type": "Wedding Reception",
            "guest_count": 450,
            "catering_preference": "veg_non_veg",
            "visit_date": "2026-10-20",
            "visit_time_slot": "04:30 PM",
            "customer_name": "Rohan Verma",
            "customer_mobile": "9988776655",
            "customer_email": "rohan.buyer@example.com",
            "notes": "Interested in stage decoration and catering menu pricing.",
        }

        resp = self.client.post(schedule_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertTrue(resp.data.get("success"))

        pass_data = resp.data["data"]
        self.assertTrue(pass_data["booking_id"].startswith("SRV"))

        # Verify Venue section in Pass
        venue = pass_data["venue"]
        self.assertEqual(venue["listing_id"], self.listing.listing_id)
        self.assertEqual(venue["manager_name"], "Ashok Manager")
        self.assertEqual(venue["manager_phone"], "9876543210")
        self.assertIn("Mayfair", venue["title"])

        # Verify Space section in Pass
        space = pass_data["space"]
        self.assertEqual(space["name"], "Grand Royal Lawn (Evening)")
        self.assertEqual(space["shifting_time"], "6pm-11pm")
        self.assertEqual(space["price"], 150000.0)

        # Verify Appointment section
        appointment = pass_data["appointment"]
        self.assertEqual(str(appointment["visit_date"]), "2026-10-20")
        self.assertEqual(appointment["visit_time_slot"], "04:30 PM")

        # Verify Event details
        event = pass_data["event"]
        self.assertEqual(str(event["event_date"]), "2026-12-10")
        self.assertEqual(event["shifting_time"], "6pm-11pm")
        self.assertEqual(event["event_type"], "Wedding Reception")
        self.assertEqual(event["guest_count"], 450)
        self.assertEqual(event["catering_preference"], "veg_non_veg")

        # Verify Google Maps link
        self.assertIn("google.com/maps/search", pass_data["map_link"])

        # Verify Notifications sent to both Manager and Buyer
        from LoginAccess.models import InAppNotification
        manager_notifs = InAppNotification.objects.filter(recipient=self.manager_user)
        self.assertTrue(manager_notifs.exists())
        self.assertTrue(manager_notifs.filter(title__icontains="Walkthrough Scheduled").exists())

        buyer_notifs = InAppNotification.objects.filter(recipient=self.buyer_user)
        self.assertTrue(buyer_notifs.exists())
        self.assertTrue(buyer_notifs.filter(title__icontains="Confirmed").exists())

    def test_buyer_can_list_their_venue_visits(self):
        self.client.force_authenticate(user=self.buyer_user)

        # Create 1 booking via API
        schedule_url = reverse("sp-venue-schedule-visit")
        payload = {
            "listing_id": self.listing.id,
            "space_id": self.space_morning.id,
            "event_date": "2026-11-25",
            "preferred_time_slot": "10am-1pm",
            "event_type": "Engagement Party",
            "guest_count": 200,
            "catering_preference": "pure_veg",
            "visit_date": "2026-10-18",
            "visit_time_slot": "11:00 AM",
        }
        create_resp = self.client.post(schedule_url, payload, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)

        # View visits
        visits_url = reverse("sp-buyer-venue-visits")
        resp = self.client.get(visits_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)
        visits = resp.data["results"]
        self.assertEqual(len(visits), 1)
        self.assertEqual(visits[0]["space"]["name"], "Crystal Ballroom (Morning)")
        self.assertEqual(visits[0]["space"]["shifting_time"], "10am-1pm")
        self.assertEqual(visits[0]["event"]["event_type"], "Engagement Party")

    def test_unauthenticated_guest_can_schedule_walkthrough(self):
        self.client.logout()
        schedule_url = reverse("sp-venue-schedule-visit")
        payload = {
            "listing_id": self.listing.listing_id,
            "space_id": self.space_morning.id,
            "event_date": "2026-11-30",
            "preferred_time_slot": "10am-1pm",
            "event_type": "Birthday Celebration",
            "guest_count": 80,
            "catering_preference": "non_veg",
            "visit_date": "2026-10-22",
            "visit_time_slot": "02:00 PM",
            "customer_name": "Guest Visitor",
            "customer_mobile": "9123456789",
            "customer_email": "guest@example.com",
        }
        resp = self.client.post(schedule_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(resp.data["success"])
        self.assertEqual(resp.data["data"]["customer"]["name"], "Guest Visitor")

    def test_multiple_buyers_waitlist_priority_and_confirmed_collision(self):
        # 1. Buyer A schedules for 10 Dec Evening Shift (6pm-11pm)
        self.client.force_authenticate(user=self.buyer_user)
        schedule_url = reverse("sp-venue-schedule-visit")

        payload_a = {
            "listing_id": self.listing.listing_id,
            "space_id": self.space_evening.id,
            "event_date": "2026-12-10",
            "preferred_time_slot": "6pm-11pm",
            "event_type": "Wedding Reception",
            "guest_count": 400,
            "visit_date": "2026-10-20",
            "visit_time_slot": "04:00 PM",
            "customer_name": "Buyer A",
            "customer_mobile": "9911223344",
        }
        resp_a = self.client.post(schedule_url, payload_a, format="json")
        self.assertEqual(resp_a.status_code, status.HTTP_201_CREATED)
        pass_a = resp_a.data["data"]
        self.assertEqual(pass_a["queue"]["queue_position"], 1)
        self.assertFalse(pass_a["queue"]["is_waitlisted"])
        self.assertEqual(pass_a["queue"]["inquiries_ahead"], 0)
        self.assertEqual(pass_a["queue"]["queue_badge"], "First in Line")

        # 2. Buyer B schedules for the SAME space, date, and shift
        buyer_b = Admin.objects.create_user(
            name="Buyer B",
            email="buyer.b@example.com",
            mobile_number="9922334455",
            password="BuyerPassword123!",
            role=UserRoles.BUYER,
            is_active=True,
        )
        self.client.force_authenticate(user=buyer_b)
        payload_b = {
            "listing_id": self.listing.listing_id,
            "space_id": self.space_evening.id,
            "event_date": "2026-12-10",
            "preferred_time_slot": "6pm-11pm",
            "event_type": "Wedding Reception",
            "guest_count": 500,
            "visit_date": "2026-10-21",
            "visit_time_slot": "11:00 AM",
            "customer_name": "Buyer B",
            "customer_mobile": "9922334455",
        }
        resp_b = self.client.post(schedule_url, payload_b, format="json")
        self.assertEqual(resp_b.status_code, status.HTTP_201_CREATED)
        pass_b = resp_b.data["data"]
        self.assertEqual(pass_b["queue"]["queue_position"], 2)
        self.assertTrue(pass_b["queue"]["is_waitlisted"])
        self.assertEqual(pass_b["queue"]["inquiries_ahead"], 1)
        self.assertEqual(pass_b["queue"]["queue_badge"], "Waitlist #1")

        # 3. Check Live Availability API for 10 Dec 2026
        spaces_url = reverse("sp-venue-spaces-list", kwargs={"identifier": self.listing.listing_id})
        avail_resp = self.client.get(spaces_url, {"event_date": "2026-12-10"})
        self.assertEqual(avail_resp.status_code, status.HTTP_200_OK)
        evening_space_data = next(s for s in avail_resp.data["spaces"] if s["id"] == self.space_evening.id)
        evening_shifts = evening_space_data["shifts_availability"]
        evening_slot = next(s for s in evening_shifts if s["shifting_time"] == "6pm-11pm")
        self.assertEqual(evening_slot["status"], "waitlist")
        self.assertTrue(evening_slot["is_waitlist"])
        self.assertEqual(evening_slot["inquiries_ahead"], 2)

        morning_slot = next(s for s in evening_shifts if s["shifting_time"] == "10am-1pm")
        self.assertEqual(morning_slot["status"], "available")
        self.assertFalse(morning_slot["is_waitlist"])

        # 4. Manager confirms Buyer A's booking
        from ServiceProvider.models import ServiceBooking
        booking_a_obj = ServiceBooking.objects.get(booking_id=pass_a["booking_id"])
        booking_a_obj.status = "confirmed"
        booking_a_obj.save()

        # Buyer B should receive alert that slot was confirmed
        from LoginAccess.models import InAppNotification
        buyer_b_notifs = InAppNotification.objects.filter(recipient=buyer_b)
        self.assertTrue(buyer_b_notifs.filter(title__icontains="Confirmed by Primary Host").exists())

        # 5. Buyer C attempts to schedule for the confirmed shift -> rejected with 400
        payload_c = {
            "listing_id": self.listing.listing_id,
            "space_id": self.space_evening.id,
            "event_date": "2026-12-10",
            "preferred_time_slot": "6pm-11pm",
            "customer_name": "Buyer C",
            "customer_mobile": "9933445566",
        }
        resp_c = self.client.post(schedule_url, payload_c, format="json")
        self.assertEqual(resp_c.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already confirmed and booked", str(resp_c.data))


class VenueLifecyclePostingFlowTests(APITestCase):
    """
    Tests the complete 8-step Venue Hall lifecycle requested:
    1. Category selection (mandap / Wedding Hall) + Sub-category / Tier (premium) + Halls & sqft.
    2. Dynamic platform fee auto-calculation based on sqft and tier.
    3. Listing submitted in pending / draft state with unpaid payment status.
    4. Admin generates Razorpay payment link.
    5. Provider pays; listing becomes PAID, but remains DRAFT / unposted (NOT live yet).
    6. Attempting to post without required hall specs (buyer prices, capacities) is rejected.
    7. Provider updates hall time slots, capacities, amenities, and buyer pricing.
    8. Provider posts listing -> Validated, becomes ACTIVE (is_live=True), and expires_at is set.
    """

    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus

        # 1. Admin user
        self.admin = Admin.objects.create_superuser(
            name="Admin Moderator",
            email="admin_venue_flow@example.com",
            mobile_number="9112233445",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_active=True,
        )

        # 2. Service Provider user
        self.provider_user = Admin.objects.create_user(
            name="Ramesh Venue Manager",
            email="ramesh.venue@example.com",
            mobile_number="9876501234",
            password="ProviderPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )

        # Subscription plan
        self.plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="mandap",
            name="Venue Elite Plan",
            price=0,
            duration_days=60,
            max_listings=10,
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.provider_user,
            plan=self.plan,
            status=SubscriptionStatus.ACTIVE,
        )

        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="Grand Palace Convention & Mandap",
            owner_name="Ramesh Venue Manager",
            phone="9876501234",
            email="ramesh.venue@example.com",
            city="Bhubaneswar",
            category="mandap",
            is_active=True,
        )

    def test_complete_venue_onboarding_payment_and_post_lifecycle(self):
        # Step 1 & 2: Dynamic price calculation for halls (Category: Wedding Hall/Mandap, Tier: Premium)
        calc_url = reverse("sp-venue-calculate-price")
        calc_payload = {
            "tier": "premium",
            "spaces": [
                {"name": "Hall 1 (Main Hall)", "area_sqft": 5000},
                {"name": "Hall 2 (Dining Hall)", "area_sqft": 3000},
            ],
        }
        calc_resp = self.client.post(calc_url, calc_payload, format="json")
        self.assertEqual(calc_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(calc_resp.data["total_calculated_price"] > 0)

        # Step 3: Provider creates initial Venue Listing with Category, Tier, and Halls
        self.client.force_authenticate(user=self.provider_user)
        create_url = reverse("sp-listing-list-create")
        create_payload = {
            "title": "Grand Palace Mandap & Convention",
            "provider_type": "mandap",
            "venue_tier": "premium",
            "city": "Bhubaneswar",
            "spaces": [
                {"name": "Hall 1", "area_sqft": 5000},
                {"name": "Hall 2", "area_sqft": 3000},
            ],
        }
        create_resp = self.client.post(create_url, create_payload, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED, create_resp.data)
        listing_data = create_resp.data["data"]
        listing_id = listing_data["listing_id"]
        # Platform fees removed -> listing_fee_amount is 0.0
        self.assertEqual(float(listing_data["listing_fee_amount"]), 0.0)
        self.assertEqual(listing_data["payment_status"], "unpaid")
        self.assertNotIn("listingFeeAmount", listing_data)
        self.assertNotIn("paymentStatus", listing_data)
        self.assertFalse(listing_data["is_live"])

        # Step 4: Admin reviews request and generates payment link
        self.client.force_authenticate(user=self.admin)
        gen_url = reverse("admin-sp-listing-generate-payment", kwargs={"identifier": listing_id})
        gen_resp = self.client.post(gen_url, {"amount": 35000.0, "listing_duration_days": 60}, format="json")
        self.assertEqual(gen_resp.status_code, status.HTTP_200_OK, gen_resp.data)
        self.assertEqual(gen_resp.data["payment_status"], "pending_payment")
        self.assertTrue(gen_resp.data["payment_link_id"])

        # Step 5: Service provider completes payment
        self.client.force_authenticate(user=self.provider_user)
        sync_url = reverse("sp-listing-sync-payment", kwargs={"identifier": listing_id})
        pay_resp = self.client.post(sync_url, {"confirm_payment": True}, format="json")
        self.assertEqual(pay_resp.status_code, status.HTTP_200_OK, pay_resp.data)
        self.assertTrue(pay_resp.data["is_paid"])
        # CRITICAL CHECK: Listing must NOT be live immediately upon payment!
        self.assertFalse(pay_resp.data["is_live"])
        self.assertEqual(pay_resp.data["payment_status"], "paid")
        self.assertEqual(pay_resp.data["status"], "draft")

        # Step 6: Provider tries to post before adding buyer pricing & specs -> Must fail validation
        publish_url = reverse("sp-listing-publish", kwargs={"identifier": listing_id})
        premature_post_resp = self.client.post(publish_url, {}, format="json")
        self.assertEqual(premature_post_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(
            "buyer rental price" in str(premature_post_resp.data)
            or "time slots / shifts" in str(premature_post_resp.data)
        )

        # Step 7: Provider configures time slots, capacities, amenities, and buyer pricing for each hall
        spaces_in_db = list(self.profile.service_listings.get(listing_id=listing_id).spaces.all())
        update_payload = {
            "spaces": [
                {
                    "id": spaces_in_db[0].id,
                    "name": "Hall 1",
                    "area_sqft": 5000,
                    "price": 75000.0,
                    "guest_capacity_min": 100,
                    "guest_capacity_max": 600,
                    "shifting_time": "10am-1pm",
                },
                {
                    "id": spaces_in_db[1].id,
                    "name": "Hall 2",
                    "area_sqft": 3000,
                    "price": 45000.0,
                    "guest_capacity_min": 50,
                    "guest_capacity_max": 350,
                    "shifting_time": "6pm-11pm",
                },
            ],
            "services_offered": ["Central AC", "Parking", "Catering Service", "DJ Setup"],
        }
        patch_url = reverse("sp-listing-detail", kwargs={"identifier": listing_id})
        patch_resp = self.client.patch(patch_url, update_payload, format="json")
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK, patch_resp.data)
        self.assertEqual(patch_resp.data["data"]["status"], "draft")
        self.assertFalse(patch_resp.data["data"]["is_live"])

        # Step 8: Provider clicks "Post" -> Successfully published and goes LIVE!
        post_resp = self.client.post(publish_url, {}, format="json")
        self.assertEqual(post_resp.status_code, status.HTTP_200_OK, post_resp.data)
        self.assertTrue(post_resp.data["is_live"])
        self.assertEqual(post_resp.data["status"], "active")
        self.assertIsNotNone(post_resp.data["expires_at"])

        # Also verify listing is now publicly visible in marketplace
        public_url = reverse("public-sp-listings")
        public_resp = self.client.get(public_url, {"category": "mandap"})
        self.assertEqual(public_resp.status_code, status.HTTP_200_OK)
        active_ids = [l["listing_id"] for l in public_resp.data]
        self.assertIn(listing_id, active_ids)

    def test_partial_update_preserves_spaces(self):
        """Verify that updating a listing (e.g. PATCH description) without spaces in payload does not delete spaces."""
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="mandap",
            venue_tier="premium",
            title="Sagar Mandap",
            business_name="Sagar Mandap",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
            payment_status=ListingPaymentStatus.PAID,
            price_starting=35000,
        )
        VenueHallSpace.objects.create(
            listing=listing,
            name="Main Mandap",
            space_type="mandap",
            area_sqft=3500,
            price=35000,
            time_slot="10am-1pm",
        )
        self.assertEqual(listing.spaces.count(), 1)

        # PATCH without spaces key
        self.client.force_authenticate(user=self.provider_user)
        patch_url = reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id})
        resp = self.client.patch(patch_url, {"description": "Updated hall details"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Confirm space was NOT deleted
        listing.refresh_from_db()
        self.assertEqual(listing.spaces.count(), 1)
        resp_data = resp.data["data"]
        self.assertEqual(len(resp_data["spaces"]), 1)
        self.assertEqual(resp_data["spaces_count"], 1)
        self.assertEqual(float(resp_data["total_spaces_area_sqft"]), 3500.0)

    def test_venue_listing_auto_creates_default_space(self):
        """Verify that a mandap/convention hall listing created without explicit spaces automatically gets a default space."""
        self.client.force_authenticate(user=self.provider_user)
        create_url = reverse("sp-listing-list-create")
        payload = {
            "title": "Bhubaneswar Royal Mandap",
            "provider_type": "mandap",
            "venue_tier": "premium",
            "price_starting": 35000,
            "description": "Complete Mandap Hall Management",
        }
        resp = self.client.post(create_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data["data"]
        self.assertGreaterEqual(len(data["spaces"]), 1)
        self.assertGreaterEqual(data["spaces_count"], 1)
        self.assertGreater(data["total_spaces_area_sqft"], 0)
        self.assertEqual(data["spaces"][0]["name"], "Main Mandap")

    def test_public_listing_detail_clean_snake_case_only(self):
        """Verify that GET /api/service-providers/public/service-listings/<id>/ contains zero camelCase keys."""
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="mandap",
            venue_tier="premium",
            title="Public Mandap Test",
            business_name="Public Mandap Test",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
            price_starting=35000,
        )
        VenueHallSpace.objects.create(
            listing=listing,
            name="Main Hall",
            space_type="mandap",
            area_sqft=3000,
            price=35000,
            time_slot="10am-1pm",
        )
        url = reverse("public-sp-listing-detail", kwargs={"identifier": listing.listing_id})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data

        # Check spaces is populated and counts are non-zero
        self.assertEqual(len(data["spaces"]), 1)
        self.assertEqual(data["spaces_count"], 1)
        self.assertEqual(float(data["total_spaces_area_sqft"]), 3000.0)

        # Check zero camelCase duplicate keys in root object
        forbidden_camels = [
            "listingId", "providerType", "venueTier", "paymentStatus", "paymentLink",
            "paymentLinkId", "listingFeeAmount", "spacesCount", "totalSpacesAreaSqft",
            "businessName", "contactPerson", "servicesOffered", "priceStarting",
            "priceUnit", "businessImage", "rejectionReason", "adminNotes",
            "listingDurationDays", "approvedAt", "expiresAt", "workingHours",
            "businessStartTime", "businessEndTime", "createdAt",
        ]
        for key in forbidden_camels:
            self.assertNotIn(key, data, f"Found duplicate camelCase key in response: {key}")

        # Check zero camelCase duplicate keys in space object
        space_camels = [
            "spaceType", "areaSqft", "timeSlot", "startTime", "endTime",
            "shiftingTime", "shiftTimeShort", "guestCapacityMin", "guestCapacityMax",
        ]
        space_data = data["spaces"][0]
        for key in space_camels:
            self.assertNotIn(key, space_data, f"Found duplicate camelCase key in space: {key}")

    def test_interval_based_shift_collision_detection(self):
        """
        Gap #1 Fix Verification:
        Verify interval-based collision detection catches overlapping shifts even with different string representations.
        e.g. '10-9' (10 AM - 9 PM) overlaps with '6-11' (6 PM - 11 PM).
        """
        from ServiceProvider.models import ServiceBooking
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="mandap",
            venue_tier="premium",
            title="Interval Collision Mandap",
            business_name="Interval Mandap",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
            price_starting=50000,
        )
        space = VenueHallSpace.objects.create(
            listing=listing,
            name="Grand Darbar",
            space_type="mandap",
            area_sqft=3500,
            price=75000,
            time_slots=["10-9", "6-11"],
        )

        # 1. Existing confirmed booking for '10-9' (10:00 to 21:00)
        ServiceBooking.objects.create(
            provider=self.profile,
            service_listing=listing,
            venue_space=space,
            service_type="mandap",
            customer_name="Existing Host",
            customer_mobile="9999988888",
            event_or_move_date=datetime.date(2026, 11, 20),
            preferred_time_slot="10-9",
            status="confirmed",
        )

        # 2. Buyer attempts to book '6-11' (18:00 to 23:00) on the same date
        url = reverse("sp-venue-schedule-visit")
        payload = {
            "listing_id": listing.listing_id,
            "space_id": space.id,
            "event_date": "2026-11-20",
            "shifting_time": "6-11",
            "customer_name": "New Host",
            "customer_mobile": "9876543210",
            "visit_date": "2026-11-15",
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("shifting_time", resp.data)
        self.assertIn("already confirmed and booked", str(resp.data["shifting_time"]))

    def test_turnaround_buffer_detection(self):
        """
        Gap #2 Fix Verification:
        Verify turnaround cleaning buffer prevents shifts from colliding back-to-back.
        """
        from ServiceProvider.models import ServiceBooking
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="mandap",
            venue_tier="premium",
            title="Buffer Mandap",
            business_name="Buffer Mandap",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
            price_starting=50000,
        )
        space = VenueHallSpace.objects.create(
            listing=listing,
            name="Emerald Hall",
            space_type="banquet",
            area_sqft=3000,
            price=60000,
            turnaround_buffer_minutes=30,
        )

        # Shift 1: 10am-4pm (ends at 16:00, occupies until 16:30 with 30m buffer)
        ServiceBooking.objects.create(
            provider=self.profile,
            service_listing=listing,
            venue_space=space,
            service_type="mandap",
            customer_name="Morning Host",
            customer_mobile="9999988888",
            event_or_move_date=datetime.date(2026, 11, 22),
            preferred_time_slot="10am-4pm",
            status="confirmed",
        )

        url = reverse("sp-venue-schedule-visit")

        # Shift 2 starts at 4:00 PM ('4pm-11pm') -> Overlaps with buffer [16:00, 16:30] -> Rejected
        payload_clashing = {
            "listing_id": listing.listing_id,
            "space_id": space.id,
            "event_date": "2026-11-22",
            "shifting_time": "4pm-11pm",
            "customer_name": "Evening Host",
            "customer_mobile": "9876543210",
            "visit_date": "2026-11-18",
        }
        resp_clash = self.client.post(url, payload_clashing, format="json")
        self.assertEqual(resp_clash.status_code, status.HTTP_400_BAD_REQUEST)

        # Shift 3 starts at 5:00 PM ('5pm-11pm') -> Starts after buffer (17:00 > 16:30) -> Accepted
        payload_allowed = {
            "listing_id": listing.listing_id,
            "space_id": space.id,
            "event_date": "2026-11-22",
            "shifting_time": "5pm-11pm",
            "customer_name": "Late Evening Host",
            "customer_mobile": "9876543210",
            "visit_date": "2026-11-18",
        }
        resp_allowed = self.client.post(url, payload_allowed, format="json")
        self.assertEqual(resp_allowed.status_code, status.HTTP_201_CREATED)

    def test_multi_space_booking_in_single_request(self):
        """
        Gap #3 Fix Verification:
        Verify single booking request can book multiple spaces (e.g. Mandap + Lawn) together.
        """
        from ServiceProvider.models import ServiceBooking
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="mandap",
            venue_tier="luxury",
            title="Royal Mandap & Lawn Complex",
            business_name="Royal Complex",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
            price_starting=100000,
        )
        s1 = VenueHallSpace.objects.create(
            listing=listing,
            name="Main Mandap",
            space_type="mandap",
            area_sqft=4000,
            price=120000,
        )
        s2 = VenueHallSpace.objects.create(
            listing=listing,
            name="Open Lawn",
            space_type="lawn",
            area_sqft=6000,
            price=180000,
        )

        url = reverse("sp-venue-schedule-visit")
        payload = {
            "listing_id": listing.listing_id,
            "space_ids": [s1.id, s2.id],
            "event_date": "2026-12-01",
            "shifting_time": "10am-11pm",
            "customer_name": "Grand Wedding Host",
            "customer_mobile": "9876543210",
            "visit_date": "2026-11-25",
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data["data"]

        # Verify space metadata in digital pass
        space_info = data["space"]
        self.assertEqual(space_info["spaces_count"], 2)
        self.assertIn("Main Mandap", space_info["space_names"])
        self.assertIn("Open Lawn", space_info["space_names"])
        self.assertEqual(len(space_info["spaces"]), 2)

        # Verify database record
        booking = ServiceBooking.objects.get(booking_id=data["booking_id"])
        self.assertEqual(booking.venue_spaces.count(), 2)

    def test_multi_day_event_collision_across_date_range(self):
        """
        Gap #5 Fix Verification:
        Verify multi-day booking (Nov 15-17) blocks intervening dates on the same space.
        """
        from ServiceProvider.models import ServiceBooking
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="mandap",
            venue_tier="premium",
            title="MultiDay Mandap",
            business_name="MultiDay Mandap",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
            price_starting=50000,
        )
        space = VenueHallSpace.objects.create(
            listing=listing,
            name="Imperial Hall",
            space_type="mandap",
            area_sqft=3000,
            price=70000,
        )

        # 3-Day Wedding Confirmed Booking: Dec 10 to Dec 12
        ServiceBooking.objects.create(
            provider=self.profile,
            service_listing=listing,
            venue_space=space,
            service_type="mandap",
            customer_name="MultiDay Host",
            customer_mobile="9999988888",
            event_or_move_date=datetime.date(2026, 12, 10),
            event_end_date=datetime.date(2026, 12, 12),
            preferred_time_slot="10am-11pm",
            status="confirmed",
        )

        url = reverse("sp-venue-schedule-visit")

        # Booking attempt for Dec 11 (mid-event) -> Collides and blocked
        payload_mid = {
            "listing_id": listing.listing_id,
            "space_id": space.id,
            "event_date": "2026-12-11",
            "shifting_time": "10am-1pm",
            "customer_name": "Day 2 Host",
            "customer_mobile": "9876543210",
            "visit_date": "2026-12-01",
        }
        resp_mid = self.client.post(url, payload_mid, format="json")
        self.assertEqual(resp_mid.status_code, status.HTTP_400_BAD_REQUEST)

        # Booking attempt for Dec 13 (after event) -> Allowed
        payload_post = {
            "listing_id": listing.listing_id,
            "space_id": space.id,
            "event_date": "2026-12-13",
            "shifting_time": "10am-1pm",
            "customer_name": "Post Event Host",
            "customer_mobile": "9876543210",
            "visit_date": "2026-12-01",
        }
        resp_post = self.client.post(url, payload_post, format="json")
        self.assertEqual(resp_post.status_code, status.HTTP_201_CREATED)

    def test_overnight_muhurat_shift_collision_and_buffer(self):
        """
        Gap #6 Fix Verification:
        Verify overnight shift (e.g. 10pm-4am) spans across midnight and protects the next morning.
        """
        from ServiceProvider.models import ServiceBooking
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="mandap",
            venue_tier="premium",
            title="Overnight Mandap",
            business_name="Overnight Mandap",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            payment_status=ListingPaymentStatus.PAID,
            price_starting=50000,
        )
        space = VenueHallSpace.objects.create(
            listing=listing,
            name="Vedic Muhurat Mandap",
            space_type="mandap",
            area_sqft=3000,
            price=80000,
            turnaround_buffer_minutes=30,
        )

        # Confirmed overnight booking on Dec 15: 10pm-4am (runs until Dec 16 04:00 + 30m buffer = 04:30)
        ServiceBooking.objects.create(
            provider=self.profile,
            service_listing=listing,
            venue_space=space,
            service_type="mandap",
            customer_name="Night Muhurat Host",
            customer_mobile="9999988888",
            event_or_move_date=datetime.date(2026, 12, 15),
            preferred_time_slot="10pm-4am",
            is_overnight=True,
            status="confirmed",
        )

        url = reverse("sp-venue-schedule-visit")

        # Early morning Dec 16 shift starting at 4:00 AM ('4am-8am') -> Collides with Dec 15 overnight
        payload_early = {
            "listing_id": listing.listing_id,
            "space_id": space.id,
            "event_date": "2026-12-16",
            "shifting_time": "4am-8am",
            "customer_name": "Early Morning Host",
            "customer_mobile": "9876543210",
            "visit_date": "2026-12-10",
        }
        resp_early = self.client.post(url, payload_early, format="json")
        self.assertEqual(resp_early.status_code, status.HTTP_400_BAD_REQUEST)

        # Standard morning Dec 16 shift at 10:00 AM ('10am-1pm') -> Allowed
        payload_morning = {
            "listing_id": listing.listing_id,
            "space_id": space.id,
            "event_date": "2026-12-16",
            "shifting_time": "10am-1pm",
            "customer_name": "Morning Host",
            "customer_mobile": "9876543210",
            "visit_date": "2026-12-10",
        }
        resp_morning = self.client.post(url, payload_morning, format="json")
        self.assertEqual(resp_morning.status_code, status.HTTP_201_CREATED)

    def test_normalize_space_time_slots_json_and_formats(self):
        from ServiceProvider.utils import normalize_space_time_slots, parse_json_or_list

        # Test line 369: JSON string array e.g. '["10-9", "9-12"]'
        aliases, labels, objs = normalize_space_time_slots('["10-9", "9-12"]')
        self.assertEqual(aliases, ["10-9", "9-12"])
        self.assertEqual(labels, ["10am-9pm", "9am-12pm"])
        self.assertEqual(len(objs), 2)

        # Test comma-separated string
        aliases_csv, _, _ = normalize_space_time_slots("10-9, 9-12")
        self.assertEqual(aliases_csv, ["10-9", "9-12"])

        # Test JSON string with objects
        raw_json_objs = '[{"alias": "10-9", "price": 50000}, {"alias": "9-12", "price": 30000}]'
        aliases_obj, _, objs_parsed = normalize_space_time_slots(raw_json_objs)
        self.assertEqual(aliases_obj, ["10-9", "9-12"])
        self.assertEqual(len(objs_parsed), 2)
        self.assertEqual(objs_parsed[0]["price"], 50000)

        # Test legacy slot fallback
        aliases_leg, _, _ = normalize_space_time_slots(None, legacy_slot='["10-9"]')
        self.assertEqual(aliases_leg, ["10-9"])

        # Test fallback for unquoted bracketed string "[10-9, 9-12]"
        aliases_unquoted, _, _ = normalize_space_time_slots("[10-9, 9-12]")
        self.assertEqual(aliases_unquoted, ["10-9", "9-12"])


class ServiceProviderReviewTests(APITestCase):
    """
    Comprehensive tests for the Ratings & Reviews system across all service provider types,
    sub-categories, and eligible user roles.
    """
    def setUp(self):
        from ServiceProvider.models import (
            BookingStatus,
            ServiceBooking,
            ServiceProviderProfile,
            ServiceProviderReview,
            VenueHallSpace,
            ProviderServiceListing,
        )

        # 1. Service Provider
        self.provider_user = Admin.objects.create_user(
            name="Shree Mandap & Events",
            email="provider_mandap@example.com",
            mobile_number="9800000001",
            password="Password123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="Shree Mandap & Events",
            owner_name="Subhashish Das",
            phone="9800000001",
            email="provider_mandap@example.com",
            city="Bhubaneswar",
            category="venue_rental",
            rating=4.80,
            reviews_count=0,
        )

        # Listing & Hall Space (mandap subcategory)
        self.listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="mandap",
            title="Luxury Wedding Mandap Hall",
            city="Bhubaneswar",
        )
        self.space = VenueHallSpace.objects.create(
            listing=self.listing,
            name="Grand Royal Mandap",
            space_type="mandap",
            area_sqft=4000,
            price=80000,
        )

        # 2. Customers with different roles
        self.buyer = Admin.objects.create_user(
            name="Anita Buyer",
            email="anita_buyer@example.com",
            mobile_number="9800000002",
            password="Password123!",
            role=UserRoles.BUYER,
        )
        self.owner = Admin.objects.create_user(
            name="Rajesh Owner",
            email="rajesh_owner@example.com",
            mobile_number="9800000003",
            password="Password123!",
            role=UserRoles.OWNER,
        )
        self.builder = Admin.objects.create_user(
            name="Apex Builders",
            email="apex_builder@example.com",
            mobile_number="9800000004",
            password="Password123!",
            role=UserRoles.BUILDER,
        )
        self.builder_agent = Admin.objects.create_user(
            name="Sunil Agent",
            email="sunil_agent@example.com",
            mobile_number="9800000005",
            password="Password123!",
            role=UserRoles.BUILDER_AGENT,
        )
        self.partner_sp = Admin.objects.create_user(
            name="Creative Interior Partner",
            email="creative_sp@example.com",
            mobile_number="9800000006",
            password="Password123!",
            role=UserRoles.SERVICE_PROVIDER,
        )
        self.city_nest_agent = Admin.objects.create_user(
            name="Staff Agent",
            email="cna_staff@example.com",
            mobile_number="9800000007",
            password="Password123!",
            role=UserRoles.CITY_NEST_AGENT,
        )
        self.admin = Admin.objects.create_superuser(
            name="System Admin",
            email="admin_review@example.com",
            mobile_number="9800000008",
            password="Password123!",
        )

        # Create a completed booking for Buyer
        self.buyer_booking = ServiceBooking.objects.create(
            provider=self.profile,
            customer=self.buyer,
            service_listing=self.listing,
            venue_space=self.space,
            service_type="Mandap Booking",
            customer_name="Anita Buyer",
            customer_mobile="9800000002",
            customer_email="anita_buyer@example.com",
            status=BookingStatus.COMPLETED,
        )

    def test_unauthenticated_user_cannot_submit_review(self):
        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        resp = self.client.post(url, {"rating": 5.0, "comment": "Great service!"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_city_nest_agent_cannot_submit_review(self):
        self.client.force_authenticate(user=self.city_nest_agent)
        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        resp = self.client.post(url, {"rating": 5.0, "comment": "Internal review attempt"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("CityNest Agents are internal platform staff", str(resp.data))

    def test_admin_cannot_submit_customer_review(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        resp = self.client.post(url, {"rating": 5.0, "comment": "Admin review attempt"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Administrators cannot post customer reviews", str(resp.data))

    def test_provider_cannot_review_own_profile(self):
        self.client.force_authenticate(user=self.provider_user)
        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        resp = self.client.post(url, {"rating": 5.0, "comment": "Self review attempt"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("You cannot review your own service provider profile", str(resp.data))

    def test_customer_without_booking_cannot_review(self):
        self.client.force_authenticate(user=self.owner)  # Owner has no booking yet
        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        resp = self.client.post(url, {"rating": 5.0, "comment": "Attempt without booking"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Only customers who have booked and completed a service", str(resp.data))

    def test_customer_with_unconfirmed_booking_cannot_review(self):
        from ServiceProvider.models import ServiceBooking, BookingStatus
        unconfirmed = ServiceBooking.objects.create(
            provider=self.profile,
            customer=self.owner,
            service_type="Event Space Inquiry",
            customer_name="Rajesh Owner",
            customer_mobile="9800000003",
            status=BookingStatus.NEW,
        )
        self.client.force_authenticate(user=self.owner)
        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        resp = self.client.post(url, {
            "bookingId": unconfirmed.booking_id,
            "rating": 5.0,
            "comment": "Unconfirmed booking review",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("only review services that have been confirmed or completed", str(resp.data))

    def test_buyer_completed_booking_submits_review_successfully(self):
        self.client.force_authenticate(user=self.buyer)
        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        payload = {
            "bookingId": self.buyer_booking.booking_id,
            "rating": 5.0,
            "qualityRating": 5,
            "punctualityRating": 5,
            "pricingRating": 4,
            "title": "Outstanding Mandap Decoration & Hospitality!",
            "comment": "The wedding mandap was decorated beyond our expectations. Guests loved the space.",
            "images": ["https://example.com/mandap1.jpg"],
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["data"]["rating"], "5.0")
        self.assertEqual(resp.data["data"]["subcategory"], "mandap")
        self.assertEqual(resp.data["data"]["venueSpaceName"], "Grand Royal Mandap")
        self.assertTrue(resp.data["data"]["isVerifiedConsumer"])

        # Check provider rating updated
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.rating, 5.00)
        self.assertEqual(self.profile.reviews_count, 1)

    def test_duplicate_review_on_same_booking_rejected(self):
        self.client.force_authenticate(user=self.buyer)
        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        payload = {
            "bookingId": self.buyer_booking.booking_id,
            "rating": 5.0,
            "comment": "First review",
        }
        resp1 = self.client.post(url, payload, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)

        # Attempt second review for same booking
        resp2 = self.client.post(url, payload, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been reviewed", str(resp2.data))

    def test_all_eligible_roles_can_review(self):
        """Test OWNER, BUILDER, BUILDER_AGENT, and cross-hiring SERVICE_PROVIDER can all review."""
        from ServiceProvider.models import ServiceBooking, BookingStatus
        roles_and_users = [
            ("OWNER", self.owner),
            ("BUILDER", self.builder),
            ("BUILDER_AGENT", self.builder_agent),
            ("SERVICE_PROVIDER", self.partner_sp),
        ]
        for role_name, u in roles_and_users:
            b = ServiceBooking.objects.create(
                provider=self.profile,
                customer=u,
                service_type=f"{role_name} Service Request",
                customer_name=u.name,
                customer_mobile=u.mobile_number,
                status=BookingStatus.COMPLETED,
            )
            self.client.force_authenticate(user=u)
            url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
            resp = self.client.post(url, {
                "bookingId": b.booking_id,
                "rating": 4.5,
                "comment": f"Satisfactory service taken by {role_name}.",
            }, format="json")
            self.assertEqual(resp.status_code, status.HTTP_201_CREATED, f"Failed for {role_name}")
            self.assertEqual(resp.data["data"]["customerRole"], role_name)

    def test_public_reviews_list_and_subcategory_breakdown(self):
        from ServiceProvider.models import ServiceProviderReview
        # Create reviews in different subcategories
        ServiceProviderReview.objects.create(
            provider=self.profile,
            customer=self.buyer,
            booking=self.buyer_booking,
            category="venue_rental",
            subcategory="mandap",
            service_type="Mandap Booking",
            rating=5.0,
            comment="Excellent mandap setup!",
        )
        self.profile.recalculate_rating()

        url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)
        self.assertIn("summary", resp.data)
        self.assertEqual(resp.data["summary"]["averageRating"], 5.0)
        self.assertIn("mandap", resp.data["summary"]["subcategoryBreakdown"])
        self.assertEqual(resp.data["summary"]["subcategoryBreakdown"]["mandap"]["averageRating"], 5.0)

        # Test subcategory filter
        resp_filter = self.client.get(f"{url}?subcategory=mandap")
        self.assertEqual(resp_filter.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_filter.data["count"], 1)

        resp_filter_none = self.client.get(f"{url}?subcategory=banquet")
        self.assertEqual(resp_filter_none.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_filter_none.data["count"], 0)

    def test_customer_my_reviews_and_patch_update(self):
        from ServiceProvider.models import ServiceProviderReview
        rev = ServiceProviderReview.objects.create(
            provider=self.profile,
            customer=self.buyer,
            booking=self.buyer_booking,
            category="venue_rental",
            subcategory="mandap",
            rating=4.0,
            comment="Initial feedback",
        )
        self.profile.recalculate_rating()
        self.assertEqual(self.profile.rating, 4.00)

        self.client.force_authenticate(user=self.buyer)
        # 1. My reviews list
        my_url = reverse("sp-my-reviews")
        resp_my = self.client.get(my_url)
        self.assertEqual(resp_my.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_my.data["count"], 1)

        # 2. Patch update review
        detail_url = reverse("sp-review-detail", kwargs={"pk": rev.pk})
        resp_patch = self.client.patch(detail_url, {"rating": 5.0, "comment": "Upgraded to 5 stars!"}, format="json")
        self.assertEqual(resp_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_patch.data["data"]["rating"], "5.0")

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.rating, 5.00)

        # 3. Delete review and verify rating resets
        resp_del = self.client.delete(detail_url)
        self.assertEqual(resp_del.status_code, status.HTTP_200_OK)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.reviews_count, 0)

    def test_provider_reply_to_review(self):
        from ServiceProvider.models import ServiceProviderReview
        rev = ServiceProviderReview.objects.create(
            provider=self.profile,
            customer=self.buyer,
            booking=self.buyer_booking,
            category="venue_rental",
            subcategory="mandap",
            rating=5.0,
            comment="Loved it!",
        )

        reply_url = reverse("sp-review-reply", kwargs={"pk": rev.pk})
        # Unauthorized customer attempts to reply
        self.client.force_authenticate(user=self.owner)
        resp_fail = self.client.post(reply_url, {"reply": "Fake reply"}, format="json")
        self.assertEqual(resp_fail.status_code, status.HTTP_403_FORBIDDEN)

        # Provider owner replies
        self.client.force_authenticate(user=self.provider_user)
        resp_ok = self.client.post(reply_url, {"reply": "Thank you for choosing Shree Mandap!"}, format="json")
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)
        self.assertIn("Thank you for choosing Shree Mandap!", resp_ok.data["data"]["providerReply"])

    def test_admin_review_moderation(self):
        from ServiceProvider.models import ServiceProviderReview
        rev = ServiceProviderReview.objects.create(
            provider=self.profile,
            customer=self.buyer,
            booking=self.buyer_booking,
            category="venue_rental",
            subcategory="mandap",
            rating=1.0,
            comment="Inappropriate comment",
            is_approved=True,
        )
        self.profile.recalculate_rating()
        self.assertEqual(self.profile.reviews_count, 1)

        # Admin hides review
        self.client.force_authenticate(user=self.admin)
        mod_url = reverse("sp-admin-review-moderate", kwargs={"pk": rev.pk})
        resp = self.client.post(mod_url, {"is_approved": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertFalse(resp.data["data"]["isApproved"])

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.reviews_count, 0)
        self.assertEqual(float(self.profile.rating), 0.00)

    def test_customer_booking_completion_and_authorization(self):
        """Customers can mark booking complete to unlock review, but unauthorized users are blocked."""
        from ServiceProvider.models import ServiceBooking, BookingStatus

        # 1. Create a new booking for Anita Buyer
        booking = ServiceBooking.objects.create(
            provider=self.profile,
            customer=self.buyer,
            service_type="Mandap Decoration Package",
            customer_name="Anita Buyer",
            customer_mobile="9800000002",
            status=BookingStatus.CONFIRMED,
        )

        # 2. Unauthorized attacker attempts to complete the booking -> 403 Forbidden
        self.client.force_authenticate(user=self.owner)
        complete_url = reverse("sp-booking-complete", kwargs={"pk": booking.booking_id})
        resp_unauth = self.client.post(complete_url)
        self.assertEqual(resp_unauth.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Customer completes the booking -> 200 OK
        self.client.force_authenticate(user=self.buyer)
        resp_complete = self.client.post(complete_url)
        self.assertEqual(resp_complete.status_code, status.HTTP_200_OK)
        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.COMPLETED)

        # 4. Customer can now leave a review for this completed booking
        review_url = reverse("sp-provider-reviews", kwargs={"identifier": self.profile.id})
        resp_rev = self.client.post(review_url, {
            "bookingId": booking.booking_id,
            "rating": 5.0,
            "comment": "Work was completed flawlessly on time!",
        }, format="json")
        self.assertEqual(resp_rev.status_code, status.HTTP_201_CREATED)

    def test_provider_review_dispute_and_admin_uphold_dismiss(self):
        """Provider flags an unfair review, and Admin upholds or dismisses the dispute."""
        from ServiceProvider.models import ServiceProviderReview

        rev = ServiceProviderReview.objects.create(
            provider=self.profile,
            customer=self.buyer,
            booking=self.buyer_booking,
            category="venue_rental",
            subcategory="mandap",
            rating=1.0,
            comment="Suspected fake review by competitor.",
            is_approved=True,
        )
        self.profile.recalculate_rating()
        self.assertEqual(self.profile.reviews_count, 1)

        dispute_url = reverse("sp-review-dispute", kwargs={"pk": rev.pk})

        # 1. Customer or third-party cannot dispute review -> 403 Forbidden
        self.client.force_authenticate(user=self.buyer)
        resp_block = self.client.post(dispute_url, {
            "reason": "fake_customer",
            "details": "This reviewer never booked this service.",
        }, format="json")
        self.assertEqual(resp_block.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Provider owner disputes the review -> 200 OK
        self.client.force_authenticate(user=self.provider_user)
        resp_dispute = self.client.post(dispute_url, {
            "reason": "fake_customer",
            "details": "Client cancelled service and was not on site.",
        }, format="json")
        self.assertEqual(resp_dispute.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_dispute.data["data"]["isDisputed"])
        self.assertEqual(resp_dispute.data["data"]["disputeStatus"], "pending")

        # 3. Admin filters disputed reviews
        self.client.force_authenticate(user=self.admin)
        admin_list_url = reverse("sp-admin-reviews")
        resp_filter = self.client.get(f"{admin_list_url}?disputed=true")
        self.assertEqual(resp_filter.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_filter.data["count"], 1)

        # 4. Admin upholds the dispute -> Review is hidden and rating recalculated
        moderate_url = reverse("sp-admin-review-moderate", kwargs={"pk": rev.pk})
        resp_uphold = self.client.post(moderate_url, {"action": "uphold_dispute"}, format="json")
        self.assertEqual(resp_uphold.status_code, status.HTTP_200_OK)
        self.assertFalse(resp_uphold.data["data"]["isApproved"])
        self.assertEqual(resp_uphold.data["data"]["disputeStatus"], "upheld")

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.reviews_count, 0)
        self.assertEqual(float(self.profile.rating), 0.00)

        # 5. Admin can also dismiss a dispute
        resp_dismiss = self.client.post(moderate_url, {"action": "dismiss_dispute"}, format="json")
        self.assertEqual(resp_dismiss.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_dismiss.data["data"]["disputeStatus"], "dismissed")

    def test_review_30_day_edit_window_limit(self):
        """Reviews can only be edited within 30 days of posting."""
        from datetime import timedelta
        from django.utils import timezone
        from ServiceProvider.models import ServiceProviderReview

        rev = ServiceProviderReview.objects.create(
            provider=self.profile,
            customer=self.buyer,
            booking=self.buyer_booking,
            category="venue_rental",
            subcategory="mandap",
            rating=4.0,
            comment="Initial prompt review",
        )

        detail_url = reverse("sp-review-detail", kwargs={"pk": rev.pk})

        # 1. Edit within 30 days succeeds and sets is_edited / edited_at
        self.client.force_authenticate(user=self.buyer)
        resp_recent = self.client.patch(detail_url, {"comment": "Refined recent feedback"}, format="json")
        self.assertEqual(resp_recent.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_recent.data["data"]["isEdited"])
        self.assertIsNotNone(resp_recent.data["data"]["editedAt"])

        # 2. Backdate review creation to 35 days ago
        ServiceProviderReview.objects.filter(pk=rev.pk).update(
            created_at=timezone.now() - timedelta(days=35)
        )
        rev.refresh_from_db()

        # 3. Customer edit attempt after 30 days fails with 400
        resp_stale = self.client.patch(detail_url, {"comment": "Attempting edit after 35 days"}, format="json")
        self.assertEqual(resp_stale.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("30 days", str(resp_stale.data))

        # 4. Admin can still edit after 30 days
        self.client.force_authenticate(user=self.admin)
        resp_admin = self.client.patch(detail_url, {"comment": "Admin editorial update"}, format="json")
        self.assertEqual(resp_admin.status_code, status.HTTP_200_OK)

    def test_cold_start_and_bayesian_weighted_score(self):
        """Unreviewed providers have rating 0.00 and Bayesian weighted sorting works properly."""
        from ServiceProvider.models import ServiceProviderProfile, ServiceProviderReview

        # 1. New provider with 0 reviews
        unreviewed_profile = ServiceProviderProfile.objects.create(
            user=self.owner,
            business_name="Unreviewed Painting Services",
            owner_name="Rajesh Owner",
            phone="9800000003",
            city="Bhubaneswar",
            category="paint",
        )
        self.assertEqual(float(unreviewed_profile.rating), 0.00)
        self.assertEqual(unreviewed_profile.weighted_rating, 0.0)

        # 2. Add 1 review of 5.0 stars to self.profile
        # Formula: (1 / (1 + 3)) * 5.0 + (3 / (1 + 3)) * 4.0 = 0.25 * 5.0 + 0.75 * 4.0 = 1.25 + 3.0 = 4.25
        rev = ServiceProviderReview.objects.create(
            provider=self.profile,
            customer=self.buyer,
            booking=self.buyer_booking,
            category="venue_rental",
            subcategory="mandap",
            rating=5.0,
            comment="Perfection!",
        )
        self.profile.recalculate_rating()
        self.assertEqual(float(self.profile.rating), 5.00)
        self.assertEqual(self.profile.weighted_rating, 4.25)

        # 3. Public list sorting by recommended / highest
        public_url = reverse("public-sp-list")
        resp_sort = self.client.get(f"{public_url}?sort=recommended")
        self.assertEqual(resp_sort.status_code, status.HTTP_200_OK)
        self.assertTrue(len(resp_sort.data) >= 1)

    def test_automated_post_service_review_prompt_notification(self):
        """Completing a service booking automatically triggers an in-app review prompt notification to customer."""
        from LoginAccess.models import InAppNotification
        from ServiceProvider.models import ServiceBooking, BookingStatus

        # 1. Create a confirmed booking
        booking = ServiceBooking.objects.create(
            provider=self.profile,
            customer=self.buyer,
            service_type="Mandap Full Hall Booking",
            customer_name="Anita Buyer",
            customer_mobile="9800000002",
            status=BookingStatus.CONFIRMED,
        )

        initial_count = InAppNotification.objects.filter(recipient=self.buyer).count()

        # 2. Mark booking completed via endpoint
        self.client.force_authenticate(user=self.provider_user)
        complete_url = reverse("sp-booking-complete", kwargs={"pk": booking.booking_id})
        resp = self.client.post(complete_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # 3. Verify notification created
        new_count = InAppNotification.objects.filter(recipient=self.buyer).count()
        self.assertGreater(new_count, initial_count)
        prompt_notif = InAppNotification.objects.filter(
            recipient=self.buyer,
            title__icontains="How was your service",
        ).first()
        self.assertIsNotNone(prompt_notif)
        self.assertIn(booking.booking_id, prompt_notif.action_url)


class ServiceProviderAdvertiseTests(APITestCase):
    """
    Comprehensive tests for Service Provider 'Advertise with Us' promotional banner workflow:
    - Dual asset advertising (specific service listing vs. standalone branding)
    - Strict asset ownership authorization
    - Subscription quota pooling & decrementing
    - Role-specific post plans on payment page
    - Banner auto-scheduling, deep-linking, and CTA text
    - Banner lifecycle sync on service listing expiry
    - Role-based permission enforcement (IsServiceProvider)
    - Role-aware in-app notification routing
    """

    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus, PlanType, PlanRole
        from Listings.models import ListingLifecycleConfig
        ListingLifecycleConfig.objects.all().delete()
        ListingLifecycleConfig.objects.create(max_banner_slots=6, approval_validity_days=14)

        # 1. Service Provider user and profile
        self.sp_user = Admin.objects.create_user(
            name="Pooja Interior & Venues",
            email="pooja_sp@example.com",
            mobile_number="9876543210",
            password="SecurePassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
        )
        self.sp_profile = ServiceProviderProfile.objects.create(
            user=self.sp_user,
            business_name="Pooja Royal Events & Interiors",
            owner_name="Pooja Sharma",
            category="venue_rental",
            city="Bhubaneswar",
            address="Patia Square, Bhubaneswar",
            phone="9876543210",
            email="pooja_sp@example.com",
            is_active=True,
            is_verified=True,
        )

        # 2. Another Service Provider (for ownership tests)
        self.other_sp_user = Admin.objects.create_user(
            name="Other Contractor",
            email="other_sp@example.com",
            mobile_number="9876543211",
            password="SecurePassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
        )
        self.other_profile = ServiceProviderProfile.objects.create(
            user=self.other_sp_user,
            business_name="Other Civil Works",
            owner_name="Other Owner",
            category="civil",
            city="Cuttack",
            phone="9876543211",
            is_active=True,
        )
        self.other_listing = ProviderServiceListing.objects.create(
            user=self.other_sp_user,
            provider=self.other_profile,
            title="Other Provider Renovation Service",
            provider_type="civil",
            business_name="Other Civil Works",
            contact_person="Other Owner",
            phone="9876543211",
            city="Cuttack",
            status=ServiceListingStatus.ACTIVE,
        )

        # 3. Regular Owner user (for 403 checks)
        self.owner_user = Admin.objects.create_user(
            name="Regular Owner",
            email="owner_test@example.com",
            mobile_number="9876543212",
            password="SecurePassword123!",
            role=UserRoles.OWNER,
            is_active=True,
        )

        # 4. Platform Admin
        self.admin = Admin.objects.create_superuser(
            name="Platform Admin",
            email="admin_adv@example.com",
            mobile_number="9876543219",
            password="AdminPassword123!",
        )

        # 5. Service Listing for self.sp_user
        self.service_listing = ProviderServiceListing.objects.create(
            user=self.sp_user,
            provider=self.sp_profile,
            title="Pooja Royal Banquet Hall",
            provider_type="venue_rental",
            business_name="Pooja Royal Events & Interiors",
            contact_person="Pooja Sharma",
            phone="9876543210",
            city="Bhubaneswar",
            address="Patia, Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
        )

        # 6. Service Provider Subscription Plan
        self.sp_sub_plan = SubscriptionPlan.objects.create(
            name="SP Gold Growth Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            plan_type=PlanType.SUBSCRIPTION,
            price=2999,
            max_listings=5,
            duration_days=60,
            is_active=True,
        )

        # 7. Service Provider Post Plan (for pay-per-ad)
        self.sp_post_plan = SubscriptionPlan.objects.create(
            name="SP Premium Banner Post Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            plan_type=PlanType.POST_PLAN,
            price=999,
            duration_days=30,
            is_active=True,
        )

    def test_service_provider_submits_ad_with_linked_service_listing(self):
        """Service Provider can submit an ad request linking their own service listing."""
        self.client.force_authenticate(user=self.sp_user)
        url = reverse("sp-advertise-list-create")
        payload = {
            "serviceListingId": self.service_listing.listing_id,
            "publicationDate": str(datetime.date.today() + datetime.timedelta(days=2)),
            "description": "Exclusive wedding discount 20% off banquet bookings!",
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        req_data = resp.data.get("request") or resp.data
        self.assertIn("request_id", req_data)
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(req_data["title"], "Pooja Royal Banquet Hall")
        self.assertIsNotNone(req_data.get("service_listing"))
        self.assertEqual(req_data["service_listing"]["listing_id"], self.service_listing.listing_id)

    def test_service_provider_cannot_link_other_provider_service_listing(self):
        """Attempting to link another service provider's listing returns 400 Bad Request."""
        self.client.force_authenticate(user=self.sp_user)
        url = reverse("sp-advertise-list-create")
        payload = {
            "serviceListingId": self.other_listing.listing_id,
            "publicationDate": str(datetime.date.today() + datetime.timedelta(days=2)),
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("serviceListingId", resp.data)
        self.assertIn("Permission denied", str(resp.data["serviceListingId"]))

    def test_service_provider_submits_standalone_branding_ad(self):
        """Service Provider can submit a standalone branding ad without linking a specific listing."""
        self.client.force_authenticate(user=self.sp_user)
        url = reverse("sp-advertise-list-create")
        payload = {
            "publicationDate": str(datetime.date.today()),
            "description": "Leading interior design & event management studio in Odisha.",
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        req_data = resp.data.get("request") or resp.data
        self.assertIn("Pooja Royal Events & Interiors", req_data["title"])
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertIsNone(req_data.get("service_listing"))

    def test_service_provider_payment_page_shows_sp_plans_and_density(self):
        """Payment page returns active SERVICE_PROVIDER post plans and target date capacity density."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            title="Pooja Royal Banquet Promo",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            publication_date=datetime.date.today() + datetime.timedelta(days=1),
            submitter_name="Pooja Sharma",
            submitter_email="pooja_sp@example.com",
            approved_at=datetime.datetime.now(datetime.timezone.utc),
        )

        self.client.force_authenticate(user=self.sp_user)
        pay_page_url = reverse("sp-advertise-payment-page", kwargs={"request_id": req.request_id})
        resp = self.client.get(pay_page_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("available_plans", resp.data)
        plan_names = [p["name"] for p in resp.data["available_plans"]]
        self.assertIn(self.sp_post_plan.name, plan_names)
        self.assertIn("banner_capacity", resp.data)

    def test_service_provider_select_plan_with_quota_auto_publishes(self):
        """When Service Provider has active subscription quota, selecting plan auto-publishes without gateway payment."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Listings.models import PropertyRequest, PropertyRequestStatus
        UserSubscription.objects.create(
            user=self.sp_user,
            plan=self.sp_sub_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=datetime.datetime.now(datetime.timezone.utc),
            expires_at=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=60),
        )

        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            title="Pooja Royal Banquet Promo",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            publication_date=datetime.date.today(),
            submitter_name="Pooja Sharma",
            submitter_email="pooja_sp@example.com",
            approved_at=datetime.datetime.now(datetime.timezone.utc),
        )

        self.client.force_authenticate(user=self.sp_user)
        select_url = reverse("sp-advertise-select-plan", kwargs={"request_id": req.request_id})
        resp = self.client.post(select_url, {"plan_id": self.sp_post_plan.id}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data["is_covered"])
        self.assertEqual(resp.data["payment_status"], "paid")

        req.refresh_from_db()
        self.assertTrue(req.is_covered_by_subscription)
        self.assertEqual(req.payment_status, "paid")
        self.assertIsNotNone(req.banner_campaign)
        self.assertEqual(req.banner_campaign.queue_status, "ACTIVE")
        self.assertEqual(req.banner_campaign.cta_text, "View Hall")
        self.assertEqual(req.banner_campaign.target_url, f"/services/venues/{self.service_listing.listing_id}")

    def test_service_provider_payment_verification_auto_schedules_banner(self):
        """Gateway payment verification creates and schedules BannerCampaign with deep-link & CTA."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            plan=self.sp_post_plan,
            plan_name=self.sp_post_plan.name,
            plan_price=self.sp_post_plan.price,
            title="Pooja Royal Banquet Promo",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            publication_date=datetime.date.today(),
            submitter_name="Pooja Sharma",
            submitter_email="pooja_sp@example.com",
            approved_at=datetime.datetime.now(datetime.timezone.utc),
            amount_requested=self.sp_post_plan.price,
        )

        import hmac, hashlib
        from django.conf import settings
        order_id = "order_mock_sp_123"
        payment_id = "pay_mock_sp_456"
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "Cp2cMaMQbfpWpUt1nHWHTt4v"
        signature = hmac.new(key_secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

        self.client.force_authenticate(user=self.sp_user)
        verify_url = reverse("sp-advertise-verify-payment", kwargs={"request_id": req.request_id})
        resp = self.client.post(
            verify_url,
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.payment_status, "paid")
        self.assertIsNotNone(req.banner_campaign)
        self.assertEqual(req.banner_campaign.cta_text, "View Hall")
        self.assertEqual(req.banner_campaign.target_url, f"/services/venues/{self.service_listing.listing_id}")

    def test_service_provider_listing_expiry_pauses_banner(self):
        """When a linked service listing expires, its active BannerCampaign is automatically paused."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlan, BannerQueueStatus
        banner = BannerCampaign.objects.create(
            user=self.sp_user,
            title="Pooja Venue Promo Banner",
            target_city="Bhubaneswar",
            target_locality="Patia",
            target_url=f"/services/venues/{self.service_listing.listing_id}",
            cta_text="View Hall",
            banner_plan=BannerPlan.BASIC,
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            start_date=datetime.date.today(),
            end_date=datetime.date.today() + datetime.timedelta(days=30),
        )
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            banner_campaign=banner,
            title="Pooja Venue Promo Banner",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
        )

        # Listing expires
        self.service_listing.status = ServiceListingStatus.EXPIRED
        self.service_listing.save()

        banner.refresh_from_db()
        self.assertEqual(banner.queue_status, BannerQueueStatus.PAUSED)
        self.assertFalse(banner.is_active)

        # Listing reactivated
        self.service_listing.status = ServiceListingStatus.ACTIVE
        self.service_listing.save()

        banner.refresh_from_db()
        self.assertEqual(banner.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(banner.is_active)

    def test_service_provider_advertise_permission_denies_unauthorized_roles(self):
        """Users without SERVICE_PROVIDER role are denied access to /api/service-providers/advertise/ with 403."""
        self.client.force_authenticate(user=self.owner_user)
        url = reverse("sp-advertise-list-create")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("Permission denied", resp.data.get("detail", ""))

    def test_service_provider_ad_approval_notification_routes_to_sp_portal(self):
        """When admin approves a service provider's ad, the in-app notification routes to /service-providers/advertise/."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from LoginAccess.models import InAppNotification
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            title="Pooja Banquet Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.PENDING,
            publication_date=datetime.date.today(),
            submitter_name="Pooja Sharma",
            submitter_email="pooja_sp@example.com",
        )

        self.client.force_authenticate(user=self.admin)
        status_url = reverse("admin-property-request-status", kwargs={"request_id": req.request_id})
        resp = self.client.post(status_url, {"action": "APPROVE"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        notif = InAppNotification.objects.filter(recipient=self.sp_user, action_url__icontains=req.request_id).first()
        self.assertIsNotNone(notif)
        self.assertEqual(notif.action_url, f"/service-providers/advertise/{req.request_id}/payment")

    def test_expired_service_listing_excluded_from_quota(self):
        """Past-due service listings (expires_at <= now) do not consume quota in get_service_provider_remaining_slots."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Subscriptions.services import get_service_provider_remaining_slots
        from django.utils import timezone

        sub = UserSubscription.objects.create(
            user=self.sp_user,
            plan=self.sp_sub_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now() - datetime.timedelta(days=10),
            expires_at=timezone.now() + datetime.timedelta(days=50),
        )

        # Active listing with past expires_at
        self.service_listing.status = ServiceListingStatus.ACTIVE
        self.service_listing.expires_at = timezone.now() - datetime.timedelta(days=1)
        self.service_listing.save()

        slot_info = get_service_provider_remaining_slots(self.sp_user)
        self.assertEqual(slot_info["used_listings"], 0)
        self.assertEqual(slot_info["slots_remaining"], 5)
        self.assertTrue(slot_info["has_quota"])

        # Check DB auto-transitioned to EXPIRED
        self.service_listing.refresh_from_db()
        self.assertEqual(self.service_listing.status, ServiceListingStatus.EXPIRED)

    def test_service_listing_deletion_pauses_banner(self):
        """Deleting a ProviderServiceListing pauses linked active BannerCampaign via pre_delete."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlan, BannerQueueStatus

        banner = BannerCampaign.objects.create(
            user=self.sp_user,
            title="Pooja Deletion Test Banner",
            target_city="Bhubaneswar",
            target_locality="Patia",
            target_url=f"/services/venues/{self.service_listing.listing_id}",
            cta_text="View Hall",
            banner_plan=BannerPlan.BASIC,
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            start_date=datetime.date.today(),
            end_date=datetime.date.today() + datetime.timedelta(days=30),
        )
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            banner_campaign=banner,
            title="Pooja Deletion Test Banner",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
        )

        # Delete the service listing
        self.service_listing.delete()

        banner.refresh_from_db()
        self.assertEqual(banner.queue_status, BannerQueueStatus.PAUSED)
        self.assertFalse(banner.is_active)

    def test_service_provider_profile_deactivation_pauses_banners(self):
        """Deactivating a ServiceProviderProfile automatically pauses all active promotional banners for that provider."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlan, BannerQueueStatus

        banner = BannerCampaign.objects.create(
            user=self.sp_user,
            title="Firm Branding Banner",
            target_city="Bhubaneswar",
            target_locality="Patia",
            target_url=f"/services/providers/{self.sp_profile.id}",
            cta_text="View Profile",
            banner_plan=BannerPlan.BASIC,
            duration_days=30,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            start_date=datetime.date.today(),
            end_date=datetime.date.today() + datetime.timedelta(days=30),
        )
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            banner_campaign=banner,
            title="Firm Branding Banner",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            is_banner_posted=True,
        )

        # Deactivate provider profile
        self.sp_profile.is_active = False
        self.sp_profile.save()

        banner.refresh_from_db()
        self.assertEqual(banner.queue_status, BannerQueueStatus.PAUSED)
        self.assertFalse(banner.is_active)

        # Re-activate provider profile
        self.sp_profile.is_active = True
        self.sp_profile.save()

        banner.refresh_from_db()
        self.assertEqual(banner.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(banner.is_active)

    def test_subscription_slot_warning_routes_service_provider(self):
        """Celery cron task warns expiring Service Provider subscriptions with accurate unused slots and /service-providers/advertise/ URL."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification
        from django.utils import timezone

        sub = UserSubscription.objects.create(
            user=self.sp_user,
            plan=self.sp_sub_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now() - datetime.timedelta(days=23),
            expires_at=timezone.now() + datetime.timedelta(days=7),
        )

        stats = check_expiring_listings_and_notify_task()
        self.assertGreaterEqual(stats.get("slot_warnings_sent", 0), 1)

        notif = InAppNotification.objects.filter(recipient=self.sp_user, action_url="/service-providers/advertise/").first()
        self.assertIsNotNone(notif)
        self.assertIn("Unused Service Listing Credits", notif.title)
        self.assertEqual(notif.action_url, "/service-providers/advertise/")

    def test_service_provider_deep_link_slug_lowercase(self):
        """Banner auto-scheduling generates lowercase URL slug for uppercase service categories."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from Listings.views import auto_schedule_banner_campaign

        self.service_listing.provider_type = "ARCHITECT"
        self.service_listing.save()

        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            title="Architect Promo Banner",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            publication_date=datetime.date.today(),
        )

        banner = auto_schedule_banner_campaign(req)
        self.assertIsNotNone(banner)
        self.assertEqual(banner.target_url, f"/services/architect/{self.service_listing.listing_id}")
        self.assertEqual(banner.cta_text, "Book Service")

    def test_service_provider_submits_ad_with_upfront_plan_selection(self):
        """Service Provider selects an upfront ad plan during initial submission."""
        self.client.force_authenticate(user=self.sp_user)
        payload = {
            "title": "Luxury Banquet Hall Mega Promo",
            "post_type": "Service Promo",
            "serviceListingId": self.service_listing.listing_id,
            "planId": self.sp_post_plan.id,
            "city": "Bhubaneswar",
            "locality": "Patia",
            "publication_date": str(datetime.date.today() + datetime.timedelta(days=2)),
            "duration_days": 30,
        }
        res = self.client.post("/api/service-providers/advertise/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.data.get("data") or res.data.get("request") or res.data
        self.assertEqual(data.get("plan_id") or data.get("plan"), self.sp_post_plan.id)
        self.assertEqual(data.get("plan_name"), self.sp_post_plan.name)
        self.assertEqual(float(data.get("plan_price")), float(self.sp_post_plan.price))

    def test_admin_approves_sp_ad_with_price_override_and_locked_payment_page(self):
        """Admin approves ad with override_price discount; payment page locks plan and shows discount."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            plan=self.sp_post_plan,
            plan_name=self.sp_post_plan.name,
            plan_price=self.sp_post_plan.price,
            title="Pooja Royal Banquet Special",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.PENDING,
            publication_date=datetime.date.today(),
        )

        self.client.force_authenticate(user=self.admin)
        patch_res = self.client.patch(
            f"/api/listings/admin/property-requests/{req.request_id}/status/",
            {
                "status": "approved",
                "override_price": 599.00,
                "override_reason": "Festival season special discount",
            },
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)

        # Provider views payment page
        self.client.force_authenticate(user=self.sp_user)
        pay_res = self.client.get(f"/api/service-providers/advertise/{req.request_id}/payment-page/")
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK)
        pay_data = pay_res.data
        self.assertFalse(pay_data["can_change_plan"])
        self.assertTrue(pay_data["has_override"])
        self.assertEqual(float(pay_data["amount_due"]), 599.00)
        self.assertEqual(float(pay_data["original_plan"]["price"]), 999.00)

        # Verify /pay/ alias returns identical payload
        pay_alias_res = self.client.get(f"/api/service-providers/advertise/{req.request_id}/pay/")
        self.assertEqual(pay_alias_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pay_alias_res.data["amount_due"], pay_data["amount_due"])

    def test_service_provider_ad_staging_edit_request_lifecycle_and_reset_quota(self):
        """Comprehensive test for post-approval zero-downtime edit request, self-cancel, admin review, and reset quota."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        camp = BannerCampaign.objects.create(
            user=self.sp_user,
            title="Live Service Banner",
            target_city="Bhubaneswar",
            target_locality="Patia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=datetime.date.today(),
            end_date=datetime.date.today() + datetime.timedelta(days=30),
        )
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            plan=self.sp_post_plan,
            plan_name=self.sp_post_plan.name,
            plan_price=self.sp_post_plan.price,
            title="Live Service Banner",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            locked_for_edit=True,
            banner_campaign=camp,
            publication_date=datetime.date.today(),
        )

        self.client.force_authenticate(user=self.sp_user)

        # 1. Direct edit is rejected on approved ad
        patch_res = self.client.patch(
            f"/api/service-providers/advertise/{req.request_id}/",
            {"title": "Attempt Direct Edit"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Check edit-request eligibility
        elig_res = self.client.get(f"/api/service-providers/advertise/{req.request_id}/edit-request/")
        self.assertEqual(elig_res.status_code, status.HTTP_200_OK)
        self.assertTrue(elig_res.data["can_submit_edit_request"])

        # 3. Submit proposed edit
        post_edit_res = self.client.post(
            f"/api/service-providers/advertise/{req.request_id}/edit-request/",
            {
                "proposed_changes": {
                    "title": "Pooja Royal — Winter Wedding Hall Promo",
                    "description": "Updated booking terms with bridal suite included.",
                },
                "owner_notes": "Added bridal suite details",
            },
            format="json",
        )
        self.assertEqual(post_edit_res.status_code, status.HTTP_201_CREATED)
        edit_change_id = post_edit_res.data["edit_request"]["change_id"]

        # 4. Zero downtime check: Live banner remains unchanged
        camp.refresh_from_db()
        self.assertEqual(camp.title, "Live Service Banner")

        # 5. Second edit request is blocked by single-request quota
        dup_res = self.client.post(
            f"/api/service-providers/advertise/{req.request_id}/edit-request/",
            {"proposed_changes": {"title": "Second Edit"}},
            format="json",
        )
        self.assertEqual(dup_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 6. Provider cancels pending edit request -> quota restored
        cancel_res = self.client.post(
            f"/api/service-providers/advertise/{req.request_id}/edit-request/cancel/"
        )
        self.assertEqual(cancel_res.status_code, status.HTTP_200_OK)
        self.assertTrue(cancel_res.data["can_submit_edit_request"])

        # 7. Provider resubmits edit request
        resubmit_res = self.client.post(
            f"/api/service-providers/advertise/{req.request_id}/edit-request/",
            {
                "proposed_changes": {
                    "title": "Pooja Royal — Final Festive Offer",
                    "description": "Updated banquet package.",
                },
            },
            format="json",
        )
        self.assertEqual(resubmit_res.status_code, status.HTTP_201_CREATED)
        final_change_id = resubmit_res.data["edit_request"]["change_id"]

        # 8. Admin approves the edit request -> changes merge & banner updates dynamically
        self.client.force_authenticate(user=self.admin)
        action_res = self.client.post(
            f"/api/listings/admin/edit-requests/{final_change_id}/action/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(action_res.status_code, status.HTTP_200_OK)

        req.refresh_from_db()
        camp.refresh_from_db()
        self.assertEqual(req.title, "Pooja Royal — Final Festive Offer")
        self.assertEqual(camp.title, "Pooja Royal — Final Festive Offer")

        # 9. Provider is blocked from submitting another edit request (finalized quota)
        self.client.force_authenticate(user=self.sp_user)
        after_app_res = self.client.post(
            f"/api/service-providers/advertise/{req.request_id}/edit-request/",
            {"proposed_changes": {"title": "Another Attempt"}},
            format="json",
        )
        self.assertEqual(after_app_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 10. Admin resets the quota -> provider can submit again!
        self.client.force_authenticate(user=self.admin)
        reset_res = self.client.post(
            f"/api/listings/admin/edit-requests/{final_change_id}/action/",
            {"action": "RESET_QUOTA", "reason": "Customer service quota reset"},
            format="json",
        )
        self.assertEqual(reset_res.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.sp_user)
        can_res = self.client.get(f"/api/service-providers/advertise/{req.request_id}/edit-request/")
        self.assertTrue(can_res.data["can_submit_edit_request"])

    def test_service_provider_ad_media_upload(self):
        """Service Provider uploads creative media files for advertisement."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            title="Media Upload Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.PENDING,
            publication_date=datetime.date.today(),
        )

        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile

        img_io = BytesIO()
        image = Image.new("RGB", (600, 400), color="blue")
        image.save(img_io, format="JPEG")
        img_file = SimpleUploadedFile("ad_banner.jpg", img_io.getvalue(), content_type="image/jpeg")

        self.client.force_authenticate(user=self.sp_user)
        media_res = self.client.post(
            f"/api/service-providers/advertise/{req.request_id}/media/",
            {"file": img_file, "file_type": "image"},
            format="multipart",
        )
        self.assertEqual(media_res.status_code, status.HTTP_200_OK)
        self.assertTrue(media_res.data.get("success", False))

    def test_service_provider_singular_route_alias_parity(self):
        """Singular `/api/service-provider/advertise/...` route works identically to plural."""
        self.client.force_authenticate(user=self.sp_user)
        res_plural = self.client.get("/api/service-providers/advertise/plans/")
        res_singular = self.client.get("/api/service-provider/advertise/plans/")
        self.assertEqual(res_plural.status_code, status.HTTP_200_OK)
        self.assertEqual(res_singular.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_plural.data), len(res_singular.data))

    def test_service_provider_cannot_advertise_inactive_or_unapproved_listing(self):
        """Reject linking service listing if it is not active/approved or is_active=False."""
        self.service_listing.status = ServiceListingStatus.REJECTED
        self.service_listing.save()

        self.client.force_authenticate(user=self.sp_user)
        payload = {
            "title": "Rejected Listing Ad Attempt",
            "serviceListingId": self.service_listing.listing_id,
            "city": "Bhubaneswar",
            "locality": "Patia",
        }
        res = self.client.post("/api/service-providers/advertise/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("serviceListingId", res.data)
        self.assertIn("must be active or approved", str(res.data["serviceListingId"]))

    def test_service_provider_edit_request_notification_resolves_sp_url(self):
        """Verify edit request notification payload resolves to /service-providers/advertise/."""
        from Listings.models import PropertyRequest, PropertyRequestStatus, ListingEditRequest, EditRequestTargetType, EditRequestStatus
        from Listings.notifications.payloads import build_edit_request_submitted_payload

        req = PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            title="Notification URL Test Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
        )
        edit_req = ListingEditRequest.objects.create(
            target_type=EditRequestTargetType.ADVERTISEMENT,
            property_request=req,
            user=self.sp_user,
            status=EditRequestStatus.PENDING,
            proposed_changes={"title": "Updated Title"},
        )
        payload = build_edit_request_submitted_payload(edit_req)
        self.assertEqual(payload["owner_view_url"], f"/service-providers/advertise/{req.request_id}")

    def test_service_listing_inactivity_pauses_banner_and_dispatches_alert(self):
        """Deactivating service listing pauses banner and dispatches in-app pause alert."""
        from Listings.models import PropertyRequest, PropertyRequestStatus
        from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
        from LoginAccess.models import InAppNotification

        camp = BannerCampaign.objects.create(
            user=self.sp_user,
            title="Auto Pause Test Banner",
            target_city="Bhubaneswar",
            target_locality="Patia",
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            start_date=datetime.date.today(),
            end_date=datetime.date.today() + datetime.timedelta(days=30),
        )
        PropertyRequest.objects.create(
            user=self.sp_user,
            service_listing=self.service_listing,
            title="Auto Pause Test Ad",
            city="Bhubaneswar",
            locality="Patia",
            status=PropertyRequestStatus.APPROVED,
            payment_status="paid",
            banner_campaign=camp,
        )

        InAppNotification.objects.filter(recipient=self.sp_user).delete()

        # Self-service toggle inactive
        self.service_listing.is_active = False
        self.service_listing.status = ServiceListingStatus.INACTIVE
        self.service_listing.save()

        camp.refresh_from_db()
        self.assertEqual(camp.queue_status, BannerQueueStatus.PAUSED)
        self.assertFalse(camp.is_active)

        # Check in-app alert was dispatched
        alert = InAppNotification.objects.filter(recipient=self.sp_user, title__icontains="Ad Campaign Paused").first()
        self.assertIsNotNone(alert)
        self.assertIn("/service-providers/advertise/", alert.action_url)

        # Reactivate listing
        self.service_listing.is_active = True
        self.service_listing.status = ServiceListingStatus.ACTIVE
        self.service_listing.save()

        camp.refresh_from_db()
        self.assertEqual(camp.queue_status, BannerQueueStatus.ACTIVE)
        self.assertTrue(camp.is_active)

        resume_alert = InAppNotification.objects.filter(recipient=self.sp_user, title__icontains="Ad Campaign Resumed").first()
        self.assertIsNotNone(resume_alert)


class VenueListingWorkflowTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        self.provider_user = Admin.objects.create_user(
            name="Venue Owner",
            email="venueowner@example.com",
            mobile_number="9876543210",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            category="venue_rental",
            business_name="Grand Heritage Palace",
            owner_name="Heritage Host",
            phone="9876543210",
            city="Bhubaneswar",
            is_active=True,
        )
        self.admin_user = Admin.objects.create_superuser(
            name="Super Admin",
            email="admin_venue@example.com",
            mobile_number="9876543219",
            password="SuperPassword123!",
        )
        self.sp_plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="venue_rental",
            name="SP Venue Premium Plan",
            price=2999.00,
            duration_days=60,
            max_listings=5,
            is_active=True,
        )
        self.sp_single_plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="venue_rental",
            name="SP Venue Single Plan",
            price=999.00,
            duration_days=30,
            max_listings=1,
            is_active=True,
        )

    def test_venue_unified_submission_with_self_pricing(self):
        """Service provider submits all venue details, tier, hall prices, capacities and food prices at once."""
        self.client.force_authenticate(user=self.provider_user)
        payload = {
            "title": "Grand Heritage Palace Mandap & Lawns",
            "provider_type": "venue_rental",
            "venue_tier": "luxury",
            "business_name": "Grand Heritage Palace",
            "contact_person": "Heritage Host",
            "phone": "9876543210",
            "city": "Bhubaneswar",
            "state": "Odisha",
            "address": "Jaydev Vihar",
            "pincode": "751013",
            "description": "5-star luxury heritage venue for royal weddings",
            "price_per_plate_veg": "650.00",
            "price_per_plate_non_veg": "900.00",
            "advance_booking_percentage": "25.00",
            "amenities": ["Air Conditioning", "Valet Parking", "In-house Catering", "Bridal Suites", "Power Backup"],
            "cancellation_policy": "Full refund if cancelled 30 days prior to event.",
            "guest_capacity_min": 150,
            "guest_capacity_max": 1200,
            "spaces": [
                {
                    "name": "Royal Ballroom",
                    "space_type": "banquet",
                    "area_sqft": 6000,
                    "price": 125000.00,
                    "time_slot": "morning",
                    "guest_capacity_min": 200,
                    "guest_capacity_max": 800,
                },
                {
                    "name": "Heritage Emerald Lawn",
                    "space_type": "lawn",
                    "area_sqft": 10000,
                    "price": 250000.00,
                    "time_slot": "evening",
                    "guest_capacity_min": 300,
                    "guest_capacity_max": 1200,
                },
            ],
        }
        resp = self.client.post(reverse("sp-listing-list-create"), payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data["data"]
        self.assertEqual(data["status"], "pending_approval")
        self.assertFalse(data["is_active"])
        self.assertFalse(data["is_live"])
        self.assertEqual(float(data["advance_booking_percentage"]), 25.00)
        self.assertEqual(len(data["amenities"]), 5)
        self.assertEqual(len(data["spaces"]), 2)

        # Check provider's customer-facing hall prices
        ballroom = next(s for s in data["spaces"] if s["name"] == "Royal Ballroom")
        self.assertEqual(float(ballroom["price"]), 125000.00)
        lawn = next(s for s in data["spaces"] if s["name"] == "Heritage Emerald Lawn")
        self.assertEqual(float(lawn["price"]), 250000.00)

    def test_admin_moderation_approved_needs_revision_and_rejected(self):
        """Admin can issue approved, needs_revision, or rejected decisions on pending venue listing."""
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Heritage Banquet",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Heritage Banquet",
            contact_person="Heritage Host",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
        )

        self.client.force_authenticate(user=self.admin_user)
        # 1. Admin issues needs_revision
        rev_url = reverse("admin-sp-listing-approval", kwargs={"identifier": listing.listing_id})
        resp = self.client.post(rev_url, {
            "action": "needs_revision",
            "admin_feedback": ["Please update fire safety compliance", "Specify exact parking slot capacity"],
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.NEEDS_REVISION)
        self.assertFalse(listing.is_active)
        self.assertEqual(len(listing.admin_feedback), 2)

        # 2. Provider resubmits after correction
        self.client.force_authenticate(user=self.provider_user)
        resubmit_url = reverse("sp-listing-resubmit", kwargs={"identifier": listing.listing_id})
        resp = self.client.post(resubmit_url, {
            "description": "Updated fire safety certified 5-star venue with 150 parking slots",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.PENDING_APPROVAL)
        self.assertIsNotNone(listing.resubmitted_at)

        # 3. Admin approves
        self.client.force_authenticate(user=self.admin_user)
        resp = self.client.post(rev_url, {"action": "approve"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.APPROVED)
        self.assertIsNotNone(listing.approved_at)
        self.assertFalse(listing.is_active)  # Waiting for plan activation

        # 4. Admin rejection path
        listing.status = ServiceListingStatus.PENDING_APPROVAL
        listing.save()
        resp = self.client.post(rev_url, {
            "action": "reject",
            "rejection_reason": "Incomplete legal title deed documents provided.",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.REJECTED)
        self.assertIn("Incomplete legal title", listing.rejection_reason)

    def test_post_approval_plan_activation_with_quota(self):
        """Approved listing activates instantly at Rs 0 when provider has active subscription quota."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        active_sub = UserSubscription.objects.create(
            user=self.provider_user,
            plan=self.sp_plan,
            status=SubscriptionStatus.ACTIVE,
        )
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Heritage Banquet Approved",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Heritage Banquet",
            contact_person="Heritage Host",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            approved_at=datetime.datetime.now(datetime.timezone.utc),
        )

        self.client.force_authenticate(user=self.provider_user)
        act_url = reverse("sp-listing-activate-plan", kwargs={"identifier": listing.listing_id})
        resp = self.client.post(act_url, {"use_quota": True}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "published")
        self.assertTrue(resp.data.get("activated_via_quota"))

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertTrue(listing.is_live)
        self.assertEqual(listing.payment_status, "quota_assigned")
        self.assertIsNotNone(listing.expires_at)

    def test_post_approval_plan_activation_paid_and_verify(self):
        """Approved listing generates Razorpay order for paid plan and activates upon verification."""
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Heritage Banquet Approved Paid",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Heritage Banquet",
            contact_person="Heritage Host",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            approved_at=datetime.datetime.now(datetime.timezone.utc),
        )

        self.client.force_authenticate(user=self.provider_user)
        act_url = reverse("sp-listing-activate-plan", kwargs={"identifier": listing.listing_id})
        # 1. Initiate paid plan activation
        resp = self.client.post(act_url, {"plan_id": self.sp_single_plan.id, "use_quota": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "payment_required")
        rz_order_id = resp.data["razorpay_order_id"]
        self.assertIsNotNone(rz_order_id)

        # 2. Verify payment
        verify_url = reverse("sp-listing-verify-plan-payment", kwargs={"identifier": listing.listing_id})
        v_resp = self.client.post(verify_url, {
            "razorpay_payment_id": "pay_test_srv_123",
            "razorpay_order_id": rz_order_id,
            "razorpay_signature": "mock_sig_valid",
        }, format="json")
        self.assertEqual(v_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(v_resp.data["status"], "published")

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertTrue(listing.is_live)
        self.assertEqual(listing.payment_status, "paid")
        self.assertIsNotNone(listing.expires_at)

    def test_venue_listing_renewal_7_day_window_and_quota(self):
        """Listing renewal is gated to 7 days before expiry; renews via subscription quota when available."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        now = datetime.datetime.now(datetime.timezone.utc)
        active_sub = UserSubscription.objects.create(
            user=self.provider_user,
            plan=self.sp_plan,
            status=SubscriptionStatus.ACTIVE,
        )
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Heritage Banquet Renewal",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Heritage Banquet",
            contact_person="Heritage Host",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now + datetime.timedelta(days=20),  # > 7 days remaining
        )

        self.client.force_authenticate(user=self.provider_user)
        renew_url = reverse("sp-listing-renew", kwargs={"identifier": listing.listing_id})
        # 1. Cannot renew 20 days early
        resp = self.client.post(renew_url, {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(resp.data.get("can_renew", True))

        # 2. Set expiry within 7 days -> renewal succeeds via quota
        listing.expires_at = now + datetime.timedelta(days=3)
        listing.save(update_fields=["expires_at"])
        resp2 = self.client.post(renew_url, {"use_quota": True}, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertTrue(resp2.data.get("renewed_via_quota"))

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.renewal_count, 1)
        self.assertGreater(listing.expires_at, now + datetime.timedelta(days=50))

    def test_venue_listing_paid_renewal(self):
        """Expired listing renews via dynamic single plan payment and verify-renewal-payment."""
        now = datetime.datetime.now(datetime.timezone.utc)
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Heritage Banquet Expired Paid",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Heritage Banquet",
            contact_person="Heritage Host",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.EXPIRED,
            is_active=False,
            expires_at=now - datetime.timedelta(days=1),
        )

        self.client.force_authenticate(user=self.provider_user)
        renew_url = reverse("sp-listing-renew", kwargs={"identifier": listing.listing_id})
        resp = self.client.post(renew_url, {"plan_id": self.sp_single_plan.id, "use_quota": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "payment_required")
        rz_order_id = resp.data["razorpay_order_id"]

        v_url = reverse("sp-listing-verify-renewal-payment", kwargs={"identifier": listing.listing_id})
        v_resp = self.client.post(v_url, {
            "razorpay_payment_id": "pay_test_rnw_456",
            "razorpay_order_id": rz_order_id,
            "razorpay_signature": "mock_sig_valid",
            "plan_id": self.sp_single_plan.id,
        }, format="json")
        self.assertEqual(v_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(v_resp.data["status"], "renewed")

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.renewal_count, 1)
        self.assertGreater(listing.expires_at, now)

    def test_celery_task_deactivates_expired_service_listings_and_sends_reminders(self):
        """check_expiring_listings_and_notify_task deactivates expired listings and sends renewal reminders."""
        from Listings.tasks import check_expiring_listings_and_notify_task
        from LoginAccess.models import InAppNotification
        now = datetime.datetime.now(datetime.timezone.utc)

        # 1. Expired listing
        expired_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Expired Palace Venue",
            provider_type="venue_rental",
            venue_tier="budget",
            business_name="Expired Palace",
            contact_person="Heritage Host",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now - datetime.timedelta(hours=2),
        )

        # 2. Listing expiring in 3 days (within dynamic alert window)
        reminder_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Expiring Soon Palace Venue",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Expiring Soon Palace",
            contact_person="Heritage Host",
            phone="9876543210",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now + datetime.timedelta(days=3),
        )

        stats = check_expiring_listings_and_notify_task()

        expired_listing.refresh_from_db()
        self.assertEqual(expired_listing.status, ServiceListingStatus.EXPIRED)
        self.assertFalse(expired_listing.is_active)
        self.assertGreaterEqual(stats.get("expired_service_listings_deactivated", 0), 1)

        reminder_listing.refresh_from_db()
        self.assertEqual(reminder_listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(reminder_listing.is_active)
        self.assertGreaterEqual(stats.get("service_renewal_reminders_sent", 0), 1)

        # InAppNotification was dispatched
        exp_notif = InAppNotification.objects.filter(
            recipient=self.provider_user,
            action_url=f"/services/dashboard/listings/{expired_listing.listing_id}/renew",
        ).first()
        self.assertIsNotNone(exp_notif)
        self.assertIn("Service Listing Expired", exp_notif.title)

    def test_approved_and_active_listings_are_locked_from_edits(self):
        """Once approved or active, providers cannot modify listing fields or spaces; admin can."""
        from django.utils import timezone
        # 1. Approved listing
        approved_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Approved Locked Venue",
            provider_type="venue_rental",
            venue_tier="luxury",
            business_name="Approved Locked Palace",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            is_active=False,
            approved_at=timezone.now(),
        )

        detail_url = reverse("sp-listing-detail", kwargs={"identifier": approved_listing.listing_id})

        # Provider attempt to edit approved listing
        self.client.force_authenticate(user=self.provider_user)
        resp = self.client.patch(detail_url, {"title": "Modified Title By Provider"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(resp.data.get("code"), "LOCKED_AFTER_APPROVAL")

        # Admin attempt to edit approved listing
        self.client.force_authenticate(user=self.admin_user)
        admin_resp = self.client.patch(detail_url, {"title": "Approved Title Modified By Admin"}, format="json")
        self.assertEqual(admin_resp.status_code, status.HTTP_200_OK)
        approved_listing.refresh_from_db()
        self.assertEqual(approved_listing.title, "Approved Title Modified By Admin")

        # 2. Active listing
        approved_listing.status = ServiceListingStatus.ACTIVE
        approved_listing.is_active = True
        approved_listing.save()

        self.client.force_authenticate(user=self.provider_user)
        active_edit_resp = self.client.patch(detail_url, {"title": "Active Title By Provider"}, format="json")
        self.assertEqual(active_edit_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(active_edit_resp.data.get("code"), "LOCKED_AFTER_APPROVAL")

    def test_patch_with_resubmit_action_transitions_needs_revision_to_pending(self):
        """Provider can call PATCH with action='resubmit' to transition needs_revision listing to pending_approval."""
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Needs Revision Palace",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Needs Revision Palace",
            city="Bhubaneswar",
            status=ServiceListingStatus.NEEDS_REVISION,
            admin_feedback="Please adjust prices.",
            is_active=False,
        )

        self.client.force_authenticate(user=self.provider_user)
        detail_url = reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id})
        resp = self.client.patch(detail_url, {
            "title": "Needs Revision Palace - Updated",
            "action": "resubmit",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.PENDING_APPROVAL)
        self.assertEqual(listing.admin_feedback, "")
        self.assertIsNotNone(listing.resubmitted_at)

    def test_expired_approval_auto_lapse_and_resubmit(self):
        """Unpaid approved listing older than 14 days lapses to needs_revision via Celery task and allows resubmit."""
        from django.utils import timezone
        from Listings.tasks import check_expiring_listings_and_notify_task
        old_approved = timezone.now() - datetime.timedelta(days=15)
        lapsed_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Lapsed Approval Venue",
            provider_type="venue_rental",
            venue_tier="luxury",
            business_name="Lapsed Palace",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            is_active=False,
            approved_at=old_approved,
        )

        stats = check_expiring_listings_and_notify_task()
        lapsed_listing.refresh_from_db()
        self.assertEqual(lapsed_listing.status, ServiceListingStatus.NEEDS_REVISION)
        self.assertIn("expired without plan activation", lapsed_listing.admin_feedback)
        self.assertGreaterEqual(stats.get("service_listings_approval_lapsed", 0), 1)

        # Provider resubmits
        self.client.force_authenticate(user=self.provider_user)
        resubmit_url = reverse("sp-listing-resubmit", kwargs={"identifier": lapsed_listing.listing_id})
        r_resp = self.client.post(resubmit_url, {"description": "Updated after lapse"}, format="json")
        self.assertEqual(r_resp.status_code, status.HTTP_200_OK)
        lapsed_listing.refresh_from_db()
        self.assertEqual(lapsed_listing.status, ServiceListingStatus.PENDING_APPROVAL)

    def test_razorpay_webhook_activates_and_renews_service_listing(self):
        """Asynchronous Razorpay webhook captures plan activation and renewal for service listings."""
        import hmac
        import hashlib
        import json
        from django.conf import settings
        from django.test import Client
        raw_client = Client()

        # 1. Plan activation via webhook
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Webhook Activated Venue",
            provider_type="venue_rental",
            venue_tier="luxury",
            business_name="Webhook Palace",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            is_active=False,
            selected_plan=self.sp_plan,
        )

        webhook_url = reverse("payment-razorpay-webhook")
        payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_hook_srv_123",
                        "order_id": "order_hook_srv_123",
                        "notes": {
                            "listing_id": listing.listing_id,
                            "plan_id": str(self.sp_plan.id),
                            "action": "plan_activation",
                        },
                    }
                }
            }
        }
        raw_body = json.dumps(payload)
        webhook_secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
        sig = hmac.new(webhook_secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()
        resp = raw_client.post(webhook_url, raw_body, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=sig)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.payment_status, "paid")
        self.assertIsNotNone(listing.expires_at)

        # 2. Renewal via webhook
        renewal_payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_hook_rnw_456",
                        "order_id": "order_hook_rnw_456",
                        "notes": {
                            "listing_id": listing.listing_id,
                            "plan_id": str(self.sp_plan.id),
                            "action": "listing_renewal",
                            "renewal_days": "45",
                        },
                    }
                }
            }
        }
        raw_renewal = json.dumps(renewal_payload)
        r_sig = hmac.new(webhook_secret.encode("utf-8"), raw_renewal.encode("utf-8"), hashlib.sha256).hexdigest()
        r_resp = raw_client.post(webhook_url, raw_renewal, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=r_sig)
        self.assertEqual(r_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.renewal_count, 1)
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)


class AllCategoriesServiceListingWorkflowTests(APITestCase):
    """
    Comprehensive test suite verifying the unified service listing workflow
    across all other service categories (Interior Designers, Architects, Contractors,
    Civil, Painting, Plumbing, Electrical, Pest Control, etc.):
    1. Service Provider submits service request without upfront payment (status: pending_approval, is_active: false).
    2. Admin 3-state review (approved, needs_revision, rejected).
    3. Locking after approval (provider cannot edit approved or active listings).
    4. Resubmission via PATCH or /resubmit/ endpoint.
    5. Available subscription plans and active quota viewing.
    6. Post-approval plan activation (instant ₹0 quota or Razorpay order).
    7. Post-approval payment verification and marketplace posting.
    8. Renewal workflow (quota or paid plan within 7 days of expiry or once expired).
    9. Celery Beat tasks (14-day approval lapse, 7/3/1-day alerts, auto-deactivation).
    """

    def setUp(self):
        from decimal import Decimal
        from datetime import timedelta
        from django.utils import timezone
        from LoginAccess.models import Admin, UserRoles
        from ServiceProvider.models import ServiceProviderProfile, ServiceCategory
        from Subscriptions.models import SubscriptionPlan

        # Provider 1: Interior Designer
        self.sp_interior_user = Admin.objects.create_user(
            name="Aarav Sharma",
            email="interior_pro@example.com",
            mobile_number="9876511111",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile_interior = ServiceProviderProfile.objects.create(
            user=self.sp_interior_user,
            business_name="Aarav Interior Studios",
            owner_name="Aarav Sharma",
            category=ServiceCategory.INTERIOR,
            phone="9876511111",
            city="Bhubaneswar",
            is_verified=True,
            is_active=True,
        )

        # Provider 2: Architect
        self.sp_architect_user = Admin.objects.create_user(
            name="Meera Sen",
            email="architect_pro@example.com",
            mobile_number="9876522222",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile_architect = ServiceProviderProfile.objects.create(
            user=self.sp_architect_user,
            business_name="Meera Architectural Design",
            owner_name="Meera Sen",
            category=ServiceCategory.ARCHITECT,
            phone="9876522222",
            city="Bhubaneswar",
            is_verified=True,
            is_active=True,
        )

        # Provider 3: Civil Contractor
        self.sp_contractor_user = Admin.objects.create_user(
            name="Rajesh Civil",
            email="contractor_pro@example.com",
            mobile_number="9876533333",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile_contractor = ServiceProviderProfile.objects.create(
            user=self.sp_contractor_user,
            business_name="Rajesh Civil Works",
            owner_name="Rajesh Civil",
            category=ServiceCategory.CIVIL,
            phone="9876533333",
            city="Bhubaneswar",
            is_verified=True,
            is_active=True,
        )

        # Admin
        self.admin = Admin.objects.create_superuser(
            name="Platform Super Admin",
            email="admin_all_sp@example.com",
            mobile_number="9876599999",
            password="SuperPassword123!",
        )

        # Admin-created subscription plans
        self.interior_plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="Interior Designer",
            name="Interior Designer Pro Plan",
            price=1999.00,
            duration_days=60,
            max_listings=5,
            is_active=True,
        )
        self.general_plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="",
            name="General Service Partner Plan",
            price=1499.00,
            duration_days=30,
            max_listings=3,
            is_active=True,
        )
        self.single_plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="",
            name="Single Service Listing Plan",
            price=499.00,
            duration_days=30,
            max_listings=1,
            is_active=True,
        )

    def test_interior_designer_service_request_submission_without_upfront_plan(self):
        """Interior designer submits service request with zero upfront payment; created in pending_approval state."""
        self.client.force_authenticate(user=self.sp_interior_user)
        payload = {
            "title": "Complete 3BHK Luxury Interior Design & Execution",
            "provider_type": "interior",
            "business_name": "Aarav Interior Studios",
            "contact_person": "Aarav Sharma",
            "phone": "9876511111",
            "city": "Bhubaneswar",
            "description": "Premium 3D modeling, modular kitchen, and full false ceiling execution.",
            "price_starting": 25000.00,
            "price_unit": "per project",
            "services_offered": ["3D Interior Rendering", "Modular Kitchen", "False Ceiling", "Custom Wardrobes"],
            "working_hours": "09:00 AM - 07:00 PM",
        }
        create_url = reverse("sp-listing-list-create")
        resp = self.client.post(create_url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["status"], "pending_approval")
        self.assertFalse(data["is_active"])
        self.assertFalse(data["is_live"])
        self.assertEqual(data["provider_type"], "interior")
        self.assertEqual(float(data["price_starting"]), 25000.00)

    def test_architect_and_contractor_submissions_without_upfront_plan(self):
        """Architects and Contractors submit service requests without requiring an active upfront subscription."""
        # Architect
        self.client.force_authenticate(user=self.sp_architect_user)
        arch_payload = {
            "title": "Modern Structural & Vastu Architecture Consultancy",
            "provider_type": "architect",
            "business_name": "Meera Architectural Design",
            "contact_person": "Meera Sen",
            "phone": "9876522222",
            "city": "Bhubaneswar",
            "description": "BDA/RERA approved house plan drawings and 3D elevations.",
            "price_starting": 15000.00,
            "price_unit": "per plan",
            "services_offered": ["BDA Approvals", "Structural Engineering", "Vastu Architecture"],
        }
        resp_arch = self.client.post(reverse("sp-architect-listings"), arch_payload, format="json")
        self.assertEqual(resp_arch.status_code, status.HTTP_201_CREATED, resp_arch.data)
        self.assertEqual(resp_arch.data["data"]["status"], "pending_approval")

        # Contractor
        self.client.force_authenticate(user=self.sp_contractor_user)
        contractor_payload = {
            "title": "Turnkey RCC Construction & Civil Contracting",
            "provider_type": "civil",
            "business_name": "Rajesh Civil Works",
            "contact_person": "Rajesh Civil",
            "phone": "9876533333",
            "city": "Bhubaneswar",
            "description": "Foundations, brickwork, plastering, and RCC slab casting.",
            "price_starting": 1650.00,
            "price_unit": "per sqft",
            "services_offered": ["RCC Construction", "Plastering & Flooring", "Brick Masonry"],
        }
        resp_contractor = self.client.post(reverse("sp-contractor-listings"), contractor_payload, format="json")
        self.assertEqual(resp_contractor.status_code, status.HTTP_201_CREATED, resp_contractor.data)
        self.assertEqual(resp_contractor.data["data"]["status"], "pending_approval")

    def test_admin_three_state_moderation_for_non_venue_services(self):
        """Admin can approve, request revisions, or reject non-venue service listings."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Modern Interior Package",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
        )

        self.client.force_authenticate(user=self.admin)
        mod_url = reverse("admin-sp-listing-approval", kwargs={"identifier": listing.listing_id})

        # 1. Needs revision
        rev_resp = self.client.post(mod_url, {
            "action": "needs_revision",
            "admin_feedback": "Please attach past project portfolio photos.",
        }, format="json")
        self.assertEqual(rev_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.NEEDS_REVISION)
        self.assertIn("past project portfolio photos", listing.admin_feedback[0])

        # 2. Reject
        rej_resp = self.client.post(mod_url, {
            "action": "rejected",
            "rejection_reason": "Incomplete contact verification.",
        }, format="json")
        self.assertEqual(rej_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.REJECTED)
        self.assertEqual(listing.rejection_reason, "Incomplete contact verification.")

        # 3. Approve
        app_resp = self.client.post(mod_url, {"action": "approved"}, format="json")
        self.assertEqual(app_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.APPROVED)
        self.assertFalse(listing.is_active)  # Post-approval plan required before going live!

    def test_non_venue_locked_after_approval(self):
        """After Admin approval, providers cannot modify any listing details (403 LOCKED_AFTER_APPROVAL)."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Living Room Interior",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
        )

        self.client.force_authenticate(user=self.sp_interior_user)
        patch_url = reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id})
        resp = self.client.patch(patch_url, {"description": "Tampered description post-approval"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(resp.data["code"], "LOCKED_AFTER_APPROVAL")

        # Admin CAN edit if needed
        self.client.force_authenticate(user=self.admin)
        resp_admin = self.client.patch(patch_url, {"description": "Admin corrected description"}, format="json")
        self.assertEqual(resp_admin.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.description, "Admin corrected description")

    def test_non_venue_resubmission_via_patch_and_resubmit_view(self):
        """Provider can resubmit directly via PATCH action='resubmit' or dedicated /resubmit/ endpoint."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Modular Kitchen Package",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.NEEDS_REVISION,
            admin_feedback=["Please clarify warranty coverage on plywood."],
        )

        self.client.force_authenticate(user=self.sp_interior_user)

        # Mode A: Inline PATCH resubmit
        patch_url = reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id})
        patch_resp = self.client.patch(patch_url, {
            "description": "Updated package with 10-year marine grade BWR plywood warranty.",
            "action": "resubmit",
        }, format="json")
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.PENDING_APPROVAL)
        self.assertEqual(listing.admin_feedback, "")

        # Put back to needs_revision and test Mode B: Dedicated /resubmit/
        listing.status = ServiceListingStatus.NEEDS_REVISION
        listing.admin_feedback = ["Please provide material specs."]
        listing.save()

        resubmit_url = reverse("sp-listing-resubmit", kwargs={"identifier": listing.listing_id})
        resubmit_resp = self.client.post(resubmit_url, {
            "description": "IS:710 Marine Grade BWP ply with Hafele fittings.",
        }, format="json")
        self.assertEqual(resubmit_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.PENDING_APPROVAL)
        self.assertFalse(listing.is_active)

    def test_available_plans_retrieval_for_interior_service(self):
        """Querying available-plans returns Admin plans matching category alias and generic plans."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Interior Studios Package",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
        )

        self.client.force_authenticate(user=self.sp_interior_user)
        plans_url = reverse("sp-listing-available-plans", kwargs={"identifier": listing.listing_id})
        resp = self.client.get(plans_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        plan_names = [p["name"] for p in resp.data["available_plans"]]
        self.assertIn("Interior Designer Pro Plan", plan_names)
        self.assertIn("General Service Partner Plan", plan_names)

    def test_post_approval_quota_activation_non_venue(self):
        """Provider with active subscription quota activates approved listing instantly for ₹0."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from Subscriptions.models import UserSubscription, SubscriptionStatus

        # Assign active subscription
        sub = UserSubscription.objects.create(
            user=self.sp_interior_user,
            plan=self.interior_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=60),
        )

        listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Full Home Turnkey",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            approved_at=timezone.now(),
        )

        self.client.force_authenticate(user=self.sp_interior_user)
        act_url = reverse("sp-listing-activate-plan", kwargs={"identifier": listing.listing_id})
        act_resp = self.client.post(act_url, {"use_quota": True}, format="json")
        self.assertEqual(act_resp.status_code, status.HTTP_200_OK, act_resp.data)
        self.assertTrue(act_resp.data["activated_via_quota"])

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertTrue(listing.is_live)
        self.assertEqual(listing.payment_status, "quota_assigned")
        self.assertEqual(listing.selected_plan, self.interior_plan)
        self.assertIsNotNone(listing.expires_at)

    def test_post_approval_paid_plan_activation_non_venue(self):
        """Provider without quota selects Admin plan, creates Razorpay order, verifies payment, and goes live."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Commercial Office Fitout",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            approved_at=timezone.now(),
        )

        self.client.force_authenticate(user=self.sp_interior_user)
        act_url = reverse("sp-listing-activate-plan", kwargs={"identifier": listing.listing_id})

        # Step 1: Initiate paid plan activation
        act_resp = self.client.post(act_url, {"plan_id": self.interior_plan.id, "use_quota": False}, format="json")
        self.assertEqual(act_resp.status_code, status.HTTP_200_OK, act_resp.data)
        self.assertEqual(act_resp.data["status"], "payment_required")
        order_id = act_resp.data["razorpay_order_id"]
        self.assertTrue(order_id)

        # Step 2: Verify payment
        verify_url = reverse("sp-listing-verify-plan-payment", kwargs={"identifier": listing.listing_id})
        verify_resp = self.client.post(verify_url, {
            "razorpay_order_id": order_id,
            "razorpay_payment_id": "pay_mock_test_all_123",
            "razorpay_signature": "mock_signature_test",
        }, format="json")
        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK, verify_resp.data)
        self.assertTrue(verify_resp.data["is_active"])

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertTrue(listing.is_live)
        self.assertIsNotNone(listing.expires_at)

    def test_non_venue_renewal_flow_quota_and_paid(self):
        """Active or expired non-venue listing can be renewed via quota or paid plan."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from Subscriptions.models import UserSubscription, SubscriptionStatus

        # Active sub with quota
        UserSubscription.objects.create(
            user=self.sp_interior_user,
            plan=self.interior_plan,
            status=SubscriptionStatus.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=60),
        )

        now = timezone.now()
        listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Renovation Special",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now + timedelta(days=3),  # Within 7 days of expiry
            selected_plan=self.interior_plan,
        )

        self.client.force_authenticate(user=self.sp_interior_user)
        renew_url = reverse("sp-listing-renew", kwargs={"identifier": listing.listing_id})

        # Quota renewal
        renew_resp = self.client.post(renew_url, {"use_quota": True}, format="json")
        self.assertEqual(renew_resp.status_code, status.HTTP_200_OK, renew_resp.data)
        self.assertTrue(renew_resp.data["renewed_via_quota"])

        listing.refresh_from_db()
        self.assertEqual(listing.renewal_count, 1)
        self.assertIsNotNone(listing.renewed_at)
        self.assertTrue(listing.is_active)

    def test_celery_lapse_and_deactivation_for_non_venue(self):
        """Celery Beat tasks lapse un-activated approved listings older than 14 days and deactivate expired listings."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from Listings.tasks import check_expiring_listings_and_notify_task

        now = timezone.now()

        # 1. Un-activated approved listing past 14 days
        lapsed_listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Lapsed Interior Package",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            is_active=False,
            approved_at=now - timedelta(days=15),
        )

        # 2. Active listing that reached expiration date
        expired_listing = ProviderServiceListing.objects.create(
            user=self.sp_interior_user,
            provider=self.profile_interior,
            provider_type="interior",
            title="Aarav Expired Interior Listing",
            business_name="Aarav Interior Studios",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now - timedelta(days=1),
        )

        # Run Celery task
        check_expiring_listings_and_notify_task()

        lapsed_listing.refresh_from_db()
        self.assertEqual(lapsed_listing.status, ServiceListingStatus.NEEDS_REVISION)
        self.assertIn("expired without plan activation", lapsed_listing.admin_feedback[0] if isinstance(lapsed_listing.admin_feedback, list) else str(lapsed_listing.admin_feedback))

        expired_listing.refresh_from_db()
        self.assertEqual(expired_listing.status, ServiceListingStatus.EXPIRED)
        self.assertFalse(expired_listing.is_active)


class ServiceProviderWorkflowGapsFixedTests(APITestCase):
    """
    Unit tests verifying the 4 gap fixes in the service provider workflow:
    - Item 2: Quota slots are NOT consumed by unapproved/pending listings.
    - Item 3: Self-service pause & resume toggle (toggle-active) and deactivation (delete).
    - Item 4: Hard rejection on REJECTED blocks resubmissions; NEEDS_REVISION allows resubmissions.
    - Item 5: Duplicate listings per provider in the same category and city are blocked.
    """

    def setUp(self):
        from LoginAccess.models import Admin, UserRoles
        from ServiceProvider.models import ServiceProviderProfile, ServiceCategory
        from Subscriptions.models import SubscriptionPlan

        # Create verified provider
        self.provider_user = Admin.objects.create_user(
            name="Vikram Sharma",
            email="vikram_workflow@example.com",
            mobile_number="9876544444",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="Vikram Elite Interiors & Decor",
            owner_name="Vikram Sharma",
            category=ServiceCategory.INTERIOR,
            phone="9876544444",
            city="Bhubaneswar",
            is_verified=True,
            is_active=True,
        )

        # Create admin user
        self.admin = Admin.objects.create_superuser(
            name="Workflow Super Admin",
            email="admin_workflow@example.com",
            mobile_number="9876588888",
            password="SuperPassword123!",
        )

        # Single-slot plan for quota testing
        self.single_slot_plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            name="Single Slot Service Plan",
            price=999.00,
            duration_days=30,
            max_listings=1,
            is_active=True,
        )

    def test_item_2_quota_not_consumed_by_unapproved_listings(self):
        """Unapproved listings (pending_approval, needs_revision, approved) do NOT consume quota slots."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Subscriptions.services import get_service_provider_remaining_slots
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from django.utils import timezone
        from datetime import timedelta

        # Active subscription with 1 slot
        active_sub = UserSubscription.objects.create(
            user=self.provider_user,
            plan=self.single_slot_plan,
            status=SubscriptionStatus.ACTIVE,
            expires_at=timezone.now() + timedelta(days=30),
        )

        # Initially 1 slot remaining
        quota = get_service_provider_remaining_slots(self.provider_user)
        self.assertTrue(quota["has_quota"])
        self.assertEqual(quota["slots_remaining"], 1)

        # Create listing in pending_approval
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Vikram Modular Wardrobes",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
        )

        # Pending approval should NOT consume slot
        quota = get_service_provider_remaining_slots(self.provider_user)
        self.assertEqual(quota["slots_remaining"], 1)

        # Needs revision should NOT consume slot
        listing.status = ServiceListingStatus.NEEDS_REVISION
        listing.save()
        quota = get_service_provider_remaining_slots(self.provider_user)
        self.assertEqual(quota["slots_remaining"], 1)

        # Approved (unactivated) should NOT consume slot
        listing.status = ServiceListingStatus.APPROVED
        listing.save()
        quota = get_service_provider_remaining_slots(self.provider_user)
        self.assertEqual(quota["slots_remaining"], 1)

        # Now activate the listing
        now = timezone.now()
        listing.status = ServiceListingStatus.ACTIVE
        listing.is_active = True
        listing.expires_at = now + timedelta(days=30)
        listing.save()

        # Active listing DOES consume the slot
        quota = get_service_provider_remaining_slots(self.provider_user)
        self.assertEqual(quota["slots_remaining"], 0)
        self.assertFalse(quota["has_quota"])

        # Paused (INACTIVE) listing with active validity still holds the slot
        listing.status = ServiceListingStatus.INACTIVE
        listing.is_active = False
        listing.save()
        quota = get_service_provider_remaining_slots(self.provider_user)
        self.assertEqual(quota["slots_remaining"], 0)

        # Once expired, slot is freed up
        listing.status = ServiceListingStatus.EXPIRED
        listing.expires_at = now - timedelta(days=1)
        listing.save()
        quota = get_service_provider_remaining_slots(self.provider_user)
        self.assertEqual(quota["slots_remaining"], 1)
        self.assertTrue(quota["has_quota"])

    def test_item_3_self_service_pause_resume_toggle_and_deactivate(self):
        """Service providers can pause/resume their active listings and deactivate them via DELETE."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from django.utils import timezone
        from datetime import timedelta

        now = timezone.now()
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Vikram Full Home Luxury Package",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now + timedelta(days=30),
        )

        self.client.force_authenticate(user=self.provider_user)

        # 1. Listing is public when active
        pub_resp = self.client.get(reverse("public-sp-listings"))
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        active_items = pub_resp.data if isinstance(pub_resp.data, list) else pub_resp.data.get("results", [])
        active_ids = [item["listing_id"] for item in active_items]
        self.assertIn(listing.listing_id, active_ids)

        # 2. Toggle pause
        toggle_url = reverse("sp-listing-toggle-active", kwargs={"identifier": listing.listing_id})
        pause_resp = self.client.post(toggle_url)
        self.assertEqual(pause_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(pause_resp.data["is_active"])
        self.assertEqual(pause_resp.data["status"], "inactive")

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.INACTIVE)
        self.assertFalse(listing.is_active)
        self.assertFalse(listing.is_live)

        # 3. Paused listing does NOT appear in public directory
        pub_resp2 = self.client.get(reverse("public-sp-listings"))
        active_items2 = pub_resp2.data if isinstance(pub_resp2.data, list) else pub_resp2.data.get("results", [])
        active_ids2 = [item["listing_id"] for item in active_items2]
        self.assertNotIn(listing.listing_id, active_ids2)

        # 4. Toggle resume
        resume_resp = self.client.post(toggle_url)
        self.assertEqual(resume_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resume_resp.data["is_active"])
        self.assertEqual(resume_resp.data["status"], "active")

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertTrue(listing.is_live)

        # 5. Venue toggle-active alias also works
        venue_toggle_url = reverse("sp-venue-toggle-active", kwargs={"identifier": listing.listing_id})
        pause_venue_resp = self.client.post(venue_toggle_url)
        self.assertEqual(pause_venue_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pause_venue_resp.data["status"], "inactive")
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.INACTIVE)

        # 6. Cannot toggle if expired
        listing.expires_at = now - timedelta(days=1)
        listing.save(update_fields=["expires_at"])
        expired_resume_resp = self.client.post(toggle_url)
        self.assertEqual(expired_resume_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(expired_resume_resp.data["code"], "LISTING_EXPIRED")

        # 7. Unapproved listing cannot be toggled
        unapproved = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Unapproved Draft",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
        )
        unapproved_toggle = reverse("sp-listing-toggle-active", kwargs={"identifier": unapproved.listing_id})
        unapproved_resp = self.client.post(unapproved_toggle)
        self.assertEqual(unapproved_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(unapproved_resp.data["code"], "INVALID_STATUS_FOR_TOGGLE")

        # 8. Deactivate via DELETE
        del_url = reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id})
        del_resp = self.client.delete(del_url)
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.INACTIVE)
        self.assertFalse(listing.is_active)

    def test_item_4_hard_rejection_blocks_resubmission(self):
        """Hard rejection (status=REJECTED) permanently blocks resubmission via PATCH and /resubmit/."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Suspicious Interior Offer",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.REJECTED,
            rejection_reason="Violated community safety policies.",
        )

        self.client.force_authenticate(user=self.provider_user)

        # 1. Inline PATCH resubmission attempt -> 400 REJECTED_CANNOT_RESUBMIT
        patch_url = reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id})
        patch_resp = self.client.patch(patch_url, {
            "description": "Please reconsider my listing.",
            "action": "resubmit",
        }, format="json")
        self.assertEqual(patch_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(patch_resp.data["code"], "REJECTED_CANNOT_RESUBMIT")

        # 2. Dedicated /resubmit/ endpoint attempt -> 400 REJECTED_CANNOT_RESUBMIT
        resubmit_url = reverse("sp-listing-resubmit", kwargs={"identifier": listing.listing_id})
        resubmit_resp = self.client.post(resubmit_url, {
            "description": "Updated details.",
        }, format="json")
        self.assertEqual(resubmit_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resubmit_resp.data["code"], "REJECTED_CANNOT_RESUBMIT")

        # 3. Status remains REJECTED
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.REJECTED)

        # 4. In contrast, NEEDS_REVISION allows resubmission
        listing.status = ServiceListingStatus.NEEDS_REVISION
        listing.save()
        valid_resubmit_resp = self.client.post(resubmit_url, {
            "description": "Corrected documentation as requested.",
        }, format="json")
        self.assertEqual(valid_resubmit_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.PENDING_APPROVAL)

    def test_item_5_duplicate_listing_prevention(self):
        """Providers are blocked from creating duplicate listings in the same category and city."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        # Existing active listing in interior, Bhubaneswar
        ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Existing 3BHK Design Offer",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
        )

        self.client.force_authenticate(user=self.provider_user)

        # 1. Duplicate submission in same category and city -> 400 DUPLICATE_LISTING
        create_url = reverse("sp-listing-list-create")
        dup_payload = {
            "title": "Duplicate 2BHK Interior Offer",
            "provider_type": "interior",
            "business_name": "Vikram Elite Interiors",
            "contact_person": "Vikram Sharma",
            "phone": "9876544444",
            "city": "Bhubaneswar",
            "description": "Another interior package.",
            "price_starting": 18000.00,
        }
        dup_resp = self.client.post(create_url, dup_payload, format="json")
        self.assertEqual(dup_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(dup_resp.data["code"], "DUPLICATE_LISTING")
        self.assertIn("Duplicate listings in the same category and city are not permitted", dup_resp.data["detail"])

        # 2. Different category in same city -> Allowed
        arch_payload = dict(dup_payload)
        arch_payload["title"] = "Architectural Elevation Plan"
        arch_payload["provider_type"] = "architect"
        arch_resp = self.client.post(create_url, arch_payload, format="json")
        self.assertEqual(arch_resp.status_code, status.HTTP_201_CREATED, arch_resp.data)

        # 3. Same category in different city -> Allowed
        cuttack_payload = dict(dup_payload)
        cuttack_payload["title"] = "Cuttack Luxury Interiors"
        cuttack_payload["city"] = "Cuttack"
        cuttack_resp = self.client.post(create_url, cuttack_payload, format="json")
        self.assertEqual(cuttack_resp.status_code, status.HTTP_201_CREATED, cuttack_resp.data)

    def test_gap_1_single_slot_renewal_quota_deadlock_resolved(self):
        """Active listing on single-slot subscription can renew in-place within 7 days of expiry using quota."""
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from django.utils import timezone
        from datetime import timedelta

        now = timezone.now()
        # Active subscription with max_listings=1
        UserSubscription.objects.create(
            user=self.provider_user,
            plan=self.single_slot_plan,
            status=SubscriptionStatus.ACTIVE,
            expires_at=now + timedelta(days=30),
        )

        # Active listing expiring in 4 days (within 7-day pre-expiry window)
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Single Slot Active Listing",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now + timedelta(days=4),
            selected_plan=self.single_slot_plan,
        )

        self.client.force_authenticate(user=self.provider_user)
        renew_url = reverse("sp-listing-renew", kwargs={"identifier": listing.listing_id})

        # Pre-expiry quota renewal: should succeed instead of deadlocking at slots_remaining=0
        renew_resp = self.client.post(renew_url, {"use_quota": True}, format="json")
        self.assertEqual(renew_resp.status_code, status.HTTP_200_OK, renew_resp.data)
        self.assertIn("renewed successfully", renew_resp.data.get("message", ""))
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertEqual(listing.renewal_count, 1)
        # Expiry should now be extended by 30 days beyond previous expiry
        self.assertGreater(listing.expires_at, now + timedelta(days=30))

    def test_gap_2_show_on_top_boost_blocked_on_unapproved_listings(self):
        """Unapproved or rejected listings cannot initiate or verify boost to bypass Admin moderation."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        # 1. Unapproved listing in pending_approval
        unapproved = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Unapproved Listing Boost Attempt",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
        )

        self.client.force_authenticate(user=self.provider_user)
        boost_init_url = reverse("sp-listing-boost-initiate", kwargs={"identifier": unapproved.listing_id})
        init_resp = self.client.post(boost_init_url, {"duration_days": 7}, format="json")
        self.assertEqual(init_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(init_resp.data["code"], "CANNOT_BOOST_INACTIVE_LISTING")

        # 2. Boost verification also strictly blocks unapproved listing
        boost_verify_url = reverse("sp-listing-boost-verify", kwargs={"identifier": unapproved.listing_id})
        verify_resp = self.client.post(boost_verify_url, {
            "razorpay_order_id": "order_fake_123",
            "razorpay_payment_id": "pay_fake_123",
            "duration_days": 7,
        }, format="json")
        self.assertEqual(verify_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(verify_resp.data["code"], "CANNOT_BOOST_INACTIVE_LISTING")

        # Status must not be bypassed to ACTIVE
        unapproved.refresh_from_db()
        self.assertEqual(unapproved.status, ServiceListingStatus.PENDING_APPROVAL)
        self.assertFalse(unapproved.is_featured)

    def test_gap_3_celery_task_expires_paused_listings_and_sends_renewal_alerts(self):
        """Celery daily task properly expires paused (INACTIVE) listings when expires_at <= now."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from Listings.tasks import check_expiring_listings_and_notify_task
        from django.utils import timezone
        from datetime import timedelta

        now = timezone.now()
        # Paused listing whose expiry has passed
        paused_expired = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Paused Listing Expired",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.INACTIVE,
            is_active=False,
            expires_at=now - timedelta(days=1),
        )

        # Run Celery task
        check_expiring_listings_and_notify_task()

        paused_expired.refresh_from_db()
        self.assertEqual(paused_expired.status, ServiceListingStatus.EXPIRED)
        self.assertFalse(paused_expired.is_active)

    def test_gap_4_ghost_leads_rejected_on_inactive_or_expired_listings(self):
        """Bookings/quote requests are rejected if the target service listing is not live."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        # Paused listing
        paused_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Paused Vacation Studio",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.INACTIVE,
            is_active=False,
        )

        booking_url = reverse("sp-booking-list-create")
        booking_payload = {
            "service_listing": paused_listing.id,
            "customer_name": "Rohan Das",
            "customer_mobile": "9998887777",
            "service_type": "Home Interior",
            "message": "Need kitchen makeover.",
        }

        resp = self.client.post(booking_url, booking_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("service_listing", resp.data)
        self.assertIn("cannot accept new bookings", str(resp.data["service_listing"]))

    def test_gap_5_boost_duration_frozen_on_pause_and_restored_on_resume(self):
        """Promotional boost duration is frozen while listing is paused, and restored when unpaused."""
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from django.utils import timezone
        from datetime import timedelta

        now = timezone.now()
        # Active listing with 10 days of boost remaining
        boosted_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            provider_type="interior",
            title="Premium Boosted Listing",
            business_name="Vikram Elite Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now + timedelta(days=30),
            is_featured=True,
            featured_at=now - timedelta(days=5),
            featured_until=now + timedelta(days=10),
        )

        self.client.force_authenticate(user=self.provider_user)
        toggle_url = reverse("sp-listing-toggle-active", kwargs={"identifier": boosted_listing.listing_id})

        # 1. Pause: boost should be frozen
        pause_resp = self.client.post(toggle_url)
        self.assertEqual(pause_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(pause_resp.data.get("boost_frozen"))

        boosted_listing.refresh_from_db()
        self.assertEqual(boosted_listing.status, ServiceListingStatus.INACTIVE)
        self.assertFalse(boosted_listing.is_featured)
        self.assertIsNone(boosted_listing.featured_until)
        # Should have captured remaining seconds (~10 days)
        self.assertGreater(boosted_listing.featured_paused_seconds, 800000)

        # 2. Resume: boost should be restored
        resume_resp = self.client.post(toggle_url)
        self.assertEqual(resume_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resume_resp.data.get("boost_restored"))

        boosted_listing.refresh_from_db()
        self.assertEqual(boosted_listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(boosted_listing.is_featured)
        self.assertIsNotNone(boosted_listing.featured_until)
        self.assertEqual(boosted_listing.featured_paused_seconds, 0)
        self.assertGreater(boosted_listing.featured_until, now + timedelta(days=9))

    def test_guest_capacity_min_greater_than_max_fails(self):
        """Validates that guest_capacity_min cannot exceed guest_capacity_max."""
        from ServiceProvider.serializers import ProviderServiceListingCreateSerializer, VenueHallSpaceSerializer
        # 1. Hall Space Serializer
        s = VenueHallSpaceSerializer(data={
            "name": "Invalid Hall",
            "area_sqft": 2000,
            "price": 50000,
            "guest_capacity_min": 500,
            "guest_capacity_max": 100,
        })
        self.assertFalse(s.is_valid())
        self.assertIn("guest_capacity_min", s.errors)

        # 2. Listing Create Serializer
        ls = ProviderServiceListingCreateSerializer(data={
            "title": "Invalid Capacity Venue",
            "provider_type": "venue_rental",
            "guest_capacity_min": 1000,
            "guest_capacity_max": 200,
        })
        self.assertFalse(ls.is_valid())
        self.assertIn("guest_capacity_min", ls.errors)

    def test_advance_booking_percentage_boundaries(self):
        """Validates that advance_booking_percentage must be between 0 and 100."""
        from ServiceProvider.serializers import ProviderServiceListingCreateSerializer
        # Over 100%
        ls_over = ProviderServiceListingCreateSerializer(data={
            "title": "Invalid Advance Booking %",
            "advance_booking_percentage": 150.00,
        })
        self.assertFalse(ls_over.is_valid())
        self.assertTrue("advance_booking_percentage" in ls_over.errors or "advanceBookingPercentage" in ls_over.errors)

        # Under 0%
        ls_under = ProviderServiceListingCreateSerializer(data={
            "title": "Negative Advance Booking %",
            "advance_booking_percentage": -10.00,
        })
        self.assertFalse(ls_under.is_valid())
        self.assertTrue("advance_booking_percentage" in ls_under.errors or "advanceBookingPercentage" in ls_under.errors)

    def test_plan_activation_syncs_duration_and_activates_provider(self):
        """Activating plan syncs listing_duration_days to plan duration and activates provider profile."""
        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
        annual_plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="venue_rental",
            name="Annual Venue Partner Plan",
            price=0,
            duration_days=365,
            listing_duration_days=365,
            is_active=True,
            max_listings=5,
        )
        UserSubscription.objects.create(
            user=self.provider_user,
            plan=annual_plan,
            status=SubscriptionStatus.ACTIVE,
        )
        self.profile.is_active = False
        self.profile.save(update_fields=["is_active"])

        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Annual Palace Venue",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Annual Palace",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            listing_duration_days=60,
        )

        self.client.force_authenticate(user=self.provider_user)
        act_url = reverse("sp-listing-activate-plan", kwargs={"identifier": listing.listing_id})
        resp = self.client.post(act_url, {"use_quota": True}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertEqual(listing.listing_duration_days, 365)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_active)

    def test_public_listings_exclude_inactive_provider_and_map_venue_categories(self):
        """Public listings endpoint hides inactive provider listings and maps venue_rental umbrella category."""
        # 1. Inactive provider listing is excluded
        self.profile.is_active = False
        self.profile.save(update_fields=["is_active"])
        inactive_prov_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Inactive Provider Palace",
            provider_type="mandap",
            business_name="Inactive Provider Palace",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )
        pub_resp = self.client.get(reverse("public-sp-listings"))
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        ids = [item["listing_id"] for item in pub_resp.data]
        self.assertNotIn(inactive_prov_listing.listing_id, ids)

        # 2. Reactivate provider: listing is visible under ?category=venue_rental
        self.profile.is_active = True
        self.profile.save(update_fields=["is_active"])
        pub_resp_venue = self.client.get(reverse("public-sp-listings"), {"category": "venue_rental"})
        self.assertEqual(pub_resp_venue.status_code, status.HTTP_200_OK)
        venue_ids = [item["listing_id"] for item in pub_resp_venue.data]
        self.assertIn(inactive_prov_listing.listing_id, venue_ids)

    def test_available_plans_category_aliases(self):
        """Category aliases like party_hall, open_lawn, convention_hall resolve to venue_rental plans."""
        from Subscriptions.models import SubscriptionPlan
        SubscriptionPlan.objects.get_or_create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="venue_rental",
            name="Venue Grand Partner",
            defaults={"price": 1000, "duration_days": 30, "is_active": True}
        )
        self.client.force_authenticate(user=self.provider_user)

        for alias in ["party_hall", "open_lawn", "convention_hall", "venue_hall"]:
            alias_listing = ProviderServiceListing.objects.create(
                user=self.provider_user,
                provider=self.profile,
                title=f"Alias Listing {alias}",
                provider_type=alias,
                business_name="Alias Business",
                city="Bhubaneswar",
                status=ServiceListingStatus.APPROVED,
            )
            avail_url = reverse("sp-listing-available-plans", kwargs={"identifier": alias_listing.listing_id})
            resp = self.client.get(avail_url)
            self.assertEqual(resp.status_code, status.HTTP_200_OK, f"Failed for alias {alias}")
            types = [p["service_provider_type"] for p in resp.data.get("available_plans", [])]
            self.assertIn("venue_rental", types, f"venue_rental not in plans for {alias}")

    def test_safe_space_deletion_with_and_without_confirmed_bookings(self):
        """Updating listing with omitted spaces soft-deactivates booked spaces and hard-deletes unbooked ones."""
        from ServiceProvider.models import VenueHallSpace, ServiceBooking

        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Triple Spaces Banquet",
            provider_type="venue_rental",
            venue_tier="premium",
            business_name="Triple Spaces Banquet",
            city="Bhubaneswar",
            status=ServiceListingStatus.DRAFT,
        )
        sp_booked = VenueHallSpace.objects.create(
            listing=listing,
            name="Booked Space A",
            space_type="banquet",
            area_sqft=2000,
            price=25000,
            guest_capacity_min=50,
            guest_capacity_max=200,
            is_active=True,
        )
        sp_unbooked = VenueHallSpace.objects.create(
            listing=listing,
            name="Unbooked Space B",
            space_type="lawn",
            area_sqft=4000,
            price=40000,
            guest_capacity_min=100,
            guest_capacity_max=500,
            is_active=True,
        )
        sp_retained = VenueHallSpace.objects.create(
            listing=listing,
            name="Retained Space C",
            space_type="banquet",
            area_sqft=3000,
            price=35000,
            guest_capacity_min=80,
            guest_capacity_max=300,
            is_active=True,
        )
        # Add a booking for sp_booked
        ServiceBooking.objects.create(
            booking_id="BK-SAFE-SP-01",
            service_listing=listing,
            venue_space=sp_booked,
            provider=self.profile,
            customer_name="Booking Customer",
            customer_mobile="9876543210",
            service_type="venue_rental",
            budget=25000,
            status="confirmed",
        )

        self.client.force_authenticate(user=self.provider_user)
        detail_url = reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id})

        # Update listing retaining only sp_retained by its ID (omitting sp_booked and sp_unbooked)
        update_payload = {
            "title": "Triple Spaces Banquet Updated",
            "spaces": [
                {
                    "id": sp_retained.id,
                    "name": "Retained Space C Renamed",
                    "space_type": "banquet",
                    "area_sqft": 3000,
                    "price": 35000,
                    "guest_capacity_min": 80,
                    "guest_capacity_max": 300,
                }
            ]
        }
        resp = self.client.patch(detail_url, update_payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # sp_booked must still exist in DB, but with is_active=False because it has confirmed bookings
        sp_booked.refresh_from_db()
        self.assertFalse(sp_booked.is_active)

        # sp_unbooked had no bookings, so it was safely hard deleted
        self.assertFalse(VenueHallSpace.objects.filter(id=sp_unbooked.id).exists())

        # sp_retained remains active with updated name
        sp_retained.refresh_from_db()
        self.assertTrue(sp_retained.is_active)
        self.assertEqual(sp_retained.name, "Retained Space C Renamed")

    def test_permanent_deletion_of_draft_or_rejected_listing(self):
        """Draft or rejected listing can be permanently removed with ?permanent=true."""
        draft_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Draft Listing To Delete",
            provider_type="venue_rental",
            business_name="Draft Venue",
            city="Bhubaneswar",
            status=ServiceListingStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.provider_user)
        del_url = reverse("sp-listing-detail", kwargs={"identifier": draft_listing.listing_id})

        resp = self.client.delete(f"{del_url}?permanent=true")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("deleted"))
        self.assertFalse(ProviderServiceListing.objects.filter(listing_id=draft_listing.listing_id).exists())

    def test_public_listings_optional_pagination(self):
        """Public listings endpoint returns paginated structure when page/page_size query params are present."""
        listing1 = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Pagination Venue 1",
            provider_type="venue_rental",
            business_name="Venue 1",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )
        listing2 = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Pagination Venue 2",
            provider_type="venue_rental",
            business_name="Venue 2",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )
        pub_url = reverse("public-sp-listings")
        resp = self.client.get(pub_url, {"page": 1, "page_size": 1})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("count", resp.data)
        self.assertIn("total_pages", resp.data)
        self.assertIn("current_page", resp.data)
        self.assertIn("page_size", resp.data)
        self.assertIn("results", resp.data)
        self.assertEqual(resp.data["current_page"], 1)
        self.assertEqual(resp.data["page_size"], 1)
        self.assertEqual(len(resp.data["results"]), 1)

    def test_payment_signals_srv_lst_and_subscription_fulfillment(self):
        """Payments fulfill_service auto-activates approved service listings for direct fee and subscription payment."""
        from Payments.models import PaymentTransaction, PaymentStatus, PaymentPurpose
        from Payments.signals import fulfill_service
        from Subscriptions.models import SubscriptionPlan

        # 1. Direct SRV-LST payment fulfillment
        listing1 = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Approved Direct Pay Palace",
            provider_type="venue_rental",
            business_name="Direct Pay Palace",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            listing_duration_days=45,
            requires_payment=True,
        )
        self.profile.is_active = False
        self.profile.save(update_fields=["is_active"])

        txn_direct = PaymentTransaction.objects.create(
            user=self.provider_user,
            purpose=PaymentPurpose.OTHER,
            reference_id=listing1.listing_id,
            amount=5000,
            status=PaymentStatus.SUCCESS,
        )
        fulfill_service(txn_direct)

        listing1.refresh_from_db()
        self.assertEqual(listing1.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing1.is_active)
        self.assertFalse(listing1.requires_payment)
        self.assertEqual(listing1.payment_status, "paid")
        self.assertIsNotNone(listing1.expires_at)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_active)

        # 2. Subscription payment auto-activates pending approved listing
        plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="venue_rental",
            name="Quarterly Partner Plan",
            price=2999,
            duration_days=90,
            listing_duration_days=90,
            is_active=True,
            max_listings=10,
        )
        listing2 = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Subscription Waiting Palace",
            provider_type="venue_rental",
            business_name="Sub Palace",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            requires_payment=True,
        )

        txn_sub = PaymentTransaction.objects.create(
            user=self.provider_user,
            purpose=PaymentPurpose.SUBSCRIPTION,
            reference_id=str(plan.id),
            amount=2999,
            status=PaymentStatus.SUCCESS,
        )
        fulfill_service(txn_sub)

        listing2.refresh_from_db()
        self.assertEqual(listing2.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing2.is_active)
        self.assertFalse(listing2.requires_payment)
        self.assertEqual(listing2.listing_duration_days, 90)
        self.assertIsNotNone(listing2.expires_at)


class AdminDynamicCategoryTests(APITestCase):
    def setUp(self):
        from LoginAccess.models import Admin, UserRoles
        from ServiceProvider.models import ServiceProviderProfile, ProviderServiceListing, ServiceListingStatus

        self.admin = Admin.objects.create_superuser(
            email="admin_cat@citynest.com",
            mobile_number="9988776655",
            password="adminpassword123",
            name="Admin User",
            role=UserRoles.ADMIN,
        )
        self.user1 = Admin.objects.create_user(
            email="sp1_cat@citynest.com",
            mobile_number="9988776656",
            password="password123",
            name="SP User 1",
            role=UserRoles.SERVICE_PROVIDER,
        )
        self.profile1 = ServiceProviderProfile.objects.create(
            user=self.user1,
            business_name="SP Business 1",
            owner_name="SP User 1",
            phone="9988776656",
            city="Bhubaneswar",
            category="general",
        )

        self.user2 = Admin.objects.create_user(
            email="sp2_cat@citynest.com",
            mobile_number="9988776657",
            password="password123",
            name="SP User 2",
            role=UserRoles.SERVICE_PROVIDER,
        )
        self.profile2 = ServiceProviderProfile.objects.create(
            user=self.user2,
            business_name="SP Business 2",
            owner_name="SP User 2",
            phone="9988776657",
            city="Bhubaneswar",
            category="general",
        )

    def test_dynamic_category_in_admin_list(self):
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus

        self.client.force_authenticate(user=self.admin)
        url = reverse("admin-sp-list-create")

        # 1. Initially, neither provider has any listings -> category should be "no listing yet"
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        p1_data = next(x for x in resp.data if x["id"] == self.profile1.id)
        self.assertEqual(p1_data["category"], "no listing yet")
        self.assertEqual(p1_data["categories"], [])
        self.assertEqual(p1_data["total_listings"], 0)

        # 2. Add a service listing for profile1 (interior)
        listing = ProviderServiceListing.objects.create(
            user=self.user1,
            provider=self.profile1,
            title="Interior Works",
            provider_type="interior",
            business_name="SP Business 1",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
        )

        # Now GET /api/service-providers/admin/ should automatically reflect "interior"
        resp2 = self.client.get(url)
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        p1_data2 = next(x for x in resp2.data if x["id"] == self.profile1.id)
        self.assertEqual(p1_data2["category"], "interior")
        self.assertEqual(p1_data2["categories"], ["interior"])
        self.assertEqual(p1_data2["total_listings"], 1)

        # Profile2 should still be "no listing yet"
        p2_data = next(x for x in resp2.data if x["id"] == self.profile2.id)
        self.assertEqual(p2_data["category"], "no listing yet")

        # 3. Filter by category=interior
        resp_filter = self.client.get(f"{url}?category=interior")
        self.assertEqual(resp_filter.status_code, status.HTTP_200_OK)
        ids = [x["id"] for x in resp_filter.data]
        self.assertIn(self.profile1.id, ids)
        self.assertNotIn(self.profile2.id, ids)

        # 4. Filter by category=no listing yet
        resp_no_list = self.client.get(f"{url}?category=no listing yet")
        self.assertEqual(resp_no_list.status_code, status.HTTP_200_OK)
        ids_no = [x["id"] for x in resp_no_list.data]
        self.assertIn(self.profile2.id, ids_no)
        self.assertNotIn(self.profile1.id, ids_no)

        # 5. Verify DB column auto-sync
        self.profile1.refresh_from_db()
        self.assertEqual(self.profile1.category, "interior")

        # 6. Verify Public Directory filter works across listings
        public_url = reverse("public-sp-list")
        public_resp = self.client.get(f"{public_url}?category=interior")
        self.assertEqual(public_resp.status_code, status.HTTP_200_OK)
        pub_ids = [x["id"] for x in public_resp.data]
        self.assertIn(self.profile1.id, pub_ids)
        self.assertNotIn(self.profile2.id, pub_ids)

        # 7. Delete listing -> DB column reverts to "general", admin representation reverts to "no listing yet"
        listing.delete()
        self.profile1.refresh_from_db()
        self.assertEqual(self.profile1.category, "general")
        resp_after_del = self.client.get(url)
        p1_after = next(x for x in resp_after_del.data if x["id"] == self.profile1.id)
        self.assertEqual(p1_after["category"], "no listing yet")
        self.assertEqual(p1_after["total_listings"], 0)



    def test_check_subscription_allows_verified_provider_free_submission(self):
        # Mark user1 as verified
        self.user1.is_verified = True
        self.user1.verification_status = "VERIFIED"
        self.user1.save()

        self.client.force_authenticate(user=self.user1)
        resp = self.client.get(reverse("sp-check-subscription"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data["can_post"])
        self.assertTrue(resp.data["can_post_listing"])
        self.assertFalse(resp.data["requires_subscription"])

    def test_request_reapproval_endpoint(self):
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        import datetime

        listing = ProviderServiceListing.objects.create(
            user=self.user1,
            provider=self.profile1,
            title="Expired Approval Service",
            provider_type="interior",
            status=ServiceListingStatus.APPROVED,
            approved_at=timezone.now() - datetime.timedelta(days=20),
            is_active=False,
        )

        self.client.force_authenticate(user=self.user1)
        reapp_url = reverse("sp-listing-request-reapproval", kwargs={"identifier": listing.listing_id})
        resp = self.client.post(reapp_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.PENDING_APPROVAL)
        self.assertIsNone(listing.approved_at)

    def test_expiry_sweep_sets_is_active_false(self):
        from unittest.mock import patch
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from Subscriptions.tasks import sweep_subscription_expiries_and_reminders_task
        import datetime

        listing = ProviderServiceListing.objects.create(
            user=self.user1,
            provider=self.profile1,
            title="Past Due Service",
            provider_type="interior",
            status=ServiceListingStatus.ACTIVE,
            expires_at=timezone.now() - datetime.timedelta(days=1),
            is_active=True,
        )

        with patch("Subscriptions.notifications.service.dispatch_subscription_notifications"),              patch("LoginAccess.models.InAppNotification.send_notification"):
            sweep_subscription_expiries_and_reminders_task()

        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.EXPIRED)
        self.assertFalse(listing.is_active)

    def test_full_listing_approval_revision_and_free_plan_auto_select(self):
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        from Subscriptions.models import SubscriptionPlan, PlanRole

        # 1. Create an active Free plan in the database
        free_plan = SubscriptionPlan.objects.create(
            name="Free Starter Partner Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            price=0,
            duration_days=60,
            listing_duration_days=60,
            max_listings=5,
            is_active=True,
        )

        # 2. Service provider creates listing -> status is PENDING_APPROVAL, is_active is False
        self.user1.is_verified = True
        self.user1.verification_status = "VERIFIED"
        self.user1.save()

        listing = ProviderServiceListing.objects.create(
            user=self.user1,
            provider=self.profile1,
            title="House Painting Pro",
            provider_type="paint",
            business_name="SP Business 1",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
            is_active=False,
        )

        # 3. Admin reviews: Sends NEED_REVISION with remarks
        self.client.force_authenticate(user=self.admin)
        approval_url = reverse("admin-sp-listing-approval", kwargs={"identifier": listing.listing_id})
        rev_resp = self.client.post(approval_url, {
            "action": "needs_revision",
            "admin_feedback": "Please add clearer description and pricing.",
        })
        self.assertEqual(rev_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.NEEDS_REVISION)

        # 4. Service provider revises and resubmits
        self.client.force_authenticate(user=self.user1)
        resubmit_url = reverse("sp-listing-resubmit", kwargs={"identifier": listing.listing_id})
        resub_resp = self.client.post(resubmit_url, {
            "description": "Professional 3-coat painting with primer included.",
        })
        self.assertEqual(resub_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.PENDING_APPROVAL)
        self.assertEqual(listing.description, "Professional 3-coat painting with primer included.")

        # 5. Admin reviews: Approves listing
        self.client.force_authenticate(user=self.admin)
        app_resp = self.client.post(approval_url, {"action": "approve"})
        self.assertEqual(app_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.APPROVED)

        # 6. Provider views available plans -> auto_selected_plan detects the Free Plan
        self.client.force_authenticate(user=self.user1)
        avail_url = reverse("sp-listing-available-plans", kwargs={"identifier": listing.listing_id})
        avail_resp = self.client.get(avail_url)
        self.assertEqual(avail_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(avail_resp.data["has_free_plan"])
        self.assertEqual(avail_resp.data["auto_selected_plan"]["plan_id"], free_plan.id)

        # 7. Provider activates plan (without passing plan_id) -> automatically selects Free Plan and goes live
        act_url = reverse("sp-listing-activate-plan", kwargs={"identifier": listing.listing_id})
        act_resp = self.client.post(act_url, {})
        self.assertEqual(act_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertEqual(listing.selected_plan.id, free_plan.id)

    def test_admin_reject_action_and_cannot_resubmit(self):
        """Test admin reject action marks listing rejected and prevents provider resubmission."""
        self.user1.is_verified = True
        self.user1.verification_status = 'VERIFIED'
        self.user1.save()

        listing = ProviderServiceListing.objects.create(
            user=self.user1,
            provider=self.profile1,
            title='Roof Waterproofing',
            provider_type='civil',
            business_name='SP Business 1',
            city='Bhubaneswar',
            status=ServiceListingStatus.PENDING_APPROVAL,
            is_active=False,
        )

        # Admin rejects
        self.client.force_authenticate(user=self.admin)
        approval_url = reverse('admin-sp-listing-approval', kwargs={'identifier': listing.listing_id})
        rej_resp = self.client.post(approval_url, {
            'action': 'reject',
            'rejection_reason': 'Incomplete contractor license provided.',
        })
        self.assertEqual(rej_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ServiceListingStatus.REJECTED)
        self.assertEqual(listing.rejection_reason, 'Incomplete contractor license provided.')
        self.assertFalse(listing.is_active)

        # Provider attempts to resubmit rejected listing -> 400 Bad Request
        self.client.force_authenticate(user=self.user1)
        resub_url = reverse('sp-listing-resubmit', kwargs={'identifier': listing.listing_id})
        resub_resp = self.client.post(resub_url, {'description': 'Updated contractor info'})
        self.assertEqual(resub_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resub_resp.data.get('code'), 'REJECTED_CANNOT_RESUBMIT')

    def test_free_trial_abuse_prevented_and_paid_plan_activation(self):
        """Test that free trial can only be claimed once, and 2nd listing requires paid subscription quota."""
        from decimal import Decimal
        from Subscriptions.models import SubscriptionPlan, PlanRole, UserSubscription, SubscriptionStatus

        # Ensure single free plan exists
        free_plan = SubscriptionPlan.objects.create(
            name='SP Free Trial 2',
            role_type=PlanRole.SERVICE_PROVIDER,
            price=Decimal('0.00'),
            duration_days=30,
            max_listings=1,
            is_active=True,
        )
        paid_plan = SubscriptionPlan.objects.create(
            name='SP Pro 5 Listings',
            role_type=PlanRole.SERVICE_PROVIDER,
            price=Decimal('999.00'),
            duration_days=60,
            max_listings=5,
            is_active=True,
        )

        self.user1.is_verified = True
        self.user1.verification_status = 'VERIFIED'
        self.user1.save()

        # Listing 1 in Bhubaneswar
        l1 = ProviderServiceListing.objects.create(
            user=self.user1,
            provider=self.profile1,
            title='Painting Bhubaneswar',
            provider_type='paint',
            business_name='SP Business 1',
            city='Bhubaneswar',
            status=ServiceListingStatus.APPROVED,
            is_active=False,
        )

        # Activate Listing 1 on Free Plan
        self.client.force_authenticate(user=self.user1)
        act1_resp = self.client.post(reverse('sp-listing-activate-plan', kwargs={'identifier': l1.listing_id}), {})
        self.assertEqual(act1_resp.status_code, status.HTTP_200_OK)
        l1.refresh_from_db()
        self.assertEqual(l1.status, ServiceListingStatus.ACTIVE)

        # Listing 2 in Cuttack
        l2 = ProviderServiceListing.objects.create(
            user=self.user1,
            provider=self.profile1,
            title='Painting Cuttack',
            provider_type='paint',
            business_name='SP Business 1',
            city='Cuttack',
            status=ServiceListingStatus.APPROVED,
            is_active=False,
        )

        # Query available plans for Listing 2: free plan should NOT be auto-selected (trial exhausted)
        avail2_resp = self.client.get(reverse('sp-listing-available-plans', kwargs={'identifier': l2.listing_id}))
        self.assertEqual(avail2_resp.status_code, status.HTTP_200_OK)
        self.assertIsNone(avail2_resp.data.get('auto_selected_plan'))

        # Explicitly trying to activate listing 2 with free plan returns 400 FREE_TRIAL_EXHAUSTED
        act2_free_resp = self.client.post(
            reverse('sp-listing-activate-plan', kwargs={'identifier': l2.listing_id}),
            {'plan_id': free_plan.id},
        )
        self.assertEqual(act2_free_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(act2_free_resp.data.get('code'), 'FREE_TRIAL_EXHAUSTED')

        # Now provider buys the paid plan (simulated active UserSubscription)
        paid_sub = UserSubscription.objects.create(
            user=self.user1,
            plan=paid_plan,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=60),
            status=SubscriptionStatus.ACTIVE,
        )

        # Listing 2 can now be activated using quota under paid subscription
        act2_paid_resp = self.client.post(
            reverse('sp-listing-activate-plan', kwargs={'identifier': l2.listing_id}),
            {'use_quota': True},
        )
        self.assertEqual(act2_paid_resp.status_code, status.HTTP_200_OK)
        l2.refresh_from_db()
        self.assertEqual(l2.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(l2.is_active)



class AdminServiceProviderVerificationFlowTests(APITestCase):
    def setUp(self):
        self.admin = Admin.objects.create_superuser(
            name="Super Admin",
            email="admin_verify@example.com",
            mobile_number="9888888888",
            password="AdminPassword123!",
        )

        self.sp_user = Admin.objects.create_user(
            name="Ramesh Construction",
            email="ramesh@example.com",
            mobile_number="9777777777",
            password="VendorPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=False,
            verification_status="UNVERIFIED",
        )

        self.profile = ServiceProviderProfile.objects.create(
            user=self.sp_user,
            business_name="Ramesh Builders & Civil Works",
            owner_name="Ramesh Kumar",
            phone="9777777777",
            email="ramesh@example.com",
            city="Bhubaneswar",
            category="contractor",
            verification_status="pending",
            is_verified=False,
        )

    def test_admin_approves_business_onboarding(self):
        self.client.force_authenticate(user=self.admin)
        url = f"/api/service-providers/admin/{self.profile.id}/verify/"
        resp = self.client.post(url, {
            "action": "approve",
            "remarks": "Business profile verified and approved",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["verification_status"], "approved")
        self.assertTrue(resp.data["is_verified"])

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.verification_status, "approved")
        self.assertTrue(self.profile.is_verified)
        self.assertIsNotNone(self.profile.verified_at)
        self.assertEqual(self.profile.admin_remarks, "Business profile verified and approved")

    def test_admin_requests_revision_on_business_details(self):
        self.client.force_authenticate(user=self.admin)
        url = f"/api/service-providers/admin/{self.profile.id}/verify/"
        resp = self.client.post(url, {
            "action": "needs_revision",
            "remarks": "Please update your full business office address and operating hours.",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["verification_status"], "needs_revision")
        self.assertFalse(resp.data["is_verified"])

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.verification_status, "needs_revision")
        self.assertFalse(self.profile.is_verified)
        self.assertIn("operating hours", self.profile.admin_remarks)

        # Provider in needs_revision can edit and resubmit their business profile
        self.client.force_authenticate(user=self.sp_user)
        edit_resp = self.client.put(
            reverse("sp-my-profile"),
            {
                "address": "Plot 123, Saheed Nagar, Near Metro Station",
                "about": "Updated about section with full experience info",
            },
            format="json",
        )
        self.assertEqual(edit_resp.status_code, status.HTTP_200_OK)

        self.profile.refresh_from_db()
        # Automatically resets back to pending for admin review
        self.assertEqual(self.profile.verification_status, "pending")
        self.assertEqual(self.profile.address, "Plot 123, Saheed Nagar, Near Metro Station")

    def test_admin_rejects_business_onboarding(self):
        self.client.force_authenticate(user=self.admin)
        url = f"/api/service-providers/admin/{self.profile.id}/verify/"
        resp = self.client.post(url, {
            "action": "reject",
            "reason": "Business documentation is invalid and failed credibility check.",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["verification_status"], "rejected")
        self.assertFalse(resp.data["is_verified"])

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.verification_status, "rejected")
        self.assertFalse(self.profile.is_verified)
        self.assertEqual(self.profile.rejection_reason, "Business documentation is invalid and failed credibility check.")

    def test_lookup_by_formatted_id_and_user_id(self):
        self.client.force_authenticate(user=self.admin)
        formatted_id = f"SP-{self.profile.id:04d}"
        url_formatted = f"/api/service-providers/admin/{formatted_id}/verify/"
        resp_fmt = self.client.post(url_formatted, {"action": "approve"}, format="json")
        self.assertEqual(resp_fmt.status_code, status.HTTP_200_OK)

        # Reset back
        self.profile.verification_status = "pending"
        self.profile.is_verified = False
        self.profile.save()

        # By linked User user_id
        url_user_id = f"/api/service-providers/admin/{self.sp_user.user_id}/verify/"
        resp_uid = self.client.post(url_user_id, {"action": "approve"}, format="json")
        self.assertEqual(resp_uid.status_code, status.HTTP_200_OK)

        # By linked User integer pk
        self.profile.verification_status = "pending"
        self.profile.is_verified = False
        self.profile.save()

        url_user_pk = f"/api/service-providers/admin/{self.sp_user.id}/verify/"
        resp_upk = self.client.post(url_user_pk, {"action": "approve"}, format="json")
        self.assertEqual(resp_upk.status_code, status.HTTP_200_OK)

    def test_permission_denied_for_non_admin(self):
        self.client.force_authenticate(user=self.sp_user)
        url = f"/api/service-providers/admin/{self.profile.id}/verify/"
        resp = self.client.post(url, {"action": "approve"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_action_returns_400(self):
        self.client.force_authenticate(user=self.admin)
        url = f"/api/service-providers/admin/{self.profile.id}/verify/"
        resp = self.client.post(url, {"action": "unknown_action"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Invalid action", resp.data["detail"])

    def test_listing_creation_blocked_when_profile_in_needs_revision(self):
        # Authenticate provider with user.is_verified=True, but profile in needs_revision
        self.sp_user.is_verified = True
        self.sp_user.verification_status = "VERIFIED"
        self.sp_user.save()

        self.profile.verification_status = "needs_revision"
        self.profile.admin_remarks = "Please fix company address details"
        self.profile.save()

        self.client.force_authenticate(user=self.sp_user)
        post_resp = self.client.post(
            reverse("sp-listing-list-create"),
            {"title": "Civil Construction Project", "provider_type": "contractor"},
            format="json",
        )
        self.assertEqual(post_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(post_resp.data["code"], "BUSINESS_PROFILE_REVISION_REQUIRED")
        self.assertEqual(post_resp.data["admin_remarks"], "Please fix company address details")

    def test_listing_creation_blocked_when_profile_rejected(self):
        self.sp_user.is_verified = True
        self.sp_user.verification_status = "VERIFIED"
        self.sp_user.save()

        self.profile.verification_status = "rejected"
        self.profile.rejection_reason = "Unverified business credentials"
        self.profile.save()

        self.client.force_authenticate(user=self.sp_user)
        post_resp = self.client.post(
            reverse("sp-listing-list-create"),
            {"title": "Civil Construction Project", "provider_type": "contractor"},
            format="json",
        )
        self.assertEqual(post_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(post_resp.data["code"], "BUSINESS_PROFILE_REJECTED")

    def test_hard_rejection_locks_profile_updates(self):
        self.profile.verification_status = "rejected"
        self.profile.rejection_reason = "Fraudulent identity"
        self.profile.save()

        self.client.force_authenticate(user=self.sp_user)
        put_resp = self.client.put(
            reverse("sp-my-profile"),
            {"business_name": "Tampered Name Post Rejection"},
            format="json",
        )
        self.assertEqual(put_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(put_resp.data["code"], "PROFILE_REJECTED_LOCKED")

    def test_profile_resubmit_endpoint(self):
        self.profile.verification_status = "needs_revision"
        self.profile.save()

        self.client.force_authenticate(user=self.sp_user)
        resubmit_resp = self.client.post(reverse("sp-profile-resubmit"))
        self.assertEqual(resubmit_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resubmit_resp.data["verification_status"], "pending")

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.verification_status, "pending")

        # Calling resubmit when already approved returns 400
        self.profile.verification_status = "approved"
        self.profile.is_verified = True
        self.profile.save()

        approved_resubmit = self.client.post(reverse("sp-profile-resubmit"))
        self.assertEqual(approved_resubmit.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_metrics_counters(self):
        self.client.force_authenticate(user=self.admin)
        metrics_resp = self.client.get(reverse("admin-sp-list-create") + "?metrics=true")
        self.assertEqual(metrics_resp.status_code, status.HTTP_200_OK)
        self.assertIn("total", metrics_resp.data)
        self.assertIn("pending", metrics_resp.data)
        self.assertIn("needs_revision", metrics_resp.data)
        self.assertIn("approved", metrics_resp.data)
        self.assertIn("rejected", metrics_resp.data)

    def test_verification_status_endpoint_returns_business_details(self):
        self.profile.verification_status = "needs_revision"
        self.profile.admin_remarks = "Need clearer license photo"
        self.profile.save()

        self.client.force_authenticate(user=self.sp_user)
        status_resp = self.client.get(reverse("sp-verification-status"))
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(status_resp.data["business_verification_status"], "needs_revision")
        self.assertEqual(status_resp.data["business_admin_remarks"], "Need clearer license photo")
        self.assertFalse(status_resp.data["can_post_listings"])
        self.assertEqual(status_resp.data["popup_title"], "Action Required: Business Profile Revision")


class ProviderServiceListingEditRequestTests(APITestCase):
    """
    Test suite for post-approval Service Provider listing edit requests & admin moderation.
    Ensures zero downtime for live listings while allowing providers to submit modifications
    and admins to review, approve, or reject with remarks.
    """

    def setUp(self):
        from decimal import Decimal
        from datetime import timedelta
        from django.utils import timezone
        from LoginAccess.models import Admin, UserRoles
        from ServiceProvider.models import (
            ServiceProviderProfile,
            ServiceCategory,
            ProviderServiceListing,
            ServiceListingStatus,
            ProviderServiceListingEditRequest,
            ServiceListingEditRequestStatus,
        )

        # Provider user & profile
        self.provider_user = Admin.objects.create_user(
            name="Ramesh Pest Control",
            email="ramesh_pest@example.com",
            mobile_number="9876543210",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="Ramesh Pest Solutions",
            owner_name="Ramesh",
            category=ServiceCategory.PEST_CONTROL,
            phone="9876543210",
            city="Bhubaneswar",
            is_verified=True,
            is_active=True,
        )

        # Another provider user (to test authorization boundaries)
        self.other_user = Admin.objects.create_user(
            name="Other Provider",
            email="other_sp@example.com",
            mobile_number="9876543211",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
        )

        # Admin user
        self.admin = Admin.objects.create_superuser(
            name="Admin User",
            email="admin_review@example.com",
            mobile_number="9876599988",
            password="SuperPassword123!",
        )

        # Live published service listing (ACTIVE after payment)
        self.listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Professional Pest Control",
            business_name="Ramesh Pest Solutions",
            contact_person="Ramesh",
            phone="9876543210",
            city="Bhubaneswar",
            provider_type=ServiceCategory.PEST_CONTROL,
            price_starting=Decimal("500.00"),
            price_unit="per service",
            description="Original description of pest control services.",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            approved_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=60),
        )

    def test_approved_and_active_listing_locked_direct_edit_suggests_request_edit(self):
        """Direct PATCH without request_edit flag returns 403 LOCKED_AFTER_APPROVAL with request_edit_url."""
        self.client.force_authenticate(user=self.provider_user)
        url = reverse("sp-listing-detail", kwargs={"identifier": self.listing.listing_id})
        resp = self.client.patch(url, {"title": "Sneaked In Title"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(resp.data.get("code"), "LOCKED_AFTER_APPROVAL")
        self.assertTrue(resp.data.get("can_request_edit"))
        self.assertIn("request-edit", resp.data.get("request_edit_url"))

    def test_provider_submits_edit_request_on_active_listing(self):
        """Provider submits an edit request via /request-edit/. Listing remains live with old data while request is PENDING."""
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus

        self.client.force_authenticate(user=self.provider_user)
        url = reverse("sp-listing-request-edit", kwargs={"identifier": self.listing.listing_id})
        payload = {
            "title": "Eco-Friendly Premium Pest Control",
            "price_starting": "750.00",
            "provider_notes": "Updated summer discount pricing and chemical details.",
            "description": "Upgraded chemical-free pest control methods with warranty.",
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["status"], "success")
        self.assertEqual(resp.data["data"]["status"], ServiceListingEditRequestStatus.PENDING)
        self.assertEqual(resp.data["data"]["requested_changes"]["title"], "Eco-Friendly Premium Pest Control")

        # Crucial: Live listing data remains UNCHANGED in the database
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title, "Professional Pest Control")
        self.assertEqual(self.listing.price_starting, Decimal("500.00"))
        self.assertEqual(self.listing.status, "active")
        self.assertTrue(self.listing.is_active)

    def test_submitting_again_updates_existing_pending_request(self):
        """Submitting changes while an edit request is already pending updates the existing pending request."""
        from ServiceProvider.models import ProviderServiceListingEditRequest

        self.client.force_authenticate(user=self.provider_user)
        url = reverse("sp-listing-request-edit", kwargs={"identifier": self.listing.listing_id})

        # 1st submission
        resp1 = self.client.post(url, {"title": "Title Version 1"}, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)
        req_id = resp1.data["data"]["id"]

        # 2nd submission
        resp2 = self.client.post(url, {"title": "Title Version 2", "price_starting": "800.00"}, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(resp2.data["data"]["id"], req_id)
        self.assertEqual(resp2.data["data"]["requested_changes"]["title"], "Title Version 2")
        self.assertEqual(resp2.data["data"]["requested_changes"]["price_starting"], "800.00")

        # Only one pending request in DB
        self.assertEqual(ProviderServiceListingEditRequest.objects.filter(listing=self.listing).count(), 1)

    def test_admin_lists_pending_edit_requests_and_views_diff(self):
        """Admin can list pending edit requests and view field-by-field diff comparison."""
        self.client.force_authenticate(user=self.provider_user)
        req_url = reverse("sp-listing-request-edit", kwargs={"identifier": self.listing.listing_id})
        self.client.post(req_url, {"title": "Brand New Title", "price_starting": "999.00"}, format="json")

        self.client.force_authenticate(user=self.admin)
        list_url = reverse("admin-sp-listing-edit-requests-list")
        list_resp = self.client.get(list_url)
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(list_resp.data["count"], 1)

        req_id = list_resp.data["results"][0]["id"]
        detail_url = reverse("admin-sp-listing-edit-request-detail", kwargs={"request_id": req_id})
        detail_resp = self.client.get(detail_url)
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        diff = detail_resp.data["differences"]
        self.assertIn("title", diff)
        self.assertEqual(diff["title"]["current"], "Professional Pest Control")
        self.assertEqual(diff["title"]["proposed"], "Brand New Title")

    def test_admin_approves_edit_request_applies_changes_to_live_listing(self):
        """Admin approval applies proposed changes to the live listing, keeps it ACTIVE, and records remarks."""
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus

        edit_req = ProviderServiceListingEditRequest.objects.create(
            listing=self.listing,
            provider=self.profile,
            user=self.provider_user,
            requested_changes={
                "title": "Approved New Title",
                "price_starting": "850.00",
                "description": "Approved new description with warranty.",
            },
            provider_notes="Price adjusted for inflation.",
            status=ServiceListingEditRequestStatus.PENDING,
        )

        self.client.force_authenticate(user=self.admin)
        review_url = reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": edit_req.id})
        resp = self.client.post(review_url, {
            "action": "approve",
            "admin_remarks": "Pricing verified and approved.",
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["data"]["status"], "approved")
        self.assertEqual(resp.data["data"]["admin_remarks"], "Pricing verified and approved.")

        # Listing in DB has the updated changes
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title, "Approved New Title")
        self.assertEqual(self.listing.price_starting, Decimal("850.00"))
        self.assertEqual(self.listing.description, "Approved new description with warranty.")
        self.assertEqual(self.listing.status, "active")
        self.assertTrue(self.listing.is_active)

    def test_admin_rejects_edit_request_with_remarks_keeps_live_listing_untouched(self):
        """Admin rejection keeps the live listing unchanged and requires remarks."""
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus

        edit_req = ProviderServiceListingEditRequest.objects.create(
            listing=self.listing,
            provider=self.profile,
            user=self.provider_user,
            requested_changes={
                "title": "Unapproved Crazy Title",
                "price_starting": "10.00",
            },
            status=ServiceListingEditRequestStatus.PENDING,
        )

        self.client.force_authenticate(user=self.admin)
        review_url = reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": edit_req.id})

        # Reject without remarks -> fails validation
        fail_resp = self.client.post(review_url, {"action": "reject"}, format="json")
        self.assertEqual(fail_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("admin_remarks", fail_resp.data)

        # Reject with valid remark
        resp = self.client.post(review_url, {
            "action": "reject",
            "admin_remarks": "Price is below minimum allowed rate for pest control category.",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["data"]["status"], "rejected")

        # Live listing remains 100% untouched
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title, "Professional Pest Control")
        self.assertEqual(self.listing.price_starting, Decimal("500.00"))
        self.assertTrue(self.listing.is_active)

    def test_provider_cancels_pending_edit_request(self):
        """Provider can cancel their pending edit request before admin reviews it."""
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus

        edit_req = ProviderServiceListingEditRequest.objects.create(
            listing=self.listing,
            provider=self.profile,
            user=self.provider_user,
            requested_changes={"title": "Cancelled Title"},
            status=ServiceListingEditRequestStatus.PENDING,
        )

        self.client.force_authenticate(user=self.provider_user)
        cancel_url = reverse(
            "sp-listing-cancel-edit-request",
            kwargs={"identifier": self.listing.listing_id, "request_id": edit_req.id},
        )
        resp = self.client.post(cancel_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["data"]["status"], "cancelled")

        edit_req.refresh_from_db()
        self.assertEqual(edit_req.status, ServiceListingEditRequestStatus.CANCELLED)

    def test_patch_with_request_edit_flag_delegates_to_edit_request(self):
        """Calling PATCH on active listing with request_edit=True delegates cleanly to edit request."""
        self.client.force_authenticate(user=self.provider_user)
        url = reverse("sp-listing-detail", kwargs={"identifier": self.listing.listing_id})
        payload = {
            "title": "Delegated Patch Title",
            "request_edit": True,
            "provider_notes": "Submitted via unified patch",
        }
        resp = self.client.patch(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["status"], "success")
        self.assertEqual(resp.data["data"]["requested_changes"]["title"], "Delegated Patch Title")

    def test_unauthorized_provider_cannot_submit_or_view_edit_requests(self):
        """Another provider cannot submit or view edit requests for a listing they do not own."""
        self.client.force_authenticate(user=self.other_user)
        url = reverse("sp-listing-request-edit", kwargs={"identifier": self.listing.listing_id})
        resp = self.client.post(url, {"title": "Hacked Title"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_provider_cannot_change_category_via_edit_request(self):
        """Guardrail: provider_type cannot be changed via edit request."""
        self.client.force_authenticate(user=self.provider_user)
        url = reverse("sp-listing-request-edit", kwargs={"identifier": self.listing.listing_id})
        resp = self.client.post(url, {"provider_type": "contractor", "title": "Attempted Category Switch"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("provider_type", resp.data)

    def test_admin_partial_approval_with_override_changes(self):
        """Admin can selectively modify or override proposed changes prior to approval."""
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus

        edit_req = ProviderServiceListingEditRequest.objects.create(
            listing=self.listing,
            provider=self.profile,
            user=self.provider_user,
            requested_changes={
                "title": "Provider Dream Title",
                "price_starting": "1.00",
                "description": "Provider description.",
            },
            status=ServiceListingEditRequestStatus.PENDING,
        )

        self.client.force_authenticate(user=self.admin)
        review_url = reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": edit_req.id})
        resp = self.client.post(review_url, {
            "action": "approve",
            "admin_remarks": "Adjusted price to meet category floor.",
            "approved_changes": {
                "title": "Provider Dream Title",
                "price_starting": "550.00",
                "description": "Provider description.",
            },
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title, "Provider Dream Title")
        self.assertEqual(self.listing.price_starting, Decimal("550.00"))

    def test_admin_conflict_detection_requires_force(self):
        """If live listing was modified after edit request was created, approval returns 409 unless force=true."""
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus
        import time

        edit_req = ProviderServiceListingEditRequest.objects.create(
            listing=self.listing,
            provider=self.profile,
            user=self.provider_user,
            requested_changes={"title": "Stale Edit Proposal"},
            status=ServiceListingEditRequestStatus.PENDING,
        )

        # Simulate direct modification to live listing after request creation
        time.sleep(0.01)
        self.listing.updated_at = timezone.now() + timedelta(seconds=1)
        self.listing.save(update_fields=["updated_at"])

        self.client.force_authenticate(user=self.admin)
        review_url = reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": edit_req.id})

        # Without force -> 409 Conflict
        conflict_resp = self.client.post(review_url, {"action": "approve"}, format="json")
        self.assertEqual(conflict_resp.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(conflict_resp.data.get("code"), "EDIT_CONFLICT")

        # With force=True -> approval proceeds
        ok_resp = self.client.post(review_url, {"action": "approve", "force": True}, format="json")
        self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title, "Stale Edit Proposal")

    def test_venue_spaces_staged_and_applied_upon_approval(self):
        """Venue hall spaces in requested_changes are created on listing upon admin approval."""
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus

        edit_req = ProviderServiceListingEditRequest.objects.create(
            listing=self.listing,
            provider=self.profile,
            user=self.provider_user,
            requested_changes={
                "spaces": [
                    {
                        "name": "Emerald Banquet Hall",
                        "space_type": "hall",
                        "price": "35000.00",
                        "area_sqft": 4500,
                        "capacity_seating": 300,
                        "capacity_floating": 500,
                    }
                ]
            },
            status=ServiceListingEditRequestStatus.PENDING,
        )

        self.client.force_authenticate(user=self.admin)
        review_url = reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": edit_req.id})
        resp = self.client.post(review_url, {"action": "approve"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        hall = self.listing.spaces.filter(name="Emerald Banquet Hall").first()
        self.assertIsNotNone(hall)
        self.assertEqual(hall.area_sqft, 4500)
        self.assertEqual(hall.price, Decimal("35000.00"))

    def test_staged_gallery_images_applied_upon_approval(self):
        """Uploaded gallery images are staged and merged into listing gallery images upon approval."""
        from ServiceProvider.models import ProviderServiceListingEditMedia

        # Simple 1x1 GIF
        gif = (
            b"\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00"
            b"\xff\xff\xff\x00\x00\x00\x21\xf9\x04\x01\x00\x00\x00"
            b"\x00\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02"
            b"\x44\x01\x00\x3b"
        )
        img_file = SimpleUploadedFile("gallery_test.gif", gif, content_type="image/gif")

        self.client.force_authenticate(user=self.provider_user)
        url = reverse("sp-listing-request-edit", kwargs={"identifier": self.listing.listing_id})
        post_resp = self.client.post(url, {
            "title": "Title With Image",
            "gallery_images": [img_file],
        }, format="multipart")
        self.assertEqual(post_resp.status_code, status.HTTP_201_CREATED)

        req_id = post_resp.data["data"]["id"]
        self.assertEqual(ProviderServiceListingEditMedia.objects.filter(edit_request_id=req_id).count(), 1)

        # Admin approves
        self.client.force_authenticate(user=self.admin)
        review_url = reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": req_id})
        app_resp = self.client.post(review_url, {"action": "approve"})
        self.assertEqual(app_resp.status_code, status.HTTP_200_OK)

        # Image is now attached to listing
        self.assertEqual(self.listing.gallery_images.count(), 1)


class ServiceProviderBookingMultiRoleTests(APITestCase):
    """
    Unit tests verifying:
    1. Self-booking guard: service providers cannot book their own services or venues.
    2. Service providers can book other providers and view placed bookings via as_customer=true.
    3. Builders, Owners, and Builder Agents can book services without company/agent name mismatch.
    4. Authenticated users have customer contact details auto-populated when omitted.
    """

    def setUp(self):
        from LoginAccess.models import Admin, UserRoles
        from ServiceProvider.models import ServiceProviderProfile, ProviderServiceListing, ServiceCategory, ServiceListingStatus
        from Builder.models import BuilderProfile

        # Provider 1 (Interior Designer)
        self.provider1_user = Admin.objects.create_user(
            name="Vikram Designer",
            email="vikram_p1@example.com",
            mobile_number="9876500001",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
        )
        self.provider1_profile = ServiceProviderProfile.objects.create(
            user=self.provider1_user,
            business_name="Vikram Luxury Interiors",
            owner_name="Vikram Designer",
            category=ServiceCategory.INTERIOR,
            phone="9876500001",
            city="Bhubaneswar",
            is_verified=True,
            is_active=True,
        )
        self.listing1 = ProviderServiceListing.objects.create(
            user=self.provider1_user,
            provider=self.provider1_profile,
            provider_type="interior",
            title="Luxury Home Interior Design",
            business_name="Vikram Luxury Interiors",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )

        # Provider 2 (Banquet Hall / Venue)
        self.provider2_user = Admin.objects.create_user(
            name="Ramesh Venue Host",
            email="ramesh_p2@example.com",
            mobile_number="9876500002",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
        )
        self.provider2_profile = ServiceProviderProfile.objects.create(
            user=self.provider2_user,
            business_name="Grand Palace Banquet",
            owner_name="Ramesh Venue Host",
            category=ServiceCategory.VENUE_HALL,
            phone="9876500002",
            city="Bhubaneswar",
            is_verified=True,
            is_active=True,
        )
        self.listing2 = ProviderServiceListing.objects.create(
            user=self.provider2_user,
            provider=self.provider2_profile,
            provider_type="banquet",
            title="Grand Palace Royal Ballroom",
            business_name="Grand Palace Banquet",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
        )

        # Builder User
        self.builder_user = Admin.objects.create_user(
            name="Apex Builder Admin",
            email="apex_builder@example.com",
            mobile_number="9876500003",
            password="StrongPassword123!",
            role=UserRoles.BUILDER,
            is_active=True,
            is_verified=True,
        )
        self.builder_profile = BuilderProfile.objects.create(
            user=self.builder_user,
            company_name="Apex Infrastructure Ltd",
            contact_person="Alok Apex",
            contact_mobile="9876500033",
            contact_email="alok@apexinfra.com",
            city="Bhubaneswar",
        )

        # Builder Agent User
        self.agent_user = Admin.objects.create_user(
            name="Suresh Agent",
            email="suresh_agent@example.com",
            mobile_number="9876500004",
            password="StrongPassword123!",
            role=UserRoles.BUILDER_AGENT,
            is_active=True,
            is_verified=True,
        )

        # Owner User
        self.owner_user = Admin.objects.create_user(
            name="Manoj Owner",
            email="manoj_owner@example.com",
            mobile_number="9876500005",
            password="StrongPassword123!",
            role=UserRoles.OWNER,
            is_active=True,
            is_verified=True,
        )

    def test_provider_cannot_book_own_service(self):
        """Service provider attempting to book their own profile or listing is blocked."""
        self.client.force_authenticate(user=self.provider1_user)
        booking_url = reverse("sp-booking-list-create")

        # 1. Attempt to book own provider profile directly
        resp = self.client.post(booking_url, {
            "provider": self.provider1_profile.id,
            "service_type": "Home Interior",
            "message": "Self booking test",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("You cannot book your own service", str(resp.data))

        # 2. Attempt to book own service listing
        resp2 = self.client.post(booking_url, {
            "service_listing": self.listing1.id,
            "service_type": "Home Interior",
            "message": "Self booking listing test",
        }, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("You cannot book your own service", str(resp2.data))

    def test_provider_can_book_another_provider_and_view_placed_bookings(self):
        """Provider 1 books Provider 2's venue; can view under as_customer=true."""
        self.client.force_authenticate(user=self.provider1_user)
        booking_url = reverse("sp-booking-list-create")

        resp = self.client.post(booking_url, {
            "service_listing": self.listing2.id,
            "service_type": "Banquet Hall Booking",
            "preferred_date": "2026-12-15",
            "preferred_time_slot": "10am-1pm",
            "message": "Booking banquet hall for family event.",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(resp.data["success"])
        booking_id = resp.data["booking_id"]

        # Default GET /bookings/ for Provider 1 returns bookings RECEIVED by Provider 1 (should be 0)
        get_resp = self.client.get(booking_url)
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp.data["count"], 0)

        # GET /bookings/?as_customer=true returns bookings PLACED by Provider 1 (should be 1)
        cust_resp = self.client.get(f"{booking_url}?as_customer=true")
        self.assertEqual(cust_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(cust_resp.data["count"], 1)
        self.assertEqual(cust_resp.data["results"][0]["booking_id"], booking_id)
        self.assertEqual(cust_resp.data["results"][0]["provider_name"], "Grand Palace Banquet")

    def test_builder_booking_does_not_mismatch_company_name(self):
        """Builder sending company_name does not confuse builder company with service provider."""
        self.client.force_authenticate(user=self.builder_user)
        booking_url = reverse("sp-booking-list-create")

        resp = self.client.post(booking_url, {
            "service_listing": self.listing1.id,
            "company_name": "Apex Infrastructure Ltd",
            "contact_person": "Alok Apex",
            "phone": "9876500033",
            "message": "Need interior design for new model apartment.",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        booking_data = resp.data["data"]
        # The provider MUST be Vikram Luxury Interiors, NOT an accidental lookup for Apex
        self.assertEqual(booking_data["provider_name"], "Vikram Luxury Interiors")
        self.assertEqual(booking_data["customer_name"], "Alok Apex")
        self.assertEqual(booking_data["customer_mobile"], "9876500033")
        self.assertEqual(booking_data["customer_role"], "BUILDER")

    def test_builder_agent_booking_does_not_mismatch_agent_name(self):
        """Builder agent sending agent_name and agent_mobile maps to customer details."""
        self.client.force_authenticate(user=self.agent_user)
        booking_url = reverse("sp-booking-list-create")

        resp = self.client.post(booking_url, {
            "service_listing": self.listing1.id,
            "agent_name": "Suresh Agent",
            "agent_mobile": "9876500004",
            "message": "Inquiring interior packages for client.",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        booking_data = resp.data["data"]
        self.assertEqual(booking_data["provider_name"], "Vikram Luxury Interiors")
        self.assertEqual(booking_data["customer_name"], "Suresh Agent")
        self.assertEqual(booking_data["customer_mobile"], "9876500004")
        self.assertEqual(booking_data["customer_role"], "BUILDER_AGENT")

    def test_owner_authenticated_booking_autofills_missing_customer_info(self):
        """When an owner books without typing name/phone, details are auto-populated from user."""
        self.client.force_authenticate(user=self.owner_user)
        booking_url = reverse("sp-booking-list-create")

        resp = self.client.post(booking_url, {
            "service_listing": self.listing2.id,
            "service_type": "Banquet Hall Booking",
            "message": "Need venue for anniversary party.",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        booking_data = resp.data["data"]
        # Auto-populated from owner_user account
        self.assertEqual(booking_data["customer_name"], "Manoj Owner")
        self.assertEqual(booking_data["customer_mobile"], "9876500005")
        self.assertEqual(booking_data["customer_role"], "OWNER")


from unittest.mock import patch
from LoginAccess.models import InAppNotification
from ServiceProvider.models import ServiceCategory


class ServiceProviderServiceListingWorkflowTests(APITestCase):
    """
    End-to-end test suite for the new Service Provider Service Listing Workflow:
    1. Business onboarding remains separate & prerequisite (`is_verified=True`).
    2. Upfront plan selection (`selected_plan_id`) during service listing creation.
    3. Admin moderation actions: APPROVE/ACCEPT, NEEDS_REVISION, REJECT, PLAN_OVERRIDE, REMOVE_OVERRIDE.
    4. Dedicated locked payment page displaying crossed-out original catalog price vs custom override discount,
       savings percentage, 14-day approval validity countdown, and `can_change_plan: False`.
    5. Approval validity expiration guard + override deadlock breaker (`revert_override: True`).
    6. Payment verification activating listing LIVE (`status='active'`, `is_active=True`).
    7. Zero-downtime Edit Request lifecycle with cycle-scoped quota, Admin `needs_revision`, `reset_quota`, `approve`, `reject`.
    8. Non-renewable custom override plans & override flag clearing on standard renewal.
    """

    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType

        rz_patcher = patch("LoginAccess.services.RazorpayClient")
        mock_rz_cls = rz_patcher.start()
        self.addCleanup(rz_patcher.stop)
        mock_rz = mock_rz_cls.return_value
        mock_rz.is_mock = False
        mock_rz.client = True
        mock_rz.create_order.side_effect = lambda amount, **kwargs: {"id": f"order_test_{amount}"}
        mock_rz.verify_signature.return_value = True

        self.provider_user = Admin.objects.create_user(
            name="Priya Interior Studio",
            email="priya_sp_wf@example.com",
            mobile_number="9876501111",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="Priya Luxury Interiors",
            owner_name="Priya Das",
            category=ServiceCategory.INTERIOR,
            phone="9876501111",
            city="Bhubaneswar",
            is_verified=True,
            is_active=True,
        )
        self.other_provider = Admin.objects.create_user(
            name="Other SP",
            email="other_sp_wf@example.com",
            mobile_number="9876501112",
            password="StrongPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.admin = Admin.objects.create_superuser(
            name="SP Workflow Admin",
            email="sp_wf_admin@example.com",
            mobile_number="9876509999",
            password="SuperPassword123!",
        )

        self.plan_standard = SubscriptionPlan.objects.create(
            name="SP Standard 60D Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            plan_type=PlanType.SUBSCRIPTION,
            price=Decimal("2000.00"),
            duration_days=60,
            listing_duration_days=60,
            max_listings=1,
            is_active=True,
        )
        self.plan_premium = SubscriptionPlan.objects.create(
            name="SP Premium Pack Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            plan_type=PlanType.SUBSCRIPTION,
            price=Decimal("4999.00"),
            duration_days=90,
            listing_duration_days=90,
            max_listings=5,
            is_active=True,
        )
        self.plan_owner = SubscriptionPlan.objects.create(
            name="Owner Listing Plan",
            role_type=PlanRole.OWNER,
            plan_type=PlanType.POST_PLAN,
            price=Decimal("499.00"),
            duration_days=30,
            is_active=True,
        )

    def test_upfront_plan_selection_locks_plan_and_blocks_cross_role_plans(self):
        """Provider selects plan in the last step of service creation; plan goes to admin and locks against tampering."""
        self.client.force_authenticate(user=self.provider_user)
        create_url = reverse("sp-listing-list-create")

        # Cross-role plan rejected
        bad_resp = self.client.post(create_url, {
            "title": "Cross Role Attempt",
            "provider_type": "interior",
            "city": "Bhubaneswar",
            "selected_plan_id": self.plan_owner.id,
        }, format="json")
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid SP plan accepted
        ok_resp = self.client.post(create_url, {
            "title": "Priya Full Turnkey Interior Package",
            "provider_type": "interior",
            "city": "Bhubaneswar",
            "price_starting": "45000.00",
            "selected_plan_id": self.plan_standard.id,
        }, format="json")
        self.assertEqual(ok_resp.status_code, status.HTTP_201_CREATED, ok_resp.data)
        data = ok_resp.data["data"]
        self.assertEqual(data["status"], "pending_approval")
        self.assertEqual(data["selected_plan"], self.plan_standard.id)
        self.assertEqual(Decimal(str(data["selected_plan_price"])), Decimal("2000.00"))
        self.assertFalse(data["is_active"])

        listing_id = data["listing_id"]

        # Admin reviews & approves
        self.client.force_authenticate(user=self.admin)
        app_url = reverse("admin-sp-listing-approval", kwargs={"identifier": listing_id})
        app_resp = self.client.post(app_url, {"action": "accept"}, format="json")
        self.assertEqual(app_resp.status_code, status.HTTP_200_OK)

        # Provider opens payment page -> locked plan shown, can_change_plan=False
        self.client.force_authenticate(user=self.provider_user)
        pay_page_url = reverse("sp-listing-payment-page", kwargs={"identifier": listing_id})
        pp_resp = self.client.get(pay_page_url)
        self.assertEqual(pp_resp.status_code, status.HTTP_200_OK, pp_resp.data)
        self.assertFalse(pp_resp.data["can_change_plan"])
        self.assertTrue(pp_resp.data["can_activate_plan"])
        self.assertEqual(pp_resp.data["amount_due"], 2000.0)
        self.assertEqual(pp_resp.data["selected_plan"]["id"], self.plan_standard.id)
        self.assertFalse(pp_resp.data["has_override"])

        # Attempt to swap to premium plan at activate-plan -> blocked
        act_url = reverse("sp-listing-activate-plan", kwargs={"identifier": listing_id})
        tamper_resp = self.client.post(act_url, {"plan_id": self.plan_premium.id}, format="json")
        self.assertEqual(tamper_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(tamper_resp.data["can_change_plan"])

    def test_admin_plan_override_shows_crossed_original_price_and_goes_live_after_payment(self):
        """
        Admin applies PLAN_OVERRIDE (and REMOVE_OVERRIDE); provider sees crossed catalog price + discounted price,
        activates payment order at discounted price, verifies payment, and goes LIVE.
        """
        self.client.force_authenticate(user=self.provider_user)
        create_resp = self.client.post(reverse("sp-listing-list-create"), {
            "title": "Priya Custom Kitchen Interiors",
            "provider_type": "interior",
            "city": "Cuttack",
            "price_starting": "35000.00",
            "selected_plan_id": self.plan_standard.id,
        }, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        listing_id = create_resp.data["data"]["listing_id"]

        # Admin overrides price from ₹2000 -> ₹1200 with dynamic plan
        self.client.force_authenticate(user=self.admin)
        app_url = reverse("admin-sp-listing-approval", kwargs={"identifier": listing_id})
        ovr_resp = self.client.post(app_url, {
            "action": "PLAN_OVERRIDE",
            "override_plan_name": "Festive SP Special Offer",
            "override_price": "1200.00",
            "override_reason": "40% Launch Partner Discount",
        }, format="json")
        self.assertEqual(ovr_resp.status_code, status.HTTP_200_OK, ovr_resp.data)
        self.assertTrue(ovr_resp.data["data"]["is_plan_overridden"])
        self.assertEqual(Decimal(str(ovr_resp.data["data"]["override_price"])), Decimal("1200.00"))

        # Check multi-tenant isolation: other provider must NOT see this custom plan in available-plans
        other_profile = ServiceProviderProfile.objects.create(
            user=self.other_provider,
            business_name="Other Interior Studio",
            owner_name="Other SP",
            category=ServiceCategory.INTERIOR,
            phone="9876501112",
            city="Puri",
            is_verified=True,
            is_active=True,
        )
        self.client.force_authenticate(user=self.other_provider)
        other_listing = ProviderServiceListing.objects.create(
            user=self.other_provider,
            provider=other_profile,
            title="Other SP Service",
            provider_type="interior",
            city="Puri",
            status=ServiceListingStatus.APPROVED,
        )
        other_avail = self.client.get(reverse("sp-listing-available-plans", kwargs={"identifier": other_listing.listing_id}))
        self.assertEqual(other_avail.status_code, status.HTTP_200_OK)
        other_plan_names = [p["name"] for p in other_avail.data["available_plans"]]
        self.assertNotIn("Festive SP Special Offer", other_plan_names)

        # Provider visits payment-page -> original price crossed out, discounted price highlighted
        self.client.force_authenticate(user=self.provider_user)
        pp_resp = self.client.get(reverse("sp-listing-payment-page", kwargs={"identifier": listing_id}))
        self.assertEqual(pp_resp.status_code, status.HTTP_200_OK, pp_resp.data)
        self.assertTrue(pp_resp.data["has_override"])
        self.assertTrue(pp_resp.data["is_plan_overridden"])
        self.assertEqual(pp_resp.data["original_plan"]["price"], 2000.0)
        self.assertTrue(pp_resp.data["original_plan"]["is_crossed_out"])
        self.assertEqual(pp_resp.data["payable_plan"]["price"], 1200.0)
        self.assertTrue(pp_resp.data["payable_plan"]["is_override"])
        self.assertFalse(pp_resp.data["payable_plan"]["is_crossed_out"])
        self.assertEqual(pp_resp.data["discount_amount"], 800.0)
        self.assertEqual(pp_resp.data["discount_percentage"], 40.0)
        self.assertEqual(pp_resp.data["amount_due"], 1200.0)

        # Provider checks action_section on detail API
        detail_resp = self.client.get(reverse("sp-listing-detail", kwargs={"identifier": listing_id}))
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        action_sec = detail_resp.data["action_section"]
        self.assertEqual(action_sec["type"], "MAKE_PAYMENT")
        self.assertTrue(action_sec["original_plan"]["is_crossed_out"])
        self.assertEqual(action_sec["payable_plan"]["price"], 1200.0)

        # Provider initiates Razorpay order & verifies payment -> goes LIVE
        act_url = reverse("sp-listing-activate-plan", kwargs={"identifier": listing_id})
        act_resp = self.client.post(act_url, {}, format="json")
        self.assertEqual(act_resp.status_code, status.HTTP_200_OK, act_resp.data)
        self.assertEqual(act_resp.data["status"], "payment_required")
        self.assertEqual(act_resp.data["amount"], 1200.0)
        self.assertEqual(act_resp.data["amount_paise"], 120000)
        rz_order_id = act_resp.data["razorpay_order_id"]

        verify_url = reverse("sp-listing-verify-plan-payment", kwargs={"identifier": listing_id})
        v_resp = self.client.post(verify_url, {
            "razorpay_order_id": rz_order_id,
            "razorpay_payment_id": "pay_mock_sp_ovr_01",
            "razorpay_signature": "sig_mock",
        }, format="json")
        self.assertEqual(v_resp.status_code, status.HTTP_200_OK, v_resp.data)
        self.assertEqual(v_resp.data["status"], "published")
        self.assertTrue(v_resp.data["is_active"])
        self.assertEqual(v_resp.data["amount_paid"], 1200.0)

        listing = ProviderServiceListing.objects.get(listing_id=listing_id)
        self.assertEqual(listing.status, ServiceListingStatus.ACTIVE)
        self.assertTrue(listing.is_active)
        self.assertTrue(listing.is_live)

        # Verify override Notification routed to payment-page AND Live notification fired on payment
        ovr_notif = InAppNotification.objects.filter(
            recipient=self.provider_user,
            action_url__icontains="payment-page",
        ).order_by("-created_at").first()
        self.assertIsNotNone(ovr_notif)
        self.assertIn("payment-page", ovr_notif.action_url)
        self.assertIn("special custom plan", ovr_notif.message)
        live_notif = InAppNotification.objects.filter(
            recipient=self.provider_user,
            title__icontains="Live",
        ).order_by("-created_at").first()
        self.assertIsNotNone(live_notif)

        # Test REMOVE_OVERRIDE works on an unpaid approved listing
        l2 = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Remove Override Service",
            provider_type="interior",
            city="Puri",
            selected_plan=self.plan_standard,
            selected_plan_name=self.plan_standard.name,
            selected_plan_price=self.plan_standard.price,
            status=ServiceListingStatus.APPROVED,
            approved_at=timezone.now(),
            is_plan_overridden=True,
            override_price=Decimal("999.00"),
            override_plan_name="Temporary Deal",
        )
        self.client.force_authenticate(user=self.admin)
        rem_resp = self.client.post(
            reverse("admin-sp-listing-approval", kwargs={"identifier": l2.listing_id}),
            {"action": "REMOVE_OVERRIDE"},
            format="json",
        )
        self.assertEqual(rem_resp.status_code, status.HTTP_200_OK)
        l2.refresh_from_db()
        self.assertFalse(l2.is_plan_overridden)
        self.assertIsNone(l2.override_price)
        self.assertEqual(l2.selected_plan_price, Decimal("2000.00"))

    def test_approval_expiration_and_override_deadlock_breaker(self):
        """Expired custom override blocks self-extension until provider passes `revert_override: True`."""
        past = timezone.now() - timedelta(days=20)
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Expired Override Service",
            provider_type="interior",
            city="Bhubaneswar",
            selected_plan=self.plan_standard,
            selected_plan_name=self.plan_standard.name,
            selected_plan_price=self.plan_standard.price,
            status=ServiceListingStatus.APPROVED,
            approved_at=past,
            approval_valid_until=past + timedelta(days=14),
            is_active=False,
            is_plan_overridden=True,
            override_price=Decimal("999.00"),
            override_plan_name="Expired Deal",
        )

        self.client.force_authenticate(user=self.provider_user)

        # Payment page returns 400 APPROVAL_EXPIRED with can_revert_override_to_extend=True
        pp_resp = self.client.get(reverse("sp-listing-payment-page", kwargs={"identifier": listing.listing_id}))
        self.assertEqual(pp_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(pp_resp.data["is_approval_expired"])
        self.assertFalse(pp_resp.data["can_extend_approval"])
        self.assertTrue(pp_resp.data["can_revert_override_to_extend"])

        # Attempting extend-approval without revert_override -> 400
        ext_url = reverse("sp-listing-extend-approval", kwargs={"identifier": listing.listing_id})
        blk_resp = self.client.post(ext_url, {}, format="json")
        self.assertEqual(blk_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(blk_resp.data["code"], "OVERRIDE_EXTENSION_BLOCKED")

        # Passing revert_override=True discards discount and extends validity by 14 days
        ok_resp = self.client.post(ext_url, {"revert_override": True}, format="json")
        self.assertEqual(ok_resp.status_code, status.HTTP_200_OK, ok_resp.data)
        self.assertEqual(ok_resp.data["extensions_count"], 1)
        self.assertFalse(ok_resp.data["can_extend_again"])

        listing.refresh_from_db()
        self.assertFalse(listing.is_plan_overridden)
        self.assertFalse(listing.is_approval_expired)

        # Payment page now loads standard ₹2000 price cleanly
        pp_ok = self.client.get(reverse("sp-listing-payment-page", kwargs={"identifier": listing.listing_id}))
        self.assertEqual(pp_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(pp_ok.data["amount_due"], 2000.0)
        self.assertFalse(pp_ok.data["has_override"])

        # Attempting a 2nd extension after it expires again -> blocked (max 1 extension)
        listing.approved_at = past
        listing.approval_valid_until = past + timedelta(days=14)
        listing.save(update_fields=["approved_at", "approval_valid_until"])
        sec_resp = self.client.post(ext_url, {}, format="json")
        self.assertEqual(sec_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(sec_resp.data["code"], "MAX_EXTENSIONS_REACHED")

    def test_edit_request_needs_revision_quota_limit_and_admin_reset_button(self):
        """
        Tests Edit Request lifecycle with:
        1. Zero downtime while pending.
        2. Admin `needs_revision` -> Provider updates & resubmits -> Admin `approve` (merges changes).
        3. 1-per-cycle quota blocks subsequent edit request (`400 EDIT_QUOTA_EXCEEDED`).
        4. Admin clicks `reset_quota` -> unlocks fresh edit request for provider while keeping history intact.
        """
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus

        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Priya Live Service",
            provider_type="interior",
            city="Bhubaneswar",
            price_starting=Decimal("10000.00"),
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            approved_at=timezone.now() - timedelta(days=1),
            expires_at=timezone.now() + timedelta(days=60),
        )

        self.client.force_authenticate(user=self.provider_user)
        edit_url = reverse("sp-listing-edit-request", kwargs={"identifier": listing.listing_id})

        # 1. Check eligibility
        elig_resp = self.client.get(edit_url)
        self.assertEqual(elig_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(elig_resp.data["can_submit_edit_request"])

        # 2. Submit edit request (live listing stays untouched & active)
        sub_resp = self.client.post(edit_url, {
            "title": "Priya Updated Live Title",
            "price_starting": "15000.00",
            "provider_notes": "Updated pricing for 2026.",
        }, format="json")
        self.assertEqual(sub_resp.status_code, status.HTTP_201_CREATED)
        req_id = sub_resp.data["data"]["id"]

        listing.refresh_from_db()
        self.assertEqual(listing.title, "Priya Live Service")
        self.assertTrue(listing.is_live)

        # 3. Admin sends REQUEST_REVISION (needs_revision)
        self.client.force_authenticate(user=self.admin)
        action_url = reverse("admin-sp-listing-edit-request-action", kwargs={"request_id": req_id})
        rev_resp = self.client.post(action_url, {
            "action": "needs_revision",
            "revision_notes": "Please specify warranty period in description.",
        }, format="json")
        self.assertEqual(rev_resp.status_code, status.HTTP_200_OK, rev_resp.data)
        self.assertEqual(rev_resp.data["data"]["status"], ServiceListingEditRequestStatus.NEEDS_REVISION)
        self.assertEqual(rev_resp.data["data"]["revision_notes"], "Please specify warranty period in description.")

        # 4. Provider updates the revision-requested edit request -> goes back to PENDING
        self.client.force_authenticate(user=self.provider_user)
        upd_resp = self.client.post(edit_url, {
            "description": "Includes 5-year comprehensive warranty.",
        }, format="json")
        self.assertEqual(upd_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(upd_resp.data["data"]["status"], ServiceListingEditRequestStatus.PENDING)
        self.assertEqual(upd_resp.data["data"]["id"], req_id)

        # 5. Admin approves -> merges changes into live listing
        self.client.force_authenticate(user=self.admin)
        app_resp = self.client.post(action_url, {
            "action": "approve",
            "admin_remarks": "Warranty verified and accepted.",
        }, format="json")
        self.assertEqual(app_resp.status_code, status.HTTP_200_OK)
        listing.refresh_from_db()
        self.assertEqual(listing.title, "Priya Updated Live Title")
        self.assertEqual(listing.price_starting, Decimal("15000.00"))
        self.assertEqual(listing.description, "Includes 5-year comprehensive warranty.")
        self.assertTrue(listing.is_live)

        # 6. Provider attempts another edit request in same cycle -> blocked (EDIT_QUOTA_EXCEEDED)
        self.client.force_authenticate(user=self.provider_user)
        quota_resp = self.client.post(edit_url, {"title": "Second Change Attempt"}, format="json")
        self.assertEqual(quota_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(quota_resp.data["code"], "EDIT_QUOTA_EXCEEDED")
        self.assertFalse(quota_resp.data["can_submit_edit_request"])

        # 7. Admin clicks Reset button (`reset_quota`) -> unlocks new edit request while keeping req #1 approved
        self.client.force_authenticate(user=self.admin)
        reset_resp = self.client.post(action_url, {
            "action": "reset_quota",
            "admin_remarks": "Customer support granted additional edit.",
        }, format="json")
        self.assertEqual(reset_resp.status_code, status.HTTP_200_OK, reset_resp.data)

        first_req = ProviderServiceListingEditRequest.objects.get(id=req_id)
        self.assertEqual(first_req.status, ServiceListingEditRequestStatus.APPROVED)

        # 8. Provider can now submit a new edit request
        self.client.force_authenticate(user=self.provider_user)
        elig_after = self.client.get(edit_url)
        self.assertTrue(elig_after.data["can_submit_edit_request"])
        new_resp = self.client.post(edit_url, {"title": "Post-Reset Update Title"}, format="json")
        self.assertEqual(new_resp.status_code, status.HTTP_201_CREATED)

    def test_renewal_blocks_custom_override_and_clears_override_flags_on_standard_renewal(self):
        """Custom override plans have no renewal; renewing under standard plan purges override flags."""
        from Subscriptions.models import SubscriptionPlan, PlanRole

        custom_plan = SubscriptionPlan.objects.create(
            name="VIP SP Custom Deal",
            role_type=PlanRole.SERVICE_PROVIDER,
            price=Decimal("799.00"),
            duration_days=30,
            listing_duration_days=30,
            target_user=self.provider_user,
            is_custom=True,
            is_active=True,
        )
        now = timezone.now()
        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Override Deal Service",
            provider_type="interior",
            city="Bhubaneswar",
            selected_plan=custom_plan,
            selected_plan_name=custom_plan.name,
            selected_plan_price=custom_plan.price,
            is_plan_overridden=True,
            override_plan=custom_plan,
            override_plan_name=custom_plan.name,
            override_price=Decimal("799.00"),
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at=now - timedelta(days=1),
        )

        self.client.force_authenticate(user=self.provider_user)
        renew_url = reverse("sp-listing-renew", kwargs={"identifier": listing.listing_id})

        # 1. Renewing without plan_id or with custom_plan -> blocked with 400
        blk_empty = self.client.post(renew_url, {"use_quota": False}, format="json")
        self.assertEqual(blk_empty.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Custom override plans cannot be renewed", blk_empty.data["detail"])

        blk_custom = self.client.post(renew_url, {"plan_id": custom_plan.id, "use_quota": False}, format="json")
        self.assertEqual(blk_custom.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Custom override plans cannot be renewed", blk_custom.data["detail"])

        # 2. Renewing with standard plan succeeds & clears override flags
        std_resp = self.client.post(renew_url, {"plan_id": self.plan_standard.id, "use_quota": False}, format="json")
        self.assertEqual(std_resp.status_code, status.HTTP_200_OK, std_resp.data)
        rz_order_id = std_resp.data["razorpay_order_id"]

        v_url = reverse("sp-listing-verify-renewal-payment", kwargs={"identifier": listing.listing_id})
        v_resp = self.client.post(v_url, {
            "razorpay_order_id": rz_order_id,
            "razorpay_payment_id": "pay_rnw_std_01",
            "razorpay_signature": "sig_mock",
            "plan_id": self.plan_standard.id,
        }, format="json")
        self.assertEqual(v_resp.status_code, status.HTTP_200_OK, v_resp.data)

        listing.refresh_from_db()
        self.assertFalse(listing.is_plan_overridden)
        self.assertIsNone(listing.override_plan)
        self.assertIsNone(listing.override_price)
        self.assertEqual(listing.selected_plan_id, self.plan_standard.id)
        self.assertEqual(listing.selected_plan_price, Decimal("2000.00"))
        self.assertGreater(listing.expires_at, now)

    def test_security_and_validation_guardrails_for_extend_override_and_free_trial(self):
        """
        Verifies workflow guardrails:
        1. `/extend-approval/` refuses non-APPROVED listings (PENDING_APPROVAL / NEEDS_REVISION / EXPIRED).
        2. Exhausted free trial (`₹0`) cannot be selected upfront on a second listing (`400 FREE_TRIAL_EXHAUSTED`).
        3. Negative `override_price` is rejected.
        4. `override_duration_days` is respected even without `override_plan_name` AND original catalog
           price is preserved after `verify-plan-payment`.
        5. `/extend-approval/` preserves `approved_at` so edit request cycle quota is not bypassed.
        """
        from Subscriptions.models import SubscriptionPlan, PlanRole, UserSubscription, SubscriptionStatus
        from ServiceProvider.models import ProviderServiceListingEditRequest, ServiceListingEditRequestStatus

        # 1. `/extend-approval/` must refuse PENDING_APPROVAL & NEEDS_REVISION
        pending_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Pending Extend Bypass Attempt",
            provider_type="interior",
            city="Bhubaneswar",
            status=ServiceListingStatus.PENDING_APPROVAL,
        )
        self.client.force_authenticate(user=self.provider_user)
        ext_pending = self.client.post(
            reverse("sp-listing-extend-approval", kwargs={"identifier": pending_listing.listing_id}),
            {},
            format="json",
        )
        self.assertEqual(ext_pending.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(ext_pending.data.get("code"), "INVALID_STATUS_FOR_EXTENSION")
        pending_listing.refresh_from_db()
        self.assertEqual(pending_listing.status, ServiceListingStatus.PENDING_APPROVAL)

        # 2. Exhausted Free Trial blocked upfront
        free_plan = SubscriptionPlan.objects.create(
            name="SP Free Starter Guard",
            role_type=PlanRole.SERVICE_PROVIDER,
            price=Decimal("0.00"),
            duration_days=14,
            listing_duration_days=14,
            max_listings=1,
            is_active=True,
        )
        UserSubscription.objects.create(
            user=self.provider_user,
            plan=free_plan,
            started_at=timezone.now() - timedelta(days=5),
            expires_at=timezone.now() + timedelta(days=9),
            status=SubscriptionStatus.ACTIVE,
        )
        free_dup_resp = self.client.post(reverse("sp-listing-list-create"), {
            "title": "Exhausted Free Trial Attempt",
            "provider_type": "paint",
            "city": "Cuttack",
            "selected_plan_id": free_plan.id,
        }, format="json")
        self.assertEqual(free_dup_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(free_dup_resp.data.get("code"), "FREE_TRIAL_EXHAUSTED")

        # 3. Negative override_price rejected; override_duration_days respected + original price preserved after payment
        paid_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Duration & Price Preserve Test",
            provider_type="interior",
            city="Puri",
            selected_plan=self.plan_standard,
            selected_plan_name=self.plan_standard.name,
            selected_plan_price=self.plan_standard.price,
            status=ServiceListingStatus.PENDING_APPROVAL,
        )
        self.client.force_authenticate(user=self.admin)
        app_url = reverse("admin-sp-listing-approval", kwargs={"identifier": paid_listing.listing_id})
        neg_resp = self.client.post(app_url, {"action": "PLAN_OVERRIDE", "override_price": "-100.00"}, format="json")
        self.assertEqual(neg_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Rapid override price updates (both within 15s) should dispatch distinct price messages (not silenced!)
        InAppNotification.objects.filter(recipient=self.provider_user).delete()
        ovr1 = self.client.post(app_url, {"action": "PLAN_OVERRIDE", "override_price": "1500.00", "override_duration_days": 90}, format="json")
        self.assertEqual(ovr1.status_code, status.HTTP_200_OK)
        ovr2 = self.client.post(app_url, {"action": "PLAN_OVERRIDE", "override_price": "1200.00", "override_duration_days": 90}, format="json")
        self.assertEqual(ovr2.status_code, status.HTTP_200_OK)
        pay_notifs = InAppNotification.objects.filter(recipient=self.provider_user, action_url__icontains="payment-page")
        self.assertEqual(pay_notifs.count(), 2)

        # Provider checks available-plans -> auto_selected_plan must be None when locked
        self.client.force_authenticate(user=self.provider_user)
        avail_resp = self.client.get(reverse("sp-listing-available-plans", kwargs={"identifier": paid_listing.listing_id}))
        self.assertEqual(avail_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(avail_resp.data["can_change_plan"])
        self.assertIsNone(avail_resp.data["auto_selected_plan"])

        # Pay override & verify duration=90 and original selected_plan_price=2000 preserved
        act_resp = self.client.post(reverse("sp-listing-activate-plan", kwargs={"identifier": paid_listing.listing_id}), {}, format="json")
        self.assertEqual(act_resp.status_code, status.HTTP_200_OK)
        v_resp = self.client.post(
            reverse("sp-listing-verify-plan-payment", kwargs={"identifier": paid_listing.listing_id}),
            {"razorpay_order_id": act_resp.data["razorpay_order_id"], "razorpay_payment_id": "pay_mock_90", "razorpay_signature": "sig"},
            format="json",
        )
        self.assertEqual(v_resp.status_code, status.HTTP_200_OK)
        paid_listing.refresh_from_db()
        self.assertEqual(paid_listing.listing_duration_days, 90)
        self.assertEqual(paid_listing.selected_plan_price, Decimal("2000.00"))
        self.assertEqual(paid_listing.override_price, Decimal("1200.00"))

        # 5. `/extend-approval/` must NOT reset edit-request cycle quota (`approved_at` stays preserved)
        past = timezone.now() - timedelta(days=20)
        ext_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Edit Quota Not Bypassed By Extend",
            provider_type="civil",
            city="Sambalpur",
            selected_plan=self.plan_standard,
            selected_plan_name=self.plan_standard.name,
            selected_plan_price=self.plan_standard.price,
            status=ServiceListingStatus.APPROVED,
            approved_at=past,
            approval_valid_until=past + timedelta(days=14),
            is_active=False,
        )
        ProviderServiceListing.objects.filter(pk=ext_listing.pk).update(created_at=past - timedelta(days=1))
        ext_listing.refresh_from_db()
        er = ProviderServiceListingEditRequest.objects.create(
            listing=ext_listing,
            provider=self.profile,
            user=self.provider_user,
            requested_changes={"title": "Already Used Edit"},
            status=ServiceListingEditRequestStatus.APPROVED,
        )
        ProviderServiceListingEditRequest.objects.filter(pk=er.pk).update(created_at=past + timedelta(minutes=5))
        ext_ok = self.client.post(reverse("sp-listing-extend-approval", kwargs={"identifier": ext_listing.listing_id}), {}, format="json")
        self.assertEqual(ext_ok.status_code, status.HTTP_200_OK)
        blocked_edit = self.client.post(
            reverse("sp-listing-edit-request", kwargs={"identifier": ext_listing.listing_id}),
            {"title": "Illegal 2nd Edit After Extend"},
            format="json",
        )
        self.assertEqual(blocked_edit.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(blocked_edit.data.get("code"), "EDIT_QUOTA_EXCEEDED")

    def test_edit_request_validation_notifications_and_direct_quota_reset(self):
        """
        Verifies:
        1. Malformed / negative space edits are rejected upfront (400).
        2. Serializer exposes `has_needs_revision_edit` & `action_section["edit_request_status"]`.
        3. Resetting quota on an in-flight edit request does NOT fire a conflicting Cancelled notification.
        4. Listing-level `/reset-edit-quota/` unlocks edits directly.
        5. `/request-reapproval/` blocks REJECTED listings and clears `approval_valid_until`.
        """
        from ServiceProvider.models import ServiceListingEditRequestStatus

        listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Edit Audit Service",
            provider_type="banquet",
            venue_tier="premium",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            approved_at=timezone.now() - timedelta(days=1),
            expires_at=timezone.now() + timedelta(days=60),
        )
        self.client.force_authenticate(user=self.provider_user)
        edit_url = reverse("sp-listing-edit-request", kwargs={"identifier": listing.listing_id})

        # Negative space price rejected upfront
        bad_space_resp = self.client.post(edit_url, {
            "spaces": [{"name": "Bad Hall", "price": -500, "area_sqft": 2000}]
        }, format="json")
        self.assertEqual(bad_space_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Submit valid edit request (with ISO business_start_time coercion check)
        sub_resp = self.client.post(edit_url, {
            "title": "Edit Audit Updated",
            "business_start_time": "10:00",
        }, format="json")
        self.assertEqual(sub_resp.status_code, status.HTTP_201_CREATED)
        req_id = sub_resp.data["data"]["id"]

        # Admin flags NEEDS_REVISION -> verify serializer visibility & single notification
        self.client.force_authenticate(user=self.admin)
        InAppNotification.objects.filter(recipient=self.provider_user).delete()
        rev_resp = self.client.post(
            reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": req_id}),
            {"action": "needs_revision", "revision_notes": "Clarify timing"},
            format="json",
        )
        self.assertEqual(rev_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(InAppNotification.objects.filter(recipient=self.provider_user).count(), 1)

        self.client.force_authenticate(user=self.provider_user)
        detail_resp = self.client.get(reverse("sp-listing-detail", kwargs={"identifier": listing.listing_id}))
        self.assertTrue(detail_resp.data["has_needs_revision_edit"])
        self.assertIsNotNone(detail_resp.data["needs_revision_edit_request"])
        self.assertEqual(detail_resp.data["action_section"]["edit_request_status"], ServiceListingEditRequestStatus.NEEDS_REVISION)
        self.assertEqual(detail_resp.data["action_section"]["needs_revision_notes"], "Clarify timing")

        # Admin calls reset_quota while NEEDS_REVISION -> no "Cancelled" notification emitted
        self.client.force_authenticate(user=self.admin)
        InAppNotification.objects.filter(recipient=self.provider_user).delete()
        rq_resp = self.client.post(
            reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": req_id}),
            {"action": "reset_quota"},
            format="json",
        )
        self.assertEqual(rq_resp.status_code, status.HTTP_200_OK)
        notifs = list(InAppNotification.objects.filter(recipient=self.provider_user))
        self.assertEqual(len(notifs), 1)
        self.assertIn("Reset", notifs[0].title)

        # Listing-level `/reset-edit-quota/` resets quota directly
        dir_reset = self.client.post(
            reverse("admin-sp-listing-reset-edit-quota", kwargs={"identifier": listing.listing_id}),
            {"admin_remarks": "Direct listing quota reset"},
            format="json",
        )
        self.assertEqual(dir_reset.status_code, status.HTTP_200_OK)
        self.assertTrue(dir_reset.data["can_submit_edit_request"])

        # Re-approval guardrails
        rej_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Rejected Listing Reapp Guard",
            provider_type="paint",
            city="Puri",
            status=ServiceListingStatus.REJECTED,
        )
        self.client.force_authenticate(user=self.provider_user)
        reapp_rej = self.client.post(
            reverse("sp-listing-request-reapproval", kwargs={"identifier": rej_listing.listing_id}),
            {},
            format="json",
        )
        self.assertEqual(reapp_rej.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(reapp_rej.data.get("code"), "REJECTED_CANNOT_RESUBMIT")

    def test_second_pass_audit_fixes_tasks_cleanup_idempotency_renewal_and_duplicates(self):
        """
        Verifies all second-pass audit fixes:
        1. Celery Beat expiry reminder & lapse tasks respect extended `approval_valid_until` and route to `/payment-page`.
        2. `REMOVE_OVERRIDE` restores `listing_duration_days` and deactivates orphaned custom plans.
        3. Duplicate `verify-plan-payment/` call is idempotent (`already_paid: True`, single UserSubscription).
        4. `/renew/` rejects wrong-role plans & unpaid APPROVED listings.
        5. Duplicate `(user, provider_type, city)` rule is enforced on PATCH, resubmit, and Edit Request approval.
        6. `payment-page/` exposes `can_use_quota=False` on paid overrides and `can_submit_edit_request` matches while PENDING.
        """
        from Subscriptions.models import SubscriptionPlan, PlanRole, UserSubscription, SubscriptionStatus
        from Listings.tasks import check_expiring_listings_and_notify_task
        from Subscriptions.tasks import sweep_subscription_expiries_and_reminders_task

        now = timezone.now()

        # 1. Extended approval_valid_until within 48h -> NOT lapsed by Listings task, and Subscriptions task warns via /payment-page
        extended_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Extended Approval Guard",
            provider_type="electrical",
            city="Bhubaneswar",
            selected_plan=self.plan_standard,
            selected_plan_name=self.plan_standard.name,
            selected_plan_price=self.plan_standard.price,
            status=ServiceListingStatus.APPROVED,
            approved_at=now - timedelta(days=20),
            approval_valid_until=now + timedelta(hours=24),
            approval_extensions_count=1,
            requires_payment=True,
            is_active=False,
        )
        InAppNotification.objects.filter(recipient=self.provider_user).delete()
        check_expiring_listings_and_notify_task()
        extended_listing.refresh_from_db()
        self.assertEqual(extended_listing.status, ServiceListingStatus.APPROVED)

        sweep_subscription_expiries_and_reminders_task()
        warn_notif = InAppNotification.objects.filter(
            recipient=self.provider_user,
            action_url__icontains="payment-page",
        ).first()
        self.assertIsNotNone(warn_notif)

        # 2. REMOVE_OVERRIDE restores listing_duration_days & deactivates orphaned custom plan
        self.client.force_authenticate(user=self.admin)
        app_url = reverse("admin-sp-listing-approval", kwargs={"identifier": extended_listing.listing_id})
        ovr_resp = self.client.post(app_url, {
            "action": "PLAN_OVERRIDE",
            "override_plan_name": "Orphan Check Custom Plan",
            "override_price": "1500.00",
            "override_duration_days": 90,
        }, format="json")
        self.assertEqual(ovr_resp.status_code, status.HTTP_200_OK)
        extended_listing.refresh_from_db()
        custom_plan_id = extended_listing.override_plan_id
        self.assertEqual(extended_listing.listing_duration_days, 90)

        # Also check payment-page can_use_quota=False when override > 0 even if provider has active pack
        pack_sub = UserSubscription.objects.create(
            user=self.provider_user,
            plan=self.plan_premium,
            started_at=now - timedelta(days=1),
            expires_at=now + timedelta(days=89),
            status=SubscriptionStatus.ACTIVE,
        )
        self.client.force_authenticate(user=self.provider_user)
        pp_ovr = self.client.get(reverse("sp-listing-payment-page", kwargs={"identifier": extended_listing.listing_id}))
        self.assertEqual(pp_ovr.status_code, status.HTTP_200_OK)
        self.assertFalse(pp_ovr.data["active_subscription_quota"]["can_use_quota"])

        self.client.force_authenticate(user=self.admin)
        rem_resp = self.client.post(app_url, {"action": "REMOVE_OVERRIDE"}, format="json")
        self.assertEqual(rem_resp.status_code, status.HTTP_200_OK)
        extended_listing.refresh_from_db()
        self.assertEqual(extended_listing.listing_duration_days, 60)
        self.assertFalse(SubscriptionPlan.objects.get(pk=custom_plan_id).is_active)

        # 3. Verify verify-plan-payment idempotency (second call creates NO duplicate subscription)
        self.client.force_authenticate(user=self.provider_user)
        act_resp = self.client.post(
            reverse("sp-listing-activate-plan", kwargs={"identifier": extended_listing.listing_id}),
            {"use_quota": False},
            format="json",
        )
        self.assertEqual(act_resp.status_code, status.HTTP_200_OK)
        v_url = reverse("sp-listing-verify-plan-payment", kwargs={"identifier": extended_listing.listing_id})
        payload_v = {
            "razorpay_order_id": act_resp.data["razorpay_order_id"],
            "razorpay_payment_id": "pay_idemp_01",
            "razorpay_signature": "sig",
        }
        v1 = self.client.post(v_url, payload_v, format="json")
        self.assertEqual(v1.status_code, status.HTTP_200_OK)
        sub_count_after_v1 = UserSubscription.objects.filter(user=self.provider_user).count()
        v2 = self.client.post(v_url, payload_v, format="json")
        self.assertEqual(v2.status_code, status.HTTP_200_OK)
        self.assertTrue(v2.data.get("already_paid"))
        self.assertEqual(UserSubscription.objects.filter(user=self.provider_user).count(), sub_count_after_v1)

        # 4. Renewal guardrails: unpaid APPROVED listing & cross-role plan rejected
        unpaid_app = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Unpaid Cannot Renew",
            provider_type="plumbing",
            city="Bhubaneswar",
            status=ServiceListingStatus.APPROVED,
            approved_at=now,
        )
        rnw_unpaid = self.client.post(
            reverse("sp-listing-renew", kwargs={"identifier": unpaid_app.listing_id}),
            {"use_quota": False, "plan_id": self.plan_standard.id},
            format="json",
        )
        self.assertEqual(rnw_unpaid.status_code, status.HTTP_400_BAD_REQUEST)

        # Wrong-role plan on expired listing renewal -> rejected 400
        extended_listing.expires_at = now - timedelta(days=1)
        extended_listing.save(update_fields=["expires_at"])
        rnw_cross_role = self.client.post(
            reverse("sp-listing-renew", kwargs={"identifier": extended_listing.listing_id}),
            {"use_quota": False, "plan_id": self.plan_owner.id},
            format="json",
        )
        self.assertEqual(rnw_cross_role.status_code, status.HTTP_400_BAD_REQUEST)

        # 5. Duplicate `(user, provider_type, city)` blocked on PATCH and Edit Request approval
        extended_listing.status = ServiceListingStatus.ACTIVE
        extended_listing.is_active = True
        extended_listing.expires_at = now + timedelta(days=30)
        extended_listing.save(update_fields=["status", "is_active", "expires_at"])

        puri_elec = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Puri Electrical",
            provider_type="electrical",
            city="Puri",
            status=ServiceListingStatus.PENDING_APPROVAL,
        )
        dup_patch = self.client.patch(
            reverse("sp-listing-detail", kwargs={"identifier": puri_elec.listing_id}),
            {"city": "Bhubaneswar"},
            format="json",
        )
        self.assertEqual(dup_patch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(dup_patch.data.get("code"), "DUPLICATE_LISTING")

        puri_elec.status = ServiceListingStatus.ACTIVE
        puri_elec.is_active = True
        puri_elec.save(update_fields=["status", "is_active"])
        er_dup = self.client.post(
            reverse("sp-listing-edit-request", kwargs={"identifier": puri_elec.listing_id}),
            {"city": "Bhubaneswar"},
            format="json",
        )
        self.assertEqual(er_dup.status_code, status.HTTP_201_CREATED)

        # 6. Check `can_submit_edit_request` aligned (False on both endpoints while PENDING) & duplicate blocked on admin approve
        detail_pending = self.client.get(reverse("sp-listing-detail", kwargs={"identifier": puri_elec.listing_id}))
        hist_pending = self.client.get(reverse("sp-listing-edit-request", kwargs={"identifier": puri_elec.listing_id}))
        self.assertFalse(detail_pending.data["can_submit_edit_request"])
        self.assertFalse(hist_pending.data["can_submit_edit_request"])
        self.assertTrue(hist_pending.data["can_update_pending_edit"])

        self.client.force_authenticate(user=self.admin)
        dup_approve = self.client.post(
            reverse("admin-sp-listing-edit-request-review", kwargs={"request_id": er_dup.data["data"]["id"]}),
            {"action": "approve"},
            format="json",
        )
        self.assertEqual(dup_approve.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(dup_approve.data.get("code"), "DUPLICATE_LISTING")

    def test_notifications_and_signals_full_workflow_coverage(self):
        """
        Verifies signal + multi-channel notification coverage:
        1. `submitted` webhook carries upfront selected plan metadata & links to `/approval`.
        2. `PLAN_OVERRIDE` & `REMOVE_OVERRIDE` emit distinct webhooks, In-App notifications & emails.
        3. `resubmitted` (`NEEDS_REVISION -> PENDING_APPROVAL`) & `reapproval_requested` fire via signals.
        4. Listing-level `/reset-edit-quota/` works even with zero prior edit requests (webhook + In-App + email).
        5. QuerySet bulk `.delete()` deactivates orphaned custom override plans via `pre_delete`.
        """
        from django.core import mail
        from Subscriptions.models import SubscriptionPlan

        with patch("ServiceProvider.notifications.service.post_webhook") as mock_webhook:
            # 1. Submit listing with plan -> signal fires submitted webhook to admin
            self.client.force_authenticate(user=self.provider_user)
            c_resp = self.client.post(reverse("sp-listing-list-create"), {
                "title": "Signal & Notification Service",
                "provider_type": "plumbing",
                "city": "Cuttack",
                "selected_plan_id": self.plan_standard.id,
            }, format="json")
            self.assertEqual(c_resp.status_code, status.HTTP_201_CREATED)
            lid = c_resp.data["data"]["listing_id"]
            sub_payloads = [c.args[0] for c in mock_webhook.call_args_list if c.args]
            sub_evt = next((p for p in sub_payloads if p.get("notification_type") == "service_listing_submitted"), None)
            self.assertIsNotNone(sub_evt)
            self.assertEqual(sub_evt["selected_plan_id"], self.plan_standard.id)
            self.assertIn(f"/admin/service-listings/{lid}/approval", sub_evt["action_url"])

            # 2. Admin applies NEEDS_REVISION -> signal notifies provider (In-App + Webhook + Email), then resubmit fires signal
            mock_webhook.reset_mock()
            mail.outbox.clear()
            self.client.force_authenticate(user=self.admin)
            app_url = reverse("admin-sp-listing-approval", kwargs={"identifier": lid})
            self.client.post(app_url, {"action": "needs_revision", "admin_feedback": "Clarify SLA"}, format="json")
            rev_payloads = [c.args[0] for c in mock_webhook.call_args_list if c.args]
            self.assertTrue(any(p.get("notification_type") == "service_listing_needs_revision" for p in rev_payloads))
            self.assertGreaterEqual(len(mail.outbox), 1)

            mock_webhook.reset_mock()
            InAppNotification.objects.filter(recipient=self.admin).delete()
            self.client.force_authenticate(user=self.provider_user)
            self.client.post(reverse("sp-listing-resubmit", kwargs={"identifier": lid}), {"description": "24h SLA included"}, format="json")
            resub_payloads = [c.args[0] for c in mock_webhook.call_args_list if c.args]
            self.assertTrue(any(p.get("notification_type") == "service_listing_resubmitted" for p in resub_payloads))
            self.assertTrue(InAppNotification.objects.filter(recipient=self.admin, title="Service Listing Resubmitted").exists())

            # 3. Admin applies PLAN_OVERRIDE -> structured webhook + email + In-App; REMOVE_OVERRIDE -> distinct `override_removed` event
            mock_webhook.reset_mock()
            mail.outbox.clear()
            InAppNotification.objects.filter(recipient=self.provider_user).delete()
            self.client.force_authenticate(user=self.admin)
            self.client.post(app_url, {
                "action": "PLAN_OVERRIDE",
                "override_plan_name": "Bulk Delete & Signal Plan",
                "override_price": "1100.00",
            }, format="json")
            ovr_payloads = [c.args[0] for c in mock_webhook.call_args_list if c.args]
            ovr_evt = next((p for p in ovr_payloads if p.get("notification_type") == "service_listing_approved"), None)
            self.assertIsNotNone(ovr_evt)
            self.assertTrue(ovr_evt["is_plan_overridden"])
            self.assertEqual(ovr_evt["override_price"], 1100.0)
            self.assertIn("payment-page", ovr_evt["action_url"])

            # REMOVE_OVERRIDE
            mock_webhook.reset_mock()
            self.client.post(app_url, {"action": "REMOVE_OVERRIDE"}, format="json")
            rem_payloads = [c.args[0] for c in mock_webhook.call_args_list if c.args]
            self.assertTrue(any(p.get("notification_type") == "service_listing_override_removed" for p in rem_payloads))
            self.assertTrue(
                InAppNotification.objects.filter(
                    recipient=self.provider_user,
                    title__icontains="Custom Discount Removed",
                ).exists()
            )

            # 4. Listing-level `/reset-edit-quota/` on listing with zero prior edit requests -> fires webhook + In-App + Email
            mock_webhook.reset_mock()
            mail.outbox.clear()
            self.client.post(reverse("admin-sp-listing-reset-edit-quota", kwargs={"identifier": lid}), {}, format="json")
            qr_payloads = [c.args[0] for c in mock_webhook.call_args_list if c.args]
            self.assertTrue(any(p.get("notification_type") == "service_listing_edit_quota_reset" for p in qr_payloads))
            self.assertGreaterEqual(len(mail.outbox), 1)

            # 5. Re-approval signal from APPROVED -> PENDING_APPROVAL
            mock_webhook.reset_mock()
            self.client.force_authenticate(user=self.provider_user)
            self.client.post(reverse("sp-listing-request-reapproval", kwargs={"identifier": lid}), {}, format="json")
            ra_payloads = [c.args[0] for c in mock_webhook.call_args_list if c.args]
            self.assertTrue(any(p.get("notification_type") == "service_listing_reapproval_requested" for p in ra_payloads))

        # 6. Bulk QuerySet `.delete()` deactivates orphaned custom override plan via pre_delete signal
        custom_bulk_plan = SubscriptionPlan.objects.create(
            name="Bulk Delete Cleanup Target",
            role_type="SERVICE_PROVIDER",
            price=Decimal("888.00"),
            duration_days=30,
            listing_duration_days=30,
            max_listings=1,
            target_user=self.provider_user,
            is_custom=True,
            is_active=True,
        )
        bulk_listing = ProviderServiceListing.objects.create(
            user=self.provider_user,
            provider=self.profile,
            title="Bulk Delete Target Service",
            provider_type="pest_control",
            city="Rourkela",
            status=ServiceListingStatus.APPROVED,
            is_plan_overridden=True,
            override_plan=custom_bulk_plan,
            override_price=Decimal("888.00"),
        )
        ProviderServiceListing.objects.filter(pk=bulk_listing.pk).delete()
        custom_bulk_plan.refresh_from_db()
        self.assertFalse(custom_bulk_plan.is_active)


class PackersAndMoversCategoryTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan
        self.user = Admin.objects.create_user(
            name="Packers User",
            email="packers_test@example.com",
            mobile_number="9876543210",
            password="testpassword123",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.user,
            business_name="FastTrack Packers & Movers",
            owner_name="Ramesh Movers",
            phone="9876543210",
            email="packers_test@example.com",
            city="Bhubaneswar",
            category="PACKERS_MOVERS",
            is_verified=True,
            verification_status="approved",
        )
        self.plan = SubscriptionPlan.objects.create(
            role_type="SERVICE_PROVIDER",
            service_provider_type="packers_movers",
            name="Packers Basic Plan",
            price=0,
            duration_days=30,
            max_listings=5,
            is_active=True,
        )

    def test_provider_service_listing_creation_with_packers_aliases(self):
        """Test listing creation with various aliases for packers & movers."""
        self.client.force_authenticate(user=self.user)
        create_url = reverse("sp-listing-list-create")
        cities = ["Bhubaneswar", "Cuttack", "Puri", "Rourkela", "Sambalpur"]

        for i, alias in enumerate(["packers_movers", "packers_and_movers", "PACKERS_MOVERS", "packers", "movers"]):
            resp = self.client.post(create_url, {
                "title": f"Safe Moving Service {alias}",
                "provider_type": alias,
                "city": cities[i],
                "price_starting": "5000.00",
                "selected_plan_id": self.plan.id,
            }, format="json")
            self.assertEqual(
                resp.status_code,
                status.HTTP_201_CREATED,
                f"Failed for alias: {alias}, error: {resp.data}",
            )
            self.assertEqual(resp.data["data"]["provider_type"], "packers_movers")

    def test_public_service_listing_filter_packers(self):
        """Test public directory listing filters by various aliases."""
        listing = ProviderServiceListing.objects.create(
            user=self.user,
            provider=self.profile,
            title="Express Interstate Moving",
            provider_type="packers_movers",
            city="Bhubaneswar",
            status=ServiceListingStatus.ACTIVE,
            services_offered=["household_shifting", "office_relocation"],
        )
        url = reverse("public-sp-listings")

        for q in ["packers_movers", "packers_and_movers", "packers", "movers", "packers & movers"]:
            resp = self.client.get(f"{url}?category={q}")
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            raw = resp.data.get("results", resp.data) if isinstance(resp.data, dict) else resp.data
            listing_ids = [item["listing_id"] for item in raw]
            self.assertIn(listing.listing_id, listing_ids, f"Listing not found for query: {q}")

    def test_service_provider_profile_filter_packers(self):
        """Test provider profile directory filtering by category aliases."""
        url = reverse("public-sp-list")
        for cat in ["packers_movers", "packers_and_movers", "packers", "movers", "packers & movers"]:
            resp = self.client.get(f"{url}?category={cat}")
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            raw = resp.data.get("results", resp.data) if isinstance(resp.data, dict) else resp.data
            provider_ids = [p["id"] for p in raw]
            self.assertIn(self.profile.id, provider_ids, f"Profile not found for category: {cat}")

    def test_packers_enquiry_auto_service_type_and_locations(self):
        """Test enquiry submitted to packers endpoint sets correct service_type and saves from/to location."""
        from ServiceProvider.models import ServiceBooking
        url = reverse("sp-packers-enquiry")
        payload = {
            "customer_name": "Suresh Panda",
            "customer_mobile": "9998887776",
            "customer_email": "suresh@example.com",
            "from_location": "Patia, Bhubaneswar",
            "to_location": "CDA, Cuttack",
            "mover_id": self.profile.id,
            "message": "Need 2BHK shifting",
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        booking = ServiceBooking.objects.filter(customer_name="Suresh Panda").first()
        self.assertIsNotNone(booking)
        self.assertEqual(booking.service_type, "Packers & Movers Booking")
        self.assertEqual(booking.from_location, "Patia, Bhubaneswar")
        self.assertEqual(booking.to_location, "CDA, Cuttack")
        self.assertEqual(booking.provider_id, self.profile.id)

    def test_request_callback_for_packers(self):
        """Test callback request specifically for Packers & Movers category."""
        from ServiceProvider.models import ServiceBooking
        url = reverse("sp-request-call")
        payload = {
            "name": "Ananya Dash",
            "phone": "9887766554",
            "category": "packers_and_movers",
            "city": "Bhubaneswar",
            "message": "Looking for vehicle relocation quote",
        }
        resp = self.client.post(url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        booking = ServiceBooking.objects.filter(customer_name="Ananya Dash").first()
        self.assertIsNotNone(booking)
        self.assertEqual(booking.service_type, "Packers & Movers Call Request")
        self.assertEqual(booking.provider_id, self.profile.id)


class MultiListingFreePlanQuotaTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, PlanRole
        self.admin = Admin.objects.create_superuser(
            name="Super Admin",
            email="admin_sp_test@example.com",
            mobile_number="9000000001",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
        )
        self.provider_user = Admin.objects.create_user(
            name="Free Plan Provider",
            email="sp_free_multi@example.com",
            mobile_number="9876000001",
            password="ProviderPassword123!",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="Apex Home Renovations",
            owner_name="Subrat Das",
            phone="9876000001",
            email="sp_free_multi@example.com",
            city="Bhubaneswar",
            category="interior",
            is_verified=True,
            verification_status="approved",
        )
        # Create a free trial plan with max_listings = 2
        self.free_plan = SubscriptionPlan.objects.create(
            role_type=PlanRole.SERVICE_PROVIDER,
            service_provider_type="interior",
            name="Starter Free Pack (2 Listings)",
            price=0,
            duration_days=30,
            listing_duration_days=30,
            max_listings=2,
            is_active=True,
        )

    def test_free_plan_with_max_listings_2_allows_both_listings_and_blocks_third(self):
        """
        Verify that a free plan with max_listings=2 allows creating and publishing 2 listings,
        and only blocks when the 3rd listing is attempted after quota is fully exhausted.
        """
        self.client.force_authenticate(user=self.provider_user)
        create_url = reverse("sp-listing-list-create")

        # 1. Post Listing 1 with the free plan
        resp1 = self.client.post(create_url, {
            "title": "Renovation Service Alpha",
            "provider_type": "interior",
            "city": "Bhubaneswar",
            "price_starting": "3000.00",
            "selected_plan_id": self.free_plan.id,
        }, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED, resp1.data)
        listing1_id = resp1.data["data"]["listing_id"]

        # 2. Admin approves Listing 1 -> Goes LIVE under Free Trial and creates UserSubscription
        self.client.force_authenticate(user=self.admin)
        app_url1 = reverse("admin-sp-listing-approval", kwargs={"identifier": listing1_id})
        app_resp1 = self.client.post(app_url1, {"action": "accept"}, format="json")
        self.assertEqual(app_resp1.status_code, status.HTTP_200_OK, app_resp1.data)

        # 3. Check plans endpoint: Free plan should still be eligible with 1 slot remaining
        self.client.force_authenticate(user=self.provider_user)
        plans_url = reverse("plans-available")
        plans_resp = self.client.get(plans_url)
        self.assertEqual(plans_resp.status_code, status.HTTP_200_OK)
        free_p_data = next((p for p in plans_resp.data if p["id"] == self.free_plan.id), None)
        self.assertIsNotNone(free_p_data)
        self.assertTrue(free_p_data["is_eligible"])
        self.assertIn("1 listing slot(s) remaining", free_p_data["eligibility_message"])

        # 4. Post Listing 2 with the same free plan -> MUST SUCCEED (not blocked by FREE_TRIAL_EXHAUSTED)
        resp2 = self.client.post(create_url, {
            "title": "Renovation Service Beta",
            "provider_type": "interior",
            "city": "Cuttack",
            "price_starting": "4000.00",
            "selected_plan_id": self.free_plan.id,
        }, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_201_CREATED, resp2.data)
        listing2_id = resp2.data["data"]["listing_id"]

        # 5. Admin approves Listing 2 -> Goes LIVE automatically using quota!
        self.client.force_authenticate(user=self.admin)
        app_url2 = reverse("admin-sp-listing-approval", kwargs={"identifier": listing2_id})
        app_resp2 = self.client.post(app_url2, {"action": "accept"}, format="json")
        self.assertEqual(app_resp2.status_code, status.HTTP_200_OK, app_resp2.data)

        listing2 = ProviderServiceListing.objects.get(listing_id=listing2_id)
        self.assertEqual(listing2.status, ServiceListingStatus.ACTIVE)
        self.assertEqual(listing2.payment_status, "quota_assigned")
        self.assertFalse(listing2.requires_payment)

        # 6. Check plans endpoint: Quota is now 0, free trial is exhausted
        self.client.force_authenticate(user=self.provider_user)
        plans_resp2 = self.client.get(plans_url)
        free_p_data2 = next((p for p in plans_resp2.data if p["id"] == self.free_plan.id), None)
        self.assertFalse(free_p_data2["is_eligible"])
        self.assertEqual(free_p_data2["eligibility_message"], "Complimentary free trial already claimed.")

        # 7. Post Listing 3 with the free plan -> MUST BE REJECTED with FREE_TRIAL_EXHAUSTED
        resp3 = self.client.post(create_url, {
            "title": "Renovation Service Gamma",
            "provider_type": "interior",
            "city": "Puri",
            "price_starting": "5000.00",
            "selected_plan_id": self.free_plan.id,
        }, format="json")
        self.assertEqual(resp3.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp3.data.get("code"), "FREE_TRIAL_EXHAUSTED")


class VenueCategoriesPlatePricingTests(APITestCase):
    """
    Tests for Veg Price per Plate & Non-Veg Price per Plate in:
    - Wedding Hall / Mixed Venue (venue_rental)
    - Mandap (mandap)
    - Banquet Hall (banquet)
    - Convention Hall (convention)
    - Party Hall (party_hall)
    - Open Lawn (open_lawn)
    Ensuring they are properly saved, visible in Admin side, and visible in Public side.
    """
    def setUp(self):
        from LoginAccess.models import Admin, UserRoles
        from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType
        from ServiceProvider.models import VenueHallDetail
        from decimal import Decimal
        self.admin = Admin.objects.create_superuser(
            name="Admin Venue",
            email="admin_venue@citynest.com",
            mobile_number="9000000001",
            password="adminpassword123",
            role=UserRoles.ADMIN,
        )
        self.provider_user = Admin.objects.create_user(
            name="Venue Provider",
            email="provider_venue@citynest.com",
            mobile_number="9000000002",
            password="password123",
            role=UserRoles.SERVICE_PROVIDER,
            is_active=True,
            is_verified=True,
            verification_status="VERIFIED",
        )
        self.profile = ServiceProviderProfile.objects.create(
            user=self.provider_user,
            business_name="Grand Celebrations Palace",
            category="general",
            city="Bhubaneswar",
            phone="9000000002",
            email="provider_venue@citynest.com",
            is_active=True,
            verification_status="approved",
            is_verified=True,
        )
        VenueHallDetail.objects.create(
            provider=self.profile,
            venue_type="banquet_hall",
            hall_type="Banquet Hall",
            price_per_plate_veg=Decimal("600.00"),
            price_per_plate_non_veg=Decimal("850.00"),
        )
        self.plan = SubscriptionPlan.objects.create(
            name="Venue Pro Plan",
            role_type=PlanRole.SERVICE_PROVIDER,
            plan_type=PlanType.SUBSCRIPTION,
            price=Decimal("1999.00"),
            duration_days=30,
            listing_duration_days=60,
            max_listings=10,
            is_active=True,
        )

    def test_venue_listing_plate_prices_saved_and_returned_across_categories(self):
        categories = ["venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn"]
        self.client.force_authenticate(user=self.provider_user)

        for idx, cat in enumerate(categories):
            veg_p = 500.00 + (idx * 50)
            nonveg_p = 750.00 + (idx * 50)
            city_name = f"City{idx}"
            payload = {
                "title": f"Grand {cat.title()} Venue",
                "provider_type": cat,
                "city": city_name,
                "venue_tier": "premium",
                "price_starting": "100000.00",
                "price_per_plate_veg": str(veg_p),
                "price_per_plate_non_veg": str(nonveg_p),
                "spaces": [
                    {
                        "name": f"Main {cat.title()} Space",
                        "space_type": "hall",
                        "area_sqft": 5000,
                        "price": 80000.00,
                        "guest_capacity_min": 100,
                        "guest_capacity_max": 600,
                    }
                ],
            }
            resp = self.client.post(reverse("sp-listing-list-create"), payload, format="json")
            self.assertEqual(resp.status_code, status.HTTP_201_CREATED, f"Failed for category {cat}: {resp.data}")
            data = resp.data["data"]
            self.assertEqual(float(data["price_per_plate_veg"]), veg_p)
            self.assertEqual(float(data["price_per_plate_non_veg"]), nonveg_p)
            self.assertEqual(float(data["veg_price_per_plate"]), veg_p)
            self.assertEqual(float(data["nonveg_price_per_plate"]), nonveg_p)

            listing_id = data["listing_id"]
            db_listing = ProviderServiceListing.objects.get(listing_id=listing_id)
            self.assertEqual(float(db_listing.price_per_plate_veg), veg_p)
            self.assertEqual(float(db_listing.price_per_plate_non_veg), nonveg_p)

            # 2. Check Admin Pending Listings View returns plate prices
            self.client.force_authenticate(user=self.admin)
            admin_list_resp = self.client.get(reverse("admin-sp-listings-pending"))
            self.assertEqual(admin_list_resp.status_code, status.HTTP_200_OK)
            pending_item = next((item for item in admin_list_resp.data if item["listing_id"] == listing_id), None)
            self.assertIsNotNone(pending_item)
            self.assertEqual(float(pending_item["price_per_plate_veg"]), veg_p)
            self.assertEqual(float(pending_item["price_per_plate_non_veg"]), nonveg_p)

            # 3. Admin approves listing and activates it
            db_listing.status = ServiceListingStatus.ACTIVE
            db_listing.is_active = True
            db_listing.save()

            # 4. Check Public Service Listing Detail View returns plate prices
            self.client.logout()
            pub_detail_url = reverse("public-sp-listing-detail", kwargs={"identifier": listing_id})
            pub_resp = self.client.get(pub_detail_url)
            self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
            self.assertEqual(float(pub_resp.data["price_per_plate_veg"]), veg_p)
            self.assertEqual(float(pub_resp.data["price_per_plate_non_veg"]), nonveg_p)

            self.client.force_authenticate(user=self.provider_user)

    def test_admin_and_public_provider_profile_returns_plate_prices(self):
        # Admin checks provider profile
        self.client.force_authenticate(user=self.admin)
        admin_url = reverse("admin-sp-detail", kwargs={"identifier": self.profile.id})
        admin_resp = self.client.get(admin_url)
        self.assertEqual(admin_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(float(admin_resp.data["price_per_plate_veg"]), 600.00)
        self.assertEqual(float(admin_resp.data["price_per_plate_non_veg"]), 850.00)

        # Public checks provider profile
        self.client.logout()
        pub_url = reverse("public-sp-detail", kwargs={"identifier": self.profile.id})
        pub_resp = self.client.get(pub_url)
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(pub_resp.data["hall_details"])
        self.assertEqual(float(pub_resp.data["hall_details"]["price_per_plate_veg"]), 600.00)
        self.assertEqual(float(pub_resp.data["hall_details"]["price_per_plate_non_veg"]), 850.00)





