from django.urls import path

from .api import (holder_search, issuer_create, issuer_logo_default,
                  issuer_logos, layout_create,
                  layout_placements, preview_symbols,
                  summary_anchor, summary_issue, summary_members,
                  summary_seal)
from .history_api import HistoryDataView
from .views import (CodeDetailView, CodeGeneratorView, CodeHistoryListView,
                    StampLayoutDeleteView, StampLayoutEditView,
                    StampLayoutListView,
                    SummaryComposerView, SummaryCreateView, SummaryListView,
                    SummaryUSBExportView)

app_name = "code_gen"

urlpatterns = [
    path(
        "generate/code/",
        CodeGeneratorView.as_view(),
        name="code_generate"
    ),

    # JSON de la pantalla del generador: titulares y emisores externos.
    path(
        "generate/code/holders/",
        holder_search,
        name="holder_search"
    ),
    path(
        "generate/code/issuers/",
        issuer_create,
        name="issuer_create"
    ),
    # Logos del QR de un emisor: GET los lista, POST sube uno.
    path(
        "generate/code/issuers/<slug:slug>/logos/",
        issuer_logos,
        name="issuer_logos"
    ),
    path(
        "generate/code/issuers/<slug:slug>/logos/<uuid:pk>/default/",
        issuer_logo_default,
        name="issuer_logo_default"
    ),

    # Historial: el resultado de cada generacion en una URL permanente.
    path(
        "generate/code/history/",
        CodeHistoryListView.as_view(),
        name="code_history"
    ),
    # JSON de la lista del historial (DataTables, en el servidor).
    path(
        "generate/code/history/data/",
        HistoryDataView.as_view(),
        name="code_history_data"
    ),
    path(
        "generate/code/<int:pk>/",
        CodeDetailView.as_view(),
        name="code_detail"
    ),

    # Disposiciones de estampado.
    path(
        "generate/layouts/",
        StampLayoutListView.as_view(),
        name="layout_list"
    ),
    path(
        "generate/layouts/new/",
        StampLayoutEditView.as_view(),
        name="layout_create"
    ),
    path(
        "generate/layouts/<int:pk>/",
        StampLayoutEditView.as_view(),
        name="layout_edit"
    ),
    path(
        "generate/layouts/<int:pk>/delete/",
        StampLayoutDeleteView.as_view(),
        name="layout_delete"
    ),
    # JSON: GET lee las posiciones, PATCH las reemplaza.
    path(
        "generate/layouts/<int:pk>/placements/",
        layout_placements,
        name="layout_placements"
    ),
    path(
        "generate/summary/",
        SummaryListView.as_view(),
        name="summary_list"
    ),
    path(
        "generate/summary/new/",
        SummaryCreateView.as_view(),
        name="summary_create"
    ),
    path(
        "generate/summary/<uuid:pk>/compose/",
        SummaryComposerView.as_view(),
        name="summary_compose"
    ),

    # Resumen AEGIS: miembros y sellado.
    path(
        "generate/summary/<uuid:pk>/members/",
        summary_members,
        name="summary_members"
    ),
    path(
        "generate/summary/<uuid:pk>/seal/",
        summary_seal,
        name="summary_seal"
    ),

    # Segundo tiempo de «solo sellar»: mandar a Bitcoin un hash ya sellado.
    path(
        "generate/summary/<uuid:pk>/anchor/",
        summary_anchor,
        name="summary_anchor"
    ),

    # El dossier para el USB. Solo sale si el resumen esta en verde.
    path(
        "generate/summary/<uuid:pk>/usb/",
        SummaryUSBExportView.as_view(),
        name="summary_usb_export"
    ),

    # Emitir el PDF del resumen. No espera al anclaje: el QR estampado lleva la
    # URL de la pagina de anclaje, y esa pagina se actualiza sola.
    path(
        "generate/summary/<uuid:pk>/issue/",
        summary_issue,
        name="summary_issue"
    ),

    path(
        "generate/layouts/save/",
        layout_create,
        name="layout_create_api"
    ),

    # JSON: simbolos de ejemplo para la vista previa (QR real y Code128 de la
    # longitud que se pida), con su tamano natural.
    path(
        "generate/preview/symbols/",
        preview_symbols,
        name="preview_symbols"
    ),
]
