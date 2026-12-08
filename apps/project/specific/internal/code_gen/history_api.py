# apps/project/specific/internal/code_gen/history_api.py
"""
El endpoint JSON de la lista del historial de codigos.

Es lo que `datatables_init.js` llama desde `<table data-dt-ajax>`: buscar,
ordenar y paginar en el servidor, porque el historial crece sin tope y
entregarlo entero no escala (`apps/common/utils/datatables.py`).

Permisos: los de la pagina (`HistoryAccessMixin`), no unos propios. Quien no
puede abrir el historial recibe lo mismo aqui que alli.

**El recorte del titular se aplica al queryset antes de pasarlo a
`datatables_response`**, igual que en el resto del historial
(`access.visible_registrations`, invariantes 7, 20 y 33): buscar y contar
sobre filas que esa persona no puede ver ya es contestarle sobre ellas. Los
filtros (`history.apply_filters`) van **despues** del recorte, asi que ninguno
puede ensanchar lo que ve.

Las columnas dependen del papel: la de titulares es solo del operador, y como
DataTables ordena por **indice**, la lista de columnas del servidor tiene que
coincidir con las `<th>` que pinta la plantilla para ese papel.
"""

from django.utils.html import format_html, format_html_join
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View

from apps.common.utils.datatables import Column, datatables_response

from .access import is_operator, visible_registrations
from .history import annotate_flat, apply_filters, search_condition
from .models import CodeRegistrationModel
from .views import HistoryAccessMixin

def _description(registration):
    """
    Recortada a la vista (CSS), nunca en el dato: el texto entero va en `title`
    y, en pantallas estrechas, en la fila expandida de Responsive.
    """
    text = (registration.description or '').strip()

    if not text:
        return ''

    return format_html(
        '<span class="d-inline-block text-truncate align-bottom" '
        'style="max-width:14rem" title="{}">{}</span>',
        text, text,
    )


def _date(registration):
    return format_html(
        '<time datetime="{}">{}</time>',
        registration.created.isoformat(),
        registration.created.strftime('%d/%m/%Y %H:%M'),
    )


def _actions(registration):
    return format_html(
        '<a class="btn btn-outline-primary btn-sm" href="{}" '
        'target="_blank" rel="noopener">{}</a>',
        reverse('code_gen:code_detail', args=[registration.pk]),
        _('View'),
    )


class HistoryDataView(HistoryAccessMixin, View):

    def get(self, request, *args, **kwargs):
        operator = is_operator(request.user)

        queryset = (
            CodeRegistrationModel.objects
            .select_related('document')
            .prefetch_related('document__holders')
        )
        # Primero el recorte; los filtros van DESPUES (`refine`), asi que
        # ninguno puede ensanchar lo que se ve ni mover `recordsTotal`.
        queryset = visible_registrations(queryset, request.user)

        flat = {}

        def prepare(page):
            # Dos consultas para toda la pagina, no dos por fila. Es la misma
            # pregunta que hace el arbol (`history._summary_lookups`).
            flat.update(
                (row.registration.pk, row) for row in annotate_flat(page))

        def summaries(registration):
            return format_html_join(
                ' ', '<span class="badge bg-info text-dark">{}</span>',
                ((label,) for label in flat[registration.pk].labels),
            )

        def type_label(registration):
            document = registration.document
            return document.get_certificate_type_display() if document else ''

        def holders(registration):
            document = registration.document
            if not document:
                return ''
            return ', '.join(
                user.username for user in document.holders.all())

        columns = [
            Column('code', field='code_information'),
            Column('reference'),
            Column('description', render=_description),
            Column('title', field='document__document_title'),
            Column('type', field='document__certificate_type',
                   render=type_label, searchable=False),
            Column('issuer', field='document__external_issuer'),
            Column('summaries', field=None, orderable=False,
                   render=summaries),
        ]
        if operator:
            columns.append(Column('holders', field=None, orderable=False,
                                  render=holders))
        columns += [
            Column('created', render=_date, searchable=False),
            Column('actions', field=None, orderable=False,
                   render=_actions),
        ]

        # Lo que la busqueda cubre ademas de las columnas visibles: secuencia,
        # codigo publico, hash, y (operador) titulares y resumenes.
        def search_q(term):
            from apps.project.specific.documents.certificates.models import (
                AegisSummaryDocumentModel, AegisSummaryModel)
            from django.db.models import Q

            condition = search_condition(term, holders=operator)
            condition |= Q(document_id__in=(
                AegisSummaryDocumentModel.objects
                .filter(summary__title__icontains=term)
                .values('document_id')))
            condition |= Q(document_id__in=(
                AegisSummaryModel.objects
                .filter(title__icontains=term,
                        summary_document__isnull=False)
                .values('summary_document_id')))
            return condition

        return datatables_response(
            request, queryset, columns,
            row_id=lambda registration: f'code-{registration.pk}',
            search_q=search_q, prepare=prepare,
            refine=lambda qs: apply_filters(qs, request.GET),
        )
