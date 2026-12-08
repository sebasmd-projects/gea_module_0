import hashlib

from django.db import migrations


def copy_logos(apps, schema_editor):
    """
    El ``qr_logo`` de cada emisor pasa a ser su logo predeterminado.

    Apunta **al mismo fichero**: se copia el nombre, no los bytes, asi que no
    hay nada que duplicar en el disco. Si el fichero ya no esta, la fila se crea
    igual (con el hash vacio): el nombre es lo que el emisor tenia configurado,
    y quien lo vea en el admin puede sustituirlo.
    """
    Issuer = apps.get_model('certificates', 'ExternalIssuerModel')
    Logo = apps.get_model('certificates', 'ExternalIssuerLogoModel')

    for issuer in Issuer.objects.exclude(qr_logo=''):
        if not issuer.qr_logo:
            continue

        digest = ''

        try:
            with issuer.qr_logo.open('rb') as handle:
                digest = hashlib.sha256(handle.read()).hexdigest()
        except (OSError, ValueError):
            pass

        Logo.objects.get_or_create(
            issuer=issuer,
            image=issuer.qr_logo.name,
            defaults={'is_default': True, 'content_hash': digest},
        )


def restore_logos(apps, schema_editor):
    """Al deshacer, el logo resuelto vuelve al campo unico."""
    Issuer = apps.get_model('certificates', 'ExternalIssuerModel')
    Logo = apps.get_model('certificates', 'ExternalIssuerLogoModel')

    for issuer in Issuer.objects.all():
        logos = list(Logo.objects.filter(issuer=issuer).order_by('-created'))
        chosen = next((item for item in logos if item.is_default), None) or (
            logos[0] if logos else None)

        if chosen:
            issuer.qr_logo = chosen.image.name
            issuer.save(update_fields=['qr_logo'])


class Migration(migrations.Migration):

    dependencies = [
        ('certificates', '0013_external_issuer_logo'),
    ]

    operations = [
        migrations.RunPython(copy_logos, restore_logos),
    ]
