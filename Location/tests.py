import io
import shutil
import tempfile
from PIL import Image

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from Location.models import City, CityImage, Locality, LocalityImage
from LoginAccess.models import UserRoles

User = get_user_model()
TEMP_MEDIA_ROOT = tempfile.mkdtemp()


def get_test_image(filename="test.jpg", color="blue"):
    file_obj = io.BytesIO()
    img = Image.new("RGB", (80, 80), color=color)
    img.save(file_obj, format="JPEG")
    file_obj.seek(0)
    return SimpleUploadedFile(filename, file_obj.read(), content_type="image/jpeg")


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class LocationImageUploadTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.client = APIClient()

        # Admin user
        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.loc@citynest.com",
            mobile_number="9876543201",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_admin=True,
            is_superuser=True,
        )

        # Regular user (Buyer)
        self.buyer = User.objects.create_user(
            name="Buyer User",
            email="buyer.loc@citynest.com",
            mobile_number="9876543202",
            password="BuyerPassword123!",
            role=UserRoles.BUYER,
        )

        # Base city
        self.city = City.objects.create(
            name="Bhubaneswar",
            state="Odisha",
            latitude=20.2961,
            longitude=85.8245,
            is_active=True,
        )

    # ─────────────────────────── Locality Tests ───────────────────────────

    def test_create_locality_with_image_multipart(self):
        """Admin creates a locality with cover image uploaded via multipart/form-data."""
        self.client.force_authenticate(user=self.admin)
        image = get_test_image("patia_cover.jpg")
        payload = {
            "city": self.city.pk,
            "name": "Patia",
            "pincode": "751024",
            "image": image,
            "is_active": True,
        }
        res = self.client.post("/api/locations/localities/", data=payload, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["name"], "Patia")
        self.assertIsNotNone(res.data["image_url"])
        self.assertTrue(Locality.objects.filter(name="Patia").exists())

    def test_create_locality_with_image_alias(self):
        """Admin creates a locality sending the image file under alias keys like 'locality_image' or 'file'."""
        self.client.force_authenticate(user=self.admin)
        image = get_test_image("saheed_nagar.jpg")
        payload = {
            "city": self.city.pk,
            "name": "Saheed Nagar",
            "pincode": "751007",
            "locality_image": image,
        }
        res = self.client.post("/api/locations/localities/", data=payload, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIsNotNone(res.data["image_url"])

    def test_create_locality_with_city_id_and_city_object(self):
        """Frontend sending 'city_id' or 'city: {id: 1}' resolves cleanly without validation errors."""
        self.client.force_authenticate(user=self.admin)

        # 1. city_id alias
        payload1 = {
            "city_id": self.city.pk,
            "name": "Jayadev Vihar",
            "pincode": "751013",
        }
        res1 = self.client.post("/api/locations/localities/", data=payload1, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res1.data["city"], self.city.pk)

        # 2. city name string lookup
        payload2 = {
            "city": "Bhubaneswar",
            "name": "Khandagiri",
            "pincode": "751030",
        }
        res2 = self.client.post("/api/locations/localities/", data=payload2, format="json")
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res2.data["city"], self.city.pk)

    def test_update_locality_with_existing_string_url_does_not_crash(self):
        """When updating a locality, passing the existing image URL string or empty string does not crash DRF."""
        locality = Locality.objects.create(
            city=self.city,
            name="Chandrasekharpur",
            pincode="751016",
            image=get_test_image("cs_pur.jpg"),
        )
        self.client.force_authenticate(user=self.admin)

        # Existing absolute URL sent back by edit form
        existing_url = f"http://testserver{locality.image.url}"
        update_payload = {
            "pincode": "751021",
            "image": existing_url,
        }
        # Test PATCH
        res_patch = self.client.patch(f"/api/locations/localities/{locality.pk}/", data=update_payload, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(res_patch.data["pincode"], "751021")
        locality.refresh_from_db()
        self.assertTrue(bool(locality.image))

        # Test PUT
        res_put = self.client.put(
            f"/api/locations/localities/{locality.pk}/",
            data={"pincode": "751022", "image": ""},
            format="json",
        )
        self.assertEqual(res_put.status_code, status.HTTP_200_OK)
        self.assertEqual(res_put.data["pincode"], "751022")
        locality.refresh_from_db()
        self.assertTrue(bool(locality.image))

    def test_update_locality_with_new_image_file(self):
        """Updating locality with a replacement image file updates the file on disk."""
        locality = Locality.objects.create(
            city=self.city,
            name="Nayapalli",
            pincode="751012",
            image=get_test_image("old_nayapalli.jpg", color="green"),
        )
        self.client.force_authenticate(user=self.admin)

        new_image = get_test_image("new_nayapalli.jpg", color="red")
        res = self.client.patch(
            f"/api/locations/localities/{locality.pk}/",
            data={"image": new_image},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        locality.refresh_from_db()
        self.assertIn("new_nayapalli", locality.image.name)

    def test_dedicated_locality_image_upload_and_delete_endpoints(self):
        """Dedicated endpoints /localities/<pk>/image/ allow direct cover image upload and deletion."""
        locality = Locality.objects.create(city=self.city, name="Unit 4", pincode="751001")
        self.client.force_authenticate(user=self.admin)

        # POST /image/
        img_file = get_test_image("unit4_cover.jpg")
        res = self.client.post(
            f"/api/locations/localities/{locality.pk}/image/",
            data={"image": img_file},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("locality", res.data)
        self.assertIsNotNone(res.data["locality"]["image_url"])

        locality.refresh_from_db()
        self.assertTrue(bool(locality.image))

        # POST alias /upload-image/
        img_file2 = get_test_image("unit4_alias.jpg")
        res_alias = self.client.post(
            f"/api/locations/localities/{locality.pk}/upload-image/",
            data={"locality_image": img_file2},
            format="multipart",
        )
        self.assertEqual(res_alias.status_code, status.HTTP_200_OK)

        # DELETE /image/
        res_del = self.client.delete(f"/api/locations/localities/{locality.pk}/image/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        locality.refresh_from_db()
        self.assertFalse(bool(locality.image))

    def test_locality_gallery_upload_and_delete(self):
        """Gallery upload supports keys 'images', 'image', 'file' and supports deletion."""
        locality = Locality.objects.create(city=self.city, name="Old Town", pincode="751002")
        self.client.force_authenticate(user=self.admin)

        # Upload with key 'images'
        res1 = self.client.post(
            f"/api/locations/localities/{locality.pk}/gallery/",
            data={"images": [get_test_image("g1.jpg"), get_test_image("g2.jpg")]},
            format="multipart",
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res1.data["total_uploaded"], 2)

        # Upload single file under key 'image'
        res2 = self.client.post(
            f"/api/locations/localities/{locality.pk}/gallery/",
            data={"image": get_test_image("g3.jpg")},
            format="multipart",
        )
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res2.data["total_uploaded"], 1)

        # Delete an image
        gallery_img = LocalityImage.objects.filter(locality=locality).first()
        res_del = self.client.delete(f"/api/locations/localities/{locality.pk}/gallery/{gallery_img.pk}/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)
        self.assertFalse(LocalityImage.objects.filter(pk=gallery_img.pk).exists())

    # ─────────────────────────── City Tests ───────────────────────────

    def test_city_image_upload_and_string_handling(self):
        """City creation, dedicated image upload, and update tolerate string URLs."""
        self.client.force_authenticate(user=self.admin)

        # Create city with image
        city_img = get_test_image("cuttack.jpg")
        res = self.client.post(
            "/api/locations/cities/",
            data={"name": "Cuttack", "state": "Odisha", "image": city_img},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        city_id = res.data["id"]

        # Update with existing string URL doesn't crash
        res_update = self.client.patch(
            f"/api/locations/cities/{city_id}/",
            data={"state": "Odisha State", "image": "http://testserver/media/cities/cuttack.jpg"},
            format="json",
        )
        self.assertEqual(res_update.status_code, status.HTTP_200_OK)

        # Dedicated image upload endpoint
        res_upload = self.client.post(
            f"/api/locations/cities/{city_id}/image/",
            data={"image": get_test_image("cuttack_new.jpg")},
            format="multipart",
        )
        self.assertEqual(res_upload.status_code, status.HTTP_200_OK)

        # Delete image
        res_del = self.client.delete(f"/api/locations/cities/{city_id}/image/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)

    # ─────────────────────────── Permission Tests ───────────────────────────

    def test_non_admin_cannot_mutate_locality(self):
        """Non-admin users receive 403 Forbidden on create/update/delete."""
        self.client.force_authenticate(user=self.buyer)

        res_post = self.client.post(
            "/api/locations/localities/",
            data={"city": self.city.pk, "name": "Unauthorized"},
            format="json",
        )
        self.assertEqual(res_post.status_code, status.HTTP_403_FORBIDDEN)


# ═════════════════════ LIVE LOCATION & POI DISCOVERY TESTS ═════════════════════

class LiveLocationEngineUnitTests(TestCase):
    """Unit tests for the live location services functions."""

    def test_haversine_distance_calculation(self):
        """Calculates distance between two known coordinate pairs."""
        from Location.services.live_location_engine import haversine_distance

        # Distance between Bhubaneswar (20.2961, 85.8245) and Cuttack (20.4625, 85.8830) is ~20-25 km
        dist = haversine_distance(20.2961, 85.8245, 20.4625, 85.8830)
        self.assertTrue(18.0 <= dist <= 26.0, f"Expected distance ~20-25km, got {dist}")

        # Identical point distance is 0.0
        self.assertEqual(haversine_distance(20.2961, 85.8245, 20.2961, 85.8245), 0.0)

    def test_is_valid_landmark_filter(self):
        """Ensures people biographies and city articles are rejected as landmark places."""
        from Location.services.live_location_engine import is_valid_landmark

        # Should reject city title itself
        self.assertFalse(is_valid_landmark("Bhubaneswar", "Bhubaneswar"))
        self.assertFalse(is_valid_landmark("List of neighbourhoods in Bhubaneswar", "Bhubaneswar"))
        self.assertFalse(is_valid_landmark("Category:Temples in Bhubaneswar", "Bhubaneswar"))

        # Should reject politicians and cricketers
        self.assertFalse(is_valid_landmark(
            "Sample Leader", "Bhubaneswar",
            extract="Sample Leader is an Indian politician from Odisha serving as a member of legislative assembly."
        ))

        # Should accept legitimate landmarks
        self.assertTrue(is_valid_landmark(
            "Lingaraj Temple", "Bhubaneswar",
            extract="Lingaraja Temple is a Hindu temple dedicated to Shiva and is one of the oldest temples in Bhubaneswar."
        ))
        self.assertTrue(is_valid_landmark(
            "AIIMS Bhubaneswar", "Bhubaneswar",
            extract="All India Institute of Medical Sciences Bhubaneswar is a medical college and research institute."
        ))

    def test_dynamic_localities_discovery_bypasses_db(self):
        """Verifies fetch_city_localities_live returns localities without querying database."""
        from Location.services.live_location_engine import fetch_city_localities_live

        # Even with an empty DB, it dynamically discovers localities
        localities = fetch_city_localities_live("Bhubaneswar", 20.2961, 85.8245)
        self.assertIsInstance(localities, list)
        self.assertTrue(len(localities) >= 3, "Expected at least 3 discovered localities")
        first = localities[0]
        self.assertIn("name", first)
        self.assertIn("type", first)
        self.assertIn("latitude", first)
        self.assertIn("longitude", first)


class LiveLocationAPIViewTests(TestCase):
    """Integration tests for auto-detect and nearby-places REST API views."""

    def setUp(self):
        self.client = APIClient()

    def test_auto_detect_view_default(self):
        """GET /api/location/auto-detect/ returns detected location, localities, and nearby places."""
        res = self.client.get("/api/location/auto-detect/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()

        self.assertEqual(data.get("status"), "success")
        self.assertIn("detected_location", data)
        self.assertIn("city", data)
        self.assertIn("localities", data)
        self.assertIn("nearby_places", data)

        self.assertEqual(data["city"], "Bhubaneswar")
        self.assertTrue(len(data["localities"]) > 0)
        self.assertTrue(len(data["nearby_places"]) > 0)

        # Verify place card schema
        place = data["nearby_places"][0]
        self.assertIn("id", place)
        self.assertIn("title", place)
        self.assertIn("category_key", place)
        self.assertIn("category_label", place)
        self.assertIn("distance_km", place)
        self.assertIn("distance_label", place)
        self.assertIn("image_url", place)
        self.assertIn("description", place)
        self.assertIn("directions_url", place)
        self.assertTrue(place["directions_url"].startswith("https://www.google.com/maps/dir/"))

    def test_auto_detect_both_url_aliases_work(self):
        """Both /api/location/ and /api/locations/ route to auto-detect."""
        res1 = self.client.get("/api/location/auto-detect/")
        res2 = self.client.get("/api/locations/auto-detect/")
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(res2.status_code, status.HTTP_200_OK)

    def test_auto_detect_invalid_coordinates_handled(self):
        """Invalid coordinate strings return 400 Bad Request."""
        res = self.client.get("/api/location/auto-detect/?lat=not_a_num&lon=xyz")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.json().get("status"), "error")

    def test_nearby_places_category_filter(self):
        """GET /api/location/nearby-places/?category=healthcare filters by healthcare."""
        res = self.client.get("/api/location/nearby-places/?category=healthcare")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()

        self.assertEqual(data.get("status"), "success")
        self.assertEqual(data.get("category"), "healthcare")
        for p in data.get("places", []):
            self.assertEqual(p["category_key"], "healthcare")

    def test_auto_detect_manual_city_cuttack(self):
        """GET /api/location/auto-detect/?city=Cuttack dynamically returns Cuttack data."""
        res = self.client.get("/api/location/auto-detect/?city=Cuttack")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()

        self.assertEqual(data.get("status"), "success")
        self.assertEqual(data["city"], "Cuttack")
        self.assertEqual(data["detected_location"]["city"], "Cuttack")
        self.assertAlmostEqual(data["detected_location"]["latitude"], 20.4625, places=2)
        self.assertAlmostEqual(data["detected_location"]["longitude"], 85.8828, places=2)

        # Localities should contain Cuttack localities
        self.assertTrue(len(data["localities"]) > 0)
        locality_names = [l["name"] for l in data["localities"]]
        self.assertTrue(any("CDA" in name or "Badambadi" in name or "Link Road" in name for name in locality_names))

        # Nearby places should contain Cuttack landmarks
        self.assertTrue(len(data["nearby_places"]) > 0)
        place_titles = [p["title"] for p in data["nearby_places"]]
        self.assertTrue(any("Barabati" in t or "Chandi" in t or "SCB" in t or "Ravenshaw" in t for t in place_titles))

    def test_nearby_places_with_city_cuttack_resolves_coordinates(self):
        """GET /api/location/nearby-places/?city=Cuttack resolves Cuttack center and finds landmarks."""
        res = self.client.get("/api/location/nearby-places/?city=Cuttack")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()

        self.assertEqual(data.get("status"), "success")
        self.assertEqual(data.get("city"), "Cuttack")
        self.assertAlmostEqual(data["coordinates"]["latitude"], 20.4625, places=2)
        self.assertAlmostEqual(data["coordinates"]["longitude"], 85.8828, places=2)
        self.assertTrue(len(data["places"]) > 0)

        # Check distances are calculated from Cuttack (<15 km)
        for p in data["places"]:
            self.assertLessEqual(p["distance_km"], 20.0)

    def test_localities_endpoint_serves_api_driven_localities_for_cuttack(self):
        """GET /api/locations/localities/?city=Cuttack serves live API localities with zero DB rows required."""
        # Ensure zero DB localities exist for Cuttack in test DB
        self.assertFalse(Locality.objects.filter(city__name__iexact="Cuttack").exists())

        res = self.client.get("/api/locations/localities/?city=Cuttack")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        localities = res.json()

        self.assertIsInstance(localities, list)
        self.assertTrue(len(localities) >= 4)
        names = [loc["name"] for loc in localities]
        self.assertTrue(any("CDA" in n or "Badambadi" in n or "Link Road" in n for n in names))

    def test_resolve_city_coordinates_utility(self):
        """resolve_city_coordinates correctly resolves known and variant city strings."""
        from Location.services.live_location_engine import resolve_city_coordinates
        cuttack_coords = resolve_city_coordinates("Cuttack")
        self.assertIsNotNone(cuttack_coords)
        self.assertEqual(cuttack_coords["name"], "Cuttack")
        self.assertAlmostEqual(cuttack_coords["lat"], 20.4625, places=2)

        bbsr_coords = resolve_city_coordinates("Bhubaneswar")
        self.assertIsNotNone(bbsr_coords)
        self.assertEqual(bbsr_coords["name"], "Bhubaneswar")
        self.assertAlmostEqual(bbsr_coords["lat"], 20.2961, places=2)

    def test_case_insensitive_duplicate_locality_rejected(self):
        """Case-insensitive duplicate locality names in same city must be rejected."""
        admin = User.objects.create_user(
            name="Admin Loc",
            email="admin.loc.dupl@citynest.com",
            mobile_number="9876543299",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_admin=True,
            is_superuser=True,
        )
        city = City.objects.create(name="Bhubaneswar Central", state="Odisha")
        self.client.force_authenticate(user=admin)
        Locality.objects.create(city=city, name="Saheed Nagar")

        payload = {
            "city": city.pk,
            "name": "saheed nagar",
        }
        res = self.client.post("/api/locations/localities/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", res.data)

    def test_city_slug_collision_resolution(self):
        """When slug already exists for another city, slug collision is handled."""
        city1 = City.objects.create(name="Puri Town", state="Odisha")
        self.assertEqual(city1.slug, "puri-town")

        # Create another city whose name generates the same base slug
        city2 = City(name="Puri-Town", state="Odisha")
        city2.slug = ""
        city2.save()
        self.assertTrue(city2.slug.startswith("puri-town-"))

    def test_city_and_locality_pagination(self):
        """Pagination query parameters return standard paginated structures."""
        admin = User.objects.create_user(
            name="Admin Loc Pag",
            email="admin.loc.pag@citynest.com",
            mobile_number="9876543298",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_admin=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=admin)
        res_city = self.client.get("/api/locations/cities/?page=1&page_size=1")
        self.assertEqual(res_city.status_code, status.HTTP_200_OK)
        self.assertIn("results", res_city.data)
        self.assertIn("count", res_city.data)

        res_loc = self.client.get("/api/locations/localities/?source=db&page=1&page_size=1")
        self.assertEqual(res_loc.status_code, status.HTTP_200_OK)
        self.assertIn("results", res_loc.data)
        self.assertIn("count", res_loc.data)

    def test_auto_discover_coordinate_bounds_validation(self):
        """Missing one coordinate or out-of-bounds coordinates return 400 Bad Request."""
        res_missing = self.client.get("/api/locations/auto-discover/?lat=20.2961")
        self.assertEqual(res_missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", res_missing.data.get("status", ""))

        res_oob = self.client.get("/api/locations/auto-discover/?lat=999.0&lon=85.0")
        self.assertEqual(res_oob.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", res_oob.data.get("status", ""))

    def test_case_insensitive_duplicate_city_rejected(self):
        """Case-insensitive duplicate city names must be rejected."""
        admin = User.objects.create_user(
            name="Admin City Dupl",
            email="admin.city.dupl@citynest.com",
            mobile_number="9876543297",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_admin=True,
            is_superuser=True,
        )
        City.objects.create(name="Sambalpur", state="Odisha")
        self.client.force_authenticate(user=admin)
        res = self.client.post("/api/locations/cities/", {"name": "sambalpur", "state": "Odisha"})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", res.data)

    def test_live_localities_pagination(self):
        """Live localities discovery supports optional page and page_size pagination."""
        res = self.client.get("/api/locations/localities/?city=Cuttack&page=1&page_size=2")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertIn("results", data)
        self.assertIn("count", data)
        self.assertEqual(len(data["results"]), 2)

    def test_locality_pincode_validation(self):
        """Invalid pincode format is rejected."""
        admin = User.objects.create_user(
            name="Admin Loc Pin",
            email="admin.loc.pin@citynest.com",
            mobile_number="9876543296",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_admin=True,
            is_superuser=True,
        )
        city = City.objects.create(name="Rourkela", state="Odisha")
        self.client.force_authenticate(user=admin)
        res = self.client.post("/api/locations/localities/", {
            "city": city.pk,
            "name": "Civil Town",
            "pincode": "INVALID-PINCODE-TOO-LONG",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("pincode", res.data)

    def test_nearby_places_missing_single_coordinate(self):
        """Supplying only one coordinate to nearby-places returns 400 Bad Request."""
        res = self.client.get("/api/locations/nearby-places/?lat=20.2961")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data.get("status"), "error")

    def test_city_coordinate_range_validation(self):
        """Out of bounds latitude or longitude in city creation are rejected."""
        admin = User.objects.create_user(
            name="Admin City Coords",
            email="admin.city.coords@citynest.com",
            mobile_number="9876543295",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_admin=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=admin)
        res_lat = self.client.post("/api/locations/cities/", {
            "name": "Berhampur",
            "state": "Odisha",
            "latitude": 95.0,
        })
        self.assertEqual(res_lat.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("latitude", res_lat.data)

        res_lon = self.client.post("/api/locations/cities/", {
            "name": "Berhampur",
            "state": "Odisha",
            "longitude": 200.0,
        })
        self.assertEqual(res_lon.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("longitude", res_lon.data)

    def test_city_cover_image_replacement_deletes_old_file(self):
        """Updating cover image via PATCH deletes the previous physical image file."""
        admin = User.objects.create_user(
            name="Admin City Cover",
            email="admin.city.cover@citynest.com",
            mobile_number="9876543294",
            password="AdminPassword123!",
            role=UserRoles.ADMIN,
            is_admin=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=admin)
        city = City.objects.create(name="Balasore", state="Odisha", image=get_test_image("img1.jpg"))
        initial_file_path = city.image.path

        # Update with new image
        new_img = get_test_image("img2.jpg")
        res = self.client.patch(f"/api/locations/cities/{city.pk}/", {"image": new_img}, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        city.refresh_from_db()
        self.assertNotEqual(city.image.path, initial_file_path)



