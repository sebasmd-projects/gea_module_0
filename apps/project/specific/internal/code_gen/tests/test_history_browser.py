"""
La lista del historial en un navegador de verdad.

Opt-in, con el mismo mecanismo y las mismas variables que
`apps/common/utils/tests/test_datatables_browser.py` (ver su docstring):
Node, Playwright, un Chromium y la cache del CDN. Sin ellos se salta.

Lo que comprueba: que la tabla pagina contra el endpoint, que un filtro
(el tipo de certificado) llega al servidor y cambia las filas, que borrar los
filtros las devuelve, y que la pestaña del arbol sigue mostrandose sin
DataTables.
"""

import json
import unittest
from datetime import date

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse

from apps.common.utils.tests import test_datatables_browser as dtb
from apps.project.common.users.models import UserModel
from apps.project.specific.documents.certificates.models import (
    AegisSummaryDocumentModel, AegisSummaryModel, CertificationStatusChoices,
    DocumentCertificateTypeChoices, DocumentVerificationModel)

from ..models import CodeRegistrationModel


@unittest.skipUnless(
    dtb.can_run(),
    'DT_PLAYWRIGHT_DIR, DT_CDN_CACHE y un Chromium: ver test_datatables_browser.py')
class HistoryListBrowserTests(StaticLiveServerTestCase):
    # La misma funcion de las pruebas de DataTables (mismo guion de Node); no
    # depende de esa clase salvo de `self.client`. Se importa el MODULO y no
    # la clase: en el espacio de nombres de este modulo, el descubrimiento
    # volveria a ejecutar sus pruebas.
    browse = dtb.DataTablesBrowserTests.browse

    def setUp(self):
        self.staff = UserModel.objects.create_user(
            username='ops', email='ops@example.com', password=dtb.PASSWORD,
            is_staff=True)

        for number in range(60):
            kind = (DocumentCertificateTypeChoices.AEGIS if number % 6 == 0
                    else DocumentCertificateTypeChoices.GENERIC)
            document = DocumentVerificationModel.objects.create(
                document_title=f'Documento {number:02d}',
                issued_at=date(2026, 1, 15),
                certification_status=CertificationStatusChoices.CERTIFIED,
                document_hash=f'{number:064x}', certificate_type=kind)
            CodeRegistrationModel.objects.create(
                reference=f'COD-{number:02d}', document=document,
                description=f'Descripcion numero {number}',
                code_information=f'PAYLOAD-{number:02d}')

        summary = AegisSummaryModel.objects.create(title='Resumen del navegador')
        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=DocumentVerificationModel.objects.first(),
            code='AEGIS-1')

        self.url = reverse('code_gen:code_history')

    SCRIPT_AFTER = """async () => {
        const wait = (ms) => new Promise((r) => setTimeout(r, ms));
        const rows = () => Array.from(document.querySelectorAll('#history-table tbody tr'))
          .map((tr) => tr.cells[1] ? tr.cells[1].textContent.trim() : '');
        const info = () => document.querySelector('.dt-info').textContent.trim();
        const out = { first: rows(), firstInfo: info() };

        document.querySelector('.dt-paging button[data-dt-idx="next"]').click();
        await wait(1200);
        out.second = rows();
        out.secondInfo = info();

        const type = document.querySelector('#hf-type');
        type.value = 'ASSET_AEGIS';
        type.dispatchEvent(new Event('change', { bubbles: true }));
        await wait(1200);
        out.byType = rows();
        out.byTypeInfo = info();

        document.querySelector('#history-filters button[type=reset]').click();
        await wait(1200);
        out.cleared = rows().length;
        out.clearedInfo = info();
        return out;
    }"""

    def test_the_list_pages_and_filters_against_the_endpoint(self):
        result = self.browse(
            self.url + '?view=list', ['#history-table'], login=self.staff,
            after=self.SCRIPT_AFTER)

        self.assertEqual(result['errors'], [])
        run = result['runs']['1366x768']
        table = run['tables']['#history-table']
        after = run['after']

        self.assertTrue(table['initialised'])
        self.assertEqual(table['rows'], 25)
        self.assertIn('de 60 registros', after['firstInfo'])
        # Orden inicial: fecha descendente, o sea el ultimo creado primero.
        self.assertEqual(after['first'][0], 'COD-59')
        # La pagina 2 viene del servidor y es otra.
        self.assertEqual(len(after['second']), 25)
        self.assertEqual(after['second'][0], 'COD-34')
        # El filtro de tipo: 10 documentos AEGIS (0, 6, ... 54).
        self.assertEqual(len(after['byType']), 10)
        self.assertIn('de 10 registros', after['byTypeInfo'])
        self.assertIn('filtrado de 60', after['byTypeInfo'])
        # Y quitar los filtros devuelve las 25 de la pagina.
        self.assertEqual(after['cleared'], 25)
        self.assertIn('de 60 registros', after['clearedInfo'])
        # El operador lleva los botones de exportar.
        self.assertEqual(len(table['buttons']), 4)

    def test_the_filters_above_do_not_shrink_the_table(self):
        """
        Los filtros van encima de la tabla y antes le quitaban su altura: la
        tabla se ajustaba desde donde empezaba en la pagina y se quedaba en
        fila y media. Lo que se ve es la tabla entera, dentro de la ventana.
        """
        # El tamano de la captura con la que se reporto (a esta anchura los
        # filtros ocupan dos lineas), y la pagina tal como carga: sin
        # desplazarla hasta la tabla, que es lo que hace quien entra. Con
        # `scroll` el arnes la sube arriba y dispara un `resize`, y eso
        # tapaba el fallo.
        result = self.browse(
            self.url + '?view=list', ['#history-table'], login=self.staff,
            viewports=((1100, 700),), scroll=False,
            after="() => new Promise((r) => setTimeout(r, 1200))")

        self.assertEqual(result['errors'], [])
        table = result['runs']['1100x700']['tables']['#history-table']

        container = table['container']
        self.assertLessEqual(
            container['bottom'] - container['top'], table['viewport']['h'])
        self.assertGreater(table['scrollBody'], 300)

    def test_the_tree_tab_still_shows_without_datatables(self):
        result = self.browse(
            self.url + '?view=tree', ['table'], login=self.staff,
            scroll=False)

        self.assertEqual(result['errors'], [])
        table = result['runs']['1366x768']['tables']['table']

        self.assertFalse(table['initialised'])
        self.assertTrue(table['visible'])
        self.assertGreater(table['bodyRows'], 0)

    def test_the_list_on_a_phone_collapses_columns_and_fits(self):
        result = self.browse(
            self.url + '?view=list', ['#history-table'], login=self.staff,
            viewports=(dtb.PHONE,),
            after="() => document.querySelectorAll('#history-table td.dtr-control, #history-table th.dtr-control').length")

        self.assertEqual(result['errors'], [])
        run = result['runs']['390x844']
        self.assertTrue(run['tables']['#history-table']['initialised'])
        self.assertGreater(run['after'], 0)
