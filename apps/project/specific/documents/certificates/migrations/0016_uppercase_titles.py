from django.db import migrations

from apps.common.utils.normalize import normalize_title

BATCH = 500


def uppercase(model, field, max_length):
    """
    Pasa ``field`` a mayusculas **solo la columna**, por lotes y sin cargar la
    tabla entera.

    No se toca nada mas: el registro de certificacion se construye al pedirlo
    (``record.build_certification_record``) y se firma entonces; las huellas
    son de los archivos y el master hash de los codigos de los miembros. Los
    registros ya entregados (el ``.json`` de un USB, por ejemplo) conservan su
    texto y su firma, que cubren lo que decian cuando se firmaron. Ninguno de
    los campos es ``unique``, asi que dos filas que solo difieran en
    mayusculas no chocan.
    """
    pending = []

    def flush():
        for pk, value in pending:
            model.objects.filter(pk=pk).update(**{field: value})

        del pending[:]

    for pk, current in model.objects.values_list('pk', field).iterator(
            chunk_size=BATCH):
        normalized = normalize_title(current, max_length=max_length)

        if normalized != current:
            pending.append((pk, normalized))

        if len(pending) >= BATCH:
            flush()

    flush()


def forwards(apps, schema_editor):
    uppercase(
        apps.get_model('certificates', 'DocumentVerificationModel'),
        'document_title', 200)
    uppercase(
        apps.get_model('certificates', 'AegisSummaryModel'), 'title', 200)


class Migration(migrations.Migration):

    dependencies = [
        ('certificates', '0015_remove_externalissuer_qr_logo'),
    ]

    operations = [
        # No hay vuelta atras: el texto original no se conserva.
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
