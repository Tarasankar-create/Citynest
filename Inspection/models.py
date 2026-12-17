from datetime import timedelta
from django.conf import settings
from django.db import models


class InspectionStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    HOLD = "hold", "Temporary Hold"
    CONFIRMED = "confirmed", "Confirmed"
    IN_PROGRESS = "in_progress", "In Progress"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"
    RESCHEDULED = "rescheduled", "Rescheduled"
    PAYMENT_EXPIRED = "payment_expired", "Payment Hold Expired"
    UNASSIGNED_ALERT = "unassigned_alert", "Paid but Unassigned (Alert)"


class InspectionSlot(models.Model):
    listing_id = models.CharField(max_length=20)  # e.g. LST2407260001
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="inspection_slots",
        limit_choices_to={"role": "CITY_NEST_AGENT"},
    )
    buyer_name = models.CharField(max_length=255)
    buyer_mobile = models.CharField(max_length=15)
    scheduled_datetime = models.DateTimeField()
    slot_start = models.DateTimeField(null=True, blank=True, db_index=True)
    slot_end = models.DateTimeField(null=True, blank=True, db_index=True)
    hold_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    booking_source = models.CharField(max_length=20, default="OWNER")  # OWNER, BUYER, AGENT, ADMIN
    created_by_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_inspections",
    )
    actual_check_in = models.DateTimeField(null=True, blank=True)
    actual_check_out = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=InspectionStatus.choices,
        default=InspectionStatus.PENDING,
    )
    remarks = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["scheduled_datetime"]

    def __str__(self):
        return f"{self.listing_id} — {self.scheduled_datetime} ({self.status})"

    def save(self, *args, **kwargs):
        if self.scheduled_datetime and not self.slot_start:
            self.slot_start = self.scheduled_datetime
        if self.slot_start and not self.slot_end:
            try:
                from AvailabilityConfig.models import BusinessHoursConfig
                slot_duration = timedelta(minutes=BusinessHoursConfig.get_config().slot_duration_minutes)
            except Exception:
                slot_duration = timedelta(minutes=60)
            self.slot_end = self.slot_start + slot_duration
        if self.slot_start and not self.scheduled_datetime:
            self.scheduled_datetime = self.slot_start
        super().save(*args, **kwargs)


class AssignmentActionType(models.TextChoices):
    AUTO_ASSIGN = "AUTO_ASSIGN", "Automated Post-Payment Assignment"
    ADMIN_MANUAL = "ADMIN_MANUAL", "Admin Manual Assignment"
    ADMIN_FORCE = "ADMIN_FORCE", "Admin Forced Override"
    RESCHEDULE = "RESCHEDULE", "Reschedule Assignment"
    ABSENCE_REASSIGN = "ABSENCE_REASSIGN", "Reassigned Due to Inspector Absence"


class InspectionAssignmentLog(models.Model):
    """Audit trail recording who was assigned, by whom, and why."""
    slot = models.ForeignKey(
        InspectionSlot,
        on_delete=models.CASCADE,
        related_name="assignment_logs",
    )
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
    )
    previous_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    action_type = models.CharField(max_length=30, choices=AssignmentActionType.choices)
    reason = models.TextField()
    was_forced = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Inspection Assignment Log"
        verbose_name_plural = "Inspection Assignment Logs"

    def __str__(self):
        return f"Log #{self.pk} — Slot {self.slot_id} ({self.action_type}): Agent {self.assigned_agent_id}"


class ReminderType(models.TextChoices):
    EMAIL = "email", "Email"
    SMS = "sms", "SMS"
    PUSH = "push", "Push"


class InspectionReminder(models.Model):
    slot = models.ForeignKey(
        InspectionSlot,
        on_delete=models.CASCADE,
        related_name="reminders",
    )
    reminder_type = models.CharField(max_length=10, choices=ReminderType.choices)
    timing_label = models.CharField(max_length=20, default="24 hours")
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("slot", "reminder_type", "timing_label")

    def __str__(self):
        return f"Reminder({self.slot_id} — {self.reminder_type} — {self.timing_label})"


