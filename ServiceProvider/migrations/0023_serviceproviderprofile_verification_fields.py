# Generated on 2026-11-05

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ServiceProvider', '0022_serviceproviderkyc_cin_number'),
    ]

    operations = [
        migrations.AddField(
            model_name='serviceproviderprofile',
            name='verification_status',
            field=models.CharField(
                choices=[
                    ('pending', 'Pending Review'),
                    ('approved', 'Approved'),
                    ('needs_revision', 'Needs Revision'),
                    ('rejected', 'Rejected'),
                ],
                db_index=True,
                default='pending',
                help_text='Admin business onboarding review status',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='serviceproviderprofile',
            name='admin_remarks',
            field=models.TextField(blank=True, default='', help_text='Admin feedback / revision notes'),
        ),
        migrations.AddField(
            model_name='serviceproviderprofile',
            name='rejection_reason',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='serviceproviderprofile',
            name='verified_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]

