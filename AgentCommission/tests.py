from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status

from .models import (
    BrokerageConfig,
    CommissionDeal,
    CommissionRule,
    CommissionType,
    DealCategory,
    RuleScope,
)

User = get_user_model()


class CommissionRuleAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Admin user
        self.admin = User.objects.create_user(
            name="Admin User",
            email="admin.test@citynest.com",
            password="AdminPassword123!",
            role="ADMIN",
            is_admin=True,
            is_superuser=True,
        )

        # Agent user
        self.agent = User.objects.create_user(
            name="Suresh Agent",
            email="suresh.agent@citynest.com",
            password="AgentPassword123!",
            role="CITY_NEST_AGENT",
        )

        self.client.force_authenticate(user=self.admin)

    def test_create_global_rule_percent(self):
        payload = {
            "commissionType": "percent",
            "percent": 12.5,
            "effectiveFrom": "01/01/2026",
            "isActive": True,
        }
        res = self.client.post("/api/commission/rules/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.data
        self.assertEqual(data["scope"], "global")
        self.assertTrue(data["ruleId"].startswith("GR"))
        self.assertEqual(data["commissionType"], "percent")
        self.assertEqual(data["percent"], 12.5)
        self.assertEqual(data["effectiveFrom"], "01/01/2026")
        self.assertIsNone(data["effectiveTo"])
        self.assertTrue(data["isActive"])
        self.assertIsNone(data["agentId"])

    def test_create_global_rule_fixed(self):
        payload = {
            "commissionType": "fixed",
            "fixedAmount": 500.00,
            "effectiveFrom": "15/03/2026",
            "effectiveTo": "31/12/2026",
            "isActive": True,
        }
        res = self.client.post("/api/commission/rules/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.data
        self.assertEqual(data["scope"], "global")
        self.assertTrue(data["ruleId"].startswith("GR"))
        self.assertEqual(data["commissionType"], "fixed")
        self.assertEqual(data["fixedAmount"], 500.00)
        self.assertEqual(data["effectiveFrom"], "15/03/2026")
        self.assertEqual(data["effectiveTo"], "31/12/2026")

    def test_create_agent_rule_percent(self):
        payload = {
            "agentId": self.agent.user_id,
            "commissionType": "percent",
            "percent": 15.0,
            "effectiveFrom": "01/02/2026",
            "isActive": True,
        }
        res = self.client.post("/api/commission/rules/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.data
        self.assertEqual(data["scope"], "agent")
        self.assertTrue(data["ruleId"].startswith("AR"))
        self.assertEqual(data["agentId"], self.agent.user_id)
        self.assertEqual(data["agentName"], self.agent.name)
        self.assertEqual(data["commissionType"], "percent")
        self.assertEqual(data["percent"], 15.0)

    def test_create_agent_rule_fixed(self):
        payload = {
            "agentId": self.agent.user_id,
            "commissionType": "fixed",
            "fixedAmount": 750.00,
            "effectiveFrom": "10/03/2026",
            "isActive": True,
        }
        res = self.client.post("/api/commission/rules/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.data
        self.assertEqual(data["scope"], "agent")
        self.assertTrue(data["ruleId"].startswith("AR"))
        self.assertEqual(data["agentId"], self.agent.user_id)
        self.assertEqual(data["commissionType"], "fixed")
        self.assertEqual(data["fixedAmount"], 750.00)

    def test_filter_rules_by_scope(self):
        # Create 1 global and 1 agent rule
        self.client.post("/api/commission/rules/", {
            "commissionType": "percent",
            "percent": 10.0,
            "effectiveFrom": "01/01/2026",
        }, format="json")

        self.client.post("/api/commission/rules/", {
            "agentId": self.agent.user_id,
            "commissionType": "percent",
            "percent": 15.0,
            "effectiveFrom": "01/01/2026",
        }, format="json")

        res_global = self.client.get("/api/commission/rules/?scope=global")
        self.assertEqual(res_global.status_code, status.HTTP_200_OK)
        for r in res_global.data:
            self.assertEqual(r["scope"], "global")

        res_agent = self.client.get("/api/commission/rules/?scope=agent")
        self.assertEqual(res_agent.status_code, status.HTTP_200_OK)
        for r in res_agent.data:
            self.assertEqual(r["scope"], "agent")

    def test_update_and_delete_rule(self):
        res_create = self.client.post("/api/commission/rules/", {
            "commissionType": "percent",
            "percent": 12.0,
            "effectiveFrom": "01/01/2026",
            "isActive": True,
        }, format="json")
        rule_id = res_create.data["id"]
        custom_rule_id = res_create.data["ruleId"]

        # PATCH by integer id
        res_patch = self.client.patch(f"/api/commission/rules/{rule_id}/", {
            "percent": 14.5,
            "isActive": False,
        }, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(res_patch.data["percent"], 14.5)
        self.assertFalse(res_patch.data["isActive"])

        # GET by string rule_id (e.g. GR001)
        res_get = self.client.get(f"/api/commission/rules/{custom_rule_id}/")
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        self.assertEqual(res_get.data["id"], rule_id)

        # DELETE by string rule_id
        res_del = self.client.delete(f"/api/commission/rules/{custom_rule_id}/")
        self.assertEqual(res_del.status_code, status.HTTP_200_OK)

        # Verify not found
        res_verify = self.client.get(f"/api/commission/rules/{rule_id}/")
        self.assertEqual(res_verify.status_code, status.HTTP_404_NOT_FOUND)

    def test_commission_agents_dropdown(self):
        res = self.client.get("/api/commission/agents/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        agent_ids = [a["user_id"] for a in res.data]
        self.assertIn(self.agent.user_id, agent_ids)

    def test_commission_summary_kpi(self):
        self.client.post("/api/commission/rules/", {
            "commissionType": "percent",
            "percent": 10.0,
            "effectiveFrom": "01/01/2026",
        }, format="json")
        res = self.client.get("/api/commission/summary/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("global_rules_count", res.data)
        self.assertIn("agent_rules_count", res.data)
        self.assertIn("total_commission", res.data)
        self.assertGreaterEqual(res.data["global_rules_count"], 1)

    def test_calculate_preview_with_rule(self):
        # Create global rule: 2.5%
        CommissionRule.objects.create(
            scope=RuleScope.GLOBAL,
            commission_type=CommissionType.PERCENT,
            commission_rate_percentage=Decimal("2.50"),
            agent_split_percentage=Decimal("70.00"),
            platform_split_percentage=Decimal("30.00"),
            category=DealCategory.RESIDENTIAL_SALE,
        )

        res = self.client.post("/api/commission/deals/calculate-preview/", {
            "category": "Residential Sale",
            "deal_value": "1000000.00",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["commission_rate_applied"], Decimal("2.50"))
        self.assertEqual(Decimal(str(res.data["total_commission"])), Decimal("25000.00"))
        self.assertEqual(Decimal(str(res.data["agent_payout"])), Decimal("17500.00"))
        self.assertEqual(Decimal(str(res.data["platform_revenue"])), Decimal("7500.00"))

    def test_agent_rule_notification_signal(self):
        from unittest.mock import patch
        with patch("AgentCommission.signals._safe_delay") as mock_delay:
            res = self.client.post("/api/commission/rules/", {
                "agentId": self.agent.user_id,
                "commissionType": "percent",
                "percent": 15.0,
                "effectiveFrom": "01/02/2026",
                "isActive": True,
            }, format="json")
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            self.assertTrue(mock_delay.called)
            args = mock_delay.call_args[0]
            self.assertEqual(args[1], "rule")
            self.assertEqual(args[2], res.data["id"])
            self.assertEqual(args[3], "created")

    def test_global_rule_no_agent_notification_signal(self):
        from unittest.mock import patch
        with patch("AgentCommission.signals._safe_delay") as mock_delay:
            res = self.client.post("/api/commission/rules/", {
                "commissionType": "percent",
                "percent": 12.0,
                "effectiveFrom": "01/01/2026",
                "isActive": True,
            }, format="json")
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            self.assertFalse(mock_delay.called)

    def test_agent_cannot_self_verify_banking_profile(self):
        """Security: Non-admin agent cannot set isVerified to True."""
        self.client.force_authenticate(user=self.agent)
        payload = {
            "beneficiaryName": "Suresh Agent",
            "bankAccountNumber": "123456789012",
            "bankIfsc": "HDFC0001234",
            "isVerified": True,
        }
        res = self.client.post("/api/commission/agent/banking-profile/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # Verify isVerified remained False
        self.assertFalse(res.data["isVerified"])

        # Platform admin CAN verify the bank profile
        self.client.force_authenticate(user=self.admin)
        res_admin = self.client.post("/api/commission/agent/banking-profile/", data={
            "agentId": self.agent.user_id,
            "isVerified": True,
        }, format="json")
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)
        self.assertTrue(res_admin.data["isVerified"])

    def test_deal_partial_update_recalculates_splits_and_reconciles(self):
        """Financial integrity: PATCH total_commission recalculates splits proportionally."""
        deal = CommissionDeal.objects.create(
            agent=self.agent,
            category=DealCategory.RESIDENTIAL_SALE,
            property_title="Green Valley Villa",
            client_name="Rohan Sharma",
            client_mobile="9876543210",
            deal_value=Decimal("1000000.00"),
            commission_rate=Decimal("2.00"),
            total_commission=Decimal("20000.00"),
            agent_payout=Decimal("14000.00"),
            platform_revenue=Decimal("6000.00"),
        )
        self.client.force_authenticate(user=self.admin)
        # Update total_commission to 30000 without explicitly providing splits
        res = self.client.patch(f"/api/commission/deals/{deal.deal_id}/", data={
            "total_commission": 30000.00,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        deal.refresh_from_db()
        self.assertEqual(deal.total_commission, Decimal("30000.00"))
        # 70/30 split ratio preserved
        self.assertEqual(deal.agent_payout, Decimal("21000.00"))
        self.assertEqual(deal.platform_revenue, Decimal("9000.00"))
        self.assertEqual(deal.agent_payout + deal.platform_revenue, deal.total_commission)

    def test_deal_split_discrepancy_rejected(self):
        """Financial integrity: Submitting invalid splits raises validation error."""
        deal = CommissionDeal.objects.create(
            agent=self.agent,
            category=DealCategory.RESIDENTIAL_SALE,
            property_title="Green Valley Villa",
            client_name="Rohan Sharma",
            client_mobile="9876543210",
            deal_value=Decimal("1000000.00"),
            commission_rate=Decimal("2.00"),
            total_commission=Decimal("20000.00"),
            agent_payout=Decimal("14000.00"),
            platform_revenue=Decimal("6000.00"),
        )
        self.client.force_authenticate(user=self.admin)
        res = self.client.patch(f"/api/commission/deals/{deal.deal_id}/", data={
            "total_commission": 20000.00,
            "agent_payout": 15000.00,
            "platform_revenue": 7000.00,  # Sum = 22000 != 20000
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("agent_payout", res.data)

    def test_payout_reversal_signal_reopens_deals(self):
        """Signals: Marking AgentPayout as REVERSED reopens deals from PAID to APPROVED."""
        from .models import AgentPayout, PayoutStatus, DealStatus
        deal = CommissionDeal.objects.create(
            agent=self.agent,
            category=DealCategory.RESIDENTIAL_SALE,
            property_title="Sunset Apartment",
            client_name="Amit Patel",
            client_mobile="9123456780",
            deal_value=Decimal("500000.00"),
            commission_rate=Decimal("2.00"),
            total_commission=Decimal("10000.00"),
            agent_payout=Decimal("7000.00"),
            platform_revenue=Decimal("3000.00"),
            status=DealStatus.APPROVED,
        )
        payout = AgentPayout.objects.create(
            agent=self.agent,
            amount=Decimal("7000.00"),
            status=PayoutStatus.COMPLETED,
        )
        payout.deals.add(deal)
        # Completed payout marks deal as PAID
        deal.refresh_from_db()
        self.assertEqual(deal.status, DealStatus.PAID)

        # Reverse the payout
        payout.status = PayoutStatus.REVERSED
        payout.save()

        deal.refresh_from_db()
        self.assertEqual(deal.status, DealStatus.APPROVED)

    def test_builder_agent_deal_creation(self):
        """Role compatibility: BUILDER_AGENT can be associated with a CommissionDeal."""
        builder_agent = User.objects.create_user(
            name="Vikram Builder Broker",
            email="vikram.builder@citynest.com",
            password="Password123!",
            role="BUILDER_AGENT",
        )
        deal = CommissionDeal.objects.create(
            agent=builder_agent,
            category=DealCategory.CO_BROKING,
            property_title="City Towers Project",
            client_name="Preeti Nair",
            client_mobile="9988776655",
            deal_value=Decimal("5000000.00"),
            commission_rate=Decimal("1.50"),
            total_commission=Decimal("75000.00"),
            agent_payout=Decimal("52500.00"),
            platform_revenue=Decimal("22500.00"),
        )
        self.assertIsNotNone(deal.deal_id)
        self.assertEqual(deal.agent, builder_agent)

    def test_iso_date_parsing_in_deals(self):
        """Date handling: ISO-8601 timestamps parse cleanly without error."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post("/api/commission/deals/", data={
            "agentId": self.agent.user_id,
            "category": "Residential Sale",
            "propertyTitle": "Lakeview Residency",
            "clientName": "Ananya Roy",
            "clientMobile": "9811223344",
            "dealValue": 2500000.00,
            "dealDate": "2026-10-26T11:08:27Z",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["dealDate"], "26/10/2026")

