/*
 * datatables_init.js: el unico inicializador de DataTables de la plataforma.
 *
 * Recorre las `<table data-datatable>` y arma cada una por separado. La
 * configuracion sale de atributos HTML, nunca de indices ni de ids escritos
 * aqui: una tabla nueva no toca este fichero.
 *
 *   <th data-dt-no-sort>       columna ni ordenable ni buscable (ni exportada)
 *   <th data-dt-data="campo">  clave del JSON; solo con data-dt-ajax
 *   <table data-dt-order="3 desc">      orden inicial ("1 asc, 3 desc")
 *   <table data-dt-empty="texto">       sustituye solo `emptyTable`
 *   <table data-dt-compact>             modo compacto (tarjetas, modales)
 *   <table data-dt-export>              botones copy/csv/pdf/print (el
 *                                       servidor lo pinta solo al personal)
 *   <table data-dt-ajax="/url/">        serverSide contra datatables_response()
 *   <table data-dt-ajax-params="#form"> con data-dt-ajax: los campos de ese
 *                                       formulario viajan como parametros
 *                                       extra en cada peticion; al cambiar o
 *                                       enviar el formulario se vuelve a la
 *                                       pagina 1. Es el sitio de los filtros
 *                                       en modo servidor
 *   <table data-dt-filters="2,4">       select por columna (modo normal)
 *   cualquier hermano con data-dt-fallback   se oculta al inicializar
 *
 * Si `window.DataTable` no existe (el CDN no respondio) no hace nada y la
 * tabla HTML sigue entera: esa es la degradacion, y no puede lanzar nada.
 */
(function () {
  'use strict';

  var RESIZE_DEBOUNCE_MS = 150;
  var FIT_MARGIN = 24;
  var FIT_MIN = 200;
  var COMPACT_SHARE = 0.4;

  function readI18n() {
    var node = document.getElementById('dt-i18n');
    if (!node) return {};
    try { return JSON.parse(node.textContent) || {}; } catch (e) { return {}; }
  }

  function parseOrder(text) {
    if (!text) return [];
    return text.split(',').map(function (part) {
      var bits = part.trim().split(/\s+/);
      var index = parseInt(bits[0], 10);
      if (isNaN(index)) return null;
      return [index, (bits[1] || 'asc').toLowerCase() === 'desc' ? 'desc' : 'asc'];
    }).filter(Boolean);
  }

  function parseIndexes(text) {
    return (text || '').split(',').map(function (n) {
      return parseInt(n, 10);
    }).filter(function (n) { return !isNaN(n); });
  }

  function escapeRegex(text) {
    return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  function title(table) {
    var caption = table.querySelector('caption');
    return (caption && caption.textContent.trim()) ||
      table.getAttribute('aria-label') || document.title;
  }

  // Lo que tapa una barra fija arriba (la `topnav` del panel).
  function fixedTop() {
    var bottom = 0;
    Array.prototype.forEach.call(
      document.querySelectorAll('.fixed-top, .sticky-top, .topnav'),
      function (el) {
        var position = window.getComputedStyle(el).position;
        if (position !== 'fixed' && position !== 'sticky') return;
        var rect = el.getBoundingClientRect();
        if (rect.top <= 1 && rect.height < window.innerHeight / 2) {
          bottom = Math.max(bottom, rect.bottom);
        }
      }
    );
    return bottom;
  }

  // La tabla entera —botones, buscador, cabecera, filas, informacion y
  // paginador— cabe en la ventana. Lo que se ajusta es solo el cuerpo con
  // scroll, y se calcula con lo que ocupa la propia tabla, NO con donde
  // empieza en la pagina: medirlo desde su posicion dejaba una fila y media
  // cuando la tarjeta traia algo encima, y lo que tiene que verse es la tabla,
  // no la tarjeta. La pagina se desplaza hasta ella; dentro, las filas.
  function fit(container, compact) {
    var body = container.querySelector('.dt-scroll-body');
    if (!body) return;
    var chrome = container.getBoundingClientRect().height -
      body.getBoundingClientRect().height;
    var filters = container.previousElementSibling;
    if (filters && filters.classList.contains('dt-column-filters')) {
      chrome += filters.offsetHeight;
    }
    var room = window.innerHeight - fixedTop() - chrome - FIT_MARGIN;
    if (compact) room = Math.min(room, window.innerHeight * COMPACT_SHARE);
    var px = Math.max(FIT_MIN, room);
    body.setAttribute('data-dt-fit', '');
    body.style.setProperty('--dt-fit-height', Math.round(px) + 'px');
  }

  function buildFilters(api, table, indexes) {
    var container = api.table().container();
    var bar = document.createElement('div');
    bar.className = 'd-flex flex-wrap gap-2 mb-2 dt-column-filters';
    indexes.forEach(function (index) {
      var header = api.column(index).header();
      if (!header) return;
      var label = header.textContent.trim();
      var select = document.createElement('select');
      select.className = 'form-select form-select-sm w-auto';
      select.setAttribute('aria-label', label);
      var all = document.createElement('option');
      all.value = '';
      all.textContent = label;
      select.appendChild(all);
      var seen = {};
      api.column(index).nodes().each(function (cell) {
        // El valor que DataTables usa para buscar: `data-search` si existe.
        var text = (cell.getAttribute('data-search') || cell.textContent).trim();
        if (text) seen[text] = true;
      });
      Object.keys(seen).sort().forEach(function (text) {
        var option = document.createElement('option');
        option.value = text;
        option.textContent = text;
        select.appendChild(option);
      });
      select.addEventListener('change', function () {
        api.column(index).search(
          select.value ? '^' + escapeRegex(select.value) + '$' : '', { regex: true, smart: false }
        ).draw();
      });
      bar.appendChild(select);
    });
    container.parentNode.insertBefore(bar, container);
  }

  function build(table, i18n) {
    var compact = table.hasAttribute('data-dt-compact');
    var exportable = table.hasAttribute('data-dt-export') && !compact;
    var ajax = table.getAttribute('data-dt-ajax');
    var filters = parseIndexes(table.getAttribute('data-dt-filters'));
    var headers = Array.prototype.slice.call(table.querySelectorAll('thead th'));

    var plain = [];  // columnas sin orden ni busqueda
    headers.forEach(function (th, index) {
      if (th.hasAttribute('data-dt-no-sort')) plain.push(index);
    });

    var language = JSON.parse(JSON.stringify(i18n));
    var empty = table.getAttribute('data-dt-empty');
    if (empty) language.emptyTable = empty;

    var config = {
      language: language,
      order: parseOrder(table.getAttribute('data-dt-order')),
      columnDefs: plain.length ? [{ targets: plain, orderable: false, searchable: false }] : [],
      scrollY: compact ? '40vh' : '80vh',
      scrollCollapse: true,
      pageLength: compact ? 10 : 25
    };

    if (ajax) {
      config.serverSide = true;
      config.processing = true;
      var paramsForm = null;
      var selector = table.getAttribute('data-dt-ajax-params');
      if (selector) {
        try { paramsForm = document.querySelector(selector); } catch (e) { paramsForm = null; }
      }
      config.ajax = paramsForm ? {
        url: ajax,
        data: function (d) {
          new FormData(paramsForm).forEach(function (value, key) {
            if (value !== '') d[key] = value;
          });
        }
      } : ajax;
      config.columns = headers.map(function (th) {
        return { data: th.getAttribute('data-dt-data'), orderable: !th.hasAttribute('data-dt-no-sort') };
      });
    }

    if (compact) {
      config.layout = {
        topStart: 'search', topEnd: null,
        bottomStart: 'info', bottomEnd: 'paging'
      };
    } else {
      config.lengthMenu = [10, 25, 50, 100];
      config.responsive = true;
      config.layout = {
        topEnd: 'search',
        bottomStart: ['pageLength', 'info'],
        bottomEnd: 'paging'
      };
      if (exportable) {
        var columns = headers.map(function (th, index) { return index; })
          .filter(function (index) { return plain.indexOf(index) === -1; });
        var common = {
          exportOptions: { columns: columns },
          title: title(table)
        };
        config.layout.topStart = {
          buttons: {
            // `dom.button.className` REEMPLAZA el `btn btn-secondary` de la
            // integracion con Bootstrap; un `className` por boton se SUMA a el
            // y deja un boton relleno con el texto del mismo color.
            dom: {
              container: { className: 'dt-buttons btn-group btn-group-sm' },
              button: { className: 'btn btn-outline-secondary' }
            },
            buttons: [
              Object.assign({ extend: 'copy' }, common),
              Object.assign({ extend: 'csv' }, common),
              Object.assign({ extend: 'pdfHtml5', text: language.buttons && language.buttons.pdf,
                orientation: 'landscape', pageSize: 'LETTER' }, common),
              Object.assign({ extend: 'print' }, common)
            ]
          }
        };
      }
    }

    var api = new window.DataTable(table, config);
    var container = api.table().container();

    if (ajax && table.getAttribute('data-dt-ajax-params')) {
      var filterForm = document.querySelector(table.getAttribute('data-dt-ajax-params'));
      if (filterForm) {
        var redraw = function () { api.draw(); };
        filterForm.addEventListener('change', redraw);
        filterForm.addEventListener('submit', function (event) {
          event.preventDefault();
          redraw();
        });
        // `reset` se dispara ANTES de vaciar los campos.
        filterForm.addEventListener('reset', function () { setTimeout(redraw, 0); });
      }
    }

    if (filters.length && !ajax && !compact) buildFilters(api, table, filters);

    var pending;
    function refit() {
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(function () { fit(container, compact); });
    }
    api.on('draw', function () {
      refit();
      // Para las paginas que tocan el contenido de las celdas: las filas de
      // otras paginas no estan en el DOM hasta que se dibujan.
      table.dispatchEvent(new CustomEvent('gea:dt-draw', { bubbles: true }));
    });
    api.on('init', refit);
    window.addEventListener('resize', function () {
      clearTimeout(table.__dtResize);
      table.__dtResize = setTimeout(function () {
        api.columns.adjust();
        refit();
      }, RESIZE_DEBOUNCE_MS);
    });
    table.__dtFit = refit;
    refit();

    // Los hermanos que eran la paginacion de antes (o la tabla a pelo).
    Array.prototype.forEach.call(
      container.parentNode.querySelectorAll('[data-dt-fallback]'),
      function (node) { node.hidden = true; }
    );
    return api;
  }

  function init() {
    if (typeof window.DataTable !== 'function') return;
    var i18n = readI18n();
    Array.prototype.forEach.call(
      document.querySelectorAll('table[data-datatable]'),
      function (table) {
        try { build(table, i18n); } catch (error) {
          // Una tabla que no arranca se queda como HTML: mejor eso que nada.
          if (window.console) console.warn('datatables_init:', error);
        }
      }
    );

    // Una tabla dentro de una pestana, un colapsable o un modal se inicializa
    // oculta, con anchos de 0: al mostrarse hay que recalcularlos.
    ['shown.bs.tab', 'shown.bs.collapse', 'shown.bs.modal'].forEach(function (name) {
      document.addEventListener(name, function () {
        window.DataTable.tables({ visible: true, api: true }).columns.adjust();
        Array.prototype.forEach.call(
          document.querySelectorAll('table[data-datatable]'),
          function (t) { if (t.__dtFit) t.__dtFit(); }
        );
      });
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
