from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from LoginAccess.models import Admin, UserRoles
from .models import ServiceRequest, ServiceRequestType, ServiceRequestStatus


class PropertyListingServiceRequestTests(APITestCase):
    def setUp(self):
        self.admin = Admin.objects.create_superuser(
            name="VAS Admin",
            email="vas_admin@example.com",
            mobile_number="9998887770",
            password="AdminPassword123",
        )
        self.user = Admin.objects.create_user(
            name="Property Owner",
            email="owner_vas@example.com",
            mobile_number="9998887771",
            password="UserPassword123",
            role=UserRoles.OWNER,
            is_active=True,
        )

    def test_create_property_listing_sell_via_requests_endpoint(self):
        url = reverse("vas-request-list-create")
        payload = {
            "service_type": "property_listing",
            "listing_type": "sell",
            "client_name": "Ramesh Chandra",
            "client_mobile": "9876543210",
            "client_email": "ramesh@example.com",
            "city": "Bhubaneswar",
            "property_type": "3 BHK Apartment",
            "property_size_sqft": "1650",
            "property_address": "Flat 402, Royal Residency, Patia",
            "expected_price": "8500000",
            "description": "Looking to sell our 3BHK flat urgently.",
            "bhk": "3 BHK",
            "furnishing": "Semi-Furnished",
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("data", res.data)
        req_data = res.data["data"]
        self.assertEqual(req_data["service_type"], "PROPERTY_LISTING")
        self.assertEqual(req_data["sub_service_type"], "Sell")
        self.assertEqual(req_data["client_name"], "Ramesh Chandra")
        self.assertEqual(req_data["city"], "Bhubaneswar")
        self.assertEqual(float(req_data["estimated_budget"]), 8500000.0)
        self.assertEqual(req_data["status"], "new")

        # Verify DB record
        req_obj = ServiceRequest.objects.get(pk=req_data["id"])
        self.assertEqual(req_obj.service_type, ServiceRequestType.PROPERTY_LISTING)
        self.assertEqual(req_obj.sub_service_type, "Sell")
        self.assertEqual(req_obj.parameters.get("listing_type"), "Sell")
        self.assertEqual(req_obj.parameters.get("bhk"), "3 BHK")

    def test_create_property_listing_rent_via_requests_endpoint(self):
        url = reverse("vas-request-list-create")
        payload = {
            "service_type": "property_listing",
            "listingType": "rent",
            "client_name": "Priya Sharma",
            "client_mobile": "9876543211",
            "city": "Cuttack",
            "property_type": "Independent House",
            "expected_price": "25000",
            "description": "2BHK ground floor available for rent to family.",
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        req_data = res.data["data"]
        self.assertEqual(req_data["service_type"], "PROPERTY_LISTING")
        self.assertEqual(req_data["sub_service_type"], "Rent")
        self.assertEqual(float(req_data["estimated_budget"]), 25000.0)

    def test_create_sell_direct_service_type(self):
        url = reverse("vas-request-list-create")
        payload = {
            "service_type": "sell",
            "client_name": "Subrat Nayak",
            "client_mobile": "9876543212",
            "city": "Bhubaneswar",
            "property_type": "Commercial Land",
            "description": "5000 sqft commercial plot near Highway.",
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        req_data = res.data["data"]
        self.assertEqual(req_data["service_type"], "SELL_OR_RENT")
        self.assertEqual(req_data["service_type_display"], "SELL or RENT")
        self.assertEqual(req_data["sub_service_type"], "Sell")

    def test_create_rent_direct_service_type(self):
        url = reverse("vas-request-list-create")
        payload = {
            "service_type": "rent",
            "client_name": "Sunita Jena",
            "client_mobile": "9876543213",
            "city": "Bhubaneswar",
            "property_type": "Office Space",
            "description": "Furnished commercial office space for rent.",
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        req_data = res.data["data"]
        self.assertEqual(req_data["service_type"], "SELL_OR_RENT")
        self.assertEqual(req_data["service_type_display"], "SELL or RENT")
        self.assertEqual(req_data["sub_service_type"], "Rent")

    def test_create_sell_or_rent_direct_service_type(self):
        url = reverse("vas-request-list-create")
        payload = {
            "service_type": "SELL or RENT",
            "client_name": "Deepak Patel",
            "client_mobile": "9876543214",
            "city": "Bhubaneswar",
            "property_type": "Duplex Villa",
            "description": "Duplex villa available for sell or rent.",
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        req_data = res.data["data"]
        self.assertEqual(req_data["service_type"], "SELL_OR_RENT")
        self.assertEqual(req_data["service_type_display"], "SELL or RENT")
        self.assertEqual(req_data["sub_service_type"], "Sell or Rent")

    def test_filter_requests_by_property_listing_sell_and_rent(self):
        # Create records
        ServiceRequest.objects.create(
            service_type=ServiceRequestType.PROPERTY_LISTING,
            sub_service_type="Sell",
            client_name="Seller A",
            client_mobile="9111111111",
            city="Bhubaneswar",
        )
        ServiceRequest.objects.create(
            service_type=ServiceRequestType.PROPERTY_LISTING,
            sub_service_type="Rent",
            client_name="Landlord B",
            client_mobile="9222222222",
            city="Bhubaneswar",
        )
        ServiceRequest.objects.create(
            service_type=ServiceRequestType.SELL_OR_RENT,
            sub_service_type="Sell",
            client_name="Seller C",
            client_mobile="9333333333",
            city="Bhubaneswar",
        )
        ServiceRequest.objects.create(
            service_type=ServiceRequestType.SELL_OR_RENT,
            sub_service_type="Rent",
            client_name="Landlord D",
            client_mobile="9444444444",
            city="Bhubaneswar",
        )
        ServiceRequest.objects.create(
            service_type=ServiceRequestType.LEGAL_SERVICES,
            sub_service_type="Title Verification",
            client_name="Legal Client",
            client_mobile="9555555555",
            city="Bhubaneswar",
        )

        self.client.force_authenticate(user=self.admin)
        url = reverse("vas-request-list-create")

        # 1. Filter all property listing requests (?service_type=property_listing)
        res_all_listing = self.client.get(url, {"service_type": "property_listing"})
        self.assertEqual(res_all_listing.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_all_listing.data), 4)

        # 2. Filter sell requests (?service_type=sell)
        res_sell = self.client.get(url, {"service_type": "sell"})
        self.assertEqual(res_sell.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_sell.data), 2)
        for item in res_sell.data:
            self.assertIn(item["service_type"], ["PROPERTY_LISTING", "SELL_OR_RENT"])
            self.assertIn(item["sub_service_type"], ["Sell"])

        # 3. Filter rent requests (?service_type=rent)
        res_rent = self.client.get(url, {"service_type": "rent"})
        self.assertEqual(res_rent.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_rent.data), 2)
        for item in res_rent.data:
            self.assertIn(item["service_type"], ["PROPERTY_LISTING", "SELL_OR_RENT"])
            self.assertIn(item["sub_service_type"], ["Rent"])

        # 4. Filter sell_or_rent requests (?service_type=sell_or_rent)
        res_sor = self.client.get(url, {"service_type": "sell_or_rent"})
        self.assertEqual(res_sor.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_sor.data), 2)

    def test_dedicated_property_listing_endpoint(self):
        url = reverse("vas-property-listing")
        res = self.client.post(
            url,
            {
                "listingType": "Sell",
                "client_name": "Dedicated Tester",
                "client_mobile": "9888888888",
                "city": "Bhubaneswar",
                "property_type": "Duplex Villa",
                "expectedPrice": "15000000",
                "description": "Luxury 4BHK Villa for sale in Chandrasekharpur.",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["data"]["service_type"], "PROPERTY_LISTING")
        self.assertEqual(res.data["data"]["sub_service_type"], "Sell")

        # Admin lists property-listing requests
        self.client.force_authenticate(user=self.admin)
        get_res = self.client.get(url)
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertTrue(len(get_res.data) >= 1)


class RentAgreementAPITests(APITestCase):
    def setUp(self):
        from Configuration.models import RentAgreementServiceConfig
        self.admin = Admin.objects.create_superuser(
            name="VAS Admin",
            email="vas_admin_ra@example.com",
            mobile_number="9998887710",
            password="AdminPassword123",
        )
        self.owner = Admin.objects.create_user(
            name="Agreement Buyer",
            email="buyer_ra@example.com",
            mobile_number="9998887711",
            password="UserPassword123",
            role=UserRoles.BUYER,
            is_active=True,
        )
        self.other_user = Admin.objects.create_user(
            name="Other User",
            email="other_ra@example.com",
            mobile_number="9998887712",
            password="UserPassword123",
            role=UserRoles.BUYER,
            is_active=True,
        )
        self.active_service = RentAgreementServiceConfig.objects.create(
            service_name="11-Month Residential Rent Agreement",
            description="Standard 11-month residential lease drafting.",
            status=True,
        )
        self.inactive_service = RentAgreementServiceConfig.objects.create(
            service_name="Commercial Lease Draft",
            description="Archived commercial service.",
            status=False,
        )

    def _create_agreement(self, user):
        from .models import RentAgreementRequest
        return RentAgreementRequest.objects.create(
            user=user,
            service=self.active_service,
            service_name=self.active_service.service_name,
            name=user.name,
            email=user.email,
            phone_number=user.mobile_number,
            terms_accepted=True,
        )

    def test_admin_can_manage_rent_agreement_services_in_config(self):
        self.client.force_authenticate(user=self.admin)
        create_res = self.client.post(
            "/api/admin/configuration/rent-agreement-services/",
            {
                "service_name": "E-Stamped Rent Agreement",
                "description": "Includes e-stamp paper and consultation.",
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        svc_id = create_res.data["id"]

        patch_res = self.client.patch(
            f"/api/admin/configuration/rent-agreement-services/{svc_id}/",
            {"description": "Updated description"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["description"], "Updated description")

        toggle_res = self.client.post(f"/api/admin/configuration/rent-agreement-services/{svc_id}/toggle-status/")
        self.assertEqual(toggle_res.status_code, status.HTTP_200_OK)
        self.assertFalse(toggle_res.data["status"])

    def test_non_admin_cannot_create_rent_agreement_service(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            "/api/admin/configuration/rent-agreement-services/",
            {"service_name": "Unauthorized Service", "description": "Test"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_buyer_sees_only_active_services(self):
        res = self.client.get("/api/vas/rent-agreements/services/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        names = [item["service_name"] for item in res.data]
        self.assertIn(self.active_service.service_name, names)
        self.assertNotIn(self.inactive_service.service_name, names)

    def test_buyer_submit_autofills_details_and_requires_terms(self):
        self.client.force_authenticate(user=self.owner)

        # Missing / false terms_accepted should fail
        bad_res = self.client.post(
            "/api/vas/rent-agreements/",
            {"service_id": self.active_service.id, "terms_accepted": False},
            format="json",
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid submission auto-fills name, email, phone_number from authenticated buyer
        ok_res = self.client.post(
            "/api/vas/rent-agreements/",
            {"service_id": self.active_service.id, "terms_accepted": True},
            format="json",
        )
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED)
        data = ok_res.data["data"]
        self.assertEqual(data["service_name"], self.active_service.service_name)
        self.assertEqual(data["name"], self.owner.name)
        self.assertEqual(data["email"], self.owner.email)
        self.assertEqual(data["phone_number"], self.owner.mobile_number)
        self.assertTrue(data["terms_accepted"])

        # Admin can see the submitted request and update its status
        self.client.force_authenticate(user=self.admin)
        admin_list = self.client.get("/api/vas/rent-agreements/")
        self.assertEqual(admin_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(admin_list.data), 1)
        self.assertEqual(admin_list.data[0]["agreement_id"], data["agreement_id"])

        admin_patch = self.client.patch(
            f"/api/vas/rent-agreements/{data['agreement_id']}/",
            {"status": "in_progress", "admin_notes": "Assigned to legal team", "assigned_expert": self.admin.id},
            format="json",
        )
        self.assertEqual(admin_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_patch.data["status"], "in_progress")
        self.assertEqual(admin_patch.data["assigned_expert"], self.admin.id)

    def test_unauthenticated_cannot_submit_rent_agreement(self):
        res = self.client.post(
            "/api/vas/rent-agreements/",
            {
                "service_id": self.active_service.id,
                "name": "Anon",
                "email": "anon@example.com",
                "phone_number": "9999999999",
                "terms_accepted": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_duplicate_pending_request_is_blocked(self):
        self.client.force_authenticate(user=self.owner)
        first = self.client.post(
            "/api/vas/rent-agreements/",
            {"service_id": self.active_service.id, "terms_accepted": True},
            format="json",
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        second = self.client.post(
            "/api/vas/rent-agreements/",
            {"service_id": self.active_service.id, "terms_accepted": True},
            format="json",
        )
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_search_and_pagination_on_rent_agreements(self):
        self._create_agreement(self.owner)
        self._create_agreement(self.other_user)
        self.client.force_authenticate(user=self.admin)

        search_res = self.client.get("/api/vas/rent-agreements/?search=buyer_ra@example.com")
        self.assertEqual(search_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(search_res.data), 1)

        page_res = self.client.get("/api/vas/rent-agreements/?page=1&page_size=1")
        self.assertEqual(page_res.status_code, status.HTTP_200_OK)
        self.assertEqual(page_res.data["count"], 2)
        self.assertEqual(len(page_res.data["results"]), 1)

    def test_owner_can_delete_rent_agreement(self):
        """Owner of the agreement can delete it using agreement_id or id."""
        from .models import RentAgreementRequest
        agr = self._create_agreement(self.owner)
        self.client.force_authenticate(user=self.owner)

        res = self.client.delete(f"/api/vas/rent-agreements/{agr.agreement_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["message"], "Rent agreement deleted successfully.")
        self.assertFalse(RentAgreementRequest.objects.filter(pk=agr.pk).exists())

    def test_admin_can_delete_rent_agreement(self):
        """Admin can delete any rent agreement."""
        from .models import RentAgreementRequest
        agr = self._create_agreement(self.owner)
        self.client.force_authenticate(user=self.admin)

        res = self.client.delete(f"/api/vas/rent-agreements/{agr.agreement_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(RentAgreementRequest.objects.filter(pk=agr.pk).exists())

    def test_other_user_cannot_delete_rent_agreement(self):
        """Non-owner non-admin user receives 403 Forbidden."""
        from .models import RentAgreementRequest
        agr = self._create_agreement(self.owner)
        self.client.force_authenticate(user=self.other_user)

        res = self.client.delete(f"/api/vas/rent-agreements/{agr.agreement_id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(RentAgreementRequest.objects.filter(pk=agr.pk).exists())

    def test_delete_nonexistent_rent_agreement(self):
        """Deleting non-existent agreement returns 404."""
        self.client.force_authenticate(user=self.owner)
        res = self.client.delete("/api/vas/rent-agreements/RNT9999999999/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_request_callback_defaults_false_and_supports_flag_and_aliases(self):
        """POST /api/vas/rent-agreements/ supports optional request_callback checkbox and aliases."""
        self.client.force_authenticate(user=self.owner)

        default_res = self.client.post(
            "/api/vas/rent-agreements/",
            {"service_id": self.active_service.id, "terms_accepted": True},
            format="json",
        )
        self.assertEqual(default_res.status_code, status.HTTP_201_CREATED)
        self.assertFalse(default_res.data["data"]["request_callback"])
        self.assertEqual(default_res.data["message"], "Rent agreement request submitted successfully.")

        self.client.force_authenticate(user=self.other_user)
        callback_res = self.client.post(
            "/api/vas/rent-agreements/",
            {
                "service_id": self.active_service.id,
                "terms_accepted": True,
                "requestCallback": True,
            },
            format="json",
        )
        self.assertEqual(callback_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(callback_res.data["data"]["request_callback"])
        self.assertIn("We'll call you back", callback_res.data["message"])


class ServiceRequestDeleteAPITests(APITestCase):
    def setUp(self):
        self.admin = Admin.objects.create_superuser(
            name="VAS Admin",
            email="vas_admin_sr@example.com",
            mobile_number="9998887720",
            password="AdminPassword123",
        )
        self.owner = Admin.objects.create_user(
            name="Request Owner",
            email="owner_sr@example.com",
            mobile_number="9998887721",
            password="UserPassword123",
            role=UserRoles.OWNER,
            is_active=True,
        )
        self.agent = Admin.objects.create_user(
            name="CityNest Agent",
            email="agent_sr@example.com",
            mobile_number="9998887722",
            password="UserPassword123",
            role=UserRoles.CITY_NEST_AGENT,
            is_active=True,
        )

    def _create_request(self, service_type=ServiceRequestType.LEGAL_SERVICES):
        return ServiceRequest.objects.create(
            user=self.owner,
            service_type=service_type,
            client_name="Test Client",
            client_mobile="9800000010",
            city="Bhubaneswar",
        )

    def test_admin_can_delete_service_request(self):
        req = self._create_request()
        self.client.force_authenticate(user=self.admin)

        res = self.client.delete(reverse("vas-request-detail", kwargs={"request_id": req.request_id}))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["message"], "Service request deleted successfully.")
        self.assertFalse(ServiceRequest.objects.filter(pk=req.pk).exists())

    def test_owner_can_delete_own_service_request_via_alias_route(self):
        req = self._create_request(service_type=ServiceRequestType.LEGAL_SERVICES)
        self.client.force_authenticate(user=self.owner)

        res = self.client.delete(reverse("vas-legal-detail", kwargs={"request_id": req.request_id}))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(ServiceRequest.objects.filter(pk=req.pk).exists())

    def test_citynest_agent_cannot_delete_service_request(self):
        req = self._create_request()
        self.client.force_authenticate(user=self.agent)

        res = self.client.delete(reverse("vas-request-detail", kwargs={"request_id": req.request_id}))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(ServiceRequest.objects.filter(pk=req.pk).exists())

    def test_delete_nonexistent_service_request_returns_404(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.delete(reverse("vas-request-detail", kwargs={"request_id": "SRQ9999999999"}))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

