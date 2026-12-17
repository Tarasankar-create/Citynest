from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('Listings', '0036_propertylisting_approval_extensions_count'),
    ]

    operations = [
        migrations.RenameModel(
            old_name='PropertyRequest',
            new_name='AdvertisementRequest',
        ),
        migrations.RenameModel(
            old_name='PropertyRequestMedia',
            new_name='AdvertisementRequestMedia',
        ),
        migrations.RenameModel(
            old_name='PropertyRequestMonthlyCounter',
            new_name='AdvertisementRequestMonthlyCounter',
        ),
    ]
