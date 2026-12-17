# Generated manually for the role-based auth implementation.

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import LoginAccess.models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.CreateModel(
            name="UserIdMonthlyCounter",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("year", models.PositiveSmallIntegerField()),
                ("month", models.PositiveSmallIntegerField()),
                (
                    "prefix",
                    models.CharField(
                        choices=[
                            ("A", "Admin"),
                            ("BU", "Buyer"),
                            ("OW", "Owner"),
                            ("BA", "Builder Agent"),
                            ("BL", "Builder"),
                            ("SP", "Service Provider"),
                            ("CNA", "City Nest Agent"),
                        ],
                        max_length=3,
                    ),
                ),
                ("last_serial", models.PositiveIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.CreateModel(
            name="RolePlan",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "role",
                    models.CharField(
                        choices=[
                            ("ADMIN", "Admin"),
                            ("BUYER", "Buyer"),
                            ("OWNER", "Owner"),
                            ("BUILDER_AGENT", "Builder Agent"),
                            ("BUILDER", "Builder"),
                            ("SERVICE_PROVIDER", "Service Provider"),
                            ("CITY_NEST_AGENT", "City Nest Agent"),
                        ],
                        max_length=30,
                    ),
                ),
                ("plan_type", models.CharField(choices=[("FREE", "Free"), ("PAID", "Paid")], max_length=10)),
                ("amount", models.DecimalField(decimal_places=2, default=0, max_digits=10)),
                ("currency", models.CharField(default="INR", max_length=3)),
                ("duration_days", models.PositiveIntegerField(default=30)),
                ("trial_days", models.PositiveIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["role", "plan_type"],
            },
        ),
        migrations.CreateModel(
            name="Admin",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("password", models.CharField(max_length=128, verbose_name="password")),
                ("last_login", models.DateTimeField(blank=True, null=True, verbose_name="last login")),
                ("is_superuser", models.BooleanField(default=False, help_text="Designates that this user has all permissions without explicitly assigning them.", verbose_name="superuser status")),
                ("user_id", models.CharField(editable=False, max_length=20, unique=True)),
                ("name", models.CharField(max_length=255)),
                ("email", models.EmailField(blank=True, max_length=254, null=True, unique=True)),
                ("mobile_number", models.CharField(blank=True, max_length=15, null=True, unique=True)),
                ("deleted_email", models.EmailField(blank=True, max_length=254, null=True)),
                ("deleted_mobile_number", models.CharField(blank=True, max_length=15, null=True)),
                ("is_verified", models.BooleanField(default=False)),
                ("is_mobile_verified", models.BooleanField(default=False)),
                ("is_email_verified", models.BooleanField(default=False)),
                ("is_active", models.BooleanField(default=False)),
                ("is_admin", models.BooleanField(default=False)),
                (
                    "role",
                    models.CharField(
                        choices=[
                            ("ADMIN", "Admin"),
                            ("BUYER", "Buyer"),
                            ("OWNER", "Owner"),
                            ("BUILDER_AGENT", "Builder Agent"),
                            ("BUILDER", "Builder"),
                            ("SERVICE_PROVIDER", "Service Provider"),
                            ("CITY_NEST_AGENT", "City Nest Agent"),
                        ],
                        default="BUYER",
                        max_length=30,
                    ),
                ),
                ("otp", models.CharField(blank=True, max_length=6, null=True)),
                ("email_otp", models.CharField(blank=True, max_length=6, null=True)),
                ("registered_at", models.DateTimeField(auto_now_add=True)),
                ("email_verification_token", models.CharField(blank=True, max_length=40, null=True)),
                ("verification_expiry", models.DateTimeField(blank=True, null=True)),
                ("password_reset_token", models.CharField(blank=True, max_length=40, null=True)),
                ("password_reset_expiry", models.DateTimeField(blank=True, null=True)),
                ("can_reset_password", models.BooleanField(default=False)),
                ("plan_type", models.CharField(blank=True, choices=[("FREE", "Free"), ("PAID", "Paid")], max_length=10, null=True)),
                ("terms_accepted", models.BooleanField(default=False)),
                ("plan_started_at", models.DateTimeField(blank=True, null=True)),
                ("trial_ends_at", models.DateTimeField(blank=True, null=True)),
                ("subscription_ends_at", models.DateTimeField(blank=True, null=True)),
                ("listings_deactivate_at", models.DateTimeField(blank=True, null=True)),
                ("pan_number", models.CharField(blank=True, max_length=20, null=True)),
                ("aadhar_number", models.CharField(blank=True, max_length=20, null=True)),
                ("gst_number", models.CharField(blank=True, max_length=30, null=True)),
                ("rera_number", models.CharField(blank=True, max_length=50, null=True)),
                ("trade", models.CharField(blank=True, max_length=100, null=True)),
                ("license_number", models.CharField(blank=True, max_length=50, null=True)),
                ("electric_bill", models.FileField(blank=True, null=True, upload_to=LoginAccess.models.document_upload_path)),
                ("rera_certificate", models.FileField(blank=True, null=True, upload_to=LoginAccess.models.document_upload_path)),
                ("license_file", models.FileField(blank=True, null=True, upload_to=LoginAccess.models.document_upload_path)),
                ("verification_status", models.CharField(choices=[("PENDING", "Pending"), ("VERIFIED", "Verified"), ("REJECTED", "Rejected")], default="PENDING", max_length=10)),
                ("verified_at", models.DateTimeField(blank=True, null=True)),
                ("rejection_reason", models.TextField(blank=True, null=True)),
                ("payment_status", models.CharField(choices=[("NOT_REQUIRED", "Not Required"), ("PENDING", "Pending"), ("PAID", "Paid"), ("FAILED", "Failed")], default="NOT_REQUIRED", max_length=20)),
                ("razorpay_order_id", models.CharField(blank=True, max_length=100, null=True)),
                ("razorpay_payment_id", models.CharField(blank=True, max_length=100, null=True)),
                ("razorpay_signature", models.CharField(blank=True, max_length=255, null=True)),
                ("groups", models.ManyToManyField(blank=True, help_text="The groups this user belongs to. A user will get all permissions granted to each of their groups.", related_name="user_set", related_query_name="user", to="auth.group", verbose_name="groups")),
                ("user_permissions", models.ManyToManyField(blank=True, help_text="Specific permissions for this user.", related_name="user_set", related_query_name="user", to="auth.permission", verbose_name="user permissions")),
                ("verified_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="verified_users", to="LoginAccess.admin")),
            ],
            options={
                "abstract": False,
            },
        ),
        migrations.CreateModel(
            name="TemporaryUpdate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("field_name", models.CharField(choices=[("email", "Email"), ("mobile_number", "Mobile Number")], max_length=50)),
                ("new_value", models.CharField(max_length=255)),
                ("otp", models.CharField(blank=True, max_length=40, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name="useridmonthlycounter",
            constraint=models.UniqueConstraint(fields=("year", "month", "prefix"), name="unique_user_id_monthly_counter"),
        ),
        migrations.AddIndex(
            model_name="useridmonthlycounter",
            index=models.Index(fields=["year", "month", "prefix"], name="LoginAccess_year_690d45_idx"),
        ),
        migrations.AddConstraint(
            model_name="roleplan",
            constraint=models.UniqueConstraint(condition=models.Q(is_active=True), fields=("role", "plan_type"), name="unique_active_role_plan"),
        ),
    ]
