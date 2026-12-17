from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('Builder', '0013_builderproject_rera_valid_until'),
    ]

    operations = [
        migrations.AlterField(
            model_name='projectunitconfiguration',
            name='floor_plan_image',
            field=models.FileField(
                blank=True,
                help_text='Floor plan or unit layout document (PDF, PNG, JPG, WebP)',
                null=True,
                upload_to='projects/floor_plans/',
            ),
        ),
    ]

