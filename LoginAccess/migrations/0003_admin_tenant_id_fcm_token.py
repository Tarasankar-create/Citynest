from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('LoginAccess', '0002_rename_loginaccess_year_690d45_idx_loginaccess_year_227b62_idx'),
    ]

    operations = [
        migrations.AddField(
            model_name='admin',
            name='tenant_id',
            field=models.CharField(blank=True, db_index=True, max_length=50, null=True),
        ),
        migrations.AddField(
            model_name='admin',
            name='fcm_token',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
