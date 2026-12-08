# apps/common/utils/tests/test_datatables_browser.py
"""
DataTables en un navegador de verdad.

Lo que el HTML y el JSON no dicen: que las tablas se inicializan en sus dos
modos, que el paginador queda dentro de la ventana en un portatil y en un movil,
que `data-dt-ajax` habla con `datatables_response`, y que sin el CDN la tabla
sigue entera y sin errores.

**Es opt-in.** Necesita Node, Playwright y un Chromium, que no son dependencias
del proyecto: sin las tres variables siguientes todo se salta, y lo dice.

    DT_PLAYWRIGHT_DIR  carpeta con `node_modules/playwright`
    DT_CDN_CACHE       carpeta con los ficheros del CDN: dt3.js, dt3.css,
                       pdfmake.js, vfs.js, jq.js (solo para las paginas que traen
                       el suyo), bootstrap.css, bootstrap.js,
                       feather.js, y para el generador pdfjs.js y
                       pdfjs-worker.js (pdfjs-dist 3.11.174; sin ellos esas
                       pruebas se saltan). Han de ser los MISMOS bytes de las URL del
                       parcial: el navegador comprueba el `integrity` contra
                       ellos, asi que una copia distinta falla la prueba.
    DT_SHOTS           (opcional) carpeta donde dejar una captura por pagina
                       y tamano
    DT_CHROMIUM        (opcional) el ejecutable; por defecto el de
                       /opt/pw-browsers

La prueba no sale a Internet: lo de fuera que no esta en la cache se aborta.

    DT_PLAYWRIGHT_DIR=... DT_CDN_CACHE=... \\
    manage.py test apps.common.utils.tests.test_datatables_browser \\
        --settings=app_core.settings_test
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse

from apps.project.specific.assets_management.assets.models import \
    AssetCategoryModel
from apps.project.specific.assets_management.buyers.tests.test_buyers import \
    OfferFixtureMixin

SCRIPT = Path(__file__).with_name('datatables_browser.js')
PLAYWRIGHT = os.environ.get('DT_PLAYWRIGHT_DIR', '')
CACHE = os.environ.get('DT_CDN_CACHE', '')
CHROMIUM = os.environ.get(
    'DT_CHROMIUM', '/opt/pw-browsers/chromium-1243/chrome-linux64/chrome')

LAPTOP, PHONE = (1366, 768), (390, 844)
PASSWORD = 'pw-for-tests-123'


def can_run():
    return bool(
        shutil.which('node') and PLAYWRIGHT and CACHE
        and Path(PLAYWRIGHT, 'node_modules', 'playwright').is_dir()
        and Path(CACHE, 'dt3.js').is_file() and Path(CHROMIUM).is_file())


import unittest  # noqa: E402


@unittest.skipUnless(
    can_run(),
    'DT_PLAYWRIGHT_DIR, DT_CDN_CACHE y un Chromium: ver el docstring del modulo')
@override_settings(ROOT_URLCONF='apps.common.utils.tests.dt_urls')
class DataTablesBrowserTests(OfferFixtureMixin, StaticLiveServerTestCase):

    def setUp(self):
        # Una prueba con servidor vivo es TransactionTestCase: no hay
        # `setUpTestData`, y la base se vacia entre pruebas.
        type(self).setUpTestData()

    def browse(self, path, tables, *, viewports=(LAPTOP,), block=None,
               after=None, downloads=None, login=None, scroll=True):
        cookie = None
        if login:
            self.client.login(username=login.username, password=PASSWORD)
            cookie = {'name': 'sessionid',
                      'value': self.client.cookies['sessionid'].value}

        payload = {
            'playwright': PLAYWRIGHT, 'chromium': CHROMIUM, 'cache': CACHE,
            'base': self.live_server_url, 'path': path, 'tables': tables,
            'viewports': [list(v) for v in viewports], 'cookie': cookie,
            'block': block or [], 'after': after, 'downloads': downloads, 'scroll': scroll,
            'scenario': path, 'shots': os.environ.get('DT_SHOTS'),
        }
        done = subprocess.run(
            ['node', str(SCRIPT), json.dumps(payload)],
            capture_output=True, text=True, timeout=180)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def make_offers(self, count):
        from apps.project.specific.assets_management.buyers.models import \
            OfferModel
        for _ in range(count):
            OfferModel.objects.create(
                created_by=self.buyer, asset=self.asset,
                offer_type=OfferModel.OfferTypeChoices.values[0],
                quantity_type=OfferModel.QuantityTypeChoices.values[0],
                offer_quantity=5, buyer_country=self.country)

    # ------------------------------------------------------------------ modos

    def test_normal_and_compact_modes_initialise_and_the_pager_fits(self):
        self.make_offers(60)

        result = self.browse(
            reverse('buyers:buyer_index'), ['#offers_table', '#asset_and_category_table'],
            viewports=(LAPTOP, PHONE), login=self.staff)
        self.assertEqual(result['errors'], [])
        if os.environ.get('DT_DEBUG'):
            print(json.dumps(result, indent=1))

        for size, run in result['runs'].items():
            normal = run['tables']['#offers_table']
            compact = run['tables']['#asset_and_category_table']

            with self.subTest(size=size, mode='normal'):
                self.assertTrue(normal['initialised'])
                self.assertEqual(normal['rows'], 25)
                self.assertEqual(normal['lengthValue'], '25')
                self.assertTrue(normal['search'])
                # La «Búsqueda avanzada» (SearchBuilder) no se pidió y no sale.
                self.assertFalse(normal['searchBuilder'])
                self.assertEqual(normal['buttons'],
                                 ['Copiar', 'CSV', 'PDF', 'Imprimir'])
                self.assertIn('btn-group-sm', normal['buttonGroupClass'])
                self.assertIn('btn-outline-secondary', normal['buttonClass'])
                # Con `btn-secondary` al lado el boton sale relleno y el texto
                # del mismo color: invisible.
                self.assertNotIn('btn-secondary', normal['buttonClass'])
                self.assertIn('Buscar', normal['searchPlaceholder'])
                self.assertIn('de 60 registros', normal['info'])

                # Lo que se ve es la tabla, no la tarjeta: la tabla entera
                # —botones, cabecera, filas y paginador— cabe en la ventana,
                # se mida desde donde se mida en la pagina...
                container = normal['container']
                self.assertLessEqual(
                    container['bottom'] - container['top'],
                    normal['viewport']['h'])
                # ...y el cuerpo no se queda en el minimo (FIT_MIN = 200 px,
                # fila y media), que es lo que salia cuando la altura se
                # calculaba desde la posicion de la tabla en la pagina.
                if size == '1366x768':
                    self.assertGreater(normal['scrollBody'], 300)

            with self.subTest(size=size, mode='compact'):
                self.assertTrue(compact['initialised'])
                self.assertLessEqual(compact['rows'], 10)
                self.assertEqual(compact['buttons'], [])
                self.assertFalse(compact['length'])
                self.assertTrue(compact['search'])

    def test_the_table_fills_the_window_as_the_page_loads(self):
        """
        La pagina tal como la ve quien entra, sin desplazarla hasta la tabla.

        La altura se calculaba desde donde empezaba la tabla en la pagina, asi
        que lo que hubiera encima en la tarjeta se la comia y quedaba fila y
        media (el minimo, 200 px). Lo que se ve es la tabla entera.
        """
        self.make_offers(60)

        result = self.browse(
            reverse('buyers:buyer_index'), ['#offers_table'],
            viewports=((1100, 700),), login=self.staff, scroll=False)
        self.assertEqual(result['errors'], [])
        table = result['runs']['1100x700']['tables']['#offers_table']

        container = table['container']
        self.assertLessEqual(
            container['bottom'] - container['top'], table['viewport']['h'])
        self.assertGreater(table['scrollBody'], 300)

    def test_a_buyer_does_not_get_the_export_buttons(self):
        self.make_offers(3)

        result = self.browse(reverse('buyers:buyer_index'), ['#offers_table'], login=self.buyer)

        run = result['runs']['1366x768']['tables']['#offers_table']
        self.assertTrue(run['initialised'])
        self.assertEqual(run['buttons'], [])

    # --------------------------------------------------------------- atributos

    def test_the_attributes_drive_the_table(self):
        result = self.browse(
            '/dt-test/attributes/', ['#t', '#e'], after="""() => {
                const select = document.querySelector('.dt-column-filters select');
                const [group, color] = document.querySelectorAll('.dt-column-filters select');
                group.value = 'x';
                group.dispatchEvent(new Event('change'));
                const byGroup = Array.from(document.querySelectorAll('#t tbody tr'))
                  .map((tr) => tr.cells[0].textContent);
                group.value = '';
                group.dispatchEvent(new Event('change'));
                color.value = 'azul';
                color.dispatchEvent(new Event('change'));
                const byColor = Array.from(document.querySelectorAll('#t tbody tr'))
                  .map((tr) => tr.cells[0].textContent);
                return { byGroup, byColor, jquery: typeof window.jQuery };
            }""")
        self.assertEqual(result['errors'], [])
        run = result['runs']['1366x768']

        table = run['tables']['#t']
        # `data-dt-order="2 desc"` con data-order numerico: 10 > 3 > 2 > 1.
        self.assertEqual(
            [row[:5] for row in table['bodyRowsText']],
            ['Delta', 'Betax', 'Gamma', 'Alfay'])
        # `data-dt-no-sort`: la ultima columna no se ordena.
        self.assertEqual(table['sortable'], [True, True, True, False, True])
        # `data-dt-filters="1"`: un select con los valores unicos.
        self.assertEqual(table['filters'], [['', 'x', 'y'], ['', 'azul', 'rojo']])
        self.assertEqual(run['after']['byGroup'], ['Beta', 'Gamma'])
        # Filtra por `data-search` (el texto visible de esa celda es «*»).
        self.assertEqual(run['after']['byColor'], ['Delta', 'Alfa'])
        # Y todo esto sin jQuery en la pagina.
        self.assertEqual(run['after']['jquery'], 'undefined')
        # `data-dt-export` en modo normal.
        self.assertEqual(len(table['buttons']), 4)
        # Y con filtros por columna, no SearchBuilder.
        self.assertFalse(table['searchBuilder'])
        # `data-dt-fallback`.
        self.assertEqual(table['fallbackHidden'], [True])
        # `data-dt-empty`.
        self.assertEqual(run['tables']['#e']['emptyText'], 'Nada que ver aqui')

    # -------------------------------------------------------------------- ajax

    def test_ajax_mode_talks_to_the_server_helper(self):
        for i in range(130):
            AssetCategoryModel.objects.create(
                es_name=f'Cat {i:03d}', en_name=f'Cat {i:03d}')

        result = self.browse('/dt-test/ajax/', ['#t'], after="""async () => {
            const wait = (ms) => new Promise((r) => setTimeout(r, ms));
            const input = document.querySelector('.dt-search input');
            input.value = 'Cat 07';
            input.dispatchEvent(new Event('input', { bubbles: true }));
            await wait(1200);
            return {
              rows: Array.from(document.querySelectorAll('#t tbody tr')).map((tr) => tr.cells[0].textContent),
              info: document.querySelector('.dt-info').textContent.trim(),
            };
        }""")
        self.assertEqual(result['errors'], [])
        run = result['runs']['1366x768']

        table = run['tables']['#t']
        self.assertEqual(table['rows'], 25)
        self.assertIn('de 131 registros', table['info'])
        # `data-dt-order="0 desc"` llega al servidor como columna 0 descendente.
        self.assertTrue(table['bodyRowsText'][0].startswith('Cat 129'))
        # Y la busqueda tambien: 10 coincidencias (Cat 070..079).
        self.assertEqual(len(run['after']['rows']), 10)
        self.assertIn('filtrado de 131', run['after']['info'])

    # ------------------------------------------------------------ degradacion

    def test_without_the_cdn_the_table_stays_whole_and_quiet(self):
        self.make_offers(40)

        result = self.browse(
            reverse('buyers:buyer_index'), ['#offers_table'], login=self.staff,
            block=['cdn.datatables.net'])

        self.assertEqual(result['errors'], [])
        table = result['runs']['1366x768']['tables']['#offers_table']
        self.assertFalse(table['initialised'])
        self.assertTrue(table['visible'])
        self.assertEqual(table['bodyRows'], 40)

    # ----------------------------------------------------------------- botones

    def test_csv_and_pdf_exports_download_without_jquery(self):
        result = self.browse(
            '/dt-test/attributes/', ['#t'],
            downloads=['.buttons-csv', '.buttons-pdf'])
        self.assertEqual(result['errors'], [])

        downloads = result['runs']['1366x768']['downloads']
        self.assertTrue(downloads['.buttons-csv']['name'].endswith('.csv'))
        # La columna de acciones (data-dt-no-sort) no se exporta, pero si Color.
        self.assertGreater(downloads['.buttons-csv']['size'], 20)
        self.assertTrue(downloads['.buttons-pdf']['name'].endswith('.pdf'))
        self.assertTrue(downloads['.buttons-pdf']['head'].startswith('%PDF'))

    def test_responsive_collapses_columns_on_a_phone(self):
        self.make_offers(3)

        result = self.browse(
            reverse('buyers:buyer_index'), ['#offers_table'],
            viewports=(PHONE,), login=self.staff,
            after="() => document.querySelectorAll('#offers_table td.dtr-control, #offers_table th.dtr-control').length")

        self.assertGreater(result['runs']['390x844']['after'], 0)
