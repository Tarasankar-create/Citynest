from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class AvailabilityStatus(models.TextChoices):
    PRESENT = "present", "Present"
    ABSENT = "absent", "Absent"
    HALF_DAY = "half_day", "Half Day"
    ON_LEAVE = "on_leave", "On Leave"


class AgentAvailability(models.Model):
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="availability_records",
    )
    date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    availability_status = models.CharField(max_length=20, choices=AvailabilityStatus.choices)
    remarks = models.TextField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["agent", "date"], name="unique_agent_date_availability"),
        ]
        indexes = [
            models.Index(fields=["agent", "date"]),
            models.Index(fields=["date"]),
            models.Index(fields=["availability_status"]),
        ]

    def __str__(self):
        return f"{self.agent_id} — {self.date} ({self.availability_status})"

    def clean(self):
        errors = {}
        # Only disallow past date on initial creation, allowing historical edits/remarks
        if self.pk is None and self.date and self.date < timezone.localdate():
            errors["date"] = "Date cannot be in the past."
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            errors["end_time"] = "end_time must be later than start_time."
        if self.agent_id and self.date:
            dup = (
                AgentAvailability.objects.filter(agent_id=self.agent_id, date=self.date)
                .exclude(pk=self.pk)
                .exists()
            )
            if dup:
                errors["__all__"] = "An availability record already exists for this agent on this date."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class BusinessHoursConfig(models.Model):
    """Platform business hours and slot timing defaults."""
    business_start_time = models.TimeField(default="09:00:00")
    business_end_time = models.TimeField(default="18:00:00")
    slot_duration_minutes = models.PositiveIntegerField(
        default=60, help_text="Duration of each slot in minutes (e.g. 60 gives 9-10, 10-11)"
    )
    cooldown_gap_minutes = models.PositiveIntegerField(
        default=30, help_text="Cooldown gap between an inspector's jobs in minutes"
    )
    payment_hold_minutes = models.PositiveIntegerField(
        default=15, help_text="Temporary lock duration during checkout"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Business Hours Configuration"
        verbose_name_plural = "Business Hours Configuration"

    def __str__(self):
        return f"BusinessHours ({self.business_start_time} - {self.business_end_time}, slot={self.slot_duration_minutes}m, cooldown={self.cooldown_gap_minutes}m)"

    def clean(self):
        errors = {}
        if self.business_start_time and self.business_end_time and self.business_start_time >= self.business_end_time:
            errors["business_end_time"] = "Business end time must be later than business start time."
        if self.slot_duration_minutes is not None and self.slot_duration_minutes < 15:
            errors["slot_duration_minutes"] = "Slot duration must be at least 15 minutes."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def get_config(cls):
        """Returns the active configuration or initializes a default."""
        config = cls.objects.filter(is_active=True).first()
        if not config:
            config = cls.objects.create(
                business_start_time="09:00:00",
                business_end_time="18:00:00",
                slot_duration_minutes=60,
                cooldown_gap_minutes=30,
                payment_hold_minutes=15,
                is_active=True,
            )
        return config


class Weekday(models.IntegerChoices):
    MONDAY = 0, "Monday"
    TUESDAY = 1, "Tuesday"
    WEDNESDAY = 2, "Wednesday"
    THURSDAY = 3, "Thursday"
    FRIDAY = 4, "Friday"
    SATURDAY = 5, "Saturday"
    SUNDAY = 6, "Sunday"


class WeekdayRule(models.Model):
    """Configures open or closed status and custom hours per weekday (e.g. Sunday closed)."""
    weekday = models.IntegerField(choices=Weekday.choices, unique=True)
    is_open = models.BooleanField(default=True, help_text="False = closed for business on this day")
    custom_start_time = models.TimeField(null=True, blank=True, help_text="Optional custom start time override")
    custom_end_time = models.TimeField(null=True, blank=True, help_text="Optional custom end time override")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["weekday"]
        verbose_name = "Weekday Rule"
        verbose_name_plural = "Weekday Rules"

    def clean(self):
        errors = {}
        if self.custom_start_time and self.custom_end_time and self.custom_start_time >= self.custom_end_time:
            errors["custom_end_time"] = "custom_end_time must be later than custom_start_time."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class DateRule(models.Model):
    """Specific dates closed (holidays) or opened (special working days)."""
    date = models.DateField(unique=True)
    is_open = models.BooleanField(
        default=False, help_text="False = Closed / Holiday; True = Special working day"
    )
    reason = models.CharField(max_length=255, help_text="e.g. Gandhi Jayanti, Diwali, Year-End Special")
    custom_start_time = models.TimeField(null=True, blank=True)
    custom_end_time = models.TimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date"]
        verbose_name = "Date-Specific Rule"
        verbose_name_plural = "Date-Specific Rules"

    def __str__(self):
        status_str = "OPEN" if self.is_open else "CLOSED"
        return f"{self.date} ({self.reason}): {status_str}"

    def clean(self):
        errors = {}
        if self.custom_start_time and self.custom_end_time and self.custom_start_time >= self.custom_end_time:
            errors["custom_end_time"] = "custom_end_time must be later than custom_start_time."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class SlotOverrideType(models.TextChoices):
    GLOBAL = "GLOBAL", "Everyone / All Inspectors"
    INSPECTOR = "INSPECTOR", "Specific Inspector"


class SlotOverrideAction(models.TextChoices):
    BLOCK = "BLOCK", "Block Slot (Unavailable)"
    OPEN = "OPEN", "Force Open Slot"


class SlotOverrideRule(models.Model):
    """Blocks or opens a specific slot globally or for an individual inspector."""
    rule_type = models.CharField(
        max_length=20,
        choices=SlotOverrideType.choices,
        default=SlotOverrideType.GLOBAL,
    )
    inspector = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="slot_overrides",
        help_text="Required if rule_type is INSPECTOR",
    )
    date = models.DateField(
        null=True,
        blank=True,
        help_text="Specific date override, or leave blank if recurring weekly",
    )
    weekday = models.IntegerField(
        choices=Weekday.choices,
        null=True,
        blank=True,
        help_text="Recurring weekly override (e.g. Lunch break every Monday-Saturday)",
    )
    start_time = models.TimeField(help_text="Start time of the slot override (e.g. 13:00)")
    end_time = models.TimeField(help_text="End time of the slot override (e.g. 14:00)")
    action = models.CharField(
        max_length=10,
        choices=SlotOverrideAction.choices,
        default=SlotOverrideAction.BLOCK,
    )
    reason = models.CharField(
        max_length=255,
        help_text="Reason displayed to user or admin (e.g. Lunch Break, Team Sync)",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Slot Override Rule"
        verbose_name_plural = "Slot Override Rules"

    def __str__(self):
        target = f"Inspector {self.inspector_id}" if self.rule_type == SlotOverrideType.INSPECTOR else "Everyone"
        when = f"{self.date}" if self.date else (f"Every {self.get_weekday_display()}" if self.weekday is not None else "All Days")
        return f"[{self.action}] {target} @ {self.start_time}-{self.end_time} ({when}) — {self.reason}"

    def clean(self):
        errors = {}
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            errors["end_time"] = "end_time must be later than start_time."
        if self.rule_type == SlotOverrideType.INSPECTOR and not self.inspector_id:
            errors["inspector"] = "Inspector is required when rule_type is INSPECTOR."
        if self.date and self.weekday is not None:
            if self.date.weekday() != self.weekday:
                errors["weekday"] = f"Weekday does not match the provided date ({self.date.strftime('%A')})."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

