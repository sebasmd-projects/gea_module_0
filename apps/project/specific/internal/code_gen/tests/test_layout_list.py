# apps/project/specific/internal/code_gen/tests/test_layout_list.py
"""
El listado de disposiciones de estampado: cuanto se usa cada una y eliminarla.

Eliminar es **desactivar**, no borrar: `DocumentVerificationModel.stamp_layout`
tiene `on_delete=SET_NULL`, asi que un `DELETE` de verdad dejaria a cada
documento sin saber en que posiciones se estamparon sus codigos.

    manage.py test apps.project.specific.internal.code_gen.tests.test_layout_list \\
        --settings=app_core.settings_test
"""

from datetime import date

from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from apps.project.common.users.models import UserModel
from apps.project.specific.documents.certificates.models import (
    CertificationStatusChoices, DocumentVerificationModel)

from ..models import StampLayoutModel

PASSWORD = 'pw-for-tests-123'


class LayoutListTestCase(TestCase):

    def setUp(self):
        self.operator = UserModel.objects.create_user(
            username='ops', email='ops@example.com', password=PASSWORD,
            is_staff=True,
        )
        self.layout = StampLayoutModel.objects.create(name='Esquina inferior')

    def a_document(self, title, *, layout, active=True):
        return DocumentVerificationModel.objects.create(
            document_title=title,
            issued_at=date(2026, 1, 15),
            certification_status=CertificationStatusChoices.CERTIFIED,
            document_hash=f'{abs(hash(title)):064x}'[:64],
            code_payload=f'GEA-{title[:10]}',
            stamp_layout=layout,
            is_active=active,
        )

    def delete(self, layout):
        return self.client.post(reverse('code_gen:layout_delete', args=[layout.pk]))


class UsageCountTests(LayoutListTestCase):

    def test_in_use_counts_active_documents_and_used_counts_all(self):
        self.a_document('Uno', layout=self.layout)
        self.a_document('Dos', layout=self.layout)
        self.a_document('Retirado', layout=self.layout, active=False)
        self.client.force_login(self.operator)

        response = self.client.get(reverse('code_gen:layout_list'))

        listed = {layout.pk: layout for layout in response.context['layouts']}
        self.assertEqual(listed[self.layout.pk].in_use, 2)
        self.assertEqual(listed[self.layout.pk].times_used, 3)
        self.assertContains(response, 'In use by 2 documents')
        self.assertContains(response, 'Used 3 times')

    def test_a_layout_never_used_says_zero(self):
        self.client.force_login(self.operator)

        response = self.client.get(reverse('code_gen:layout_list'))

        self.assertContains(response, 'In use by 0 documents')
        self.assertContains(response, 'Used 0 times')


class DeleteTests(LayoutListTestCase):

    def test_deleting_deactivates_and_hides_it_from_the_list(self):
        self.client.force_login(self.operator)

        response = self.delete(self.layout)

        self.assertRedirects(response, reverse('code_gen:layout_list'))
        self.layout.refresh_from_db()
        self.assertFalse(self.layout.is_active)
        listing = self.client.get(reverse('code_gen:layout_list'))
        self.assertNotIn(self.layout, list(listing.context['layouts']))

    def test_documents_keep_the_layout_they_were_stamped_with(self):
        """El motivo de no borrar: con SET_NULL se perderia la referencia."""
        document = self.a_document('Uno', layout=self.layout)
        self.client.force_login(self.operator)

        self.delete(self.layout)

        self.assertTrue(StampLayoutModel.objects.filter(pk=self.layout.pk).exists())
        document.refresh_from_db()
        self.assertEqual(document.stamp_layout_id, self.layout.pk)

    def test_deleting_the_default_unsets_it_and_warns(self):
        self.layout.is_default = True
        self.layout.save()
        self.client.force_login(self.operator)

        response = self.delete(self.layout)

        self.layout.refresh_from_db()
        self.assertFalse(self.layout.is_default)
        self.assertIsNone(StampLayoutModel.get_default())
        texts = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any('default layout' in text for text in texts), texts)

    def test_the_button_is_on_each_card(self):
        self.client.force_login(self.operator)

        response = self.client.get(reverse('code_gen:layout_list'))

        self.assertContains(
            response,
            'action="%s"' % reverse('code_gen:layout_delete', args=[self.layout.pk]),
        )

    def test_get_does_not_delete(self):
        self.client.force_login(self.operator)

        response = self.client.get(
            reverse('code_gen:layout_delete', args=[self.layout.pk]))

        self.assertEqual(response.status_code, 405)
        self.layout.refresh_from_db()
        self.assertTrue(self.layout.is_active)

    def test_someone_who_is_not_staff_cannot_delete(self):
        client_user = UserModel.objects.create_user(
            username='cliente', email='cliente@example.com', password=PASSWORD,
        )
        self.client.force_login(client_user)

        response = self.delete(self.layout)

        self.assertIn(response.status_code, (403, 404))
        self.layout.refresh_from_db()
        self.assertTrue(self.layout.is_active)

    def test_an_already_deleted_layout_is_404(self):
        self.layout.is_active = False
        self.layout.save()
        self.client.force_login(self.operator)

        response = self.delete(self.layout)

        self.assertEqual(response.status_code, 404)
