from datetime import date, datetime, time, timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from AvailabilityConfig.models import (
    AgentAvailability,
    AvailabilityStatus,
    BusinessHoursConfig,
    DateRule,
    SlotOverrideAction,
    SlotOverrideRule,
    SlotOverrideType,
    Weekday,
    WeekdayRule,
)
from AvailabilityConfig.serializers import AgentAvailabilitySerializer
from AvailabilityConfig.services import get_agent_daily_status, is_agent_available
from AvailabilityConfig.slot_engine import generate_day_slots, resolve_slot_precedence
from Inspection.models import InspectionSlot, InspectionStatus
from LoginAccess.models import Admin, UserRoles


class AgentAvailabilityModelTests(TestCase):
    def setUp(self):
        self.agent = Admin.objects.create(
            user_id="AGN_TEST_01",
            email="agent1@example.com",
            name="Field Agent One",
            role=UserRoles.CITY_NEST_AGENT,
            mobile_number="9876543210",
            is_active=True,
        )

    def test_past_date_rejected_on_create(self):
        past_date = timezone.localdate() - timedelta(days=2)
        rec = AgentAvailability(
            agent=self.agent,
            date=past_date,
            availability_status=AvailabilityStatus.PRESENT,
            start_time=time(9, 0),
            end_time=time(18, 0),
        )
        with self.assertRaises(ValidationError):
            rec.full_clean()

    def test_historical_update_allowed_for_existing_record(self):
        # Create record for today
        today = timezone.localdate()
        rec = AgentAvailability.objects.create(
            agent=self.agent,
            date=today,
            availability_status=AvailabilityStatus.PRESENT,
            start_time=time(9, 0),
            end_time=time(18, 0),
        )
        # Simulate date moving into the past by updating date in DB directly
        past_date = today - timedelta(days=5)
        AgentAvailability.objects.filter(pk=rec.pk).update(date=past_date)

        # Now reload and update remarks / status - should succeed because pk is not None
        rec.refresh_from_db()
        self.assertEqual(rec.date, past_date)
        rec.remarks = "Retroactive sick leave note"
        rec.availability_status = AvailabilityStatus.ON_LEAVE
        rec.save()

        rec.refresh_from_db()
        self.assertEqual(rec.remarks, "Retroactive sick leave note")
        self.assertEqual(rec.availability_status, AvailabilityStatus.ON_LEAVE)

    def test_start_time_must_be_before_end_time(self):
        today = timezone.localdate() + timedelta(days=1)
        rec = AgentAvailability(
            agent=self.agent,
            date=today,
            availability_status=AvailabilityStatus.PRESENT,
            start_time=time(18, 0),
            end_time=time(9, 0),
        )
        with self.assertRaises(ValidationError):
            rec.clean()


class RulesAndConfigModelTests(TestCase):
    def setUp(self):
        self.agent = Admin.objects.create(
            user_id="AGN_TEST_02",
            email="agent2@example.com",
            name="Field Agent Two",
            role=UserRoles.CITY_NEST_AGENT,
            mobile_number="9876543211",
        )

    def test_weekday_rule_custom_times_validation(self):
        rule = WeekdayRule(
            weekday=Weekday.MONDAY.value,
            is_open=True,
            custom_start_time=time(18, 0),
            custom_end_time=time(9, 0),
        )
        with self.assertRaises(ValidationError):
            rule.full_clean()

    def test_date_rule_custom_times_validation(self):
        future_date = timezone.localdate() + timedelta(days=10)
        rule = DateRule(
            date=future_date,
            is_open=True,
            reason="Special Day",
            custom_start_time=time(17, 0),
            custom_end_time=time(10, 0),
        )
        with self.assertRaises(ValidationError):
            rule.full_clean()

    def test_slot_override_rule_validation(self):
        future_date = timezone.localdate() + timedelta(days=7)
        # Invalid start/end times
        rule_invalid_times = SlotOverrideRule(
            rule_type=SlotOverrideType.GLOBAL,
            date=future_date,
            start_time=time(15, 0),
            end_time=time(13, 0),
            action=SlotOverrideAction.BLOCK,
            reason="Meeting",
        )
        with self.assertRaises(ValidationError):
            rule_invalid_times.full_clean()

        # Rule type INSPECTOR without inspector
        rule_missing_inspector = SlotOverrideRule(
            rule_type=SlotOverrideType.INSPECTOR,
            inspector=None,
            date=future_date,
            start_time=time(13, 0),
            end_time=time(14, 0),
            action=SlotOverrideAction.BLOCK,
            reason="Personal",
        )
        with self.assertRaises(ValidationError):
            rule_missing_inspector.full_clean()

        # Valid rule
        rule_valid = SlotOverrideRule.objects.create(
            rule_type=SlotOverrideType.INSPECTOR,
            inspector=self.agent,
            date=future_date,
            start_time=time(13, 0),
            end_time=time(14, 0),
            action=SlotOverrideAction.BLOCK,
            reason="Doctor Appointment",
        )
        self.assertIsNotNone(rule_valid.pk)


class PrecedenceAndSlotEngineTests(TestCase):
    def setUp(self):
        BusinessHoursConfig.objects.all().delete()
        self.config = BusinessHoursConfig.objects.create(
            business_start_time=time(9, 0),
            business_end_time=time(18, 0),
            slot_duration_minutes=60,
            cooldown_gap_minutes=30,
            payment_hold_minutes=15,
            is_active=True,
        )
        self.agent = Admin.objects.create(
            user_id="AGN_TEST_03",
            email="agent3@example.com",
            name="Field Agent Three",
            role=UserRoles.CITY_NEST_AGENT,
            mobile_number="9876543212",
            is_active=True,
        )

    def test_tier1_inspector_override_precedence(self):
        target_date = timezone.localdate() + timedelta(days=3)
        SlotOverrideRule.objects.create(
            rule_type=SlotOverrideType.INSPECTOR,
            inspector=self.agent,
            date=target_date,
            start_time=time(10, 0),
            end_time=time(11, 0),
            action=SlotOverrideAction.BLOCK,
            reason="Special Assignment",
        )
        allowed, reason = resolve_slot_precedence(
            target_date=target_date,
            slot_start_time=time(10, 0),
            slot_end_time=time(11, 0),
            inspector=self.agent,
        )
        self.assertFalse(allowed)
        self.assertIn("Special Assignment", reason)

    def test_tier2_global_override_precedence(self):
        target_date = timezone.localdate() + timedelta(days=4)
        SlotOverrideRule.objects.create(
            rule_type=SlotOverrideType.GLOBAL,
            date=target_date,
            start_time=time(13, 0),
            end_time=time(14, 0),
            action=SlotOverrideAction.BLOCK,
            reason="Company Lunch & Learn",
        )
        allowed, reason = resolve_slot_precedence(
            target_date=target_date,
            slot_start_time=time(13, 0),
            slot_end_time=time(14, 0),
            inspector=None,
        )
        self.assertFalse(allowed)
        self.assertEqual(reason, "Company Lunch & Learn")

    def test_tier3_holiday_date_rule_precedence(self):
        target_date = timezone.localdate() + timedelta(days=5)
        DateRule.objects.create(
            date=target_date,
            is_open=False,
            reason="National Holiday",
        )
        allowed, reason = resolve_slot_precedence(
            target_date=target_date,
            slot_start_time=time(10, 0),
            slot_end_time=time(11, 0),
        )
        self.assertFalse(allowed)
        self.assertIn("National Holiday", reason)

    def test_half_day_agent_shift_in_slot_engine(self):
        # Target date Monday-Saturday (avoid Sunday)
        target_date = timezone.localdate() + timedelta(days=2)
        while target_date.weekday() == 6:
            target_date += timedelta(days=1)

        # Agent working HALF_DAY: 09:00 to 13:00
        AgentAvailability.objects.create(
            agent=self.agent,
            date=target_date,
            availability_status=AvailabilityStatus.HALF_DAY,
            start_time=time(9, 0),
            end_time=time(13, 0),
        )

        slots = generate_day_slots(target_date=target_date)
        morning_slot = next((s for s in slots if "09:00 AM - 10:00 AM" in s["display_text"]), None)
        afternoon_slot = next((s for s in slots if "02:00 PM - 03:00 PM" in s["display_text"]), None)

        self.assertIsNotNone(morning_slot)
        self.assertTrue(morning_slot["is_available"])
        self.assertGreater(morning_slot["free_inspectors"], 0)

        self.assertIsNotNone(afternoon_slot)
        self.assertFalse(afternoon_slot["is_available"])

    def test_active_checkout_hold_blocks_slot(self):
        target_date = timezone.localdate() + timedelta(days=2)
        while target_date.weekday() == 6:
            target_date += timedelta(days=1)

        AgentAvailability.objects.create(
            agent=self.agent,
            date=target_date,
            availability_status=AvailabilityStatus.PRESENT,
            start_time=time(9, 0),
            end_time=time(18, 0),
        )

        slot_start_dt = timezone.make_aware(
            datetime.combine(target_date, time(10, 0)),
            timezone.get_current_timezone(),
        )
        slot_end_dt = timezone.make_aware(
            datetime.combine(target_date, time(11, 0)),
            timezone.get_current_timezone(),
        )

        # Create active checkout hold
        InspectionSlot.objects.create(
            slot_start=slot_start_dt,
            slot_end=slot_end_dt,
            status=InspectionStatus.HOLD,
            hold_expires_at=timezone.now() + timedelta(minutes=15),
        )

        slots = generate_day_slots(target_date=target_date)
        held_slot = next((s for s in slots if "10:00 AM - 11:00 AM" in s["display_text"]), None)

        self.assertIsNotNone(held_slot)
        self.assertFalse(held_slot["is_available"])
        self.assertEqual(held_slot["free_inspectors"], 0)
        self.assertIn("checkout", held_slot["reason"].lower())


class AvailabilityAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = Admin.objects.create(
            user_id="ADM_TEST_01",
            email="admin@example.com",
            name="Super Admin",
            role=UserRoles.ADMIN,
            is_active=True,
            is_admin=True,
            is_superuser=True,
        )
        self.agent = Admin.objects.create(
            user_id="AGN_TEST_04",
            email="agent4@example.com",
            name="Field Agent Four",
            role=UserRoles.CITY_NEST_AGENT,
            mobile_number="9876543213",
            is_active=True,
        )
        self.client.force_authenticate(user=self.admin)

    def test_dynamic_slots_endpoint(self):
        future_date = timezone.localdate() + timedelta(days=3)
        while future_date.weekday() == 6:
            future_date += timedelta(days=1)

        AgentAvailability.objects.create(
            agent=self.agent,
            date=future_date,
            availability_status=AvailabilityStatus.PRESENT,
            start_time=time(9, 0),
            end_time=time(18, 0),
        )

        resp = self.client.get(f"/api/availability/slots/?date={future_date.isoformat()}")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()

        self.assertIn("date", data)
        self.assertIn("slot_duration_minutes", data)
        self.assertIn("total_slots", data)
        self.assertIn("available_slots_count", data)
        self.assertIn("slots", data)
        self.assertGreater(data["available_slots_count"], 0)

    def test_agent_weekly_schedule_endpoint(self):
        payload = {
            "agent_id": self.agent.user_id,
            "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            "start_time": "09:00",
            "end_time": "18:00",
            "weeks_ahead": 2,
        }
        resp = self.client.post("/api/availability/agent-availability/weekly-schedule/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()

        self.assertEqual(data["agent_id"], self.agent.user_id)
        self.assertIn("working_days", data)
        self.assertIn("working_hours", data)
        self.assertEqual(data["created"] + data["updated"], 14)

    def test_business_hours_config_endpoint(self):
        resp = self.client.get("/api/availability/business-hours/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertIn("slot_duration_minutes", data)
        self.assertIn("cooldown_gap_minutes", data)

        # Update slot duration dynamically
        update_resp = self.client.put("/api/availability/business-hours/", {
            "slot_duration_minutes": 90,
            "cooldown_gap_minutes": 20,
        }, format="json")
        self.assertEqual(update_resp.status_code, status.HTTP_200_OK)
        updated_data = update_resp.json()
        self.assertEqual(updated_data["slot_duration_minutes"], 90)
        self.assertEqual(updated_data["cooldown_gap_minutes"], 20)

    def test_is_agent_available_service(self):
        target_date = timezone.localdate() + timedelta(days=6)
        AgentAvailability.objects.create(
            agent=self.agent,
            date=target_date,
            availability_status=AvailabilityStatus.HALF_DAY,
            start_time=time(9, 0),
            end_time=time(13, 0),
        )
        self.assertTrue(is_agent_available(self.agent, target_date, time(10, 0), time(11, 0)))
        self.assertFalse(is_agent_available(self.agent, target_date, time(14, 0), time(15, 0)))

        daily = get_agent_daily_status(self.agent, target_date)
        self.assertTrue(daily["is_free"])
        self.assertEqual(daily["availability_status"], AvailabilityStatus.HALF_DAY)

    def test_specific_date_override_beats_recurring_rule_sub_precedence(self):
        target_date = timezone.localdate() + timedelta(days=3)
        # 1. Specific date rule opening the slot
        SlotOverrideRule.objects.create(
            rule_type=SlotOverrideType.GLOBAL,
            date=target_date,
            start_time=time(13, 0),
            end_time=time(14, 0),
            action=SlotOverrideAction.OPEN,
            reason="Special Lunch Availability",
        )
        # 2. Recurring weekly rule blocking the slot created after
        SlotOverrideRule.objects.create(
            rule_type=SlotOverrideType.GLOBAL,
            date=None,
            weekday=target_date.weekday(),
            start_time=time(13, 0),
            end_time=time(14, 0),
            action=SlotOverrideAction.BLOCK,
            reason="Standard Weekly Lunch Block",
        )
        # The specific date rule must take priority over the recurring rule
        allowed, reason = resolve_slot_precedence(
            target_date=target_date,
            slot_start_time=time(13, 0),
            slot_end_time=time(14, 0),
        )
        self.assertTrue(allowed)
        self.assertIn("open override", reason.lower())

    def test_stale_shift_hours_cleared_on_leave_or_absent(self):
        target_date = timezone.localdate() + timedelta(days=4)
        rec = AgentAvailability.objects.create(
            agent=self.agent,
            date=target_date,
            availability_status=AvailabilityStatus.PRESENT,
            start_time=time(9, 0),
            end_time=time(18, 0),
        )
        serializer = AgentAvailabilitySerializer(
            rec,
            data={"availability_status": "on_leave"},
            partial=True,
        )
        self.assertTrue(serializer.is_valid())
        updated = serializer.save()
        self.assertIsNone(updated.start_time)
        self.assertIsNone(updated.end_time)

    def test_bulk_availability_update_existing(self):
        target_date = timezone.localdate() + timedelta(days=5)
        AgentAvailability.objects.create(
            agent=self.agent,
            date=target_date,
            availability_status=AvailabilityStatus.PRESENT,
            start_time=time(9, 0),
            end_time=time(18, 0),
        )
        payload = {
            "agent_id": self.agent.user_id,
            "update_existing": True,
            "availability_entries": [
                {
                    "date": target_date.isoformat(),
                    "availability_status": "half_day",
                    "time": "09:00 AM - 01:00 PM",
                }
            ],
        }
        resp = self.client.post("/api/availability/agent-availability/bulk/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertEqual(data["updated"], 1)

        rec = AgentAvailability.objects.get(agent=self.agent, date=target_date)
        self.assertEqual(rec.availability_status, AvailabilityStatus.HALF_DAY)

    def test_all_agents_availability_defaults_to_monthly(self):
        resp = self.client.get("/api/availability/agent-availability/all/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsInstance(resp.json(), list)

    def test_date_rule_full_crud(self):
        future_date = timezone.localdate() + timedelta(days=20)
        # Create
        create_resp = self.client.post("/api/availability/date-rules/", {
            "date": future_date.isoformat(),
            "is_open": False,
            "reason": "Test Holiday",
        }, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        rule_id = create_resp.json()["id"]

        # Detail GET
        get_resp = self.client.get(f"/api/availability/date-rules/{rule_id}/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp.json()["reason"], "Test Holiday")

        # PUT
        put_resp = self.client.put(f"/api/availability/date-rules/{rule_id}/", {
            "date": future_date.isoformat(),
            "is_open": True,
            "reason": "Special Open Day",
            "custom_start_time": "10:00:00",
            "custom_end_time": "16:00:00",
        }, format="json")
        self.assertEqual(put_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(put_resp.json()["reason"], "Special Open Day")

        # DELETE
        del_resp = self.client.delete(f"/api/availability/date-rules/{rule_id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)

    def test_slot_override_full_crud(self):
        future_date = timezone.localdate() + timedelta(days=21)
        # Create
        create_resp = self.client.post("/api/availability/slot-overrides/", {
            "rule_type": "GLOBAL",
            "date": future_date.isoformat(),
            "start_time": "12:00:00",
            "end_time": "13:00:00",
            "action": "BLOCK",
            "reason": "Town Hall",
        }, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        rule_id = create_resp.json()["id"]

        # Detail GET
        get_resp = self.client.get(f"/api/availability/slot-overrides/{rule_id}/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp.json()["reason"], "Town Hall")

        # PATCH
        patch_resp = self.client.patch(f"/api/availability/slot-overrides/{rule_id}/", {
            "reason": "Annual Town Hall Meeting",
        }, format="json")
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.json()["reason"], "Annual Town Hall Meeting")

        # DELETE
        del_resp = self.client.delete(f"/api/availability/slot-overrides/{rule_id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)

    def test_dynamic_slots_post_simulation(self):
        future_date = timezone.localdate() + timedelta(days=3)
        while future_date.weekday() == 6:
            future_date += timedelta(days=1)

        AgentAvailability.objects.create(
            agent=self.agent,
            date=future_date,
            availability_status=AvailabilityStatus.PRESENT,
            start_time=time(9, 0),
            end_time=time(18, 0),
        )

        resp = self.client.post("/api/availability/slots/", {
            "date": future_date.isoformat(),
            "slot_duration_minutes": 45,
            "cooldown_gap_minutes": 15,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertEqual(data["slot_duration_minutes"], 45)
        self.assertEqual(data["cooldown_gap_minutes"], 15)
        self.assertGreater(data["total_slots"], 0)

