# apps/common/utils/normalize.py
"""
Normalizacion de referencias y titulos: una sola funcion para todos.

La usan el `save()` de los modelos que guardan una referencia o un titulo, el
`clean_*` de los formularios y las migraciones de datos, y la refleja
`public/staticfiles/js/code_generator_text.js`. Con una sola, lo que se ve al
escribir, lo que se previsualiza y lo que queda guardado coinciden siempre.

Ojo: `QuerySet.update()`, `bulk_create()` y `bulk_update()` se saltan `save()`.
Nada del flujo escribe estos campos asi hoy; si algun dia hiciera falta,
tendria que llamar a `normalize_title()` el mismo.
"""

from typing import Optional


def normalize_title(value, max_length: Optional[int] = None) -> str:
    """
    Sin espacios en los extremos, con los repetidos colapsados en uno y en
    MAYUSCULAS. ``max_length`` recorta el resultado: pasar a mayusculas puede
    alargar un texto (``ß`` -> ``SS``) y una columna llena revienta en MySQL.
    """
    text = ' '.join(str(value or '').split()).upper()

    if max_length is not None:
        text = text[:max_length].rstrip()

    return text
