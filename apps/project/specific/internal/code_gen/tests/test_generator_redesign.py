# apps/project/specific/internal/code_gen/tests/test_generator_redesign.py
"""
El rediseno de `/generate/code/`: pasos Referencia > Informacion > Codigos >
Documento > Disposicion; referencias y titulos en mayusculas; fechas;
logos del emisor; contadores y estado del formulario.

    manage.py test apps.project.specific.internal.code_gen.tests.test_generator_redesign \\
        --settings=app_core.settings_test
"""

import io
import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import translation
from PIL import Image

from apps.common.utils.normalize import normalize_title
from apps.project.common.users.models import UserModel
from apps.project.specific.documents.certificates.models import (
    MAX_ISSUER_LOGOS, AegisSummaryModel, DocumentVerificationModel,
    ExternalIssuerLogoModel, ExternalIssuerModel)

from ..constants import BARCODE_MAX_LENGTH
from ..forms import CodeGeneratorForm
from ..models import CodeRegistrationModel
from ..services.codes import add_one_year, default_document_title
from .test_generator_steps import (PASSWORD, StepsTestCase, a_pdf, an_upload)

STATIC_JS = Path(settings.BASE_DIR) / 'public' / 'staticfiles' / 'js'


def a_png(color=(200, 30, 30, 255), size=(40, 40)) -> bytes:
    buffer = io.BytesIO()
    Image.new('RGBA', size, color).save(buffer, 'PNG')
    return buffer.getvalue()


def a_logo_upload(color=(200, 30, 30, 255), name='logo.png'):
    return SimpleUploadedFile(name, a_png(color), content_type='image/png')


def make_issuer(slug='acme', name='ACME', **extra):
    return ExternalIssuerModel.objects.create(slug=slug, name=name, **extra)


def run_node(script: str):
    """Ejecuta JS con `node` y devuelve lo que imprime, ya como JSON."""
    node = shutil.which('node')

    if not node:
        raise unittest_skip('node is not installed')

    output = subprocess.run(
        [node, '-e', script], capture_output=True, text=True, timeout=60,
        check=True, cwd=str(STATIC_JS),
    ).stdout

    return json.loads(output)


def unittest_skip(reason):
    import unittest
    return unittest.SkipTest(reason)


# ======================================================================
# Los pasos
# ======================================================================

class TestTheFiveSteps(StepsTestCase):

    def html(self):
        return self.client.get(self.url).content.decode('utf-8')

    def test_the_steps_come_in_this_order_with_these_names(self):
        html = self.html()
        nav = html[html.index('data-stepper-nav'):html.index('</nav>', html.index('data-stepper-nav'))]

        keys = re.findall(r'data-step-item="(\w+)"', nav)
        labels = [
            re.sub(r'\s+', ' ', label).strip()
            for label in re.findall(
                r'gea-step__label">([^<]+)<', nav)
        ]

        self.assertEqual(
            keys, ['reference', 'information', 'codes', 'document', 'review'])
        self.assertEqual(
            labels,
            ['Reference', 'Information', 'Codes', 'Document', 'Layout'])

    def test_the_names_come_in_spanish(self):
        html = self.client.get(
            self.url, HTTP_ACCEPT_LANGUAGE='es').content.decode('utf-8')
        nav = html[html.index('data-stepper-nav'):html.index('</nav>', html.index('data-stepper-nav'))]

        labels = [
            label.strip()
            for label in re.findall(r'gea-step__label">([^<]+)<', nav)
        ]

        self.assertEqual(
            labels,
            ['Referencia', 'Información', 'Códigos', 'Documento', 'Disposición'])

    def test_information_comes_before_codes(self):
        """El emisor elegido en Informacion condiciona el logo del QR."""
        html = self.html()

        self.assertLess(
            html.index('id="id_external_issuer"'),
            html.index('id="issuerLogoBlock"'),
        )

    def test_the_information_fields_come_in_the_asked_order(self):
        html = self.html()
        order = [
            'name="certificate_type"', 'name="source_file"',
            'name="document_title"', 'name="issued_at"', 'name="expires_at"',
            'name="external_issuer"', 'id="holdersPicker"',
        ]
        positions = [html.index(marker) for marker in order]

        self.assertEqual(positions, sorted(positions))

    def test_the_review_step_holds_the_generate_button_and_edit_links(self):
        html = self.html()

        self.assertIn('id="reviewRoot"', html)
        self.assertIn('data-review-edit', open(
            STATIC_JS / 'code_generator_review.js', encoding='utf-8').read())
        self.assertEqual(html.count('type="submit"'), 1)

    def test_the_result_card_is_gone(self):
        html = self.html()

        self.assertNotIn('square-poll-horizontal', html)
        self.assertNotIn('After pressing Generate you land on', html)

    def test_the_history_link_opens_in_a_new_tab(self):
        html = self.html()
        links = re.findall(
            r'<a [^>]*href="%s"[^>]*>' % re.escape(
                reverse('code_gen:code_history')), html)

        # El del menu lateral abre en la misma pestana; el del formulario no.
        mine = [link for link in links if 'btn-outline-secondary' in link]

        self.assertEqual(len(mine), 1)
        self.assertIn('target="_blank"', mine[0])
        self.assertIn('rel="noopener noreferrer"', mine[0])

    def test_the_draft_notice_and_scripts_are_there(self):
        html = self.html()

        self.assertIn('id="draftNotice"', html)
        self.assertIn('id="draftDiscard"', html)
        self.assertIn('data-bound="0"', html)
        self.assertGreater(
            html.index('code_generator_draft.js'),
            html.index('code_generator_stepper.js'))

    def test_a_bound_form_says_so_so_the_draft_does_not_overwrite_it(self):
        response = self.client.post(self.url, self.data(
            generate_barcode='', generate_qr=''))

        self.assertIn('data-bound="1"', response.content.decode('utf-8'))

    def test_a_certification_failure_opens_the_information_step(self):
        from ..services.certification import CertificationError

        with mock.patch(
                'apps.project.specific.internal.code_gen.views.run_certification',
                side_effect=CertificationError('boom')):
            response = self.certify()

        self.assertEqual(response.context['error_step'], 'information')

    def test_the_positions_step_has_a_grid_a_9_3_split_and_collapsible_cards(self):
        html = self.html()
        workspace = html[html.index('id="layoutWorkspace"'):]

        self.assertIn('col-lg-9', workspace)
        self.assertIn('col-lg-3', workspace)
        self.assertIn('data-toggle-placement', workspace)
        self.assertIn('data-which-pages', workspace)
        self.assertIn('data-label-grid=', html)
        self.assertRegex(
            workspace, r'<i class="bi bi-plus-square me-1"></i>')

    def test_the_pages_selector_is_only_for_specific_pages(self):
        """«Que paginas» nace oculto y solo lo muestra el JS con NUMBERS."""
        html = self.html()

        self.assertRegex(
            html, r'<label [^>]*data-which-pages hidden>')


# ======================================================================
# Referencia y titulo en mayusculas
# ======================================================================

class TestUppercaseNormalization(StepsTestCase):

    def test_the_shared_function(self):
        self.assertEqual(normalize_title('  hola   mundo \t x '), 'HOLA MUNDO X')
        self.assertEqual(normalize_title(None), '')
        self.assertEqual(normalize_title('Informe'), 'INFORME')

    def test_it_cuts_what_uppercase_makes_longer(self):
        self.assertEqual(len(normalize_title('ß' * 60, max_length=100)), 100)

    def test_the_form_normalizes_the_reference(self):
        form = CodeGeneratorForm(data=self.data(
            reference='  aegis   special  edition  ', include_sequence='on'))

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['reference'], 'AEGIS SPECIAL EDITION')

    def test_the_form_normalizes_the_title(self):
        form = CodeGeneratorForm(data=self.data(
            include_sequence='on', document_title='  mi   titulo '))

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['document_title'], 'MI TITULO')

    def test_the_default_title_is_uppercase_too(self):
        self.assertEqual(
            default_document_title('  aegis  ed ', 'Informe Final (v2).pdf'),
            'AEGIS ED-INFORME-FINAL-V2')

    def test_a_generated_code_saves_the_reference_in_capitals(self):
        response = self.client.post(self.url, self.data(
            reference=' aegis   ed ', include_sequence='on'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            CodeRegistrationModel.objects.get().reference, 'AEGIS ED')

    def test_save_normalizes_a_document_title(self):
        document = DocumentVerificationModel(
            document_title='  informe   uno ', issued_at=date(2024, 1, 1))
        document.save()

        self.assertEqual(document.document_title, 'INFORME UNO')

    def test_save_normalizes_a_summary_title_and_a_registration(self):
        summary = AegisSummaryModel.objects.create(title=' bonos   1872 ')
        registration = CodeRegistrationModel.objects.create(
            reference=' ref   x ', code_information='A')

        self.assertEqual(summary.title, 'BONOS 1872')
        self.assertEqual(registration.reference, 'REF X')

    def test_the_form_and_the_model_agree(self):
        """Lo que valida el formulario es exactamente lo que guarda el modelo."""
        for raw in ('  a  b ', 'camión  rojo', 'ñandú', 'x\ty'):
            with self.subTest(raw=raw):
                document = DocumentVerificationModel(
                    document_title=raw, issued_at=date(2024, 1, 1))
                document.save()

                self.assertEqual(document.document_title, normalize_title(raw))

    def test_the_js_mirror_matches_python(self):
        cases = [
            '', '  ', 'a', '  hola   mundo  ', 'Camión rojo', 'ñandú  ÁÉÍ',
            'tab\tinside', 'mixed\n\nlines', 'ya EN MAYUSCULAS', 'straße',
            '  AEGIS   Special Edition ',
        ]
        script = (
            "const t=require('./code_generator_text.js');"
            "console.log(JSON.stringify(%s.map(c=>t.normalizeTitle(c))))"
            % json.dumps(cases)
        )

        self.assertEqual(
            run_node(script), [normalize_title(case) for case in cases])

    def test_the_js_default_title_matches_python(self):
        cases = [
            ('aegis  ed', 'Informe Final (v2).PDF'),
            ('Solo ref', ''),
            ('', 'sin_ref.pdf'),
            ('  x ', 'Báñez & Hijos.pdf'),
            ('ref', 'C:\\mis docs\\Contrato.pdf'),
            ('r', 'a' * 120 + '.pdf'),
        ]
        script = (
            "const t=require('./code_generator_text.js');"
            "console.log(JSON.stringify(%s.map(c=>t.defaultTitle(c[0],c[1]))))"
            % json.dumps(cases)
        )

        self.assertEqual(
            run_node(script),
            [default_document_title(*case) for case in cases])


# ======================================================================
# Fechas
# ======================================================================

class TestDates(StepsTestCase):

    def test_one_year_later(self):
        self.assertEqual(add_one_year(date(2024, 3, 15)), date(2025, 3, 15))
        self.assertEqual(add_one_year(date(2023, 12, 31)), date(2024, 12, 31))

    def test_leap_day_falls_on_the_28th(self):
        self.assertEqual(add_one_year(date(2024, 2, 29)), date(2025, 2, 28))

    def test_the_js_mirror_matches_python(self):
        days = [
            date(2024, 2, 29), date(2023, 2, 28), date(2023, 12, 31),
            date(2024, 1, 31), date(2020, 2, 29), date(2000, 2, 29),
            date(2099, 12, 31), date(2024, 3, 1),
        ]
        script = (
            "const t=require('./code_generator_text.js');"
            "console.log(JSON.stringify(%s.map(d=>t.addOneYear(d))))"
            % json.dumps([day.isoformat() for day in days])
        )

        self.assertEqual(
            run_node(script), [add_one_year(day).isoformat() for day in days])

    def test_the_labels_are_the_new_ones(self):
        form = CodeGeneratorForm()

        self.assertEqual(str(form.fields['issued_at'].label), 'Issue date')
        self.assertEqual(str(form.fields['expires_at'].label), 'Expiry date')

    def test_the_model_labels_did_not_change(self):
        """Cambiarlos pide una migracion: la etiqueta es del formulario."""
        field = DocumentVerificationModel._meta.get_field('issued_at')

        self.assertNotEqual(str(field.verbose_name), 'Issue date')

    def test_the_labels_come_in_spanish(self):
        html = self.client.get(
            self.url, HTTP_ACCEPT_LANGUAGE='es').content.decode('utf-8')

        self.assertIn('Fecha de emisión', html)
        self.assertIn('Fecha de vencimiento', html)

    def test_an_empty_expiry_means_it_does_not_expire(self):
        """Vaciar el vencimiento es «no vence»: el servidor no lo rellena."""
        response = self.certify(issued_at='2024-02-29', expires_at='')

        self.assertEqual(response.status_code, 302)

        document = DocumentVerificationModel.objects.get()
        self.assertEqual(document.issued_at, date(2024, 2, 29))
        self.assertIsNone(document.expires_at)
        self.assertFalse(document.is_expired)

    def test_both_dates_can_be_left_empty(self):
        response = self.certify(issued_at='', expires_at='')

        self.assertEqual(response.status_code, 302)

        document = DocumentVerificationModel.objects.get()
        self.assertIsNone(document.issued_at)
        self.assertIsNone(document.expires_at)

    def test_an_expiry_without_an_issue_date_is_kept(self):
        response = self.certify(issued_at='', expires_at='2030-06-15')

        self.assertEqual(response.status_code, 302)

        document = DocumentVerificationModel.objects.get()
        self.assertIsNone(document.issued_at)
        self.assertEqual(document.expires_at, date(2030, 6, 15))

    def test_the_public_page_hides_a_missing_issue_date(self):
        from django.template.loader import render_to_string

        document = DocumentVerificationModel(
            document_title='Sin fechas', public_code='ABC123')
        html = render_to_string(
            'dashboard/pages/certificates/documents/aegis_documents/'
            'certificate_detail.html', {'document': document})

        self.assertNotIn('Issued at:', html)
        self.assertNotIn('Expires at:', html)

    def test_a_custom_expiry_is_kept(self):
        response = self.certify(
            issued_at='2024-03-01', expires_at='2030-06-15')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            DocumentVerificationModel.objects.get().expires_at,
            date(2030, 6, 15))

    def test_an_expiry_before_the_issue_is_refused_on_its_own_field(self):
        response = self.certify(
            issued_at='2024-03-01', expires_at='2023-01-01')

        self.assertEqual(response.status_code, 200)
        self.assertIn('expires_at', response.context['form'].errors)

    def test_the_help_texts_that_were_removed_stay_out(self):
        """Decision del propietario (2026-12-08): sobraban."""
        # `override` devuelve el idioma al salir: la peticion en español lo
        # deja activo en el hilo y la prueba de etiquetas que viene detras
        # leeria «Fecha de emisión» en vez de «Issue date».
        with translation.override('es'):
            html = self.client.get(
                self.url, HTTP_ACCEPT_LANGUAGE='es').content.decode('utf-8')

        for text in (
            'Un año después de la fecha de emisión',
            'Si se deja vacío, se usa',
            'Incrusta los códigos en el PDF',
            'Se muestra en la página pública como',
            'Lo que hace distinto a cada código',
            'Al marcarla se rellenan a partir de la referencia',
            'Marca esto para usar a la vez la secuencia',
        ):
            with self.subTest(text=text):
                self.assertNotIn(text, html)

    def test_the_form_starts_with_both_dates_empty(self):
        """Decision del propietario (2026-12-08): nada de hoy y un anio."""
        html = self.client.get(self.url).content.decode('utf-8')

        for name in ('issued_at', 'expires_at'):
            with self.subTest(field=name):
                tag = re.search(
                    r'<input [^>]*name="%s"[^>]*>' % name, html).group(0)
                self.assertNotIn('value=', tag)

    def test_the_date_inputs_render_in_iso_so_the_browser_accepts_them(self):
        form = CodeGeneratorForm(initial={
            'issued_at': date(2026, 1, 2), 'expires_at': date(2027, 1, 2)})

        self.assertIn('value="2026-01-02"', str(form['issued_at']))
        self.assertIn('value="2027-01-02"', str(form['expires_at']))


# ======================================================================
# Logos del emisor: el modelo
# ======================================================================

class TestIssuerLogoModel(TestCase):

    def setUp(self):
        self.issuer = make_issuer()

    def add(self, color, default=False, issuer=None):
        return ExternalIssuerLogoModel.add_for_issuer(
            issuer or self.issuer, ContentFile(a_png(color), name='l.png'),
            make_default=default)

    def test_the_limit_is_three(self):
        for index in range(MAX_ISSUER_LOGOS):
            self.add((index * 40, 0, 0, 255))

        with self.assertRaises(ValidationError):
            self.add((250, 250, 0, 255))

        self.assertEqual(self.issuer.logos.count(), MAX_ISSUER_LOGOS)

    def test_the_limit_is_per_issuer(self):
        other = make_issuer('otro', 'Otro')

        for index in range(MAX_ISSUER_LOGOS):
            self.add((index * 40, 0, 0, 255))

        logo, created = self.add((9, 9, 9, 255), issuer=other)

        self.assertTrue(created)

    def test_a_direct_save_cannot_skip_the_limit(self):
        for index in range(MAX_ISSUER_LOGOS):
            self.add((index * 40, 0, 0, 255))

        extra = ExternalIssuerLogoModel(issuer=self.issuer)
        extra.image.save('x.png', ContentFile(a_png((1, 2, 3, 255))), save=False)

        with self.assertRaises(ValidationError):
            extra.save()

    def test_only_one_default_and_marking_one_unmarks_the_rest(self):
        first, _ = self.add((10, 0, 0, 255), default=True)
        second, _ = self.add((20, 0, 0, 255), default=True)
        third, _ = self.add((30, 0, 0, 255))

        first.refresh_from_db()
        second.refresh_from_db()

        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)
        self.assertEqual(self.issuer.logos.filter(is_default=True).count(), 1)

        third.mark_default()

        self.assertEqual(
            list(self.issuer.logos.filter(is_default=True)), [third])

    def test_the_default_of_one_issuer_does_not_touch_another(self):
        other = make_issuer('otro', 'Otro')
        mine, _ = self.add((10, 0, 0, 255), default=True)
        theirs, _ = self.add((20, 0, 0, 255), default=True, issuer=other)

        mine.refresh_from_db()

        self.assertTrue(mine.is_default)
        self.assertTrue(theirs.is_default)

    def test_the_default_is_the_logo_that_resolves(self):
        first, _ = self.add((10, 0, 0, 255), default=True)
        self.add((20, 0, 0, 255))

        self.assertEqual(self.issuer.resolved_qr_logo(), first)

    def test_without_a_default_the_last_uploaded_resolves(self):
        self.add((10, 0, 0, 255))
        last, _ = self.add((20, 0, 0, 255))

        self.assertEqual(self.issuer.resolved_qr_logo(), last)
        self.assertEqual(self.issuer.qr_logo_file().name, last.image.name)

    def test_without_logos_nothing_resolves(self):
        self.assertIsNone(self.issuer.resolved_qr_logo())
        self.assertIsNone(self.issuer.qr_logo_file())

    def test_an_inactive_logo_does_not_resolve(self):
        logo, _ = self.add((10, 0, 0, 255), default=True)
        logo.is_active = False
        logo.save()

        self.assertIsNone(self.issuer.resolved_qr_logo())

    def test_the_same_image_does_not_create_another_row(self):
        first, created = self.add((10, 0, 0, 255))
        again, created_again = self.add((10, 0, 0, 255))

        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(self.issuer.logos.count(), 1)

    def test_the_same_image_can_still_become_the_default(self):
        self.add((99, 0, 0, 255), default=True)
        first, _ = self.add((10, 0, 0, 255))
        again, _ = self.add((10, 0, 0, 255), default=True)

        again.refresh_from_db()

        self.assertTrue(again.is_default)
        self.assertEqual(self.issuer.logos.filter(is_default=True).count(), 1)

    def test_the_same_image_for_two_issuers_is_two_rows(self):
        other = make_issuer('otro', 'Otro')

        self.add((10, 0, 0, 255))
        _, created = self.add((10, 0, 0, 255), issuer=other)

        self.assertTrue(created)

    def test_the_admin_validation_also_refuses_a_duplicate(self):
        self.add((10, 0, 0, 255))

        duplicate = ExternalIssuerLogoModel(issuer=self.issuer)
        duplicate.image.save(
            'again.png', ContentFile(a_png((10, 0, 0, 255))), save=False)

        with self.assertRaises(ValidationError):
            duplicate.clean()


# ======================================================================
# Logos del emisor: el formulario y la certificacion
# ======================================================================

class TestIssuerLogoInTheForm(StepsTestCase):

    def setUp(self):
        super().setUp()
        self.issuer = make_issuer()
        self.red, _ = ExternalIssuerLogoModel.add_for_issuer(
            self.issuer, ContentFile(a_png((200, 0, 0, 255)), name='r.png'),
            make_default=True)
        self.blue, _ = ExternalIssuerLogoModel.add_for_issuer(
            self.issuer, ContentFile(a_png((0, 0, 200, 255)), name='b.png'))

    def issuer_certify(self, **overrides):
        defaults = dict(
            certificate_type='GENERIC',
            external_issuer=self.issuer.slug,
            qr_logo_mode='ISSUER',
            include_random_code='',
            include_sequence='on',
        )
        return self.certify(**{**defaults, **overrides})

    def logo_bytes_used(self):
        """Los bytes del logo que de verdad se pintaron en el QR."""
        calls = []
        real = __import__(
            'apps.project.specific.internal.code_gen.services.render',
            fromlist=['render_qr_png']).render_qr_png

        def spy(text, **kwargs):
            calls.append(kwargs)
            return real(text, **kwargs)

        return calls, spy

    def test_the_option_is_in_the_form_first(self):
        values = [value for value, _ in CodeGeneratorForm().fields[
            'qr_logo_mode'].choices]

        self.assertEqual(values, ['ISSUER', 'CUSTOM', 'DEFAULT', 'NONE'])

    def test_the_chosen_logo_is_the_one_in_the_qr(self):
        calls, spy = self.logo_bytes_used()

        with mock.patch(
                'apps.project.specific.internal.code_gen.services.'
                'certification.render_qr_png', side_effect=spy):
            response = self.issuer_certify(qr_logo_issuer_logo=str(self.blue.pk))

        self.assertEqual(response.status_code, 302, getattr(
            response, 'context', None) and response.context['form'].errors)
        self.blue.image.open('rb')
        blue_bytes = self.blue.image.read()
        self.blue.image.close()

        self.assertEqual(calls[0].get('logo_bytes'), blue_bytes)

    def test_without_a_pick_the_resolved_logo_is_used(self):
        calls, spy = self.logo_bytes_used()

        with mock.patch(
                'apps.project.specific.internal.code_gen.services.'
                'certification.render_qr_png', side_effect=spy):
            response = self.issuer_certify()

        self.assertEqual(response.status_code, 302)
        self.red.image.open('rb')
        red_bytes = self.red.image.read()
        self.red.image.close()

        self.assertEqual(calls[0].get('logo_bytes'), red_bytes)

    def test_the_choice_persists_in_the_registration(self):
        response = self.issuer_certify(qr_logo_issuer_logo=str(self.blue.pk))

        self.assertEqual(response.status_code, 302)

        registration = CodeRegistrationModel.objects.get()

        # Una imagen mas, apuntando al mismo fichero: no se duplica.
        self.assertEqual(registration.qr_logo_mode, 'CUSTOM')
        self.assertEqual(registration.qr_logo_image.name, self.blue.image.name)
        self.assertTrue(registration.qr_render_kwargs().get('logo_bytes'))

    def test_a_logo_of_another_issuer_is_refused(self):
        other = make_issuer('otro', 'Otro')
        foreign, _ = ExternalIssuerLogoModel.add_for_issuer(
            other, ContentFile(a_png((0, 200, 0, 255)), name='f.png'))

        response = self.issuer_certify(qr_logo_issuer_logo=str(foreign.pk))

        self.assertEqual(response.status_code, 200)
        self.assertIn('qr_logo_issuer_logo', response.context['form'].errors)
        self.assertFalse(DocumentVerificationModel.objects.exists())

    def test_a_made_up_logo_id_is_refused(self):
        response = self.issuer_certify(
            qr_logo_issuer_logo='00000000-0000-0000-0000-000000000000')

        self.assertEqual(response.status_code, 200)
        self.assertIn('qr_logo_issuer_logo', response.context['form'].errors)

    def test_the_option_needs_an_issuer(self):
        response = self.issuer_certify(external_issuer='')

        self.assertEqual(response.status_code, 200)
        self.assertIn('qr_logo_mode', response.context['form'].errors)

    def test_the_option_needs_the_generic_type(self):
        response = self.issuer_certify(certificate_type='ASSET_AEGIS')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            {'qr_logo_mode', 'external_issuer'}
            & set(response.context['form'].errors))

    def test_the_option_needs_certifying(self):
        response = self.client.post(self.url, self.data(
            include_sequence='on', generate_qr='on', qr_content='CODE',
            qr_logo_mode='ISSUER', external_issuer=self.issuer.slug,
            certificate_type='GENERIC'))

        self.assertEqual(response.status_code, 200)
        self.assertIn('qr_logo_mode', response.context['form'].errors)

    def test_an_issuer_without_logos_cannot_use_the_option(self):
        bare = make_issuer('desnudo', 'Desnudo')

        response = self.issuer_certify(external_issuer=bare.slug)

        self.assertEqual(response.status_code, 200)
        self.assertIn('qr_logo_issuer_logo', response.context['form'].errors)

    def test_the_other_logo_options_keep_working(self):
        for mode in ('DEFAULT', 'NONE'):
            with self.subTest(mode=mode):
                DocumentVerificationModel.objects.all().delete()
                CodeRegistrationModel.objects.all().delete()

                response = self.issuer_certify(qr_logo_mode=mode)

                self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    CodeRegistrationModel.objects.get().qr_logo_mode, mode)

    def test_a_logo_error_is_in_the_codes_step(self):
        response = self.issuer_certify(external_issuer='')
        html = response.content.decode('utf-8')
        codes = html[html.index('data-step="codes"'):html.index(
            'data-step="document"')]

        self.assertIn('invalid-feedback', codes)

    def test_the_page_carries_what_the_logo_script_needs(self):
        html = self.client.get(self.url).content.decode('utf-8')

        for marker in (
            'id="issuerLogoBlock"', 'id="issuerLogoOption"',
            'data-logos-url="', 'data-default-url="', 'data-max="3"',
            'id="id_qr_logo_issuer_logo"',
        ):
            self.assertIn(marker, html)

    def test_the_upload_controls_are_for_who_can_use_them(self):
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertNotIn('id="issuerLogoUpload"', html)

        self.operator.user_permissions.add(Permission.objects.get(
            codename='add_externalissuerlogomodel'))
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertIn('id="issuerLogoUpload"', html)
        self.assertIn('id="issuerLogoMakeDefault"', html)


# ======================================================================
# Logos del emisor: los endpoints
# ======================================================================

class TestIssuerLogoEndpoints(TestCase):

    def setUp(self):
        self.issuer = make_issuer()
        self.staff = UserModel.objects.create_user(
            username='logo-staff', email='logo-staff@example.com',
            password=PASSWORD, is_staff=True)
        self.writer = UserModel.objects.create_user(
            username='logo-writer', email='logo-writer@example.com',
            password=PASSWORD, is_staff=True)
        self.writer.user_permissions.add(Permission.objects.get(
            codename='add_externalissuerlogomodel'))
        self.editor = UserModel.objects.create_user(
            username='logo-editor', email='logo-editor@example.com',
            password=PASSWORD, is_staff=True)
        self.editor.user_permissions.add(Permission.objects.get(
            codename='change_externalissuermodel'))
        self.holder = UserModel.objects.create_user(
            username='logo-holder', email='logo-holder@example.com',
            password=PASSWORD)
        self.holder.user_permissions.add(Permission.objects.get(
            codename='add_externalissuerlogomodel'))

        self.list_url = reverse('code_gen:issuer_logos', args=[self.issuer.slug])

    def upload(self, user, file=None, **extra):
        self.client.force_login(user)
        return self.client.post(
            self.list_url, {'image': file or a_logo_upload(), **extra})

    def test_a_staff_member_can_list(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['logos'], [])
        self.assertEqual(response.json()['max'], 3)

    def test_the_list_says_which_one_would_be_used(self):
        first, _ = ExternalIssuerLogoModel.add_for_issuer(
            self.issuer, ContentFile(a_png((1, 0, 0, 255)), name='a.png'))
        last, _ = ExternalIssuerLogoModel.add_for_issuer(
            self.issuer, ContentFile(a_png((2, 0, 0, 255)), name='b.png'))
        self.client.force_login(self.staff)

        data = self.client.get(self.list_url).json()

        self.assertEqual(data['selected'], str(last.pk))
        self.assertEqual(
            [item['is_selected'] for item in data['logos']], [False, True])

    def test_an_unknown_or_inactive_issuer_is_a_404(self):
        self.client.force_login(self.staff)

        self.assertEqual(self.client.get(reverse(
            'code_gen:issuer_logos', args=['nada'])).status_code, 404)

        self.issuer.is_active = False
        self.issuer.save()

        self.assertEqual(self.client.get(self.list_url).status_code, 404)

    def test_with_the_add_permission_it_uploads(self):
        response = self.upload(self.writer)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.issuer.logos.count(), 1)
        self.assertTrue(response.json()['created'])

    def test_with_the_change_issuer_permission_it_uploads_too(self):
        self.assertEqual(self.upload(self.editor).status_code, 201)

    def test_without_either_permission_it_is_a_404(self):
        response = self.upload(self.staff)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.issuer.logos.count(), 0)

    def test_a_holder_gets_a_404_even_with_the_permission(self):
        self.assertEqual(self.upload(self.holder).status_code, 404)

    def test_an_anonymous_visitor_gets_a_404(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 404)
        self.assertEqual(
            self.client.post(self.list_url, {'image': a_logo_upload()}).status_code,
            404)

    def test_a_404_does_not_say_what_was_missing(self):
        denied = self.upload(self.staff)
        unknown = self.client.post(
            reverse('code_gen:issuer_logos', args=['nada']),
            {'image': a_logo_upload()})

        self.assertEqual(denied.status_code, unknown.status_code)
        self.assertEqual(denied.content, unknown.content)

    def test_a_file_that_is_not_an_image_is_refused(self):
        bogus = SimpleUploadedFile('x.png', b'not an image at all',
                                   content_type='image/png')

        response = self.upload(self.writer, bogus)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.issuer.logos.count(), 0)

    def test_a_missing_file_is_refused(self):
        self.client.force_login(self.writer)

        self.assertEqual(self.client.post(self.list_url, {}).status_code, 400)

    def test_a_heavy_image_is_refused(self):
        buffer = io.BytesIO()
        noise = Image.frombytes(
            'RGB', (700, 700), __import__('os').urandom(700 * 700 * 3))
        noise.save(buffer, 'PNG')
        self.assertGreater(len(buffer.getvalue()), 1024 * 1024)

        response = self.upload(
            self.writer,
            SimpleUploadedFile('big.png', buffer.getvalue(),
                               content_type='image/png'))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.issuer.logos.count(), 0)

    def test_the_fourth_logo_is_refused_with_a_message(self):
        for index in range(3):
            self.assertEqual(self.upload(
                self.writer, a_logo_upload((index * 50, 5, 5, 255))).status_code,
                201)

        response = self.upload(self.writer, a_logo_upload((250, 250, 5, 255)))

        self.assertEqual(response.status_code, 400)
        self.assertIn('3', response.json()['detail'])
        self.assertEqual(self.issuer.logos.count(), 3)

    def test_the_same_image_returns_the_existing_row(self):
        self.upload(self.writer, a_logo_upload((9, 9, 9, 255)))
        response = self.upload(self.writer, a_logo_upload((9, 9, 9, 255)))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['created'])
        self.assertEqual(self.issuer.logos.count(), 1)

    def test_a_duplicate_is_still_accepted_at_the_limit(self):
        for index in range(3):
            self.upload(self.writer, a_logo_upload((index * 50, 5, 5, 255)))

        response = self.upload(self.writer, a_logo_upload((0, 5, 5, 255)))

        self.assertEqual(response.status_code, 200)

    def test_make_default_on_upload(self):
        first = self.upload(self.writer, a_logo_upload((1, 1, 1, 255)),
                            make_default='1').json()
        second = self.upload(self.writer, a_logo_upload((2, 2, 2, 255)),
                             make_default='1').json()

        self.assertEqual(self.issuer.logos.filter(is_default=True).count(), 1)
        self.assertEqual(
            str(self.issuer.logos.get(is_default=True).pk), second['uploaded'])
        self.assertNotEqual(first['uploaded'], second['uploaded'])

    def default_url(self, logo, slug=None):
        return reverse(
            'code_gen:issuer_logo_default',
            args=[slug or self.issuer.slug, logo.pk])

    def test_marking_a_default(self):
        first, _ = ExternalIssuerLogoModel.add_for_issuer(
            self.issuer, ContentFile(a_png((1, 0, 0, 255)), name='a.png'),
            make_default=True)
        second, _ = ExternalIssuerLogoModel.add_for_issuer(
            self.issuer, ContentFile(a_png((2, 0, 0, 255)), name='b.png'))
        self.client.force_login(self.writer)

        response = self.client.post(self.default_url(second))

        self.assertEqual(response.status_code, 200)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_marking_a_default_needs_the_permission(self):
        logo, _ = ExternalIssuerLogoModel.add_for_issuer(
            self.issuer, ContentFile(a_png(), name='a.png'))
        self.client.force_login(self.staff)

        self.assertEqual(self.client.post(self.default_url(logo)).status_code, 404)
        logo.refresh_from_db()
        self.assertFalse(logo.is_default)

    def test_a_logo_cannot_be_marked_through_another_issuer(self):
        other = make_issuer('otro', 'Otro')
        foreign, _ = ExternalIssuerLogoModel.add_for_issuer(
            other, ContentFile(a_png(), name='a.png'))
        self.client.force_login(self.writer)

        response = self.client.post(self.default_url(foreign))

        self.assertEqual(response.status_code, 404)

    def test_only_get_and_post(self):
        self.client.force_login(self.writer)

        self.assertEqual(self.client.put(self.list_url).status_code, 405)


class TestPreviewWithALogo(StepsTestCase):

    def setUp(self):
        super().setUp()
        self.issuer = make_issuer()
        self.logo, _ = ExternalIssuerLogoModel.add_for_issuer(
            self.issuer, ContentFile(a_png((0, 160, 0, 255), (64, 64)),
                                     name='g.png'))
        self.symbols_url = reverse('code_gen:preview_symbols')

    def qr(self, **params):
        response = self.client.get(self.symbols_url, params)
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()['symbols']['QR']['src']

    def test_each_logo_draws_a_different_qr(self):
        gea = self.qr(logo='gea')
        none = self.qr(logo='none')
        issuer = self.qr(logo=str(self.logo.pk))

        self.assertEqual(len({gea, none, issuer}), 3)

    def test_the_default_is_the_gea_logo(self):
        self.assertEqual(self.qr(), self.qr(logo='gea'))

    def test_the_server_draws_the_logo_with_the_real_renderer(self):
        from ..services import samples

        with mock.patch.object(
                samples, 'render_qr_png',
                wraps=samples.render_qr_png) as render:
            self.qr(logo=str(self.logo.pk))

        self.logo.image.open('rb')
        expected = self.logo.image.read()
        self.logo.image.close()

        with_logo = [
            call for call in render.call_args_list
            if call.kwargs.get('logo_bytes') == expected
        ]

        self.assertTrue(with_logo)
        self.assertIsNone(with_logo[0].kwargs.get('logo_static_path'))

    def test_none_turns_the_logo_off(self):
        from ..services import samples

        with mock.patch.object(
                samples, 'render_qr_png',
                wraps=samples.render_qr_png) as render:
            self.qr(logo='none')

        self.assertTrue(any(
            'logo_static_path' in call.kwargs
            and call.kwargs['logo_static_path'] is None
            for call in render.call_args_list))

    def test_an_unknown_logo_is_a_404(self):
        for value in ('00000000-0000-0000-0000-000000000000', 'nonsense'):
            with self.subTest(value=value):
                response = self.client.get(self.symbols_url, {'logo': value})

                self.assertEqual(response.status_code, 404)

    def test_the_payload_still_decides_what_the_qr_says(self):
        one = self.qr(logo='none', qr_payload='https://a.example/x')
        two = self.qr(logo='none', qr_payload='https://b.example/y')

        self.assertNotEqual(one, two)

    def test_a_holder_cannot_use_it(self):
        holder = UserModel.objects.create_user(
            username='prev-holder', email='prev-holder@example.com',
            password=PASSWORD)
        self.client.force_login(holder)

        response = self.client.get(self.symbols_url, {'logo': 'none'})

        self.assertEqual(response.status_code, 403)


# ======================================================================
# Contador, contenido del QR y estado de la pantalla
# ======================================================================

class TestTheCounterAndTheQrPreview(StepsTestCase):

    def html(self):
        return self.client.get(self.url).content.decode('utf-8')

    def test_the_real_limits_travel_to_the_page(self):
        from ..constants import BARCODE_RECOMMENDED_MAX_LENGTH

        html = self.html()

        self.assertIn('data-barcode-max="%d"' % BARCODE_MAX_LENGTH, html)
        self.assertIn(
            'data-barcode-recommended="%d"' % BARCODE_RECOMMENDED_MAX_LENGTH,
            html)

    def test_the_limit_is_the_one_the_server_enforces(self):
        """El contador dice 80; el servidor tambien."""
        too_long = 'A' * (BARCODE_MAX_LENGTH + 1)

        response = self.client.post(self.url, self.data(
            barcode_content='CUSTOM', barcode_custom_value=too_long,
            generate_qr=''))

        self.assertEqual(response.status_code, 200)
        self.assertIn('barcode_custom_value', response.context['form'].errors)

    def test_the_sequence_and_the_date_have_their_final_length(self):
        from ..constants import SEQUENCE_PAD

        html = self.html()

        self.assertIn('data-sequence-pad="%d"' % SEQUENCE_PAD, html)

    def test_the_verification_url_template_comes_from_the_public_base(self):
        with override_settings(PUBLIC_BASE_URL='https://example.test'):
            html = self.html()

        match = re.search(r'data-verification-url="([^"]+)"', html)

        self.assertTrue(match.group(1).startswith('https://example.test/'))
        self.assertIn('{id}', match.group(1))

    def test_the_preview_has_the_counter_the_qr_content_and_the_segments(self):
        html = self.html()

        for marker in (
            'id="visibleTextCount"', 'id="visibleTextNote"',
            'id="qrContentText"', 'id="qrSegmentsList"',
            'id="qrLogoOverlay"', 'id="qrLogoLabel"',
        ):
            self.assertIn(marker, html)

    def test_the_three_identifiers_are_marked_with_a_state(self):
        html = self.html()

        for key in ('sequence', 'random', 'hash'):
            self.assertIn('data-identifier="%s"' % key, html)

        self.assertEqual(html.count('data-identifier-state'), 3)

    def test_the_identifiers_come_before_the_symbols(self):
        html = self.html()

        self.assertLess(
            html.index('id="identifiersCard"'), html.index('id="symbolsCard"'))


class TestTheHoldersPicker(StepsTestCase):

    def test_the_search_is_above_both_columns(self):
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertLess(
            html.index('id="holdersSearch"'), html.index('id="holdersResults"'))
        self.assertLess(
            html.index('id="holdersSearch"'), html.index('id="holdersSelected"'))

    def test_both_lists_have_the_same_fixed_height(self):
        css = (Path(settings.BASE_DIR) / 'public' / 'staticfiles' / 'css'
               / 'code_generator_steps.css').read_text(encoding='utf-8')
        rule = re.search(r'\.gea-picker__list\s*\{([^}]*)\}', css).group(1)

        self.assertRegex(rule, r'\bheight:\s*14rem')
        self.assertNotIn('max-height', rule)
        self.assertIn('overflow-y: auto', rule)
        self.assertNotRegex(css, r'\.gea-picker__list:empty')

    def test_the_selected_list_has_its_own_no_match_message(self):
        html = self.client.get(self.url).content.decode('utf-8')

        self.assertIn('data-msg-none-match=', html)


# ======================================================================
# Migraciones: lo ya guardado sigue valiendo
# ======================================================================

class MigrationTestCase(TransactionTestCase):
    """Lleva la base a una migracion, deja crear filas y avanza a otra."""

    migrate_from = None
    migrate_to = None
    app = 'certificates'

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())


class TestTheQrLogoMigration(MigrationTestCase):

    def test_an_issuers_old_logo_becomes_its_default_logo_without_copying_it(self):
        old = self.migrate([('certificates', '0013_external_issuer_logo')])

        Issuer = old.get_model('certificates', 'ExternalIssuerModel')
        issuer = Issuer.objects.create(
            slug='viejo', name='Viejo', qr_logo='code_gen/issuers/viejo.png')
        bare = Issuer.objects.create(slug='sin', name='Sin logo')
        issuer_pk, bare_pk = issuer.pk, bare.pk

        new = self.migrate([('certificates', '0015_remove_externalissuer_qr_logo')])

        Logo = new.get_model('certificates', 'ExternalIssuerLogoModel')
        logos = Logo.objects.filter(issuer_id=issuer_pk)

        self.assertEqual(logos.count(), 1)
        self.assertEqual(logos.get().image.name, 'code_gen/issuers/viejo.png')
        self.assertTrue(logos.get().is_default)
        self.assertFalse(Logo.objects.filter(issuer_id=bare_pk).exists())

    def test_the_old_field_is_gone_afterwards(self):
        self.migrate([('certificates', '0015_remove_externalissuer_qr_logo')])

        self.assertNotIn(
            'qr_logo',
            [field.name for field in ExternalIssuerModel._meta.get_fields()])

    def test_the_migration_is_reversible(self):
        self.migrate([('certificates', '0015_remove_externalissuer_qr_logo')])
        current = ExternalIssuerModel.objects.create(slug='nuevo', name='Nuevo')
        ExternalIssuerLogoModel.objects.create(
            issuer=current, image='code_gen/issuers/n.png', is_default=True)

        old = self.migrate([('certificates', '0013_external_issuer_logo')])

        Issuer = old.get_model('certificates', 'ExternalIssuerModel')
        self.assertEqual(
            Issuer.objects.get(slug='nuevo').qr_logo.name,
            'code_gen/issuers/n.png')


class TestTheUppercaseMigration(MigrationTestCase):

    def test_existing_titles_and_references_go_to_capitals(self):
        old = self.migrate([
            ('certificates', '0015_remove_externalissuer_qr_logo'),
            ('code_gen', '0008_coderegistrationmodel_qr_logo_image_and_more'),
        ])

        Document = old.get_model('certificates', 'DocumentVerificationModel')
        Summary = old.get_model('certificates', 'AegisSummaryModel')
        Registration = old.get_model('code_gen', 'CodeRegistrationModel')

        doc = Document.objects.create(
            document_title='informe  viejo', issued_at=date(2024, 1, 1))
        done = Document.objects.create(
            document_title='YA ESTA', issued_at=date(2024, 1, 1))
        summary = Summary.objects.create(title='bonos 1872')
        registration = Registration.objects.create(
            reference='ref antigua', code_information='X')

        new = self.migrate([
            ('certificates', '0016_uppercase_titles'),
            ('code_gen', '0009_uppercase_references'),
        ])

        Document = new.get_model('certificates', 'DocumentVerificationModel')
        self.assertEqual(
            Document.objects.get(pk=doc.pk).document_title, 'INFORME VIEJO')
        self.assertEqual(
            Document.objects.get(pk=done.pk).document_title, 'YA ESTA')
        self.assertEqual(
            new.get_model('certificates', 'AegisSummaryModel')
            .objects.get(pk=summary.pk).title, 'BONOS 1872')
        self.assertEqual(
            new.get_model('code_gen', 'CodeRegistrationModel')
            .objects.get(pk=registration.pk).reference, 'REF ANTIGUA')

    def test_it_goes_in_batches_and_handles_many_rows(self):
        old = self.migrate([('certificates', '0015_remove_externalissuer_qr_logo')])
        Document = old.get_model('certificates', 'DocumentVerificationModel')

        Document.objects.bulk_create([
            Document(document_title='titulo %d' % index,
                     issued_at=date(2024, 1, 1))
            for index in range(1205)
        ])

        new = self.migrate([('certificates', '0016_uppercase_titles')])
        Document = new.get_model('certificates', 'DocumentVerificationModel')

        self.assertEqual(
            Document.objects.filter(document_title__startswith='TITULO ').count(),
            1205)
        # `startswith` no distingue mayusculas en SQLite: se mira el texto.
        self.assertFalse([
            title for title in Document.objects.values_list(
                'document_title', flat=True) if title != title.upper()
        ])

    def test_two_rows_that_differ_only_in_case_do_not_clash(self):
        """Ninguno de los campos es unico: no hay a que chocar."""
        old = self.migrate([('certificates', '0015_remove_externalissuer_qr_logo')])
        Document = old.get_model('certificates', 'DocumentVerificationModel')

        Document.objects.create(
            document_title='mismo', issued_at=date(2024, 1, 1))
        Document.objects.create(
            document_title='MISMO', issued_at=date(2024, 1, 1))

        new = self.migrate([('certificates', '0016_uppercase_titles')])
        Document = new.get_model('certificates', 'DocumentVerificationModel')

        self.assertEqual(
            Document.objects.filter(document_title='MISMO').count(), 2)

    def test_it_is_reversible(self):
        self.migrate([('certificates', '0016_uppercase_titles')])
        old = self.migrate([('certificates', '0015_remove_externalissuer_qr_logo')])

        self.assertTrue(old.get_model('certificates', 'DocumentVerificationModel'))


class TestACertifiedDocumentStillVerifiesAfterTheMigration(TestCase):
    """
    El titulo no esta dentro de nada que este sellado ni hasheado: el registro
    se construye al pedirlo, las huellas son de los archivos y el master hash de
    los codigos de los miembros. Pasar el titulo a mayusculas cambia solo la
    columna, y lo ya emitido sigue comprobandose igual.
    """

    def certify_with_an_old_lowercase_title(self):
        from ..services.certification import certify_document

        document = DocumentVerificationModel(
            document_title='informe viejo', issued_at=date(2024, 1, 1))
        document.source_file = SimpleUploadedFile(
            'informe.pdf', a_pdf(), content_type='application/pdf')
        document.save()

        certify_document(document)
        document.refresh_from_db()

        # Como estaba antes de este cambio: el titulo en minusculas, escrito
        # sin pasar por `save()` (que ya lo normaliza).
        DocumentVerificationModel.objects.filter(pk=document.pk).update(
            document_title='informe viejo')
        document.refresh_from_db()
        return document

    def run_migration(self):
        import importlib

        from django.apps import apps as real_apps

        module = importlib.import_module(
            'apps.project.specific.documents.certificates.migrations.'
            '0016_uppercase_titles')
        module.forwards(real_apps, None)

    def test_the_stored_record_still_verifies(self):
        from ..services.record import record_json, verify_record

        document = self.certify_with_an_old_lowercase_title()
        issued_before = record_json(document)

        self.assertTrue(verify_record(json.loads(issued_before)))

        self.run_migration()
        document.refresh_from_db()

        self.assertEqual(document.document_title, 'INFORME VIEJO')
        # El que ya se entrego conserva su texto y su sello.
        self.assertIn('informe viejo', issued_before)
        self.assertTrue(verify_record(json.loads(issued_before)))
        # El que se emita ahora lleva el titulo nuevo y su propio sello.
        self.assertTrue(verify_record(json.loads(record_json(document))))

    def test_the_fingerprints_do_not_move(self):
        document = self.certify_with_an_old_lowercase_title()
        before = (
            document.source_hash, document.document_hash,
            document.public_copy_hash, document.source_content_hash,
            document.certified_content_hash,
            document.public_copy_content_hash, document.code_payload,
            document.qr_payload, document.watermark_token,
        )

        self.run_migration()
        document.refresh_from_db()

        after = (
            document.source_hash, document.document_hash,
            document.public_copy_hash, document.source_content_hash,
            document.certified_content_hash,
            document.public_copy_content_hash, document.code_payload,
            document.qr_payload, document.watermark_token,
        )

        self.assertEqual(before, after)

    def test_the_file_is_still_recognised_as_the_certified_one(self):
        from apps.project.specific.documents.certificates.verification import (
            MATCH_EXACT, identify_uploaded_document)

        document = self.certify_with_an_old_lowercase_title()
        document.document_file.open('rb')
        content = document.document_file.read()
        document.document_file.close()

        self.run_migration()

        match = identify_uploaded_document(content)

        self.assertIsNotNone(match)
        self.assertTrue(match.is_valid)
        self.assertEqual(match.document.pk, document.pk)
        self.assertEqual(match.match_level, MATCH_EXACT)
