import io
import shutil
import tempfile
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient
from LoginAccess.models import Admin


class HeroScrollImageConfigAPITests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media)
        self.media_override.enable()

        self.client = APIClient()
        self.admin = Admin.objects.create(
            user_id="ADM_HERO_TEST",
            email="admin_hero@citynest.com",
            name="Hero Admin",
            mobile_number="9888888890",
            role="ADMIN",
            is_admin=True,
        )
        self.regular_user = Admin.objects.create(
            user_id="BUYER_HERO_TEST",
            email="buyer_hero@citynest.com",
            name="Regular Buyer",
            mobile_number="9777777790",
            role="BUYER",
            is_admin=False,
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def _make_image(self, name="hero.png"):
        buf = io.BytesIO()
        Image.new("RGB", (20, 20), color=(34, 139, 34)).save(buf, format="PNG")
        buf.seek(0)
        return SimpleUploadedFile(name, buf.read(), content_type="image/png")

    def test_starts_empty_and_admin_permissions_enforced(self):
        # Public endpoint starts empty (no seed data)
        pub_resp = self.client.get("/api/configuration/hero-images/active/")
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_resp.json()["count"], 0)
        self.assertEqual(pub_resp.json()["results"], [])

        # Unauthenticated blocked from creating
        unauth_resp = self.client.post(
            "/api/admin/configuration/hero-images/",
            {"image": self._make_image()},
            format="multipart",
        )
        self.assertIn(unauth_resp.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        # Non-admin user blocked
        self.client.force_authenticate(user=self.regular_user)
        user_resp = self.client.post(
            "/api/admin/configuration/hero-images/",
            {"image": self._make_image()},
            format="multipart",
        )
        self.assertEqual(user_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_validation_rejects_missing_or_unsupported_image(self):
        self.client.force_authenticate(user=self.admin)

        missing_resp = self.client.post(
            "/api/admin/configuration/hero-images/",
            {},
            format="multipart",
        )
        self.assertEqual(missing_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("image", missing_resp.json())

        bad_ext = SimpleUploadedFile("hero.txt", b"not-an-image", content_type="text/plain")
        bad_resp = self.client.post(
            "/api/admin/configuration/hero-images/",
            {"image": bad_ext},
            format="multipart",
        )
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("image", bad_resp.json())

    def test_admin_crud_replace_toggle_public_active_and_summary(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Create two hero scroll images
        r1 = self.client.post(
            "/api/admin/configuration/hero-images/",
            {"image": self._make_image("slide1.png")},
            format="multipart",
        )
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        d1 = r1.json()
        id1 = d1["id"]
        self.assertTrue(d1["status"])
        self.assertIn("slide1", d1["image_url"])

        r2 = self.client.post(
            "/api/admin/config/hero-images/",
            {"file": self._make_image("slide2.png"), "isActive": False},
            format="multipart",
        )
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        d2 = r2.json()
        id2 = d2["id"]
        self.assertFalse(d2["status"])

        # 2. Admin list + filter by status
        all_resp = self.client.get("/api/admin/configuration/hero-images/")
        self.assertEqual(all_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(all_resp.json()), 2)

        active_filter = self.client.get("/api/admin/configuration/hero-images/?status=true")
        self.assertEqual(active_filter.status_code, status.HTTP_200_OK)
        self.assertEqual(len(active_filter.json()), 1)
        self.assertEqual(active_filter.json()[0]["id"], id1)

        # 3. Replace image via PATCH
        patch_resp = self.client.patch(
            f"/api/admin/configuration/hero-images/{id1}/",
            {"image": self._make_image("slide1_updated.png")},
            format="multipart",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertIn("slide1_updated", patch_resp.json()["image_url"])

        # 4. Toggle id2 active -> both active now, then toggle id1 inactive
        t2 = self.client.post(f"/api/admin/configuration/hero-images/{id2}/toggle-status/")
        self.assertEqual(t2.status_code, status.HTTP_200_OK)
        self.assertTrue(t2.json()["status"])

        t1 = self.client.patch(
            f"/api/admin/configuration/hero-images/{id1}/toggle-status/",
            {"status": False},
            format="json",
        )
        self.assertEqual(t1.status_code, status.HTTP_200_OK)
        self.assertFalse(t1.json()["status"])

        # 5. Public active endpoint & summary return only active image (id2)
        self.client.force_authenticate(user=None)
        pub_resp = self.client.get("/api/configuration/hero-images/active/")
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_resp.json()["count"], 1)
        self.assertEqual(pub_resp.json()["results"][0]["id"], id2)

        summary_resp = self.client.get("/api/configuration/summary/")
        self.assertEqual(summary_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(summary_resp.json()["hero_images"]), 1)
        self.assertEqual(summary_resp.json()["hero_images"][0]["id"], id2)

        # 6. Delete id2 and verify 404
        self.client.force_authenticate(user=self.admin)
        del_resp = self.client.delete(f"/api/admin/configuration/hero-images/{id2}/")
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(del_resp.json()["success"])
        self.assertEqual(del_resp.json()["deleted_id"], id2)

        not_found = self.client.get(f"/api/admin/configuration/hero-images/{id2}/")
        self.assertEqual(not_found.status_code, status.HTTP_404_NOT_FOUND)
