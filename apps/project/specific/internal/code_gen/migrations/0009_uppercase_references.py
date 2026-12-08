from django.db import migrations

from apps.common.utils.normalize import normalize_title

BATCH = 500


def forwards(apps, schema_editor):
    """La referencia de cada codigo emitido, en mayusculas (solo la columna)."""
    model = apps.get_model('code_gen', 'CodeRegistrationModel')
    pending = []

    def flush():
        for pk, value in pending:
            model.objects.filter(pk=pk).update(reference=value)

        del pending[:]

    for pk, current in model.objects.values_list('pk', 'reference').iterator(
            chunk_size=BATCH):
        normalized = normalize_title(current, max_length=100)

        if normalized != current:
            pending.append((pk, normalized))

        if len(pending) >= BATCH:
            flush()

    flush()


class Migration(migrations.Migration):

    dependencies = [
        ('code_gen', '0008_coderegistrationmodel_qr_logo_image_and_more'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
