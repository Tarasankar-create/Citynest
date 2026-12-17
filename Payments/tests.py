from decimal import Decimal
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from Payments.models import PaymentMethod, PaymentPurpose, PaymentStatus, PaymentTransaction


User = get_user_model()


class InvoiceNumberGenerationTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create(
            user_id="USR-INV-001",
            name="Invoice Test User",
            mobile_number="9999900001",
            email="invtest@example.com",
            role="OWNER",
            verification_status="VERIFIED",
        )

    def test_save_with_update_fields_persists_generated_invoice_number(self):
        txn = PaymentTransaction.objects.create(
            user=self.user,
            purpose=PaymentPurpose.SUBSCRIPTION,
            amount=Decimal("499.00"),
            total_amount=Decimal("499.00"),
            status=PaymentStatus.PENDING,
            payment_method=PaymentMethod.RAZORPAY,
        )
        self.assertIsNone(txn.invoice_number)

        txn.status = PaymentStatus.SUCCESS
        txn.is_fulfilled = True
        txn.save(update_fields=["status", "is_fulfilled", "updated_at"])

        txn.refresh_from_db()
        self.assertIsNotNone(txn.invoice_number)
        self.assertTrue(txn.invoice_number.startswith("INV-"))

    def test_invoice_detail_backfills_missing_invoice_number_for_success_txn(self):
        txn = PaymentTransaction.objects.create(
            user=self.user,
            purpose=PaymentPurpose.PROPERTY_BOOST,
            amount=Decimal("299.00"),
            total_amount=Decimal("299.00"),
            status=PaymentStatus.PENDING,
            payment_method=PaymentMethod.RAZORPAY,
        )
        # Simulate legacy record updated via QuerySet.update() without invoice_number
        PaymentTransaction.objects.filter(pk=txn.pk).update(
            status=PaymentStatus.SUCCESS,
            is_fulfilled=True,
        )

        self.client.force_authenticate(user=self.user)
        url = reverse("invoice-detail", kwargs={"transaction_id": txn.transaction_id})
        resp = self.client.get(url)

        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["invoice_number"].startswith("INV-"))
        self.assertFalse(resp.data["invoice_number"].startswith("DRAFT-"))

        txn.refresh_from_db()
        self.assertEqual(txn.invoice_number, resp.data["invoice_number"])

    def test_invoice_detail_uses_draft_prefix_only_when_not_paid(self):
        txn = PaymentTransaction.objects.create(
            user=self.user,
            purpose=PaymentPurpose.LISTING_VERIFICATION,
            amount=Decimal("999.00"),
            total_amount=Decimal("999.00"),
            status=PaymentStatus.PENDING,
            payment_method=PaymentMethod.RAZORPAY,
        )

        self.client.force_authenticate(user=self.user)
        url = reverse("invoice-detail", kwargs={"transaction_id": txn.transaction_id})
        resp = self.client.get(url)

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["invoice_number"], f"DRAFT-{txn.transaction_id}")


class InvoiceHistoryAndDownloadTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, UserSubscription, PlanRole, PlanType

        self.admin = User.objects.create(
            user_id="ADM-INV-001",
            name="Admin User",
            mobile_number="9000000001",
            email="adm_inv@example.com",
            role="ADMIN",
            is_admin=True,
        )
        self.owner = User.objects.create(
            user_id="OWN-INV-001",
            name="Owner User",
            mobile_number="9000000002",
            email="own_inv@example.com",
            role="OWNER",
        )
        self.builder = User.objects.create(
            user_id="BLD-INV-001",
            name="Builder User",
            mobile_number="9000000003",
            email="bld_inv@example.com",
            role="BUILDER",
        )
        self.buyer = User.objects.create(
            user_id="BUY-INV-001",
            name="Buyer User",
            mobile_number="9000000004",
            email="buy_inv@example.com",
            role="BUYER",
        )
        self.cn_agent = User.objects.create(
            user_id="CNA-INV-001",
            name="CityNest Agent",
            mobile_number="9000000005",
            email="cna_inv@example.com",
            role="CITY_NEST_AGENT",
        )

        self.sub_plan = SubscriptionPlan.objects.create(
            name="Owner Sub Plan",
            plan_type=PlanType.SUBSCRIPTION,
            role_type=PlanRole.OWNER,
            price=Decimal("1000.00"),
            gst_percentage=Decimal("18.00"),
        )
        self.user_sub = UserSubscription.objects.create(
            user=self.owner,
            plan=self.sub_plan,
            razorpay_order_id="order_sub_inv_1",
        )

        self.txn_sub = PaymentTransaction.objects.create(
            user=self.owner,
            purpose=PaymentPurpose.SUBSCRIPTION,
            plan_type="SUBSCRIPTION",
            subscription=self.user_sub,
            description="Owner Sub Plan",
            amount=Decimal("1000.00"),
            gst_percentage=Decimal("18.00"),
            gst_amount=Decimal("180.00"),
            total_amount=Decimal("1180.00"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
            gateway_order_id="order_sub_inv_1",
            gateway_payment_id="pay_sub_inv_1",
        )
        self.txn_post = PaymentTransaction.objects.create(
            user=self.builder,
            purpose=PaymentPurpose.SUBSCRIPTION,
            plan_type="POST_PLAN",
            description="Builder Post Plan",
            amount=Decimal("500.00"),
            gst_percentage=Decimal("12.00"),
            gst_amount=Decimal("60.00"),
            total_amount=Decimal("560.00"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
        )
        self.txn_top = PaymentTransaction.objects.create(
            user=self.owner,
            purpose=PaymentPurpose.SUBSCRIPTION,
            plan_type="SHOW_ON_TOP",
            description="Show on Top Boost",
            amount=Decimal("300.00"),
            gst_percentage=Decimal("5.00"),
            gst_amount=Decimal("15.00"),
            total_amount=Decimal("315.00"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
        )
        self.txn_verif = PaymentTransaction.objects.create(
            user=self.builder,
            purpose=PaymentPurpose.LISTING_VERIFICATION,
            plan_type="VERIFIED_TAG",
            description="Verified Tag Fee",
            amount=Decimal("999.00"),
            gst_percentage=Decimal("18.00"),
            gst_amount=Decimal("179.82"),
            total_amount=Decimal("1178.82"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
        )
        # Excluded role transaction (should not appear in admin subscription invoices)
        self.txn_buyer = PaymentTransaction.objects.create(
            user=self.buyer,
            purpose=PaymentPurpose.SUBSCRIPTION,
            plan_type="SUBSCRIPTION",
            amount=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
        )

    def test_user_invoice_history_and_pdf_html_download(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.get("/api/payments/invoices/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["count"], 2)

        # Download PDF
        res_pdf = self.client.get(f"/api/payments/invoice/{self.txn_sub.transaction_id}/download/")
        self.assertEqual(res_pdf.status_code, 200)
        self.assertEqual(res_pdf["Content-Type"], "application/pdf")
        self.assertIn("attachment;", res_pdf["Content-Disposition"])
        self.assertTrue(res_pdf.content.startswith(b"%PDF-1.4"))

        # Download HTML
        res_html = self.client.get(f"/api/payments/invoice/{self.txn_sub.transaction_id}/download/?file_type=html")
        self.assertEqual(res_html.status_code, 200)
        self.assertIn("text/html", res_html["Content-Type"])
        self.assertIn(self.txn_sub.invoice_number.encode(), res_html.content)

    def test_excluded_roles_cannot_access_invoices(self):
        for excluded in (self.buyer, self.cn_agent):
            self.client.force_authenticate(user=excluded)
            res_list = self.client.get("/api/payments/invoices/")
            self.assertEqual(res_list.status_code, 403)
            res_dl = self.client.get(f"/api/payments/invoice/{self.txn_buyer.transaction_id}/download/")
            self.assertEqual(res_dl.status_code, 403)

    def test_subscription_history_includes_linked_invoice(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.get("/api/subscriptions/history/")
        self.assertEqual(res.status_code, 200)
        sub_row = next((r for r in res.data if r["id"] == self.user_sub.id), None)
        self.assertIsNotNone(sub_row)
        self.assertIsNotNone(sub_row["invoice"])
        self.assertEqual(sub_row["invoice"]["transaction_id"], self.txn_sub.transaction_id)
        self.assertEqual(sub_row["invoice"]["invoice_number"], self.txn_sub.invoice_number)
        self.assertEqual(sub_row["invoice_download_url"], f"/api/payments/invoice/{self.txn_sub.transaction_id}/download/")

    def test_admin_invoices_grouped_and_filtered_by_four_plan_types_and_export(self):
        self.client.force_authenticate(user=self.admin)
        res_all = self.client.get("/api/payments/admin/invoices/")
        self.assertEqual(res_all.status_code, 200)
        # Excludes buyer txn
        self.assertEqual(res_all.data["total_invoices"], 4)
        summary = res_all.data["summary_by_plan_type"]
        for pt in ("SUBSCRIPTION", "POST_PLAN", "SHOW_ON_TOP", "VERIFIED_TAG"):
            self.assertEqual(summary[pt]["count"], 1)

        # Filter by POST_PLAN
        res_post = self.client.get("/api/payments/admin/invoices/?plan_type=POST_PLAN")
        self.assertEqual(res_post.status_code, 200)
        self.assertEqual(res_post.data["total_invoices"], 1)
        self.assertEqual(res_post.data["invoices"][0]["transaction_id"], self.txn_post.transaction_id)

        # Bulk CSV export
        res_csv = self.client.get("/api/payments/admin/invoices/download/?plan_type=POST_PLAN")
        self.assertEqual(res_csv.status_code, 200)
        self.assertIn("text/csv", res_csv["Content-Type"])
        self.assertIn(self.txn_post.invoice_number.encode(), res_csv.content)

        # Admin can also download individual user invoice PDF
        res_adm_pdf = self.client.get(f"/api/payments/invoice/{self.txn_verif.transaction_id}/download/")
        self.assertEqual(res_adm_pdf.status_code, 200)
        self.assertTrue(res_adm_pdf.content.startswith(b"%PDF-1.4"))

    def test_admin_invoices_categorizes_boost_purposes_and_excludes_non_subscription_txns(self):
        # Boost txns with blank plan_type should still resolve to SHOW_ON_TOP
        txn_prop_boost = PaymentTransaction.objects.create(
            user=self.owner,
            purpose=PaymentPurpose.PROPERTY_BOOST,
            reference_id="BOOST_PROP123",
            description="Show on Top (7 Days Boost)",
            amount=Decimal("200.00"),
            total_amount=Decimal("200.00"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
        )
        # Non-subscription txns for eligible users must NOT pollute admin subscription invoices
        PaymentTransaction.objects.create(
            user=self.owner,
            purpose=PaymentPurpose.SERVICE_BOOKING,
            reference_id="SB_001",
            description="Advance booking for plumber",
            amount=Decimal("500.00"),
            total_amount=Decimal("500.00"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
        )
        PaymentTransaction.objects.create(
            user=self.owner,
            purpose=PaymentPurpose.OTHER,
            reference_id="MISC_001",
            description="Misc fee",
            amount=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/payments/admin/invoices/")
        self.assertEqual(res.status_code, 200)
        # 4 original txns + 1 property boost = 5 (excludes SERVICE_BOOKING, OTHER, and BUYER)
        self.assertEqual(res.data["total_invoices"], 5)
        self.assertEqual(res.data["summary_by_plan_type"]["SHOW_ON_TOP"]["count"], 2)
        self.assertEqual(res.data["summary_by_plan_type"]["SUBSCRIPTION"]["count"], 1)

        res_top = self.client.get("/api/payments/admin/invoices/?plan_type=SHOW_ON_TOP")
        self.assertEqual(res_top.status_code, 200)
        returned_ids = {row["transaction_id"] for row in res_top.data["invoices"]}
        self.assertIn(txn_prop_boost.transaction_id, returned_ids)

    def test_admin_user_invoices_excel_download(self):
        import io
        import zipfile
        import xml.etree.ElementTree as ET

        # Add a non-subscription transaction for self.owner to ensure it is excluded from Excel
        PaymentTransaction.objects.create(
            user=self.owner,
            purpose=PaymentPurpose.SERVICE_BOOKING,
            reference_id="SB_XLS_1",
            description="Excluded service booking",
            amount=Decimal("250.00"),
            total_amount=Decimal("250.00"),
            status=PaymentStatus.SUCCESS,
            payment_method=PaymentMethod.RAZORPAY,
        )

        # Non-admin denied
        self.client.force_authenticate(user=self.owner)
        res_forbidden = self.client.get(f"/api/payments/admin/invoices/user/{self.owner.user_id}/download/")
        self.assertEqual(res_forbidden.status_code, 403)

        # Admin downloads Excel for self.owner
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f"/api/payments/admin/invoices/user/{self.owner.user_id}/download/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn(f"citynest-invoices-{self.owner.user_id}.xlsx", res["Content-Disposition"])

        with zipfile.ZipFile(io.BytesIO(res.content), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("xl/workbook.xml", names)
            self.assertIn("xl/worksheets/sheet1.xml", names)
            self.assertIn("xl/worksheets/sheet2.xml", names)
            sheet1_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            sheet2_xml = zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
            # Ensure XML parses cleanly
            ET.fromstring(sheet1_xml)
            ET.fromstring(sheet2_xml)

        # Owner has 2 subscription invoices (txn_sub + txn_top) and NOT builder's or service booking
        self.assertIn(self.txn_sub.invoice_number, sheet1_xml)
        self.assertIn(self.txn_top.invoice_number, sheet1_xml)
        self.assertNotIn(self.txn_post.invoice_number, sheet1_xml)
        self.assertNotIn("Excluded service booking", sheet1_xml)
        self.assertIn("GSTIN:", sheet1_xml)
        self.assertIn("Plan Name", sheet1_xml)
        self.assertIn("Billing Cycle", sheet1_xml)
        self.assertIn(f"http://testserver/api/payments/invoice/{self.txn_sub.transaction_id}/download/", sheet1_xml)
        self.assertIn("TOTAL (2 Invoices)", sheet1_xml)
        self.assertIn("GRAND TOTAL", sheet2_xml)

        # Alternate URL & plan_type filter
        res_alt = self.client.get(
            f"/api/payments/admin/users/{self.owner.user_id}/invoices/download/?plan_type=SHOW_ON_TOP"
        )
        self.assertEqual(res_alt.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(res_alt.content), "r") as zf:
            filtered_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertIn(self.txn_top.invoice_number, filtered_xml)
        self.assertNotIn(self.txn_sub.invoice_number, filtered_xml)

        # Excluded role & unknown user handling
        res_buyer = self.client.get(f"/api/payments/admin/invoices/user/{self.buyer.user_id}/download/")
        self.assertEqual(res_buyer.status_code, 400)
        res_missing = self.client.get("/api/payments/admin/invoices/user/NO_SUCH_USER/download/")
        self.assertEqual(res_missing.status_code, 404)

    def test_admin_date_range_all_users_excel_download(self):
        import io
        import zipfile
        import xml.etree.ElementTree as ET
        from datetime import datetime
        from django.utils import timezone as dj_tz

        # Place txn_sub, txn_post, txn_top inside 2026-12-01..2026-12-10, and txn_verif outside (2026-11-15)
        in_range_dt_1 = dj_tz.make_aware(datetime(2026, 12, 2, 10, 0, 0))
        in_range_dt_2 = dj_tz.make_aware(datetime(2026, 12, 8, 15, 30, 0))
        out_range_dt = dj_tz.make_aware(datetime(2026, 11, 15, 12, 0, 0))
        PaymentTransaction.objects.filter(pk=self.txn_sub.pk).update(created_at=in_range_dt_1)
        PaymentTransaction.objects.filter(pk=self.txn_top.pk).update(created_at=in_range_dt_2)
        PaymentTransaction.objects.filter(pk=self.txn_post.pk).update(created_at=in_range_dt_2)
        PaymentTransaction.objects.filter(pk=self.txn_verif.pk).update(created_at=out_range_dt)

        # Non-admin denied
        self.client.force_authenticate(user=self.owner)
        res_denied = self.client.get(
            "/api/payments/admin/invoices/download/excel/?date_from=2026-12-01&date_to=2026-12-10"
        )
        self.assertEqual(res_denied.status_code, 403)

        # Invalid date range returns 400
        self.client.force_authenticate(user=self.admin)
        res_bad = self.client.get("/api/payments/admin/invoices/download/excel/?date_from=bad-date")
        self.assertEqual(res_bad.status_code, 400)
        res_swapped = self.client.get(
            "/api/payments/admin/invoices/download/excel/?date_from=2026-12-10&date_to=2026-12-01"
        )
        self.assertEqual(res_swapped.status_code, 400)

        # Admin downloads Excel for 2026-12-01 to 2026-12-10
        res = self.client.get(
            "/api/payments/admin/invoices/download/excel/?date_from=2026-12-01&date_to=2026-12-10"
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("citynest-invoices-2026-12-01-to-2026-12-10.xlsx", res["Content-Disposition"])

        with zipfile.ZipFile(io.BytesIO(res.content), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("xl/worksheets/sheet1.xml", names)
            self.assertNotIn("xl/worksheets/sheet2.xml", names)
            self.assertNotIn("xl/worksheets/sheet3.xml", names)
            s1 = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            ET.fromstring(s1)

        # Sheet 1 uses continuous per-user grouped blocks with seller tax header,
        # numbered user banners, invoice details, subtotals, and grand total
        self.assertIn("GSTIN:", s1)
        self.assertIn("2026-12-01 to 2026-12-10", s1)
        self.assertIn(f"1. ", s1)
        self.assertIn(f"2. ", s1)
        self.assertIn(self.owner.user_id, s1)
        self.assertIn(self.builder.user_id, s1)
        self.assertIn("Taken Subscription Types:", s1)
        self.assertIn("Subscription Plan, Show on Top", s1)
        self.assertIn("Post Plan", s1)
        self.assertIn(self.txn_sub.invoice_number, s1)
        self.assertIn(self.txn_top.invoice_number, s1)
        self.assertIn(self.txn_post.invoice_number, s1)
        self.assertIn("Subtotal for ", s1)
        self.assertIn(f"http://testserver/api/payments/invoice/{self.txn_sub.transaction_id}/download/", s1)
        self.assertNotIn(self.txn_verif.invoice_number, s1)
        self.assertNotIn(self.txn_buyer.invoice_number, s1)
        self.assertIn("GRAND TOTAL (2 Users | 3 Invoices)", s1)

        # Also works via /api/payments/admin/invoices/download/?file_type=xlsx
        res_via_dl = self.client.get(
            "/api/payments/admin/invoices/download/?date_from=2026-12-01&date_to=2026-12-10&file_type=xlsx"
        )
        self.assertEqual(res_via_dl.status_code, 200)
        self.assertEqual(
            res_via_dl["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


class DynamicGlobalGSTConfigTests(APITestCase):
    def setUp(self):
        from Subscriptions.models import SubscriptionPlan, PlanRole, PlanType

        self.admin = User.objects.create(
            user_id="ADM-GST-001",
            name="Admin GST",
            mobile_number="9100000001",
            email="adm_gst@example.com",
            role="ADMIN",
            is_admin=True,
        )
        self.owner = User.objects.create(
            user_id="OWN-GST-001",
            name="Owner GST",
            mobile_number="9100000002",
            email="own_gst@example.com",
            role="OWNER",
        )
        self.plan1 = SubscriptionPlan.objects.create(
            name="Owner Monthly",
            plan_type=PlanType.SUBSCRIPTION,
            role_type=PlanRole.OWNER,
            price=Decimal("1000.00"),
            gst_percentage=Decimal("0.00"),
            is_active=True,
        )
        self.plan2 = SubscriptionPlan.objects.create(
            name="Owner Boost",
            plan_type=PlanType.SHOW_ON_TOP,
            role_type=PlanRole.OWNER,
            price=Decimal("500.00"),
            gst_percentage=Decimal("5.00"),
            is_active=True,
        )

    def test_admin_gst_config_auto_updates_plans_orders_and_invoices(self):
        from Subscriptions.models import SubscriptionPlan

        # Non-admin cannot update global GST
        self.client.force_authenticate(user=self.owner)
        res_denied = self.client.patch(
            "/api/payments/admin/gst-config/",
            {"gst_percentage": "18.00"},
            format="json",
        )
        self.assertEqual(res_denied.status_code, 403)

        # Admin configures global GST = 18% and updates seller details
        self.client.force_authenticate(user=self.admin)
        res_cfg = self.client.patch(
            "/api/payments/admin/gst-config/",
            {
                "gst_percentage": "18.00",
                "seller_company_name": "CityNest PropTech Pvt. Ltd.",
                "seller_gstin": "21NEWGSTIN1234Z1",
            },
            format="json",
        )
        self.assertEqual(res_cfg.status_code, 200)
        self.assertEqual(res_cfg.data["gst_percentage"], 18.0)

        # All existing SubscriptionPlans automatically update to 18%
        self.plan1.refresh_from_db()
        self.plan2.refresh_from_db()
        self.assertEqual(self.plan1.gst_percentage, Decimal("18.00"))
        self.assertEqual(self.plan2.gst_percentage, Decimal("18.00"))
        self.assertEqual(self.plan1.total_price, Decimal("1180.00"))
        self.assertEqual(self.plan2.total_price, Decimal("590.00"))

        # Newly created plan without gst_percentage inherits 18%
        res_new_plan = self.client.post(
            "/api/subscriptions/plans/",
            {
                "name": "Owner Post Pack",
                "plan_type": "POST_PLAN",
                "role_type": "OWNER",
                "price": "2000.00",
            },
            format="json",
        )
        self.assertEqual(res_new_plan.status_code, 201)
        self.assertEqual(res_new_plan.data["gst_percentage"], 18.0)
        self.assertEqual(res_new_plan.data["gst_amount"], 360.0)
        self.assertEqual(res_new_plan.data["total_price"], 2360.0)

        # CreatePaymentOrderView applies 18% global GST for subscription-related orders
        self.client.force_authenticate(user=self.owner)
        res_order = self.client.post(
            "/api/payments/order/create/",
            {
                "purpose": "SUBSCRIPTION",
                "amount": "1000.00",
                "reference_id": f"PLAN_{self.plan1.id}",
            },
            format="json",
        )
        self.assertEqual(res_order.status_code, 201)
        self.assertEqual(res_order.data["base_amount"], 1000.0)
        self.assertEqual(res_order.data["gst_percentage"], 18.0)
        self.assertEqual(res_order.data["gst_amount"], 180.0)
        self.assertEqual(res_order.data["amount"], 1180.0)

        # Invoice reflects dynamic seller details and GST rate
        res_inv = self.client.get(f"/api/payments/invoice/{res_order.data['transaction_id']}/")
        self.assertEqual(res_inv.status_code, 200)
        self.assertEqual(res_inv.data["seller"]["company_name"], "CityNest PropTech Pvt. Ltd.")
        self.assertEqual(res_inv.data["seller"]["gstin"], "21NEWGSTIN1234Z1")
        self.assertEqual(res_inv.data["gst_percentage"], 18.0)
        self.assertEqual(res_inv.data["gst_amount"], 180.0)
        self.assertEqual(res_inv.data["total"], 1180.0)

        # Updating global GST again to 12% automatically updates all plans
        self.client.force_authenticate(user=self.admin)
        res_cfg2 = self.client.patch(
            "/api/subscriptions/admin/gst-config/",
            {"gstPercentage": "12.00"},
            format="json",
        )
        self.assertEqual(res_cfg2.status_code, 200)
        self.assertEqual(SubscriptionPlan.objects.filter(gst_percentage=Decimal("12.00")).count(), 3)

