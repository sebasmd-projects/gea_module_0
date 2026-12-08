"""
El paso «Documento» del generador en un navegador de verdad.

Opt-in, con el mismo mecanismo y las mismas variables que
`apps/common/utils/tests/test_datatables_browser.py` (ver su docstring), mas
pdf.js en la cache (`pdfjs.js` y `pdfjs-worker.js`). Sin ellos se salta.

Lo que comprueba son cuatro cosas que se reportaron juntas y que ninguna prueba
de servidor puede ver:

* el PDF se lee: el lienzo se pinta al ancho con el que se muestra, no a los
  320 px del minimo. El PDF se sube con el paso oculto, cuando el contenedor
  mide 0 px, y el navegador estiraba ese lienzo pequeño;
* la tarjeta de una posicion se pliega (el `d-flex` de Bootstrap le ganaba al
  atributo `hidden`);
* la papelera queda dentro de su tarjeta;
* la cuadricula resalta los dos centros de la pagina.
"""

import base64
import io
import json
import unittest
from pathlib import Path

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from apps.common.utils.tests import test_datatables_browser as dtb
from apps.project.common.users.models import UserModel


def a_pdf():
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=letter)
    page.setFont('Helvetica', 12)
    for line in range(30):
        page.drawString(72, 720 - line * 20, f'Linea de texto numero {line}')
    page.showPage()
    page.save()
    return buffer.getvalue()


def can_run():
    return dtb.can_run() and Path(dtb.CACHE, 'pdfjs.js').is_file()


@unittest.skipUnless(
    can_run(),
    'DT_PLAYWRIGHT_DIR, DT_CDN_CACHE con pdf.js y un Chromium: '
    'ver test_datatables_browser.py')
class DocumentStepBrowserTests(StaticLiveServerTestCase):
    browse = dtb.DataTablesBrowserTests.browse

    def setUp(self):
        self.staff = UserModel.objects.create_user(
            username='ops', email='ops@example.com', password=dtb.PASSWORD,
            is_staff=True)

    SCRIPT = """async () => {
        const wait = (ms) => new Promise((r) => setTimeout(r, ms));
        const out = {};

        document.querySelector('#id_reference').value = 'PRUEBA';
        const certify = document.querySelector('#id_certify_document');
        certify.checked = true;
        certify.dispatchEvent(new Event('change', { bubbles: true }));

        const radio = document.querySelector('input[name="certificate_type"]');
        if (radio) {
          radio.checked = true;
          radio.dispatchEvent(new Event('change', { bubbles: true }));
        }

        // El PDF se sube con su paso todavia oculto: es lo que dejaba el
        // lienzo al minimo.
        const bytes = Uint8Array.from(atob(PDF), (c) => c.charCodeAt(0));
        const file = new File([bytes], 'prueba.pdf', { type: 'application/pdf' });
        const input = document.querySelector('#id_source_file');
        const transfer = new DataTransfer();
        transfer.items.add(file);
        input.files = transfer.files;
        input.dispatchEvent(new Event('change', { bubbles: true }));
        await wait(1500);

        document.querySelector('[data-step-item="document"] button').click();
        await wait(2000);
        out.documentVisible = !document.querySelector('[data-step="document"]').hidden;

        const canvas = document.querySelector('#layoutPreview canvas');
        const page = canvas && canvas.parentElement;
        out.canvas = canvas ? {
          width: canvas.width,
          shown: canvas.getBoundingClientRect().width,
          ratio: window.devicePixelRatio || 1,
        } : null;

        document.querySelector('#addPlacement').click();
        await wait(300);
        const cards = document.querySelectorAll('[data-placement-row]');
        const card = cards[cards.length - 1];
        const body = card.querySelector('[data-placement-body]');
        const toggle = card.querySelector('[data-toggle-placement]');
        const trash = card.querySelector('[data-remove-placement]');

        const cardBox = card.getBoundingClientRect();
        const trashBox = trash.getBoundingClientRect();
        out.trash = { cardRight: cardBox.right, trashRight: trashBox.right,
                      cardLeft: cardBox.left, trashLeft: trashBox.left };

        out.openHeight = body.getBoundingClientRect().height;
        toggle.click();
        await wait(100);
        out.collapsed = {
          expanded: toggle.getAttribute('aria-expanded'),
          hidden: body.hidden,
          height: body.getBoundingClientRect().height,
        };
        toggle.click();
        await wait(100);
        out.reopenedHeight = body.getBoundingClientRect().height;

        const grid = document.querySelector('.gea-stamp-preview__grid-toggle input');
        grid.checked = true;
        grid.dispatchEvent(new Event('change', { bubbles: true }));
        await wait(100);
        out.centers = Array.from(document.querySelectorAll('[data-grid-center]')).map(
          (line) => ({ axis: line.getAttribute('data-grid-center'),
                       left: line.style.left, bottom: line.style.bottom }));
        return out;
    }"""

    def run_page(self):
        script = self.SCRIPT.replace(
            'atob(PDF)', 'atob(%s)' % json.dumps(base64.b64encode(a_pdf()).decode()))
        result = self.browse(
            reverse('code_gen:code_generate'), [], login=self.staff,
            viewports=((1366, 900),), after=script, scroll=False)
        self.assertEqual(result['errors'], [])
        return result['runs']['1366x900']['after']

    def test_the_document_step(self):
        after = self.run_page()

        self.assertTrue(after['documentVisible'])

        with self.subTest('el PDF se pinta a su ancho real'):
            canvas_info = after['canvas']
            self.assertIsNotNone(canvas_info)
            # Pixeles del lienzo frente a pixeles en pantalla: estirado
            # desde 320 px salia por debajo de la mitad.
            painted = canvas_info['width'] / canvas_info['ratio']
            self.assertGreaterEqual(painted, canvas_info['shown'] * 0.95)
            self.assertGreater(canvas_info['shown'], 400)

        with self.subTest('la papelera, dentro de su tarjeta'):
            box = after['trash']
            self.assertLessEqual(box['trashRight'], box['cardRight'] + 0.5)
            self.assertGreaterEqual(box['trashLeft'], box['cardLeft'])

        with self.subTest('la tarjeta se pliega y se despliega'):
            self.assertGreater(after['openHeight'], 0)
            self.assertEqual(after['collapsed']['expanded'], 'false')
            self.assertTrue(after['collapsed']['hidden'])
            self.assertEqual(after['collapsed']['height'], 0)
            self.assertGreater(after['reopenedHeight'], 0)

        with self.subTest('la cuadricula resalta los dos centros'):
            centers = {line['axis']: line for line in after['centers']}
            self.assertEqual(set(centers), {'x', 'y'})
            self.assertEqual(centers['x']['left'], '50%')
            self.assertEqual(centers['y']['bottom'], '50%')
