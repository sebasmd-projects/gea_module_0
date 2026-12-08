from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('certificates', '0014_copy_qr_logo_to_logos'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='externalissuermodel',
            name='qr_logo',
        ),
    ]
