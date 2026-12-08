# apps/project/specific/internal/code_gen/tests/test_summary_labels.py
"""
Los nombres del listado de resúmenes y de la página de anclaje, en español.

* «Componer» pasa a «Agrupar» y «Anclaje» a «Anclaje y blockchain». No se
  cambia la traducción de «Anchor» ni de «Compose» a secas: «Anchor» es también
  la esquina de anclaje de una posición de estampado.
* La columna del bloque de Bitcoin decía «Bloqueo»: el catálogo de `utils`
  traduce «Block» como el bloqueo de una IP y gana al de plantillas. Va con su
  propio contexto (`bitcoin`).

    manage.py test apps.project.specific.internal.code_gen.tests.test_summary_labels \\
        --settings=app_core.settings_test
"""

from django.urls import reverse

from apps.project.common.users.models import UserModel

from .test_anchor_proof import AnchorTestCase

PASSWORD = 'pw-for-tests-123'


class SummaryListLabelsTests(AnchorTestCase):

    def setUp(self):
        super().setUp()
        self.operator = UserModel.objects.create_user(
            username='ops', email='ops@example.com', password=PASSWORD,
            is_staff=True,
        )
        self.client.force_login(self.operator)

    def get_list(self):
        return self.client.get(
            reverse('code_gen:summary_list'), HTTP_ACCEPT_LANGUAGE='es')

    def test_compose_is_now_group(self):
        response = self.get_list()

        self.assertContains(response, 'Agrupar')
        self.assertNotContains(response, 'Componer')

    def test_anchor_is_now_anchoring_and_blockchain(self):
        response = self.get_list()

        self.assertContains(response, 'Anclaje y blockchain')

    def test_there_is_a_button_to_the_public_summary_page(self):
        response = self.get_list()

        url = reverse('certificates:summary_detail', args=[self.summary.pk])
        self.assertContains(response, 'href="%s"' % url)
        self.assertContains(response, 'Ver resumen')


class AnchorPageBlockLabelTests(AnchorTestCase):

    def test_the_block_column_says_bloque_not_bloqueo(self):
        response = self.client.get(
            reverse('certificates:summary_anchor', args=[self.summary.pk]),
            HTTP_ACCEPT_LANGUAGE='es',
        )

        self.assertContains(response, '<th scope="col">Bloque</th>', html=False)
        self.assertNotContains(response, 'Bloqueo')
