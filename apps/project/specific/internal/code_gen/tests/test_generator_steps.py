# apps/project/specific/internal/code_gen/tests/test_generator_steps.py
"""
`/generate/code/` por pasos: lo que decide el servidor.

El formulario se recorre en el navegador en cinco pasos (Referencia,
Informacion, Codigos, Documento, Disposicion), pero **sigue siendo un solo
POST**, y lo que de verdad es una regla vive aqui y no en el JS: una regla que
solo estuviera en el navegador no seria una regla.

    manage.py test apps.project.specific.internal.code_gen.tests.test_generator_steps \\
        --settings=app_core.settings_test
"""

import io
import json
import re

from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from apps.project.common.users.models import UserModel
from apps.project.specific.documents.certificates.models import (
    DocumentVerificationModel, ExternalIssuerModel)

from ..forms import CodeGeneratorForm
from ..models import CodeRegistrationModel
from ..services.certification import CodeOptions
from ..services.codes import (build_code_payload, default_document_title,
                              short_file_name)

PASSWORD = 'pw-for-tests-123'


def a_pdf() -> bytes:
    """Un PDF de verdad: certificar lee y reescribe uno."""
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    sheet = canvas.Canvas(buffer)
    sheet.drawString(72, 720, 'Documento de prueba')
    sheet.showPage()
    sheet.save()

    return buffer.getvalue()


def an_upload(name='Informe Final (v2).pdf'):
    return SimpleUploadedFile(name, a_pdf(), content_type='application/pdf')


class StepsTestCase(TestCase):

    def setUp(self):
        self.operator = UserModel.objects.create_user(
            username='ops-steps', email='ops-steps@example.com',
            password=PASSWORD, is_staff=True,
        )
        self.client.force_login(self.operator)
        self.url = reverse('code_gen:code_generate')

    def data(self, **overrides) -> dict:
        """Un envio minimo: barcode compuesto, sin segmentos, sin certificar."""
        data = {
            'reference': 'AEGIS Special Edition',
            'description': '',
            'include_nit': '',
            'include_initials': '',
            'initials': '',
            'include_sequence': '',
            'include_document_hash': '',
            'hash_fragment_length': 16,
            'include_date': '',
            'include_random_code': '',
            'random_code_length': 12,
            'generate_barcode': 'on',
            'barcode_content': 'COMPOSED',
            'barcode_custom_value': '',
            'generate_qr': '',
            'qr_content': 'CODE',
            'qr_custom_value': '',
            'qr_logo_mode': 'DEFAULT',
            'certify_document': '',
            'document_title': '',
            'certificate_type': '',
            'holders': [],
        }
        data.update(overrides)
        return data

    def certify(self, **overrides):
        """Certificar de verdad: PDF real, QR con la URL publica."""
        defaults = dict(
            certify_document='on',
            include_nit='on',
            include_random_code='on',
            generate_qr='on',
            qr_content='VERIFICATION',
            certificate_type='ASSET_AEGIS',
        )
        payload = self.data(**{**defaults, **overrides})
        payload['source_file'] = an_upload()
        return self.client.post(self.url, payload)


# ======================================================================
# Identificadores unicos: uno de plataforma, mas el hash al certificar
# ======================================================================

class TestTheIdentifierRule(StepsTestCase):
    """
    Los de la plataforma --secuencia y codigo aleatorio-- son redundantes: por
    defecto **uno**. Al certificar se suma el hash (hash + secuencia, o hash +
    aleatorio). Los tres a la vez solo con «Permitir varios identificadores».
    """

    def post(self, **overrides):
        payload = self.data(**overrides)
        payload['source_file'] = an_upload()
        return self.client.post(self.url, payload)

    def test_the_two_platform_identifiers_at_once_are_rejected(self):
        response = self.post(
            include_sequence='on', include_random_code='on'
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('include_random_code', response.context['form'].errors)
        self.assertFalse(CodeRegistrationModel.objects.exists())

    def test_all_three_need_the_permission(self):
        response = self.post(
            include_document_hash='on',
            include_sequence='on',
            include_random_code='on',
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('include_random_code', response.context['form'].errors)

    def test_the_hash_adds_to_the_sequence(self):
        response = self.post(
            include_document_hash='on', include_sequence='on')

        self.assertEqual(response.status_code, 302)

    def test_the_hash_adds_to_the_random_code(self):
        """Antes era un error: el hash y el aleatorio eran excluyentes."""
        response = self.post(
            include_document_hash='on', include_random_code='on')

        self.assertEqual(response.status_code, 302)

        registration = CodeRegistrationModel.objects.get()
        self.assertTrue(registration.hash_fragment)
        self.assertTrue(registration.random_code)

    def test_the_hash_alone_is_accepted(self):
        self.assertEqual(
            self.post(include_document_hash='on').status_code, 302)

    def test_the_random_code_alone_is_accepted(self):
        self.assertEqual(
            self.post(include_random_code='on').status_code, 302)

    def test_all_three_are_accepted_when_asked_for_expressly(self):
        response = self.post(
            include_document_hash='on',
            include_sequence='on',
            include_random_code='on',
            allow_hash_and_random='on',
            hash_fragment_length=20,
            random_code_length=9,
        )

        self.assertEqual(response.status_code, 302)

        registration = CodeRegistrationModel.objects.get()
        self.assertEqual(len(registration.hash_fragment), 20)
        self.assertEqual(len(registration.random_code), 9)
        self.assertTrue(registration.sequence)

    def test_the_form_says_so_without_going_through_the_view(self):
        form = CodeGeneratorForm(
            data=self.data(
                include_sequence='on', include_random_code='on'
            ),
        )

        self.assertFalse(form.is_valid())
        self.assertIn('include_random_code', form.errors)

    def test_the_sequence_is_the_default_identifier(self):
        self.assertTrue(CodeGeneratorForm().fields['include_sequence'].initial)
        self.assertIn(
            'checked',
            re.search(
                r'<input [^>]*id="id_include_sequence"[^>]*>',
                self.client.get(self.url).content.decode('utf-8')
            ).group(0),
        )

    def test_the_checkbox_is_renamed_for_the_person(self):
        label = str(CodeGeneratorForm().fields['allow_hash_and_random'].label)

        self.assertEqual(label, 'Allow several unique identifiers')


# ======================================================================
# Iniciales y secuencia: dos opciones
# ======================================================================

class TestInitialsAndSequenceAreSeparate(StepsTestCase):
    """
    Antes iban juntas en `include_initials_sequence`. El formato de las que
    van juntas no cambia: mismo orden y mismo separador.
    """

    def generated(self, **overrides) -> CodeRegistrationModel:
        response = self.client.post(self.url, self.data(**overrides))
        self.assertEqual(response.status_code, 302)
        return CodeRegistrationModel.objects.latest('pk')

    def test_both_keep_the_format_they_always_had(self):
        registration = self.generated(
            include_initials='on', include_sequence='on'
        )

        self.assertRegex(registration.code_information, r'^ASE_\d+$')
        self.assertEqual(registration.initials, 'ASE')
        self.assertTrue(registration.sequence)

    def test_initials_without_a_sequence(self):
        registration = self.generated(include_initials='on')

        self.assertEqual(registration.code_information, 'ASE')
        self.assertEqual(registration.sequence, '')

    def test_a_sequence_without_initials(self):
        registration = self.generated(include_sequence='on')

        self.assertRegex(registration.code_information, r'^\d+$')
        self.assertNotIn('_', registration.code_information)
        self.assertTrue(registration.sequence)

    def test_edited_initials_win_over_the_derived_ones(self):
        registration = self.generated(
            include_initials='on', initials='GEA', include_sequence='on'
        )

        self.assertRegex(registration.code_information, r'^GEA_\d+$')

    def test_neither_asks_for_a_segment(self):
        response = self.client.post(self.url, self.data())

        self.assertEqual(response.status_code, 200)
        self.assertFalse(CodeRegistrationModel.objects.exists())

    def test_a_sequence_is_only_reserved_when_asked_for(self):
        """
        Sin la casilla no se gasta un numero de la secuencia autonoma: cada
        uno que se reserva y no se imprime es un hueco en la serie.
        """
        from ..models import CodeSequenceModel

        self.generated(include_initials='on')

        self.assertFalse(CodeSequenceModel.objects.filter(
            counter__gt=0).exists())

    def test_the_payload_builder_composes_each_combination(self):
        both = build_code_payload(initials='ASE', sequence='00000042')
        initials = build_code_payload(initials='ASE')
        sequence = build_code_payload(sequence='00000042')

        self.assertEqual(both, 'ASE_00000042')
        self.assertEqual(initials, 'ASE')
        self.assertEqual(sequence, '00000042')

    def test_the_old_flag_still_means_both(self):
        """
        La API externa y `summary.py` siguen pasando `include_initials_sequence`:
        sin las dos nuevas equivale a las dos marcadas.
        """
        old = CodeOptions(include_initials_sequence=True)
        none = CodeOptions(include_initials_sequence=False)

        self.assertTrue(old.uses_initials and old.uses_sequence)
        self.assertFalse(none.uses_initials or none.uses_sequence)

    def test_the_new_flags_override_the_old_one(self):
        only_initials = CodeOptions(
            include_initials_sequence=True,
            include_initials=True, include_sequence=False,
        )
        only_sequence = CodeOptions(
            include_initials_sequence=False,
            include_initials=False, include_sequence=True,
        )

        self.assertTrue(only_initials.uses_initials)
        self.assertFalse(only_initials.uses_sequence)
        self.assertFalse(only_sequence.uses_initials)
        self.assertTrue(only_sequence.uses_sequence)

    def test_a_certified_document_composes_them_separately_too(self):
        """El mismo formato por el camino de certificar, no solo el suelto."""
        response = self.certify(include_initials='on')

        self.assertEqual(response.status_code, 302)

        code = CodeRegistrationModel.objects.get().code_information
        self.assertNotRegex(code, r'ASE_\d')
        self.assertIn('ASE', code.split(' '))


# ======================================================================
# Titulo por defecto y tipo de documento
# ======================================================================

class TestTheDefaultTitle(StepsTestCase):

    def test_the_short_file_name(self):
        self.assertEqual(short_file_name('Informe Final (v2).PDF'), 'informe-final-v2')
        self.assertEqual(short_file_name('Báñez & Hijos.pdf'), 'banez-hijos')
        self.assertEqual(short_file_name('C:\\mis docs\\Contrato.pdf'), 'contrato')
        self.assertEqual(short_file_name('sin_extension'), 'sin-extension')
        self.assertEqual(short_file_name(''), '')

    def test_the_short_file_name_is_cut(self):
        short = short_file_name('a' * 120 + '.pdf')

        self.assertEqual(len(short), 40)

    def test_the_default_title(self):
        self.assertEqual(
            default_document_title('AEGIS Edicion', 'Informe Final (v2).pdf'),
            'AEGIS EDICION-INFORME-FINAL-V2',
        )
        self.assertEqual(default_document_title('Solo ref', ''), 'SOLO REF')

    def test_an_empty_title_uses_reference_and_file_name(self):
        response = self.certify()

        self.assertEqual(response.status_code, 302)

        document = DocumentVerificationModel.objects.get()
        self.assertEqual(
            document.document_title,
            'AEGIS SPECIAL EDITION-INFORME-FINAL-V2',
        )

    def test_a_typed_title_is_kept(self):
        response = self.certify(document_title='Mi titulo')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            DocumentVerificationModel.objects.get().document_title,
            'MI TITULO',
        )

    def test_the_title_field_is_not_required(self):
        self.assertFalse(CodeGeneratorForm().fields['document_title'].required)


class TestTheCertificateType(StepsTestCase):

    def test_aegis_is_the_default(self):
        response = self.certify(certificate_type='')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            DocumentVerificationModel.objects.get().certificate_type,
            'ASSET_AEGIS',
        )

    def test_the_type_is_a_set_of_radio_buttons(self):
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertEqual(
            len(re.findall(r'type="radio"[^>]*name="certificate_type"', html)),
            2,
        )


# ======================================================================
# Emisor externo
# ======================================================================

class TestTheExternalIssuer(StepsTestCase):

    def setUp(self):
        super().setUp()
        self.issuer = ExternalIssuerModel.objects.create(
            slug='acme', name='Acme SAS')

    def test_a_generic_document_saves_the_issuer_slug(self):
        response = self.certify(
            certificate_type='GENERIC', external_issuer='acme')

        self.assertEqual(response.status_code, 302)

        document = DocumentVerificationModel.objects.get()
        self.assertEqual(document.certificate_type, 'GENERIC')
        self.assertEqual(document.external_issuer, 'acme')

    def test_without_an_issuer_nothing_is_saved(self):
        response = self.certify(certificate_type='GENERIC')

        self.assertEqual(response.status_code, 302)
        self.assertFalse(DocumentVerificationModel.objects.get().external_issuer)

    def test_an_aegis_certificate_cannot_carry_an_issuer(self):
        response = self.certify(
            certificate_type='ASSET_AEGIS', external_issuer='acme')

        self.assertEqual(response.status_code, 200)
        self.assertIn('external_issuer', response.context['form'].errors)
        self.assertFalse(DocumentVerificationModel.objects.exists())

    def test_an_inactive_issuer_is_not_offered_nor_accepted(self):
        self.issuer.is_active = False
        self.issuer.save()

        response = self.certify(
            certificate_type='GENERIC', external_issuer='acme')

        self.assertEqual(response.status_code, 200)
        self.assertIn('external_issuer', response.context['form'].errors)

    def test_an_unknown_issuer_is_rejected(self):
        response = self.certify(
            certificate_type='GENERIC', external_issuer='no-existe')

        self.assertEqual(response.status_code, 200)
        self.assertIn('external_issuer', response.context['form'].errors)

    def test_the_public_page_says_who_issued_it(self):
        self.certify(certificate_type='GENERIC', external_issuer='acme')

        document = DocumentVerificationModel.objects.get()

        from apps.project.specific.documents.certificates.views import \
            DocumentVerificationDetailView

        view = DocumentVerificationDetailView()
        view.object = document

        self.assertEqual(view._external_issuer_name(), 'Acme SAS')


# ======================================================================
# Alta de un emisor desde el generador
# ======================================================================

class TestCreatingAnIssuer(TestCase):

    def setUp(self):
        self.url = reverse('code_gen:issuer_create')
        self.permission = Permission.objects.get(
            codename='add_externalissuermodel')

        self.allowed = UserModel.objects.create_user(
            username='allowed', email='allowed@example.com',
            password=PASSWORD, is_staff=True,
        )
        self.allowed.user_permissions.add(self.permission)

        self.staff = UserModel.objects.create_user(
            username='plain-staff', email='plain-staff@example.com',
            password=PASSWORD, is_staff=True,
        )

        self.holder = UserModel.objects.create_user(
            username='holder', email='holder@example.com', password=PASSWORD,
        )
        self.holder.user_permissions.add(self.permission)

    def post(self, body=None, raw=None):
        return self.client.post(
            self.url,
            data=raw if raw is not None else json.dumps(body or {
                'name': 'Aliados SAS', 'slug': 'aliados',
                'kind': 'THIRD_PARTY', 'contact_email': 'hola@aliados.test',
            }),
            content_type='application/json',
        )

    def test_it_creates_the_issuer_without_a_key(self):
        self.client.force_login(self.allowed)

        response = self.post()

        self.assertEqual(response.status_code, 201)

        issuer = ExternalIssuerModel.objects.get(slug='aliados')
        self.assertEqual(issuer.name, 'Aliados SAS')
        self.assertEqual(issuer.kind, 'THIRD_PARTY')
        self.assertEqual(issuer.contact_email, 'hola@aliados.test')
        self.assertEqual(issuer.key_hash, '')
        self.assertFalse(issuer.has_key)
        self.assertFalse(issuer.check_key('lo-que-sea-que-se-intente'))

    def test_it_answers_with_what_the_dropdown_needs_and_no_secret(self):
        self.client.force_login(self.allowed)

        body = self.post().json()

        self.assertEqual(body['slug'], 'aliados')
        self.assertEqual(body['name'], 'Aliados SAS')
        self.assertIn('Aliados SAS', body['label'])

        text = json.dumps(body).lower()
        self.assertNotIn('key', text)
        self.assertNotIn('hash', text)

    def test_the_slug_must_be_unique(self):
        self.client.force_login(self.allowed)
        ExternalIssuerModel.objects.create(slug='aliados', name='Otra')

        response = self.post()

        self.assertEqual(response.status_code, 400)
        self.assertIn('slug', response.json()['errors'])
        self.assertEqual(ExternalIssuerModel.objects.filter(slug='aliados').count(), 1)

    def test_it_validates_like_the_admin(self):
        self.client.force_login(self.allowed)

        for body in (
            {'name': '', 'slug': 'x'},
            {'name': 'X', 'slug': 'con espacios'},
            {'name': 'X', 'slug': 'ok', 'kind': 'INVENTADO'},
            {'name': 'X', 'slug': 'ok', 'contact_email': 'no-es-correo'},
        ):
            response = self.post(body)

            self.assertEqual(response.status_code, 400, body)
            self.assertTrue(response.json()['errors'], body)

        self.assertFalse(ExternalIssuerModel.objects.filter(slug='ok').exists())

    def test_the_key_cannot_be_set_from_here(self):
        self.client.force_login(self.allowed)

        response = self.post({
            'name': 'Aliados SAS', 'slug': 'aliados',
            'key_hash': 'x' * 64, 'new_key': 'una-clave-larga-de-prueba',
            'uses_server_key': True,
        })

        self.assertEqual(response.status_code, 201)

        issuer = ExternalIssuerModel.objects.get(slug='aliados')
        self.assertEqual(issuer.key_hash, '')
        self.assertFalse(issuer.uses_server_key)

    def test_staff_without_the_permission_gets_a_404(self):
        self.client.force_login(self.staff)

        response = self.post()

        self.assertEqual(response.status_code, 404)
        self.assertFalse(ExternalIssuerModel.objects.filter(slug='aliados').exists())

    def test_a_holder_gets_a_404_even_with_the_permission(self):
        """El permiso solo no basta: es una herramienta del personal interno."""
        self.client.force_login(self.holder)

        self.assertEqual(self.post().status_code, 404)

    def test_an_anonymous_visitor_gets_a_404(self):
        self.assertEqual(self.post().status_code, 404)

    def test_a_404_does_not_say_what_was_missing(self):
        self.client.force_login(self.staff)

        denied = self.post()
        missing = self.client.get('/generate/code/issuers-que-no-existe/')

        self.assertEqual(denied.status_code, missing.status_code)

    def test_only_post(self):
        self.client.force_login(self.allowed)

        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_a_broken_body_is_a_400(self):
        self.client.force_login(self.allowed)

        self.assertEqual(self.post(raw='{no es json').status_code, 400)
        self.assertEqual(self.post(raw='[1, 2]').status_code, 400)

    def test_the_button_is_only_offered_to_who_can_use_it(self):
        page = reverse('code_gen:code_generate')
        create = 'data-create-url="%s"' % self.url

        self.client.force_login(self.allowed)
        self.assertIn(create, self.client.get(page).content.decode('utf-8'))

        self.client.force_login(self.staff)
        self.assertNotIn(create, self.client.get(page).content.decode('utf-8'))


# ======================================================================
# Busqueda de titulares
# ======================================================================

class TestHolderSearch(TestCase):

    def setUp(self):
        self.url = reverse('code_gen:holder_search')

        self.operator = UserModel.objects.create_user(
            username='ops-search', email='ops-search@example.com',
            password=PASSWORD, is_staff=True,
        )
        self.client.force_login(self.operator)

        for number in range(1, 46):
            UserModel.objects.create_user(
                username='titular%02d' % number,
                email='t%02d@example.com' % number,
                password=PASSWORD,
                first_name='Titular', last_name='Numero %d' % number,
            )

    def get(self, **params):
        return self.client.get(self.url, params)

    def test_the_results_are_paginated(self):
        first = self.get(q='titular').json()

        self.assertEqual(len(first['results']), 20)
        self.assertEqual(first['page'], 1)
        self.assertTrue(first['has_next'])
        self.assertEqual(first['total'], 45)
        self.assertEqual(first['num_pages'], 3)

        last = self.get(q='titular', page=3).json()

        self.assertEqual(len(last['results']), 5)
        self.assertFalse(last['has_next'])

    def test_the_pages_do_not_repeat_anyone(self):
        seen = []

        for page in (1, 2, 3):
            seen += [row['id'] for row in self.get(q='titular', page=page).json()['results']]

        self.assertEqual(len(seen), 45)
        self.assertEqual(len(set(seen)), 45)

    def test_it_searches_by_username_and_by_name(self):
        by_username = self.get(q='titular07').json()
        by_surname = self.get(q='Numero 12').json()

        self.assertEqual([r['label'] for r in by_username['results']],
                         ['Titular Numero 7 (titular07)'])
        self.assertEqual([r['label'] for r in by_surname['results']],
                         ['Titular Numero 12 (titular12)'])

    def test_the_search_is_not_case_sensitive(self):
        self.assertEqual(self.get(q='TITULAR07').json()['total'], 1)

    def test_an_empty_search_lists_the_first_page(self):
        body = self.get().json()

        self.assertTrue(body['results'])
        self.assertTrue(body['has_next'])

    def test_a_nonsense_page_does_not_break(self):
        self.assertEqual(self.get(q='titular', page='abc').status_code, 200)
        self.assertEqual(self.get(q='titular', page=999).json()['page'], 3)

    def test_inactive_accounts_are_not_offered(self):
        UserModel.objects.filter(username='titular07').update(is_active=False)

        self.assertEqual(self.get(q='titular07').json()['total'], 0)

    def test_it_does_not_hand_out_emails(self):
        text = json.dumps(self.get(q='titular').json())

        self.assertNotIn('@example.com', text)

    def test_a_holder_cannot_use_it(self):
        self.client.force_login(UserModel.objects.get(username='titular01'))

        self.assertEqual(self.get(q='titular').status_code, 403)

    def test_an_anonymous_visitor_cannot_use_it(self):
        self.client.logout()

        self.assertEqual(self.get(q='titular').status_code, 403)

    def test_only_get(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)


class TestHoldersAreNotDumpedIntoThePage(StepsTestCase):

    def setUp(self):
        super().setUp()

        for number in range(1, 31):
            UserModel.objects.create_user(
                username='cuenta%02d' % number,
                email='c%02d@example.com' % number, password=PASSWORD,
            )

    def test_the_page_does_not_list_the_accounts(self):
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertNotIn('cuenta05', html)
        self.assertIn('data-search-url="%s"' % reverse('code_gen:holder_search'), html)

    def test_the_chosen_ones_come_back_after_an_error(self):
        """Tras un error del servidor la lista doble sigue mostrando a quien se eligio."""
        chosen = UserModel.objects.get(username='cuenta05')

        response = self.client.post(self.url, self.data(
            generate_barcode='', generate_qr='', holders=[str(chosen.pk)],
        ))

        self.assertEqual(response.status_code, 200)

        html = response.content.decode('utf-8')
        self.assertIn('value="%s" selected' % chosen.pk, html)
        self.assertNotIn('cuenta06', html)

    def test_the_holders_are_saved(self):
        chosen = [
            UserModel.objects.get(username='cuenta05'),
            UserModel.objects.get(username='cuenta06'),
        ]

        payload = self.data(
            certify_document='on', include_nit='on', include_random_code='on',
            generate_qr='on', qr_content='VERIFICATION',
            holders=[str(user.pk) for user in chosen],
        )
        payload['source_file'] = an_upload()

        self.assertEqual(self.client.post(self.url, payload).status_code, 302)

        self.assertEqual(
            set(DocumentVerificationModel.objects.get().holders.all()),
            set(chosen),
        )


# ======================================================================
# La pantalla
# ======================================================================

class TestTheStepsPage(StepsTestCase):

    def html(self):
        return self.client.get(self.url).content.decode('utf-8')

    def test_the_five_steps_come_in_this_order(self):
        html = self.html()

        positions = [
            html.index('data-step="%s"' % key)
            for key in (
                'reference', 'information', 'codes', 'document', 'review',
            )
        ]

        self.assertEqual(positions, sorted(positions))

    def test_it_is_still_one_form_and_one_submit(self):
        html = self.html()

        self.assertEqual(html.count('<form method="post"'), 1)
        self.assertEqual(html.count('type="submit"'), 1)

    def test_the_indicator_and_the_buttons_start_hidden(self):
        """Sin JS no hay pasos que indicar: nacen ocultos y los muestra el JS."""
        html = self.html()

        self.assertRegex(html, r'<nav [^>]*data-stepper-nav hidden')
        self.assertRegex(html, r'<button [^>]*data-step-prev hidden')
        self.assertRegex(html, r'<button [^>]*data-step-next hidden')
        self.assertNotRegex(html, r'<button [^>]*data-step-submit[^>]*hidden')

    def test_every_step_has_a_title_the_focus_can_land_on(self):
        html = self.html()

        for key in ('reference', 'information', 'codes', 'document', 'review'):
            self.assertRegex(
                html,
                r'<h2 [^>]*id="stepTitle-%s" tabindex="-1" data-step-title' % key,
            )

    def test_the_stepper_script_is_loaded_once_and_last(self):
        html = self.html()

        self.assertEqual(html.count('code_generator_stepper.js'), 1)
        self.assertGreater(
            html.index('code_generator_stepper.js'),
            html.index('code_generator_certify.js'),
        )

    def test_the_custom_text_is_gone_from_identification(self):
        html = self.html()

        self.assertNotIn('custom_text_input', html)
        self.assertNotIn('id_custom_text_input', html)
        self.assertNotIn('name="include_initials_sequence"', html)

    def test_the_symbols_are_checkboxes_and_radio_buttons(self):
        html = self.html()

        for name in ('barcode_content', 'qr_content', 'qr_logo_mode', 'certificate_type'):
            self.assertIn('type="radio"', html)
            self.assertRegex(html, r'<input [^>]*type="radio"[^>]*name="%s"' % name)
            self.assertNotRegex(html, r'<select [^>]*name="%s"' % name)

        self.assertRegex(html, r'<input [^>]*type="checkbox"[^>]*name="generate_barcode"')
        self.assertRegex(html, r'<input [^>]*type="checkbox"[^>]*name="generate_qr"')

    def test_the_options_come_in_the_order_asked_for(self):
        html = self.html()

        qr = [
            html.index('name="qr_content" value="%s"' % v)
            for v in ('VERIFICATION', 'CUSTOM', 'CODE')
        ]
        self.assertEqual(qr, sorted(qr))

        logo = [
            html.index('name="qr_logo_mode" value="%s"' % v)
            for v in ('ISSUER', 'CUSTOM', 'DEFAULT', 'NONE')
        ]
        self.assertEqual(logo, sorted(logo))

    def test_the_conditional_fields_carry_what_the_js_needs(self):
        html = self.html()

        for marker in (
            'data-shown-when-radio="barcode_content=CUSTOM"',
            'data-shown-when-radio="qr_content=CUSTOM"',
            'data-shown-when-radio="qr_logo_mode=CUSTOM"',
            'data-shown-when-radio="qr_logo_mode=ISSUER"',
            'data-shown-when-radio="certificate_type=GENERIC"',
            'data-shown-when="#id_generate_barcode"',
            'data-shown-when="#id_generate_qr"',
        ):
            self.assertIn(marker, html)

    def test_the_preview_has_its_three_blocks(self):
        html = self.html()

        for marker in (
            'id="barcodePreviewImg"', 'id="barcodePreviewCaption"',
            'id="visibleTextPreview"', 'id="qrPreviewImg"',
        ):
            self.assertIn(marker, html)

        self.assertLess(html.index('id="barcodePreviewWrap"'),
                        html.index('id="visibleTextWrap"'))
        self.assertLess(html.index('id="visibleTextWrap"'),
                        html.index('id="qrPreviewWrap"'))

    def test_the_old_preview_note_is_gone(self):
        html = self.html()

        self.assertNotIn('A sample while the composed segments', html)
        self.assertNotIn('Una muestra mientras los segmentos', html)

    def test_the_file_can_be_removed(self):
        self.assertIn('id="clearSourceFile"', self.html())

    def test_the_layout_workspace_is_in_the_document_step(self):
        html = self.html()

        self.assertGreater(
            html.index('id="layoutWorkspace"'),
            html.index('id="stepTitle-document"'),
        )
        self.assertGreater(
            html.index('id="id_stamp_layout"'),
            html.index('id="stepTitle-document"'),
        )

    def test_a_server_error_marks_the_step_to_open(self):
        """
        Un fallo que no es de un campo --el texto compuesto sin segmentos--
        dice en que paso se explica, para que el JS abra ese y no el primero.
        """
        response = self.client.post(self.url, self.data())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['error_step'], 'codes')
        self.assertIn('data-error-step="codes"', response.content.decode('utf-8'))

    def test_the_symbols_error_belongs_to_a_field_so_its_step_opens(self):
        response = self.client.post(self.url, self.data(
            generate_barcode='', generate_qr=''))

        self.assertEqual(response.status_code, 200)
        self.assertIn('generate_barcode', response.context['form'].errors)

    def test_a_custom_logo_only_needs_an_image_when_there_is_a_qr(self):
        """Con el QR apagado el logo no se ve ni se usa: no se pide la imagen."""
        response = self.client.post(self.url, self.data(
            include_nit='on', generate_qr='', qr_logo_mode='CUSTOM'))

        self.assertEqual(response.status_code, 302)


class TestThePreviewSymbolsCanSkipTheText(StepsTestCase):
    """
    La tarjeta de vista previa pone el texto del codigo en HTML, legible, y
    pide las barras sin el texto diminuto que Code128 imprime debajo.
    """

    def natural_height(self, **params):
        response = self.client.get(reverse('code_gen:preview_symbols'), params)
        return response.json()['symbols']['BARCODE']['natural_height']

    def test_without_the_text_the_bars_are_shorter(self):
        with_text = self.natural_height(payload='HOLA-123')
        without = self.natural_height(payload='HOLA-123', text='0')

        self.assertLess(without, with_text)

    def test_stamping_still_gets_the_text(self):
        """El editor de disposiciones no manda `text`: dibuja lo que se estampa."""
        self.assertEqual(
            self.natural_height(payload='HOLA-123'),
            self.natural_height(payload='HOLA-123', text='1'),
        )


class TestTheStepsPageIsTranslated(StepsTestCase):
    """
    Una cadena nueva sin su entrada en el `.po` sale en ingles sin avisar: se
    comprueba que las de esta pantalla llegan en espanol, las del formulario
    (`code_gen`) y las de la plantilla (`templates`).
    """

    def test_the_new_strings_come_in_spanish(self):
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE='es')
        html = response.content.decode('utf-8')

        for text in (
            'Agregar código de barras (Code128)',    # forms.py
            'Agregar QR',
            'URL al documento público certificado',
            'Logo institucional GEA',
            'Iniciales de la referencia',
            'Secuencia automática',
            'Permitir varios identificadores únicos',
            'Certificar un documento',
            # El mensaje del JS: con `&quot;` dentro del `{% trans %}` su
            # msgid no era el del catalogo y salia en ingles.
            'marca «Permitir varios identificadores únicos»',
            'Información',                           # plantilla
            'Texto visible',
            'Pasos del formulario',
            'Buscar usuarios',
        ):
            self.assertIn(text, html)

    def test_the_server_errors_come_in_spanish(self):
        payload = self.data(
            include_sequence='on', include_random_code='on')

        response = self.client.post(
            self.url, payload, HTTP_ACCEPT_LANGUAGE='es')

        self.assertIn('hacen lo mismo', response.content.decode('utf-8'))
