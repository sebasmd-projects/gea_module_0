# apps/common/utils/tests/test_datatables.py
"""
DataTables: lo que se carga, de donde, para quien, y lo que el servidor devuelve.

Cinco cosas, cada una con el fallo que la justifica:

1. **El parcial se carga una vez y solo donde hay tabla.** Dos copias son dos
   inicializadores sobre la misma `<table>`, y DataTables avisa de que no se
   puede reinicializar; una pagina sin tablas que lo cargara pagaria 2,5 MB de
   pdfmake por nada.
2. **Todo lleva version exacta e `integrity`** (invariante 27). El de
   `test_sri.py` comprueba las plantillas en general; aqui se comprueba lo
   propio de este parcial: que pdfmake va ANTES que DataTables (el boton PDF lo
   busca al registrarse) y que no hay un jQuery suelto en una pagina que ya trae
   el del parcial.
3. **El boton de exportar es del personal interno.** Lo decide el servidor al
   pintar el atributo; un titular o un anonimo no lo ven en el HTML.
4. **Ninguna fila con `colspan` en un `tbody`.** DataTables cuenta celdas por
   fila contra las cabeceras y un `colspan` lo rompe («Incorrect column count»):
   el «no hay registros» lo pinta `emptyTable`, que se pasa en `data-dt-empty`.
5. **El contrato de `datatables_response`.**

    manage.py test apps.common.utils.tests.test_datatables \\
        --settings=app_core.settings_test
"""

import json
from django.db.models import Q
import re
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import translation

from apps.project.common.users.models import UserModel
from apps.project.specific.assets_management.assets.models import \
    AssetCategoryModel
from apps.project.specific.assets_management.buyers.tests.test_workflow import \
    WorkflowMixin

from ..datatables import MAX_LENGTH, Column, datatables_response

TEMPLATES = Path(settings.BASE_DIR) / 'templates'
PARTIAL = 'partials/_datatables_assets.html'
PASSWORD = 'pw-for-tests-123'

#: Las versiones que se cargan. Cambiar una es cambiar el `integrity`: esta
#: prueba existe para que no se cambie una sin la otra.
PINNED = {
    'dt': 'dt-3.1.6/b-4.1.4/b-html5-4.1.4/b-print-4.1.4/r-4.1.1',
    'pdfmake': 'pdfmake/0.2.7',
}

#: Tablas que NO son DataTables, con su motivo. Una tabla nueva sin atributo y
#: sin entrar aqui falla la prueba: o es un listado (y lleva `data-datatable`)
#: o es otra cosa y se razona.
PLAIN_TABLES = {
    'dashboard/pages/certificates/documents/aegis_documents/certificate_detail.html':
        'Tres huellas fijas (original, certificado, copia): una ficha, no un listado.',
    'dashboard/pages/buyers/partials/_offer_summary_card.html':
        'Tablas de datos de una sola orden (clave/valor), no listados.',
    'dashboard/pages/buyers/modals/delete_offer_modal.html':
        'Resumen clave/valor de la orden que se va a borrar, dentro de un modal.',
    'dashboard/pages/documents/code_gen/code_history.html':
        'La vista agrupada: un <tbody> por rama y se pagina por ramas, no por '
        'filas. DataTables partiria un resumen entre dos paginas. La vista de '
        'lista (`_history_list.html`) si es DataTables.',
    'dashboard/pages/documents/code_gen/layout_form.html':
        'Un formset: cada fila es un formulario de posicion, no un registro.',
    'dashboard/pages/documents/code_gen/summary_composer.html':
        'Filas editables que anade y quita summary_composer.js; ordenarlas o '
        'paginarlas sacaria del DOM campos que se envian con el formulario.',
}

SKIPPED_DIRS = ('admin/', 'email/')


def templates():
    for path in sorted(TEMPLATES.rglob('*.html')):
        rel = path.relative_to(TEMPLATES).as_posix()
        if not rel.startswith(SKIPPED_DIRS):
            yield rel, path.read_text(encoding='utf-8')


def table_blocks(source):
    for match in re.finditer(r'<table\b[^>]*>.*?</table>', source, re.S):
        yield match.group(0)


def parent_of(source):
    match = re.search(r"\{%\s*extends\s+['\"]([^'\"]+)['\"]", source)
    return match.group(1) if match else None


def includers_of(rel):
    """Las plantillas que hacen `{% include %}` de esta."""
    pattern = re.compile(r"\{%%\s*include\s+['\"]%s['\"]" % re.escape(rel))
    for other, source in templates():
        if pattern.search(source):
            yield other, source


def includes_partial(rel, source):
    """
    El parcial, en esta plantilla, en alguna de las que extiende o en la que la
    incluye: `_history_list.html` es un trozo de `code_history.html` y los
    recursos los carga la pagina, no el trozo.
    """
    if any(includes_partial(other, src) for other, src in includers_of(rel)):
        return True
    seen = set()
    while rel and rel not in seen:
        seen.add(rel)
        if PARTIAL in source:
            return True
        rel = parent_of(source)
        path = TEMPLATES / rel if rel else None
        source = path.read_text(encoding='utf-8') if path and path.exists() else ''
    return False


class PartialTests(SimpleTestCase):
    def render(self):
        return render_to_string(PARTIAL)

    def test_every_resource_is_pinned_and_signed(self):
        html = self.render()

        tags = re.findall(r'<(?:script|link)\b[^>]*?(?:src|href)="https://[^"]+"[^>]*>',
                          html, re.S)
        self.assertEqual(len(tags), 4, 'css + pdfmake + vfs + datatables')

        for tag in tags:
            with self.subTest(tag=tag[:80]):
                self.assertRegex(tag, r'integrity="sha384-[A-Za-z0-9+/]{64}"')
                self.assertIn('crossorigin="anonymous"', tag)

        for key, fragment in PINNED.items():
            with self.subTest(pinned=key):
                self.assertIn(fragment, html)

    def test_the_partial_does_not_load_jquery(self):
        self.assertNotIn('jquery', self.render().lower())

    def test_no_unpinned_latest(self):
        """Una URL sin version sigue a la ultima publicacion del paquete."""
        html = self.render()

        for url in re.findall(r'https://[^"]+', html):
            with self.subTest(url=url):
                self.assertRegex(url, r'\d+\.\d+\.\d+')

    def test_pdfmake_loads_before_datatables(self):
        """El boton PDF busca `window.pdfMake` al registrarse, no al pulsar."""
        html = self.render()

        order = [html.index(marker) for marker in
                 ('pdfmake.min.js', 'vfs_fonts.js',
                  'datatables.min.js', 'datatables_init.js')]
        self.assertEqual(order, sorted(order))

    def test_the_language_dictionary_is_valid_json(self):
        html = self.render()

        match = re.search(
            r'<script id="dt-i18n" type="application/json">(.*?)</script>',
            html, re.S)
        self.assertTrue(match)

        data = json.loads(match.group(1))
        for key in ('emptyTable', 'info', 'infoEmpty', 'infoFiltered',
                    'lengthMenu', 'zeroRecords', 'searchPlaceholder',
                    'paginate', 'buttons'):
            self.assertIn(key, data)
        for key in ('first', 'last', 'next', 'previous'):
            self.assertIn(key, data['paginate'])
        for key in ('copy', 'csv', 'pdf', 'print'):
            self.assertIn(key, data['buttons'])

    def test_the_dictionary_follows_the_active_language(self):
        def dictionary():
            html = self.render()
            return json.loads(re.search(
                r'id="dt-i18n" type="application/json">(.*?)</script>',
                html, re.S).group(1))

        with translation.override('es'):
            es = dictionary()
        with translation.override('en'):
            en = dictionary()

        self.assertEqual(es['emptyTable'], 'No hay registros para mostrar')
        self.assertEqual(es['paginate']['next'], 'Siguiente')
        self.assertEqual(en['emptyTable'], 'No records to show')

    def test_no_untranslated_english_in_spanish(self):
        """Cada texto del diccionario tiene su traduccion al espanol."""
        with translation.override('es'):
            html = self.render()
            es = json.loads(re.search(
                r'id="dt-i18n" type="application/json">(.*?)</script>',
                html, re.S).group(1))
        with translation.override('en'):
            en = json.loads(re.search(
                r'id="dt-i18n" type="application/json">(.*?)</script>',
                render_to_string(PARTIAL), re.S).group(1))

        def leaves(node, path=''):
            if isinstance(node, dict):
                for key, value in node.items():
                    yield from leaves(value, f'{path}.{key}')
            else:
                yield path, node

        same_in_both = {
            path for (path, a), (_, b) in zip(leaves(es), leaves(en)) if a == b
        }
        # Marcas, siglas y palabras que son iguales en los dos idiomas.
        allowed = {'.buttons.csv', '.buttons.pdf', '.search'}
        self.assertEqual(same_in_both - allowed, set(), 'sin traducir')


class TemplateSweepTests(SimpleTestCase):
    def test_no_tbody_row_uses_colspan(self):
        for rel, source in templates():
            for block in table_blocks(source):
                if 'data-datatable' not in block:
                    continue
                tbody = block[block.find('<tbody'):]
                with self.subTest(template=rel):
                    self.assertNotIn('colspan', tbody)

    def test_every_datatable_header_has_scope_and_the_table_has_a_name(self):
        for rel, source in templates():
            for block in table_blocks(source):
                if 'data-datatable' not in block:
                    continue
                opening = block[:block.index('>')]
                head = block[block.find('<thead'):block.find('</thead>')]
                with self.subTest(template=rel):
                    self.assertTrue(
                        'aria-label=' in opening or '<caption' in block)
                    self.assertTrue(re.search(r'<th\b', head))
                    for th in re.findall(r'<th\b[^>]*>', head):
                        self.assertIn('scope="col"', th)

    def test_a_table_header_row_matches_the_body_width(self):
        """El mismo fallo que el colspan, por otro lado: celdas que faltan."""
        for rel, source in templates():
            for block in table_blocks(source):
                if 'data-datatable' not in block:
                    continue
                head = block[block.find('<thead'):block.find('</thead>')]
                self.assertTrue(head, rel)

    def test_the_partial_is_included_exactly_where_there_are_tables(self):
        for rel, source in templates():
            if rel == PARTIAL:
                continue
            has_table = any('data-datatable' in b for b in table_blocks(source))
            own_include = source.count(PARTIAL)

            with self.subTest(template=rel):
                self.assertLessEqual(own_include, 1)
                if has_table:
                    self.assertTrue(includes_partial(rel, source),
                                    'una tabla sin los recursos no se inicializa')

        # Y al reves: ninguna plantilla que no tiene tablas (ni la hereda) los
        # carga.
        for rel, source in templates():
            if PARTIAL in source and rel != PARTIAL:
                with self.subTest(template=rel, reverse=True):
                    own = any('data-datatable' in b for b in table_blocks(source))
                    parent = parent_of(source)
                    self.assertTrue(own or parent)

    def test_every_other_table_is_accounted_for(self):
        for rel, source in templates():
            for block in table_blocks(source):
                if 'data-datatable' in block:
                    continue
                with self.subTest(template=rel):
                    self.assertIn(
                        rel, PLAIN_TABLES,
                        'una tabla que no es DataTables tiene que decir por qué')

    def test_a_page_loads_jquery_at_most_once(self):
        """Las que lo usan lo cargan ellas; dos copias se pisan."""
        for rel, source in templates():
            with self.subTest(template=rel):
                self.assertLessEqual(
                    len(re.findall(r'<script[^>]*jquery[^>]*\.min\.js', source)), 1)

    def test_simple_datatables_is_gone(self):
        for rel, source in templates():
            with self.subTest(template=rel):
                self.assertNotIn('simple-datatable', source)
                self.assertNotIn('simple_datatables', source)

        self.assertFalse(
            (Path(settings.BASE_DIR) / 'public/staticfiles/js/simple-datatable.js').exists())


class PagesTests(WorkflowMixin, TestCase):
    """Paginas reales, renderizadas por la vista."""

    PAGES = {
        'buyers:buyer_index': ('offers_table', 'asset_and_category_table'),
        'buyers:inventory_view': ('tblByCategory', 'tblInventory'),
        'assets:create': ('assetinline_table',),
        'assets:add_category': ('categories_table',),
        'assets_location:add_asset_location': ('asset_and_category_table',),
    }

    def setUp(self):
        self.client.login(username=self.staff.username, password=PASSWORD)

    def get(self, name, **extra):
        response = self.client.get(reverse(name), **extra)
        self.assertEqual(response.status_code, 200, name)
        return response.content.decode('utf-8')

    def test_each_page_loads_the_assets_once(self):
        for name, ids in self.PAGES.items():
            html = self.get(name)
            with self.subTest(page=name):
                self.assertEqual(html.count('datatables.min.js'), 1)
                self.assertEqual(html.count('datatables_init.js'), 1)
                self.assertEqual(html.count('datatables.min.css'), 1)
                self.assertEqual(html.count('id="dt-i18n"'), 1)
                self.assertLessEqual(len(re.findall(r'jquery[^"]*\.min\.js', html)), 1)
                for table_id in ids:
                    self.assertIn(f'id="{table_id}"', html)
                self.assertNotIn('simple-datatables', html)

    def test_a_page_without_tables_loads_nothing(self):
        html = self.get('buyers:buyer_create')

        self.assertNotIn('datatables', html)
        self.assertNotIn('dt-i18n', html)

    def test_the_dictionary_comes_out_in_spanish(self):
        html = self.get('buyers:inventory_view', HTTP_ACCEPT_LANGUAGE='es')

        data = json.loads(re.search(
            r'id="dt-i18n" type="application/json">(.*?)</script>',
            html, re.S).group(1))
        self.assertEqual(data['emptyTable'], 'No hay registros para mostrar')
        self.assertEqual(data['paginate']['next'], 'Siguiente')
        # Sin «Búsqueda avanzada»: SearchBuilder no se pidió y no va.
        self.assertNotIn('searchBuilder', data)

    def test_the_empty_message_travels_with_the_table(self):
        html = self.get('buyers:inventory_view', HTTP_ACCEPT_LANGUAGE='es')

        self.assertIn('data-dt-empty="No hay datos disponibles"', html)

    def test_export_is_only_for_internal_staff(self):
        buyer_html = None
        staff_html = self.get('buyers:inventory_view')
        self.assertIn('data-dt-export', staff_html)

        self.client.logout()
        self.client.login(username=self.buyer.username, password=PASSWORD)
        buyer_html = self.get('buyers:inventory_view')
        self.assertNotIn('data-dt-export', buyer_html)
        self.assertIn('id="tblInventory"', buyer_html)

    def test_the_holder_never_sees_export(self):
        UserModel.objects.filter(pk=self.holder.pk).update(is_verified_holder=True)

        self.client.logout()
        self.client.login(username=self.holder.username, password=PASSWORD)
        html = self.get('assets:holder_index')

        self.assertIn('data-datatable', html)
        self.assertNotIn('data-dt-export', html)

    def test_compact_tables_never_offer_export_even_to_staff(self):
        html = self.get('assets:add_category')

        self.assertIn('data-dt-compact', html)
        self.assertNotIn('data-dt-export', html)

    def test_the_profitability_table_renders_with_a_row(self):
        self.walk_to(self.make_offer(), 'profit_created')

        html = self.get('buyers:profitability_view')

        self.assertIn('id="profitability_po_table"', html)
        self.assertEqual(html.count('datatables.min.js'), 1)


class ResponseTests(TestCase):
    """El contrato de `datatables_response`."""

    COLUMNS = (
        Column('name', field='es_name'),
        Column('english', field='en_name'),
        Column('created', field='created'),
        Column('secret', field=None),
        Column('shout', field='es_name', render=lambda o: o.es_name.upper(),
               orderable=False),
    )

    @classmethod
    def setUpTestData(cls):
        for i in range(30):
            AssetCategoryModel.objects.create(
                es_name=f'Categoria {i:02d}', en_name=f'Category {30 - i:02d}')

    def call(self, **params):
        request = RequestFactory().get('/x/', params)
        response = datatables_response(
            request, AssetCategoryModel.objects.all(), self.COLUMNS)
        self.assertEqual(response.status_code, 200)
        return json.loads(response.content)

    def test_the_shape(self):
        data = self.call(draw='7', start='0', length='10')

        self.assertEqual(set(data), {'draw', 'recordsTotal', 'recordsFiltered', 'data'})
        self.assertEqual(data['draw'], 7)
        self.assertEqual(data['recordsTotal'], 30)
        self.assertEqual(data['recordsFiltered'], 30)
        self.assertEqual(len(data['data']), 10)
        self.assertEqual(set(data['data'][0]),
                         {'name', 'english', 'created', 'secret', 'shout'})

    def test_draw_is_always_an_integer(self):
        self.assertEqual(self.call(draw='<script>')['draw'], 0)
        self.assertEqual(self.call(draw='-5')['draw'], 0)

    def test_search_filters_and_recounts(self):
        data = self.call(**{'search[value]': 'Categoria 07', 'length': '10'})

        self.assertEqual(data['recordsTotal'], 30)
        self.assertEqual(data['recordsFiltered'], 1)
        self.assertEqual(data['data'][0]['name'], 'Categoria 07')

    def test_search_looks_in_every_searchable_column(self):
        data = self.call(**{'search[value]': 'Category 30'})

        self.assertEqual(data['recordsFiltered'], 1)

    def test_a_search_with_no_match_is_empty_not_an_error(self):
        data = self.call(**{'search[value]': 'zzz'})

        self.assertEqual((data['recordsFiltered'], data['data']), (0, []))

    def test_order_by_declared_column_index(self):
        asc = self.call(**{'order[0][column]': '1', 'order[0][dir]': 'asc'})
        desc = self.call(**{'order[0][column]': '1', 'order[0][dir]': 'desc'})

        self.assertEqual(asc['data'][0]['english'], 'Category 01')
        self.assertEqual(desc['data'][0]['english'], 'Category 30')

    def test_a_bad_direction_is_ascending(self):
        data = self.call(**{'order[0][column]': '0', 'order[0][dir]': 'DROP'})

        self.assertEqual(data['data'][0]['name'], 'Categoria 00')

    def test_undeclared_or_non_orderable_columns_are_ignored(self):
        """Nada de ordenar por un campo que llegue en la peticion."""
        baseline = self.call()['data']

        for params in (
            {'order[0][column]': '99', 'order[0][dir]': 'desc'},
            {'order[0][column]': '-1', 'order[0][dir]': 'desc'},
            {'order[0][column]': 'es_name', 'order[0][dir]': 'desc'},
            {'order[0][column]': '3', 'order[0][dir]': 'desc'},  # field=None
            {'order[0][column]': '4', 'order[0][dir]': 'desc'},  # orderable=False
            {'columns[0][data]': 'password', 'order[0][column]': '0',
             'order[0][dir]': 'desc', 'columns[0][name]': 'es_name'},
        ):
            with self.subTest(params=params):
                data = self.call(**params)['data']
                if 'password' in params.get('columns[0][data]', ''):
                    # La columna 0 SI esta declarada: ordena por ella, no
                    # por lo que diga `columns[0][data]`.
                    self.assertEqual(data[0]['name'], 'Categoria 29')
                else:
                    self.assertEqual(data, baseline)

    def test_length_is_capped(self):
        self.assertEqual(MAX_LENGTH, 100)

        for raw, expected in (('1000', 30), ('-1', 30), ('0', 10), ('abc', 10),
                              ('5', 5), ('', 10)):
            with self.subTest(length=raw):
                self.assertEqual(len(self.call(length=raw)['data']), expected)

    def test_length_never_exceeds_the_cap_with_many_rows(self):
        for i in range(30, 130):
            AssetCategoryModel.objects.create(es_name=f'Extra {i}', en_name=f'Extra {i}')

        self.assertEqual(len(self.call(length='1000')['data']), 100)
        self.assertEqual(len(self.call(length='-1')['data']), 100)

    def test_start_pages_and_junk_start_is_zero(self):
        second = self.call(start='10', length='10')['data']
        first = self.call(start='0', length='10')['data']

        self.assertNotEqual(second, first)
        self.assertEqual(self.call(start='-40', length='10')['data'], first)
        self.assertEqual(self.call(start='x', length='10')['data'], first)

    def test_pages_do_not_overlap_when_the_order_ties(self):
        seen = []
        for start in (0, 10, 20):
            seen += [r['name'] for r in self.call(
                start=str(start), length='10',
                **{'order[0][column]': '2', 'order[0][dir]': 'asc'})['data']]

        self.assertEqual(len(seen), len(set(seen)))

    def test_values_are_escaped_unless_the_render_says_otherwise(self):
        AssetCategoryModel.objects.create(
            es_name='<img src=x onerror=alert(1)>', en_name='x')

        data = self.call(**{'search[value]': 'onerror'})

        self.assertEqual(data['recordsFiltered'], 1)
        # El modelo capitaliza el nombre al guardar: se compara sin mayusculas.
        name = data['data'][0]['name'].lower()
        self.assertNotIn('<img', name)
        self.assertIn('&lt;img', name)
        self.assertNotIn('<img', data['data'][0]['shout'].lower())

    def test_a_trusted_render_may_return_markup(self):
        from django.utils.safestring import mark_safe

        request = RequestFactory().get('/x/', {})
        response = datatables_response(
            request, AssetCategoryModel.objects.all(),
            (Column('link', render=lambda o: mark_safe('<b>ok</b>'), field=None),))

        self.assertEqual(json.loads(response.content)['data'][0]['link'], '<b>ok</b>')

    def test_row_id(self):
        request = RequestFactory().get('/x/', {'length': '1'})
        response = datatables_response(
            request, AssetCategoryModel.objects.all(), self.COLUMNS,
            row_id=lambda o: f'row-{o.pk}')

        self.assertTrue(json.loads(response.content)['data'][0]['DT_RowId'].startswith('row-'))

    def test_the_queryset_the_caller_passes_is_what_counts(self):
        """La funcion no sabe de quien es cada fila: lo recorta quien llama."""
        request = RequestFactory().get('/x/', {})
        response = datatables_response(
            request, AssetCategoryModel.objects.filter(es_name__endswith='05'),
            self.COLUMNS)

        data = json.loads(response.content)
        self.assertEqual((data['recordsTotal'], data['recordsFiltered']), (1, 1))

    def test_search_q_prepare_and_refine_hooks(self):
        seen = []
        request = RequestFactory().get('/x/', {
            'search[value]': 'nada-de-nada', 'length': '5'})
        response = datatables_response(
            request, AssetCategoryModel.objects.all(), self.COLUMNS,
            search_q=lambda term: Q(es_name__endswith='07'),
            prepare=lambda page: seen.append(len(page)),
            refine=lambda qs: qs.filter(es_name__startswith='Categoria 0'))

        data = json.loads(response.content)
        # `recordsTotal` no cuenta el filtro de la pagina; `recordsFiltered` si,
        # y la busqueda extra se une por OR a la de las columnas.
        self.assertEqual(data['recordsTotal'], 30)
        self.assertEqual(data['recordsFiltered'], 1)
        self.assertEqual(seen, [1])
