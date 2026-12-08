# apps/common/utils/datatables.py
"""
DataTables en el servidor: los textos de la interfaz y el endpoint JSON.

Dos cosas que comparten sitio porque las dos son «lo que el servidor le debe a
`public/staticfiles/js/datatables_init.js`»:

1. `interface_strings()`: el diccionario de idioma que el parcial
   `partials/_datatables_assets.html` vuelca como `#dt-i18n`. Sale de aqui y no
   del fichero de idioma del CDN: ese es un tercero mas que cargar, y sus
   textos no siguen la lengua que el usuario eligio en la plataforma.

2. `datatables_response()`: el contrato para las tablas con `data-dt-ajax`,
   es decir, las que no se pueden entregar enteras porque pasan de unos
   miles de filas (el historial de codigos).

Contrato de `datatables_response`
---------------------------------
Peticion (los parametros que DataTables manda por GET en `serverSide`):

    draw                  eco; se devuelve tal cual, como entero
    start                 desplazamiento; entero >= 0 (basura -> 0)
    length                filas por pagina; se acota a 1..MAX_LENGTH (100).
                          `-1` («todas») NO se respeta: pide MAX_LENGTH.
    search[value]         texto; OR de `icontains` sobre las columnas
                          buscables
    order[i][column]      **indice** de la columna declarada, no un nombre
    order[i][dir]         `asc` | `desc` (otra cosa -> `asc`)

Lo que llegue en `columns[i][data]`, `columns[i][name]` o cualquier campo que no
sea de la lista de arriba **se ignora**: el unico vocabulario para ordenar o
buscar es el de `columns`, que lo escribe quien declara la vista. Un indice
fuera de rango se descarta en silencio, y nunca se llega a un campo del modelo
por un nombre que mande el cliente.

Respuesta (JSON):

    {"draw": int, "recordsTotal": int, "recordsFiltered": int, "data": [...]}

`recordsTotal` es el recuento del queryset que recibe la funcion, **sin** buscar;
`recordsFiltered`, tras buscar. Cada elemento de `data` es un objeto cuyas
claves son `Column.data`. Los valores salen **escapados** (DataTables los
inserta como HTML), salvo los que `Column.render` devuelva ya como `SafeString`.
En cada fila va ademas `DT_RowId` si se pasa `row_id`.

El queryset lo recorta quien llama (permisos, titular): esta funcion no sabe de
quien es cada fila, y por eso no lo hace.

Dos ganchos para lo que no cabe en una columna (ambos opcionales):

    search_q(term) -> Q    condicion que se une por OR a la de las columnas.
                           Para buscar por lo que no se ve en ninguna (otra
                           tabla, un hash). Que no produzca filas repetidas:
                           una subconsulta (`pk__in`), no un JOIN a un M2M.
    prepare(objs)          se llama una vez con la lista de objetos de la pagina,
                           antes de pintarlos: el sitio para traer en dos
                           consultas lo que una columna necesitaria una vez por
                           fila.

    refine(queryset) -> queryset
                           los filtros propios de la pagina (tipo, rango de
                           fechas…), que se leen de `request.GET`, donde
                           `data-dt-ajax-params` los deja. Se aplican DESPUES
                           de contar `recordsTotal` y antes de buscar: son
                           «filtrar», no «lo que hay».
"""

from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from django.db.models import Q, QuerySet
from django.http import HttpRequest, JsonResponse
from django.utils.html import conditional_escape
from django.utils.translation import gettext as _

MAX_LENGTH = 100
DEFAULT_LENGTH = 10


@dataclass(frozen=True)
class Column:
    """
    Una columna del contrato.

    `data`    clave del objeto JSON (la `data-dt-data` del `<th>`).
    `field`   ruta ORM para ordenar y buscar (`'document__public_code'`);
              por defecto, igual que `data`. `None` = ni ordena ni busca.
    `render`  `obj -> valor`; por defecto, el valor de `field` (la ruta con
              `__` se recorre atributo a atributo) o, sin `field`, `getattr(obj, data)`.
    """

    data: str
    field: Optional[str] = ''
    render: Optional[Callable] = None
    orderable: bool = True
    searchable: bool = True

    @property
    def path(self) -> Optional[str]:
        if self.field is None:
            return None
        return self.field or self.data


def _int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _read(obj, column: Column):
    """El valor de `field` (ruta con `__`); sin `field`, el atributo `data`."""
    value = obj
    for part in (column.path or column.data).split('__'):
        value = getattr(value, part, '')
        if callable(value):
            value = value()
    return value


def _order_by(params, columns: Sequence[Column]) -> list[str]:
    ordering: list[str] = []
    i = 0
    # Tope: nadie ordena por mas columnas de las que hay.
    while i < len(columns):
        raw = params.get(f'order[{i}][column]')
        if raw is None:
            break
        index = _int(raw, -1)
        if 0 <= index < len(columns):
            column = columns[index]
            if column.orderable and column.path:
                descending = params.get(f'order[{i}][dir]') == 'desc'
                ordering.append(('-' if descending else '') + column.path)
        i += 1
    return ordering


def datatables_response(
    request: HttpRequest,
    queryset: QuerySet,
    columns: Sequence[Column],
    *,
    row_id: Optional[Callable] = None,
    search_q: Optional[Callable[[str], Q]] = None,
    prepare: Optional[Callable[[list], None]] = None,
    refine: Optional[Callable[[QuerySet], QuerySet]] = None,
) -> JsonResponse:
    params = request.GET

    total = queryset.count()

    filtered_by_page = False
    if refine:
        queryset = refine(queryset)
        filtered_by_page = True

    term = (params.get('search[value]') or '').strip()
    if term:
        condition = Q()
        for column in columns:
            if column.searchable and column.path:
                condition |= Q(**{f'{column.path}__icontains': term})
        if search_q:
            condition |= search_q(term)
        queryset = queryset.filter(condition)
    filtered = queryset.count() if (term or filtered_by_page) else total

    ordering = _order_by(params, columns)
    # Desempate: sin el, dos filas iguales pueden cambiar de pagina entre
    # peticiones y una sale dos veces mientras otra no sale.
    queryset = queryset.order_by(*ordering, 'pk')

    start = max(_int(params.get('start'), 0), 0)
    length = _int(params.get('length'), DEFAULT_LENGTH)
    if length < 1:
        length = MAX_LENGTH if length == -1 else DEFAULT_LENGTH
    length = min(length, MAX_LENGTH)

    page = list(queryset[start:start + length])
    if prepare:
        prepare(page)

    rows = []
    for obj in page:
        row = {}
        for column in columns:
            value = (column.render(obj) if column.render
                     else _read(obj, column))
            row[column.data] = conditional_escape(
                '' if value is None else value)
        if row_id:
            row['DT_RowId'] = str(row_id(obj))
        rows.append(row)

    return JsonResponse({
        'draw': max(_int(params.get('draw'), 0), 0),
        'recordsTotal': total,
        'recordsFiltered': filtered,
        'data': rows,
    })


def interface_strings() -> dict:
    """Los textos que DataTables y sus extensiones muestran, en el idioma activo."""
    def logic(zero, many):
        return {'0': zero, '_': many}

    return {
        'emptyTable': _('No records to show'),
        'info': _('Showing _START_ to _END_ of _TOTAL_ records'),
        'infoEmpty': _('Showing 0 records'),
        'infoFiltered': _('(filtered from _MAX_ records)'),
        'lengthMenu': _('Show _MENU_'),
        'zeroRecords': _('No matching records found'),
        'search': '',
        'searchPlaceholder': _('Search…'),
        'paginate': {
            'first': _('First'),
            'last': _('Last'),
            'next': _('Next'),
            'previous': _('Previous'),
        },
        'aria': {
            'orderable': _('Activate to sort'),
            'orderableReverse': _('Activate to reverse the order'),
            'orderableRemove': _('Activate to remove the sorting'),
            'paginate': {
                'first': _('First page'),
                'last': _('Last page'),
                'next': _('Next page'),
                'previous': _('Previous page'),
            },
        },
        'buttons': {
            'copy': _('Copy'),
            'csv': 'CSV',
            'pdf': 'PDF',
            'print': _('Print'),
            'copyTitle': _('Copied to clipboard'),
            'copySuccess': {
                '_': _('%d rows copied'),
                '1': _('1 row copied'),
            },
        },
        'searchBuilder': {
            'add': _('Add condition'),
            'button': logic(_('Advanced search'),
                            _('Advanced search (%d)')),
            'clearAll': _('Clear all'),
            'condition': _('Condition'),
            'data': _('Column'),
            'deleteTitle': _('Delete filter'),
            'leftTitle': _('Outdent'),
            'rightTitle': _('Indent'),
            'logicAnd': _('And'),
            'logicOr': _('Or'),
            'title': logic(_('Advanced search'), _('Advanced search (%d)')),
            'value': _('Value'),
            'valueJoiner': _('and'),
            'conditions': {
                'string': {
                    'contains': _('Contains'),
                    'empty': _('Empty'),
                    'endsWith': _('Ends with'),
                    'equals': _('Equals'),
                    'not': _('Not'),
                    'notContains': _('Does not contain'),
                    'notEmpty': _('Not empty'),
                    'notEndsWith': _('Does not end with'),
                    'notStartsWith': _('Does not start with'),
                    'startsWith': _('Starts with'),
                },
                'num': {
                    'between': _('Between'),
                    'empty': _('Empty'),
                    'equals': _('Equals'),
                    'gt': _('Greater than'),
                    'gte': _('Greater than or equal to'),
                    'lt': _('Less than'),
                    'lte': _('Less than or equal to'),
                    'not': _('Not'),
                    'notBetween': _('Not between'),
                    'notEmpty': _('Not empty'),
                },
                'date': {
                    'after': _('After'),
                    'before': _('Before'),
                    'between': _('Between'),
                    'empty': _('Empty'),
                    'equals': _('Equals'),
                    'not': _('Not'),
                    'notBetween': _('Not between'),
                    'notEmpty': _('Not empty'),
                },
            },
        },
    }
