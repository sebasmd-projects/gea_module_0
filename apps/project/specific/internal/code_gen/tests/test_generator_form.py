# apps/project/specific/internal/code_gen/tests/test_generator_form.py
"""
La pantalla de `/generate/code/`: vista previa de verdad, y la certificacion
escondida hasta que se pide.

Dos huecos reales, no de estilo
--------------------------------
Uno: el banco de trabajo de "Posiciones sobre el documento" montaba su
contenedor a mano en la plantilla, sin pasar por
`preview.render_preview_container()`. Le faltaban los atributos que
`stamp_preview.js` necesita para dibujar algo -- ni siquiera una muestra --,
asi que esta era la unica pantalla del generador de codigos sin vista previa
de como quedaba el codigo de barras o el QR.

Dos: "Hash del documento" (segmentos), "URL publica de verificacion"
(simbolos) y la tarjeta entera de "Certificacion del documento" -- con las
posiciones sobre el documento -- se veian siempre, aunque nadie fuera a
certificar nada. Las tres dependen de "Certificar documento", que ahora vive
en Identificacion y las revela por JS (`code_generator_certify.js`); aqui solo
se comprueba lo que depende del servidor: que esos marcadores esten en el HTML
para que el JS los pueda encontrar, y que el campo se haya movido de verdad.

    manage.py test apps.project.specific.internal.code_gen.tests.test_generator_form \\
        --settings=app_core.settings_test
"""

from django.test import TestCase
from django.urls import reverse

from apps.project.common.users.models import UserModel

PASSWORD = 'pw-for-tests-123'


class TestTheGeneratorPageRenders(TestCase):

    def setUp(self):
        self.operator = UserModel.objects.create_user(
            username='ops-generator', email='ops-generator@example.com',
            password=PASSWORD, is_staff=True,
        )
        self.client.force_login(self.operator)
        self.url = reverse('code_gen:code_generate')

    def test_it_renders_without_error(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

    def test_the_stamp_workspace_carries_real_preview_symbols(self):
        """
        Antes de esto, el contenedor no llevaba `data-symbols-url` ni
        `data-sample-length`: sin ellos `stamp_preview.js` no tiene de donde
        sacar ni una muestra que dibujar.
        """
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertIn('data-gea-preview', html)
        self.assertIn('data-symbols-url', html)
        self.assertIn('data-sample-length', html)

    def test_certify_document_moved_to_identification(self):
        """
        La casilla que decide si se certifica vive en el paso Referencia, no
        dentro del paso de Informacion que ella revela.
        """
        html = self.client.get(self.url).content.decode('utf-8')

        identification_start = html.index('id="stepTitle-reference"')
        certification_start = html.index('id="stepTitle-information"')

        certify_checkbox_at = html.index('id="id_certify_document"')

        self.assertTrue(identification_start < certify_checkbox_at)
        self.assertTrue(certify_checkbox_at < certification_start)

    def test_the_certify_only_sections_carry_their_toggle_ids(self):
        """
        `code_generator_certify.js` los busca por estos tres ids exactos. Si
        alguno se pierde en un refactor de la plantilla, el script no rompe
        --se limita a no encontrar nada-- asi que esto es lo que lo detecta.
        """
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertIn('id="informationCard"', html)
        self.assertIn('id="documentHashField"', html)
        self.assertIn('id="layoutWorkspace"', html)

    def test_the_toggle_script_is_loaded(self):
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertIn('code_generator_certify.js', html)

    def test_the_segments_and_live_preview_scripts_are_loaded(self):
        """
        `code_generator_segments.js` esconde "Code segments" cuando no hace
        falta; `code_generator_live_preview.js` pide los simbolos reales
        mientras se escribe. Los dos leen `codeSegmentsCard` y los campos
        nuevos por su id, asi que un cambio de plantilla que los pierda
        rompe el script sin que nada avise -- esto es lo que lo detecta.
        """
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertIn('code_generator_segments.js', html)
        self.assertIn('code_generator_live_preview.js', html)
        self.assertIn('id="codeSegmentsCard"', html)
        self.assertIn('id="id_barcode_content_0"', html)
        self.assertIn('id="id_barcode_custom_value"', html)
        self.assertIn('id="id_qr_logo_mode_0"', html)
        self.assertIn('id="id_qr_logo_image"', html)

    def test_no_segment_is_preselected(self):
        """
        Un fallo real ya reportado: los cuatro segmentos venian marcados de
        salida, asi que "no seleccionar nada" no era una opcion -- el codigo
        salia compuesto igual aunque nadie hubiera tocado la tarjeta.
        """
        html = self.client.get(self.url).content.decode('utf-8')

        for field_id in (
            'id_include_nit', 'id_include_initials', 'id_include_sequence',
            'id_include_date', 'id_include_random_code',
        ):
            fragment = html[html.index(f'id="{field_id}"') - 200:
                             html.index(f'id="{field_id}"') + 20]
            self.assertNotIn('checked', fragment)

    def test_the_preview_card_is_always_visible(self):
        """
        El otro fallo reportado: el unico sitio donde se dibujaba un simbolo
        era el banco de posiciones, que `code_generator_certify.js` esconde
        hasta marcar "Certificar documento" -- asi que generar un QR o un
        barcode sueltos se quedaba sin ninguna vista previa. Esta tarjeta es
        independiente de esa y no lleva ninguna clase que la oculte de
        entrada.
        """
        html = self.client.get(self.url).content.decode('utf-8')

        card_start = html.index('id="symbolPreviewCard"')
        card_tag = html[html.rindex('<div', 0, card_start):card_start + 40]

        self.assertNotIn('d-none', card_tag)
        self.assertIn('id="barcodePreviewImg"', html)
        self.assertIn('id="qrPreviewImg"', html)
        self.assertIn('data-symbols-url', html[card_start:card_start + 200])

    def test_the_preview_and_result_cards_scroll_together_and_stick(self):
        """
        `position: sticky` ya hace exactamente lo que se pidio sin nada mas:
        normal mientras se desplaza la pagina, fija en cuanto su borde
        llegaria a menos de `top` del viewport, y libre otra vez en cuanto
        se acaba el hueco de su columna -- que es justo donde empieza
        "Placements over the document", en la fila de abajo. Aqui solo se
        comprueba que la clase siga puesta y que envuelva a las dos
        tarjetas, no el layout en si (eso se verifico con un navegador real).

        `top` no puede ser un `1rem` cualquiera: este layout lleva
        `nav-fixed`, que deja `.topnav` fija (3.625rem de alto) por encima de
        toda tarjeta. Con menos hueco que eso, en cuanto la tarjeta se queda
        fija su cabecera queda tapada detras de la barra -- el titulo
        "Preview" se veia cortado. Un cambio que vuelva a dejarlo en `1rem`
        reintroduce ese corte, y esto lo detecta.
        """
        html = self.client.get(self.url).content.decode('utf-8')

        sticky_at = html.index(
            'class="sticky-top" style="top: calc(3.625rem + 1rem);"'
        )
        preview_at = html.index('id="symbolPreviewCard"')

        self.assertTrue(sticky_at < preview_at)

        # La tarjeta «Resultado» ya no existe: el historial se abre en una
        # pestana nueva desde el borde del formulario.
        self.assertNotIn('square-poll-horizontal', html)


class TestTheLayoutEditorStickyPreview(TestCase):
    """
    `layout_form.html` tiene el mismo `sticky-top` sobre el mismo layout
    `nav-fixed`, y el mismo corte de cabecera con `top: 1rem` a secas.
    """

    def setUp(self):
        self.operator = UserModel.objects.create_user(
            username='ops-layout-editor', email='ops-layout-editor@example.com',
            password=PASSWORD, is_staff=True,
        )
        self.client.force_login(self.operator)

    def test_the_live_preview_clears_the_fixed_topnav(self):
        html = self.client.get(
            reverse('code_gen:layout_create')
        ).content.decode('utf-8')

        self.assertIn(
            'class="card mb-4 sticky-top" style="top: calc(3.625rem + 1rem);"',
            html,
        )
