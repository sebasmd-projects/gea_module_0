"""
La lista del historial: el endpoint JSON y la pagina que lo pinta.

Lo que no se puede romper aqui es lo de siempre del historial (invariantes 7,
20 y 33): el titular ve **solo lo suyo**, tambien en el JSON, y el recorte va
en el queryset, antes de buscar, filtrar y contar.
"""

import json
import re
from datetime import date, datetime, timezone

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.project.common.users.models import UserModel
from apps.project.specific.documents.certificates.models import (
    AegisSummaryDocumentModel, AegisSummaryModel, CertificationStatusChoices,
    DocumentCertificateTypeChoices, DocumentVerificationModel)

from ..models import CodeRegistrationModel

PASSWORD = 'pw-for-tests-123'


class HistoryApiTestCase(TestCase):
    def setUp(self):
        self.operator = UserModel.objects.create_user(
            username='ops', email='ops@example.com', password=PASSWORD,
            is_staff=True)
        self.ana = UserModel.objects.create_user(
            username='ana', email='ana@example.com', password=PASSWORD,
            first_name='Ana', last_name='Quintero')
        self.beto = UserModel.objects.create_user(
            username='beto', email='beto@example.com', password=PASSWORD)

        self.de_ana = self.a_document('Bonos de Ana', holders=[self.ana])
        self.de_beto = self.a_document(
            'Oro de Beto', holders=[self.beto, self.ana],
            kind=DocumentCertificateTypeChoices.AEGIS)
        self.de_nadie = self.a_document('Institucional')

        self.codigo_ana = self.a_code(
            'ANA', self.de_ana, description='Bonos alemanes de 1872')
        self.codigo_beto = self.a_code('BETO', self.de_beto)
        self.codigo_nadie = self.a_code('NADIE', self.de_nadie)
        self.codigo_suelto = self.a_code('SUELTO')

        self.url = reverse('code_gen:code_history_data')

    def a_document(self, title, holders=(), kind=None):
        document = DocumentVerificationModel.objects.create(
            document_title=title,
            issued_at=date(2026, 1, 15),
            certification_status=CertificationStatusChoices.CERTIFIED,
            document_hash=f'{abs(hash(title)):064x}'[:64],
            certificate_type=kind or DocumentCertificateTypeChoices.GENERIC,
        )
        if holders:
            document.holders.set(holders)
        return document

    def a_code(self, reference, document=None, description=None):
        return CodeRegistrationModel.objects.create(
            reference=reference, document=document, description=description,
            code_information=f'PAYLOAD-{reference}')

    def fetch(self, user=None, **params):
        self.client.force_login(user or self.operator)
        params.setdefault('draw', '1')
        params.setdefault('length', '100')
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return json.loads(response.content)

    def references(self, payload):
        return sorted(row['reference'] for row in payload['data'])


class TestTheEndpointShape(HistoryApiTestCase):
    def test_it_speaks_the_datatables_format(self):
        payload = self.fetch(draw='5')

        self.assertEqual(payload['draw'], 5)
        self.assertEqual(payload['recordsTotal'], 4)
        self.assertEqual(payload['recordsFiltered'], 4)
        self.assertEqual(len(payload['data']), 4)

    def test_the_operator_gets_a_holders_column_and_the_holder_does_not(self):
        operator = self.fetch()['data'][0]
        holder = self.fetch(self.ana)['data'][0]

        self.assertIn('holders', operator)
        self.assertNotIn('holders', holder)

    def test_the_holders_column_lists_every_holder(self):
        rows = {r['reference']: r for r in self.fetch()['data']}

        self.assertEqual(
            sorted(rows['BETO']['holders'].split(', ')), ['ana', 'beto'])
        self.assertEqual(rows['SUELTO']['holders'], '')

    def test_the_full_description_travels_and_is_escaped(self):
        self.codigo_beto.description = '<script>alert(1)</script> larga ' * 5
        self.codigo_beto.save()

        rows = {r['reference']: r for r in self.fetch()['data']}

        self.assertIn('Bonos alemanes de 1872', rows['ANA']['description'])
        # Entera en el `title` y en el cuerpo: el recorte es de CSS, no del dato.
        self.assertIn('title="Bonos alemanes de 1872"',
                      rows['ANA']['description'])
        self.assertNotIn('<script>', rows['BETO']['description'])
        self.assertEqual(rows['SUELTO']['description'], '')

    def test_the_type_and_the_summaries_columns(self):
        summary = AegisSummaryModel.objects.create(title='Resumen X')
        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=self.de_ana, code='AEGIS-1')

        rows = {r['reference']: r for r in self.fetch()['data']}

        self.assertIn('RESUMEN X · AEGIS-1', rows['ANA']['summaries'])
        self.assertEqual(rows['NADIE']['summaries'], '')
        self.assertEqual(rows['SUELTO']['type'], '')
        self.assertEqual(
            rows['BETO']['type'],
            str(DocumentCertificateTypeChoices.AEGIS.label))

    def test_a_page_costs_a_fixed_number_of_queries(self):
        """Dos para los resumenes de toda la pagina, no dos por fila."""
        for n in range(40):
            self.a_code(f'EXTRA-{n}', self.de_ana)

        self.client.force_login(self.operator)
        with CaptureQueriesContext(connection) as few:
            self.client.get(self.url, {'length': '5'})
        with CaptureQueriesContext(connection) as many:
            self.client.get(self.url, {'length': '40'})

        self.assertEqual(len(few), len(many))


class TestSearchOrderAndPaging(HistoryApiTestCase):
    def test_search_by_code_reference_and_description(self):
        self.assertEqual(
            self.references(self.fetch(**{'search[value]': 'PAYLOAD-BETO'})),
            ['BETO'])
        self.assertEqual(
            self.references(self.fetch(**{'search[value]': 'suelt'})),
            ['SUELTO'])
        self.assertEqual(
            self.references(self.fetch(**{'search[value]': 'alemanes'})),
            ['ANA'])

    def test_search_by_document_title_and_summary_title(self):
        summary = AegisSummaryModel.objects.create(title='Cartera Norte')
        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=self.de_beto, code='AEGIS-1')

        self.assertEqual(
            self.references(self.fetch(**{'search[value]': 'Institucional'})),
            ['NADIE'])
        self.assertEqual(
            self.references(self.fetch(**{'search[value]': 'Cartera'})),
            ['BETO'])

    def test_the_operator_finds_by_holder_without_duplicating_rows(self):
        # `de_beto` tiene dos titulares y los dos coinciden con la busqueda.
        self.ana.first_name = self.beto.first_name = 'Pareja'
        self.ana.save()
        self.beto.save()

        payload = self.fetch(**{'search[value]': 'Pareja'})

        self.assertEqual(self.references(payload), ['ANA', 'BETO'])
        self.assertEqual(payload['recordsFiltered'], 2)

    def test_order_by_a_declared_column_index(self):
        # Sin la columna de titulares el indice 1 es `reference` solo para el
        # titular; para el operador tambien (code, reference, ...).
        asc = self.fetch(**{'order[0][column]': '1', 'order[0][dir]': 'asc'})
        desc = self.fetch(**{'order[0][column]': '1', 'order[0][dir]': 'desc'})

        self.assertEqual([r['reference'] for r in asc['data']],
                         ['ANA', 'BETO', 'NADIE', 'SUELTO'])
        self.assertEqual([r['reference'] for r in desc['data']],
                         ['SUELTO', 'NADIE', 'BETO', 'ANA'])

    def test_the_date_column_index_depends_on_the_role(self):
        """La plantilla dice 8 al operador y 7 al titular: tiene que ser la fecha."""
        old = self.codigo_ana
        CodeRegistrationModel.objects.filter(pk=old.pk).update(
            created=datetime(2020, 1, 1, tzinfo=timezone.utc))

        operator = self.fetch(**{'order[0][column]': '8', 'order[0][dir]': 'asc'})
        holder = self.fetch(self.ana, **{'order[0][column]': '7',
                                         'order[0][dir]': 'asc'})

        self.assertEqual(operator['data'][0]['reference'], 'ANA')
        self.assertEqual(holder['data'][0]['reference'], 'ANA')

    def test_a_non_orderable_or_unknown_column_is_ignored(self):
        for index in ('6', '9', '99', 'x'):
            with self.subTest(index=index):
                payload = self.fetch(**{'order[0][column]': index})
                self.assertEqual(payload['recordsTotal'], 4)

    def test_paging_and_a_capped_length(self):
        for n in range(120):
            self.a_code(f'EXTRA-{n:03d}')

        page = self.fetch(start='100', length='50')
        everything = self.fetch(length='-1')
        huge = self.fetch(length='100000')

        self.assertEqual(page['recordsTotal'], 124)
        self.assertEqual(len(page['data']), 24)
        self.assertEqual(len(everything['data']), 100)
        self.assertEqual(len(huge['data']), 100)


class TestFilters(HistoryApiTestCase):
    def test_by_certificate_type(self):
        payload = self.fetch(type=DocumentCertificateTypeChoices.AEGIS)

        self.assertEqual(self.references(payload), ['BETO'])
        self.assertEqual(payload['recordsTotal'], 4)

    def test_an_unknown_type_is_ignored(self):
        self.assertEqual(self.fetch(type='loquesea')['recordsFiltered'], 4)

    def test_with_or_without_a_document(self):
        self.assertEqual(
            self.references(self.fetch(document='without')), ['SUELTO'])
        self.assertEqual(
            self.references(self.fetch(document='with')),
            ['ANA', 'BETO', 'NADIE'])

    def test_by_summary_members_and_the_summary_paper(self):
        summary = AegisSummaryModel.objects.create(title='Resumen X')
        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=self.de_ana, code='AEGIS-1')
        paper = self.a_document('Papel del resumen')
        summary.summary_document = paper
        summary.save(update_fields=['summary_document'])
        self.a_code('PAPEL', paper)

        self.assertEqual(
            self.references(self.fetch(summary=str(summary.pk))),
            ['ANA', 'PAPEL'])

    def test_a_bad_summary_id_matches_nothing(self):
        self.assertEqual(self.fetch(summary='no-es-un-uuid')['data'], [])

    def test_by_date_range_inclusive_and_junk_ignored(self):
        CodeRegistrationModel.objects.filter(pk=self.codigo_ana.pk).update(
            created=datetime(2020, 3, 10, 12, tzinfo=timezone.utc))

        self.assertEqual(
            self.references(self.fetch(date_from='2020-03-10',
                                       date_to='2020-03-10')), ['ANA'])
        self.assertEqual(self.fetch(date_to='2020-03-09')['recordsFiltered'], 0)
        self.assertEqual(
            self.fetch(date_from='2020-13-45', date_to='basura')['recordsFiltered'], 4)

    def test_filters_combine_with_search(self):
        payload = self.fetch(document='with', **{'search[value]': 'BETO'})

        self.assertEqual(self.references(payload), ['BETO'])


class TestAHolderSeesOnlyTheirOwn(HistoryApiTestCase):
    def test_the_json_is_cut_to_their_certificates(self):
        payload = self.fetch(self.beto)

        self.assertEqual(self.references(payload), ['BETO'])
        self.assertEqual(payload['recordsTotal'], 1)

    def test_a_certificate_with_two_holders_is_in_both_lists(self):
        self.assertEqual(self.references(self.fetch(self.ana)),
                         ['ANA', 'BETO'])

    def test_no_code_without_a_document_is_theirs(self):
        refs = self.references(self.fetch(self.ana))

        self.assertNotIn('SUELTO', refs)
        self.assertNotIn('NADIE', refs)

    def test_searching_does_not_answer_about_someone_elses(self):
        for term in ('NADIE', 'Institucional', 'SUELTO'):
            with self.subTest(term=term):
                payload = self.fetch(self.beto, **{'search[value]': term})
                self.assertEqual(payload['recordsFiltered'], 0)
                self.assertEqual(payload['recordsTotal'], 1)

    def test_the_holder_search_by_username_is_the_operators_only(self):
        # `beto` buscando «ana»: es titular junto con ella de un certificado,
        # pero el buscador por titular no es suyo.
        payload = self.fetch(self.beto, **{'search[value]': 'Quintero'})

        self.assertEqual(payload['recordsFiltered'], 0)

    def test_the_filters_cannot_widen_what_they_see(self):
        summary = AegisSummaryModel.objects.create(title='Resumen ajeno')
        AegisSummaryDocumentModel.objects.create(
            summary=summary, document=self.de_ana, code='AEGIS-1')

        payload = self.fetch(self.beto, summary=str(summary.pk))

        self.assertEqual(payload['data'], [])
        self.assertEqual(
            self.fetch(self.beto, document='without')['data'], [])

    def test_the_holders_column_is_not_in_their_json(self):
        for row in self.fetch(self.ana)['data']:
            self.assertNotIn('holders', row)


class TestWhoMayCall(HistoryApiTestCase):
    def test_anonymous_gets_the_same_answer_as_the_page(self):
        page = self.client.get(reverse('code_gen:code_history'))
        data = self.client.get(self.url)

        self.assertEqual(data.status_code, page.status_code)
        self.assertEqual(data.status_code, 302)
        self.assertTrue(data['Location'].startswith(
            page['Location'].split('?')[0]))
        self.assertNotIn(b'recordsTotal', data.content)


class TestThePage(HistoryApiTestCase):
    def page(self, user, **params):
        self.client.force_login(user)
        return self.client.get(reverse('code_gen:code_history'), params)

    def headers(self, html):
        table = re.search(r'<table id="history-table".*?</table>', html, re.S)
        return re.findall(r'data-dt-data="(\w+)"', table.group(0)), table.group(0)

    def test_the_default_is_the_list_with_its_assets(self):
        html = self.page(self.operator).content.decode()

        self.assertIn('data-dt-ajax="%s"' % self.url, html)
        self.assertIn('id="dt-i18n"', html)
        self.assertEqual(html.count('datatables_init.js'), 1)

    def test_the_tree_tab_does_not_load_datatables(self):
        html = self.page(self.operator, view='tree').content.decode()

        self.assertNotIn('datatables_init.js', html)

    def test_both_tabs_are_there(self):
        html = self.page(self.operator).content.decode()

        self.assertIn('href="?view=list"', html)
        self.assertIn('href="?view=tree"', html)

    def test_the_header_matches_what_the_server_declares_for_each_role(self):
        """DataTables ordena por indice: las `<th>` y las columnas son un par."""
        for user in (self.operator, self.ana):
            html = self.page(user).content.decode()
            keys, _table = self.headers(html)
            row = self.fetch(user)['data'][0]
            row.pop('DT_RowId')

            with self.subTest(user=user.username):
                self.assertEqual(keys, list(row.keys()))

    def test_the_default_order_is_the_date_column(self):
        for user in (self.operator, self.ana):
            html = self.page(user).content.decode()
            keys, table = self.headers(html)
            index = re.search(r'data-dt-order="(\d+) desc"', table).group(1)

            with self.subTest(user=user.username):
                self.assertEqual(keys[int(index)], 'created')

    def test_export_is_only_for_internal_staff(self):
        _, operator = self.headers(self.page(self.operator).content.decode())
        _, holder = self.headers(self.page(self.ana).content.decode())

        self.assertIn('data-dt-export', operator)
        self.assertNotIn('data-dt-export', holder)

    def test_the_holders_header_is_only_for_the_operator(self):
        operator, _ = self.headers(self.page(self.operator).content.decode())
        holder, _ = self.headers(self.page(self.ana).content.decode())

        self.assertIn('holders', operator)
        self.assertNotIn('holders', holder)

    def test_the_list_table_has_no_colspan_and_no_body_rows(self):
        _, table = self.headers(self.page(self.operator).content.decode())

        self.assertNotIn('colspan', table)
        self.assertRegex(table, r'<tbody>\s*</tbody>')
        for th in re.findall(r'<th\b[^>]*>', table):
            self.assertIn('scope="col"', th)

    def test_the_filters_are_there_and_the_global_search_is_not_duplicated(self):
        html = self.page(self.operator).content.decode()

        self.assertIn('data-dt-ajax-params="#history-filters"', html)
        for name in ('type', 'document', 'summary', 'date_from', 'date_to'):
            self.assertIn('name="%s"' % name, html)
        self.assertNotIn('name="q"', html)

    def test_the_summary_filter_only_lists_summaries_they_can_see(self):
        own = AegisSummaryModel.objects.create(title='Resumen mio')
        other = AegisSummaryModel.objects.create(title='Resumen ajeno')
        AegisSummaryDocumentModel.objects.create(
            summary=own, document=self.de_ana, code='AEGIS-1')
        solo_de_beto = self.a_document('Solo Beto', holders=[self.beto])
        AegisSummaryDocumentModel.objects.create(
            summary=other, document=solo_de_beto, code='AEGIS-1')
        self.a_code('SOLO', solo_de_beto)

        html = self.page(self.ana).content.decode()

        self.assertIn('RESUMEN MIO', html)
        self.assertNotIn('RESUMEN AJENO', html)
