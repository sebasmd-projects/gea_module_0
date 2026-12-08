# apps/common/utils/tests/dt_urls.py
"""
URLconf de las pruebas de navegador de DataTables.

Pagina y endpoint solo para probar `datatables_init.js` y `datatables_response`
de punta a punta: la pagina trae el parcial real y el endpoint, el helper real.
No se monta en ningun sitio fuera de `override_settings`.
"""

from django.http import HttpResponse
from django.template.loader import render_to_string
from django.urls import include, path

from apps.project.specific.assets_management.assets.models import \
    AssetCategoryModel

from ..datatables import Column, datatables_response

COLUMNS = (
    Column('name', field='es_name'),
    Column('english', field='en_name'),
    Column('open', field=None, orderable=False),
)

PAGE = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.2.3/dist/css/bootstrap.min.css" rel="stylesheet">
<title>dt</title></head><body><div class="container py-3">
{table}
</div>{assets}</body></html>"""

HEADERS = """<thead><tr>
<th scope="col" data-dt-data="name">Nombre</th>
<th scope="col" data-dt-data="english">English</th>
<th scope="col" data-dt-data="open" data-dt-no-sort>Abrir</th>
</tr></thead>"""


def ajax_page(request):
    table = ('<table id="t" class="table w-100" data-datatable data-dt-ajax="/dt-test/data/" '
             'data-dt-order="0 desc" aria-label="Historial">%s<tbody></tbody></table>' % HEADERS)
    return HttpResponse(PAGE.format(table=table, assets=render_to_string(
        'partials/_datatables_assets.html')))


def attributes_page(request):
    body = ''.join(
        '<tr><td>%s</td><td>%s</td><td data-order="%s">%s</td><td><a href="#">ver</a></td><td data-search="%s"><b>*</b></td></tr>' % (row + (('rojo' if row[1] == 'x' else 'azul'),))
        for row in (('Beta', 'x', 3, 'tres'), ('Alfa', 'y', 1, 'uno'),
                    ('Gamma', 'x', 2, 'dos'), ('Delta', 'y', 10, 'diez')))
    filled = (
        '<p data-dt-fallback id="legacy-pager">paginacion de antes</p>'
        '<table id="t" class="table w-100" data-datatable data-dt-filters="1,4" '
        'data-dt-order="2 desc" data-dt-export aria-label="Atributos">'
        '<thead><tr><th scope="col">Nombre</th><th scope="col">Grupo</th>'
        '<th scope="col">Orden</th><th scope="col" data-dt-no-sort>Abrir</th>'
        '<th scope="col">Color</th></tr></thead>'
        '<tbody>%s</tbody></table>' % body)
    empty = (
        '<table id="e" class="table w-100" data-datatable data-dt-empty="Nada que ver aqui" '
        'aria-label="Vacia"><thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead>'
        '<tbody></tbody></table>')
    return HttpResponse(PAGE.format(table=filled + empty, assets=render_to_string(
        'partials/_datatables_assets.html')))


def data(request):
    return datatables_response(request, AssetCategoryModel.objects.all(), COLUMNS)


urlpatterns = [
    path('dt-test/ajax/', ajax_page),
    path('dt-test/attributes/', attributes_page),
    path('dt-test/data/', data),
    path('', include('app_core.urls')),
]
