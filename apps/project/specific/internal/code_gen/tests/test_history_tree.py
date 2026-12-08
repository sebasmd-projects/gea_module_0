# apps/project/specific/internal/code_gen/tests/test_history_tree.py
"""
El historial de codigos, agrupado por resumen.

La pagina listaba los codigos en una tabla plana ordenada por fecha, y eso
perdia lo unico que relaciona unos con otros: de que resumen es cada
certificado. Con varios resumenes abiertos a la vez --que es lo normal-- sus
miembros salian intercalados por hora de emision, asi que para saber que hay
dentro de un resumen habia que abrir otra pagina y cotejar a mano.

Lo que se fija aqui:

- **Los miembros cuelgan de su resumen**, con el codigo que les toca dentro
  (AEGIS-1, AEGIS-2…), y el documento del propio resumen sale como continente,
  no como un miembro mas: el master hash cubre a los miembros y nunca a si
  mismo (invariante 15), asi que ponerlo en la misma lista los confundiria.
- **AEGIS-2 va antes que AEGIS-10.** Comparados como texto se ordenan al reves,
  y el desorden aparece justo cuando el resumen tiene bastantes miembros.
- **Un codigo suelto es su propia rama**, no un cajon comun al final: un saco
  con todo lo que no es de nadie seria siempre el mas grande de la pagina.
- **Un certificado que este en dos resumenes sale en los dos.** La base lo
  permite --`uniq_document_per_summary` solo impide repetirlo dentro de uno--
  y esconderlo en uno de los dos haria que ese resumen se leyera incompleto.
- **La cifra de cabecera cuenta codigos, no filas**, por lo mismo: ese
  certificado no se ha emitido dos veces.
- **Se pagina por ramas.** Un resumen entra entero o no entra; partirlo por el
  corte lo repetiria arriba en dos paginas con miembros distintos, y un arbol a
  medias se lee como uno completo.

Nada de aqui sale a internet ni toca archivos.

    manage.py test apps.project.specific.internal.code_gen.tests.test_history_tree \\
        --settings=app_core.settings_test
"""

from datetime import date

from django.template.loader import get_template
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.project.common.users.models import UserModel
from apps.project.specific.documents.certificates.models import (
    AegisSummaryDocumentModel, AegisSummaryModel, CertificationStatusChoices,
    DocumentVerificationModel)

from ..history import HistoryNode, build_history_tree
from ..models import CodeRegistrationModel

PASSWORD = 'pw-for-tests-123'


class HistoryTreeTestCase(TestCase):
    """El armado del arbol, sin pasar por la vista."""

    def a_document(self, title):
        return DocumentVerificationModel.objects.create(
            document_title=title,
            issued_at=date(2026, 1, 15),
            certification_status=CertificationStatusChoices.CERTIFIED,
            document_hash=f'{abs(hash(title)):064x}'[:64],
            code_payload=f'GEA-{title}',
        )

    def a_code(self, reference, document=None):
        return CodeRegistrationModel.objects.create(
            reference=reference,
            document=document,
            code_information=f'PAYLOAD-{reference}',
        )

    def listing(self):
        """Como lo pide la vista: por fecha, del mas nuevo al mas viejo."""
        return (
            CodeRegistrationModel.objects
            .select_related('document')
            .order_by('-created')
        )

    def test_los_miembros_cuelgan_de_su_resumen(self):
        summary = AegisSummaryModel.objects.create(title='Bonos 1872')

        first = self.a_document('Certificado 1')
        second = self.a_document('Certificado 2')

        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=first, code='AEGIS-1'
        )
        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=second, code='AEGIS-2'
        )

        self.a_code('UNO', first)
        self.a_code('DOS', second)

        tree = build_history_tree(self.listing())

        self.assertEqual(len(tree), 1, 'los dos codigos son una sola rama')

        node = tree[0]

        self.assertTrue(node.is_summary)
        self.assertEqual(node.summary.pk, summary.pk)
        self.assertEqual(
            [row.member_code for row in node.rows],
            ['AEGIS-1', 'AEGIS-2'],
        )

    def test_el_documento_del_resumen_no_es_un_miembro(self):
        summary = AegisSummaryModel.objects.create(title='Bonos 1872')

        member = self.a_document('Certificado 1')
        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=member, code='AEGIS-1'
        )

        paper = self.a_document('Resumen AEGIS-6')
        summary.summary_document = paper
        summary.save(update_fields=['summary_document'])

        self.a_code('MIEMBRO', member)
        self.a_code('RESUMEN', paper)

        node = build_history_tree(self.listing())[0]

        self.assertEqual(len(node.rows), 2)

        # El continente va primero, y marcado como tal.
        self.assertTrue(node.rows[0].is_summary_document)
        self.assertEqual(node.rows[0].member_code, '')
        self.assertEqual(node.rows[1].member_code, 'AEGIS-1')

    def test_aegis_2_va_antes_que_aegis_10(self):
        summary = AegisSummaryModel.objects.create(title='Bonos 1872')

        # Se dan de alta al reves para que el orden no salga por casualidad.
        for number in (10, 2, 1):
            document = self.a_document(f'Certificado {number}')
            AegisSummaryDocumentModel.objects.create(
                summary=summary, document=document, code=f'AEGIS-{number}'
            )
            self.a_code(f'REF-{number}', document)

        node = build_history_tree(self.listing())[0]

        self.assertEqual(
            [row.member_code for row in node.rows],
            ['AEGIS-1', 'AEGIS-2', 'AEGIS-10'],
        )

    def test_un_codigo_suelto_es_su_propia_rama(self):
        self.a_code('SUELTO-A')
        self.a_code('SUELTO-B')

        tree = build_history_tree(self.listing())

        self.assertEqual(len(tree), 2)
        self.assertFalse(any(node.is_summary for node in tree))
        self.assertEqual(
            [node.rows[0].registration.reference for node in tree],
            ['SUELTO-B', 'SUELTO-A'],
            'el mas reciente primero, como el listado',
        )

    def test_un_certificado_en_dos_resumenes_sale_en_los_dos(self):
        first = AegisSummaryModel.objects.create(title='Resumen X')
        second = AegisSummaryModel.objects.create(title='Resumen Y')

        document = self.a_document('Compartido')

        AegisSummaryDocumentModel.objects.create(
            summary=first, document=document, code='AEGIS-1'
        )
        AegisSummaryDocumentModel.objects.create(
            summary=second, document=document, code='AEGIS-4'
        )

        self.a_code('COMPARTIDO', document)

        tree = build_history_tree(self.listing())

        self.assertEqual(len(tree), 2)
        self.assertEqual(
            sorted(row.member_code for node in tree for row in node.rows),
            ['AEGIS-1', 'AEGIS-4'],
        )

    def test_una_rama_sube_cuando_se_le_emite_un_codigo_nuevo(self):
        summary = AegisSummaryModel.objects.create(title='Bonos 1872')
        member = self.a_document('Certificado 1')
        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=member, code='AEGIS-1'
        )

        self.a_code('ANTIGUO', member)
        self.a_code('SUELTO')

        self.assertEqual(
            [node.is_summary for node in build_history_tree(self.listing())],
            [False, True],
            'el suelto es lo mas reciente',
        )

        # Recertificar al miembro emite otro codigo, y la rama sube.
        self.a_code('NUEVO', member)

        tree = build_history_tree(self.listing())

        self.assertEqual([node.is_summary for node in tree], [True, False])
        self.assertEqual(len(tree[0].rows), 2, 'los dos codigos del miembro')

    def test_no_hace_una_consulta_por_fila(self):
        summary = AegisSummaryModel.objects.create(title='Bonos 1872')

        for number in range(1, 6):
            document = self.a_document(f'Certificado {number}')
            AegisSummaryDocumentModel.objects.create(
                summary=summary, document=document, code=f'AEGIS-{number}'
            )
            self.a_code(f'REF-{number}', document)

        # El listado, las pertenencias y los documentos de resumen: tres, sean
        # cuantas filas sean. Es lo que permite armar el arbol entero antes de
        # paginar sin que el coste crezca con el historial.
        with self.assertNumQueries(3):
            build_history_tree(self.listing())


class HistoryPageTestCase(TestCase):
    """La pagina: que pagine ramas y cuente codigos."""

    def setUp(self):
        self.staff = UserModel.objects.create_user(
            username='ops', email='ops@example.com', password=PASSWORD,
            is_staff=True,
        )
        self.client.force_login(self.staff)
        self.url = reverse('code_gen:code_history')

    def a_summary_with(self, title, members):
        summary = AegisSummaryModel.objects.create(title=title)

        for number in range(1, members + 1):
            document = DocumentVerificationModel.objects.create(
                document_title=f'{title} · {number}',
                issued_at=date(2026, 1, 15),
                certification_status=CertificationStatusChoices.CERTIFIED,
                document_hash=f'{number:064d}'[:64],
            )
            AegisSummaryDocumentModel.objects.create(
                summary=summary, document=document, code=f'AEGIS-{number}'
            )
            CodeRegistrationModel.objects.create(
                reference=f'{title}-{number}', document=document
            )

        return summary

    def test_la_pagina_pinta_el_resumen_y_sus_miembros(self):
        self.a_summary_with('Bonos 1872', members=2)

        response = self.client.get(self.url, {'view': 'tree'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Bonos 1872')
        self.assertContains(response, 'AEGIS-1')
        self.assertContains(response, 'AEGIS-2')

        nodes = response.context['nodes']

        self.assertEqual(len(nodes), 1)
        self.assertEqual(len(nodes[0].rows), 2)

    def test_la_cifra_cuenta_codigos_no_filas(self):
        """Un certificado en dos resumenes no se ha emitido dos veces."""
        first = AegisSummaryModel.objects.create(title='Resumen X')
        second = AegisSummaryModel.objects.create(title='Resumen Y')

        document = DocumentVerificationModel.objects.create(
            document_title='Compartido',
            issued_at=date(2026, 1, 15),
            certification_status=CertificationStatusChoices.CERTIFIED,
            document_hash='c' * 64,
        )

        AegisSummaryDocumentModel.objects.create(
            summary=first, document=document, code='AEGIS-1'
        )
        AegisSummaryDocumentModel.objects.create(
            summary=second, document=document, code='AEGIS-2'
        )

        CodeRegistrationModel.objects.create(
            reference='COMPARTIDO', document=document
        )

        response = self.client.get(self.url, {'view': 'tree'})

        self.assertEqual(response.context['code_count'], 1)
        self.assertEqual(len(response.context['nodes']), 2, 'sale en los dos')

    def test_un_resumen_no_se_parte_entre_paginas(self):
        """
        Lo que se pagina son ramas.

        Con 30 ramas de una fila cada una y el corte en 25, la primera pagina
        lleva 25 ramas enteras. Antes el corte caia sobre las filas, asi que un
        resumen de ocho miembros a caballo del limite salia repetido arriba en
        las dos paginas, con unos miembros en cada una.
        """
        big = self.a_summary_with('Bonos 1872', members=8)

        for number in range(30):
            CodeRegistrationModel.objects.create(reference=f'SUELTO-{number}')

        first_page = self.client.get(self.url, {'view': 'tree'})
        nodes = first_page.context['nodes']

        self.assertEqual(len(nodes), 25, 'veinticinco ramas, no veinticinco filas')

        second_page = self.client.get(self.url, {'view': 'tree', 'page': 2})
        every = list(nodes) + list(second_page.context['nodes'])
        summaries = [node for node in every if node.is_summary]

        self.assertEqual(len(summaries), 1, 'el resumen aparece una sola vez')
        self.assertEqual(summaries[0].summary.pk, big.pk)
        self.assertEqual(len(summaries[0].rows), 8, 'y entero')

    def test_la_busqueda_sigue_funcionando(self):
        self.a_summary_with('Bonos 1872', members=2)
        CodeRegistrationModel.objects.create(reference='NADA QUE VER')

        response = self.client.get(self.url, {'view': 'tree', 'q': 'Bonos'})

        self.assertEqual(response.context['code_count'], 2)
        self.assertNotContains(response, 'NADA QUE VER')


class ViewModeTestCase(TestCase):
    """
    Los dos modos de la pagina: la lista (DataTables, por defecto) y el arbol.

    Las filas de la lista no salen de esta vista sino de `history_api`
    (`test_history_api.py`); aqui solo se comprueba que la pagina elige bien
    el modo, que la pestaña activa vive en la URL y que el arbol sigue
    paginando con numeros.
    """

    def setUp(self):
        self.staff = UserModel.objects.create_user(
            username='ops', email='ops@example.com', password=PASSWORD,
            is_staff=True,
        )
        self.client.force_login(self.staff)
        self.url = reverse('code_gen:code_history')

    def test_la_lista_es_el_modo_por_defecto(self):
        response = self.client.get(self.url)

        self.assertFalse(response.context['grouped'])
        self.assertNotIn('nodes', response.context)
        self.assertContains(response, 'data-dt-ajax=')

    def test_view_tree_pide_el_arbol(self):
        response = self.client.get(self.url, {'view': 'tree'})

        self.assertTrue(response.context['grouped'])
        self.assertIn('nodes', response.context)
        self.assertNotContains(response, 'data-dt-ajax=')

    def test_un_valor_desconocido_o_viejo_cae_en_la_lista(self):
        """Una URL vieja (`flat`) o manipulada no puede acabar en un error."""
        for value in ('flat', 'loquesea', ''):
            with self.subTest(view=value):
                response = self.client.get(self.url, {'view': value})

                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.context['grouped'])

    def test_la_pestana_activa_se_marca_y_vive_en_la_url(self):
        listing = self.client.get(self.url, {'view': 'list'}).content.decode()
        tree = self.client.get(self.url, {'view': 'tree'}).content.decode()

        self.assertIn('href="?view=list"', listing)
        self.assertIn('href="?view=tree"', listing)
        # La pestaña marcada como la actual es la que toca.
        self.assertRegex(
            listing, r'class="nav-link active"\s+aria-current="page"\s+href="\?view=list"')
        self.assertRegex(
            tree, r'class="nav-link active"\s+aria-current="page"\s+href="\?view=tree"')

    def test_el_arbol_pagina_con_numeros_y_conserva_vista_y_busqueda(self):
        for number in range(30):
            CodeRegistrationModel.objects.create(reference=f'SUELTO-{number}')

        response = self.client.get(self.url, {'view': 'tree', 'q': 'SUELTO'})

        self.assertContains(response, 'name="view" value="tree"')
        self.assertContains(response, 'view=tree&amp;page=2')
        self.assertNotContains(response, 'Load more')

        second = self.client.get(
            self.url, {'view': 'tree', 'q': 'SUELTO', 'page': 2})

        self.assertTrue(second.context['grouped'])
        self.assertEqual(len(second.context['nodes']), 5)

    def test_la_lista_no_duplica_la_busqueda_global(self):
        """La de DataTables es la unica: sin el formulario `q` del arbol."""
        html = self.client.get(self.url).content.decode()

        self.assertNotIn('name="q"', html)

class SharedMembersTestCase(TestCase):
    """
    Dos resumenes que comparten miembros, y dos que comparten titulo.

    Nada en la base lo impide: `uniq_document_per_summary` solo evita repetir
    un documento **dentro** de un resumen, y el titulo no es unico. Las ramas
    se indexan por el UUID del resumen, no por su nombre, asi que dos que se
    llamen igual no se funden en una — que seria juntar los miembros de dos
    resumenes distintos bajo una sola cabecera.
    """

    def a_document(self, title, h):
        return DocumentVerificationModel.objects.create(
            document_title=title,
            issued_at=date(2026, 1, 15),
            certification_status=CertificationStatusChoices.CERTIFIED,
            document_hash=h * 64,
        )

    def listing(self):
        return (
            CodeRegistrationModel.objects
            .select_related('document')
            .order_by('-created')
        )

    def test_dos_resumenes_con_los_mismos_miembros(self):
        first = AegisSummaryModel.objects.create(title='Bonos — original')
        second = AegisSummaryModel.objects.create(title='Bonos — para el banco')

        for number, letter in ((1, 'a'), (2, 'b')):
            document = self.a_document(f'Certificado {number}', letter)

            for summary in (first, second):
                AegisSummaryDocumentModel.objects.create(
                    summary=summary, document=document,
                    code=f'AEGIS-{number}',
                )

            CodeRegistrationModel.objects.create(
                reference=f'CERT-{number}', document=document
            )

        tree = build_history_tree(self.listing())

        self.assertEqual(len(tree), 2)

        for node in tree:
            self.assertEqual(
                [row.member_code for row in node.rows],
                ['AEGIS-1', 'AEGIS-2'],
                'cada resumen lleva su juego completo',
            )

    def test_dos_resumenes_con_el_mismo_titulo_no_se_funden(self):
        first = AegisSummaryModel.objects.create(title='Repetido')
        second = AegisSummaryModel.objects.create(title='Repetido')

        for summary, number, letter in ((first, 1, 'd'), (second, 2, 'e')):
            document = self.a_document(f'Certificado {number}', letter)
            AegisSummaryDocumentModel.objects.create(
                summary=summary, document=document, code='AEGIS-1'
            )
            CodeRegistrationModel.objects.create(
                reference=f'CERT-{number}', document=document
            )

        tree = build_history_tree(self.listing())

        self.assertEqual(len(tree), 2, 'son dos resumenes, no uno')
        self.assertEqual(
            {node.summary.pk for node in tree}, {first.pk, second.pk}
        )
        # Se distinguen por el codigo publico, que si es unico.
        self.assertNotEqual(
            tree[0].summary.public_code, tree[1].summary.public_code
        )

    def test_un_certificado_que_no_esta_en_ningun_resumen(self):
        """
        Un documento certificado y suelto: ni miembro, ni papel de resumen.

        Estaba cubierto el codigo **sin documento**, que toma otro camino en
        el armado: aqui hay documento, y hay que mirar sus pertenencias para
        descubrir que no tiene ninguna.
        """
        orphan = self.a_document('Certificado sin resumen', 'z')
        CodeRegistrationModel.objects.create(
            reference='HUERFANO', document=orphan
        )

        tree = build_history_tree(self.listing())

        self.assertEqual(len(tree), 1)
        self.assertFalse(tree[0].is_summary)
        self.assertEqual(tree[0].rows[0].registration.reference, 'HUERFANO')
        self.assertEqual(tree[0].rows[0].member_code, '')


class StaleContextTestCase(TestCase):
    """
    La pagina no puede caerse porque falte una variable del contexto.

    Esto salio en produccion, con un 500 y este error:

        TemplateSyntaxError: 'counter' argument to 'blocktrans' tag must be a
        number.

    `{% blocktrans count %}` **exige** que su contador sea un numero, y una
    variable que no esta en el contexto se resuelve a la **cadena vacia**, no a
    cero. Asi que una variable que falte no deja un hueco en la pagina: tira la
    pagina entera.

    Y falto por un motivo que no es un fallo de logica, y que por eso no lo
    coge ninguna prueba de la vista: el cargador de plantillas cacheado se
    llena **por plantilla y en el primer render de cada proceso**. Un worker
    arrancado antes de un `git pull` sigue ejecutando en memoria la vista
    vieja; la primera vez que alguien abre esta pagina, el cargador lee del
    disco la plantilla **nueva**. Contexto viejo, plantilla nueva.

    Reiniciar la aplicacion lo arregla, pero no puede ser lo unico que lo
    arregle: el despliegue tiene una ventana en la que esto pasa, y durante esa
    ventana la pagina tiene que verse, aunque sea con una cifra equivocada.

    Esta prueba renderiza la plantilla **a mano**, con el contexto que dejaria
    una vista anterior, porque por la vista es imposible llegar aqui.
    """

    def a_template(self):
        return get_template(
            'dashboard/pages/documents/code_gen/code_history.html'
        )

    def an_old_context(self, **extra):
        """Lo que habia en el contexto antes de que existiera `code_count`."""
        context = {
            'object_list': [HistoryNode()],
            'nodes': [HistoryNode()],
            'search': '',
            'is_paginated': False,
        }
        context.update(extra)
        return context

    def test_sin_code_count_la_pagina_se_ve_igual(self):
        request = RequestFactory().get('/generate/code/history/')

        # Sin la guarda esto levanta TemplateSyntaxError y responde 500.
        html = self.a_template().render(self.an_old_context(), request)

        self.assertIn('<table', html)

    def test_sin_el_contador_de_una_rama_tampoco(self):
        """
        La cabecera de cada resumen tiene su propio contador, con el mismo
        problema: una rama de otra forma la tumbaria igual.

        Se simula con una rama **sin `count`**, que es lo que dejaria una
        version anterior del armado: el resumen tiene que seguir viendose.
        """
        request = RequestFactory().get('/generate/code/history/')

        summary = AegisSummaryModel.objects.create(title='Bonos 1872')

        class RamaDeOtraForma:
            is_summary = True
            rows = []

            def __init__(self, summary):
                self.summary = summary

        node = RamaDeOtraForma(summary)

        html = self.a_template().render(
            self.an_old_context(
                object_list=[node], nodes=[node], grouped=True
            ),
            request,
        )

        self.assertIn('Bonos 1872', html)
