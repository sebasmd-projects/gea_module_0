/*
 * code_generator_holders.js — la lista doble de «Emitido para» en
 * /generate/code/.
 *
 * A la izquierda, cuentas que se buscan por el servidor (paginado: no se
 * vuelca toda la tabla de usuarios en el HTML); a la derecha, las elegidas.
 * Se anaden y se quitan con un clic.
 *
 * El buscador va encima de las dos columnas y filtra las dos a la vez: la de
 * disponibles por el servidor, la de elegidas aqui en el navegador (ya estan
 * todas en el `<select>`).
 *
 * La fuente de verdad es el `<select multiple name="holders">` oculto: es lo
 * que viaja en el envio. Al cargar trae ya las opciones elegidas (las que
 * vuelven tras un error del servidor); este script las pinta a la derecha y
 * mantiene el `<select>` al dia anadiendo y quitando `<option selected>`.
 *
 * Sin dependencias; no usa `searchable_select.js`, que filtra un `<select>`
 * que ya tiene todas sus opciones en el DOM, justo lo que aqui no se quiere.
 */
(function () {
  'use strict';

  var root = document.getElementById('holdersPicker');

  if (!root) {
    return;
  }

  var select = root.querySelector('select[name="holders"]');
  var searchInput = document.getElementById('holdersSearch');
  var resultsList = document.getElementById('holdersResults');
  var selectedList = document.getElementById('holdersSelected');
  var statusEl = document.getElementById('holdersStatus');
  var moreButton = document.getElementById('holdersMore');
  var countEl = document.getElementById('holdersCount');

  if (!select || !searchInput || !resultsList || !selectedList) {
    return;
  }

  var url = root.getAttribute('data-search-url');
  var msg = function (name) { return root.getAttribute('data-msg-' + name) || ''; };

  var page = 1;
  var hasNext = false;
  var timer = null;
  var controller = null;
  var lastQuery = null;

  function selectedIds() {
    return Array.prototype.map.call(select.options, function (option) {
      return option.value;
    });
  }

  function isSelected(id) {
    return selectedIds().indexOf(id) !== -1;
  }

  function item(label, buttonText, ariaLabel, onClick) {
    var li = document.createElement('li');
    li.className = 'list-group-item d-flex justify-content-between align-items-center gap-2 py-1 px-2';

    var text = document.createElement('span');
    text.className = 'text-break small';
    text.textContent = label;

    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-sm btn-outline-primary flex-shrink-0';
    button.textContent = buttonText;
    button.setAttribute('aria-label', ariaLabel + ': ' + label);
    button.addEventListener('click', onClick);

    li.appendChild(text);
    li.appendChild(button);
    return li;
  }

  function plain(value) {
    return String(value || '').normalize('NFKD')
      .replace(/[\u0300-\u036f]/g, '').toLowerCase();
  }

  function renderSelected() {
    selectedList.textContent = '';

    var needle = plain(searchInput.value.trim());
    var shown = 0;

    Array.prototype.forEach.call(select.options, function (option) {
      if (needle && plain(option.textContent).indexOf(needle) === -1) {
        return;
      }

      shown += 1;

      selectedList.appendChild(
        item(option.textContent, msg('remove'), msg('remove'), function () {
          select.removeChild(option);
          renderSelected();
          markResults();
          select.dispatchEvent(new Event('change', { bubbles: true }));
        })
      );
    });

    if (!shown) {
      var empty = document.createElement('li');
      empty.className = 'list-group-item text-muted small px-2 py-1';
      empty.textContent = select.options.length ? msg('none-match') : msg('none');
      selectedList.appendChild(empty);
    }

    if (countEl) {
      countEl.textContent = String(select.options.length);
    }
  }

  function add(id, label) {
    if (isSelected(id)) {
      return;
    }

    var option = document.createElement('option');
    option.value = id;
    option.textContent = label;
    option.selected = true;
    select.appendChild(option);

    renderSelected();
    markResults();
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }

  // Los ya elegidos salen en la lista de resultados pero sin boton de anadir.
  function markResults() {
    Array.prototype.forEach.call(resultsList.children, function (li) {
      var id = li.getAttribute('data-id');
      var button = li.querySelector('button');

      if (id && button) {
        button.disabled = isSelected(id);
      }
    });
  }

  function appendResults(results) {
    results.forEach(function (user) {
      var li = item(user.label, msg('add'), msg('add'), function () {
        add(user.id, user.label);
      });

      li.setAttribute('data-id', user.id);
      resultsList.appendChild(li);
    });

    markResults();
  }

  function setStatus(text) {
    if (statusEl) {
      statusEl.textContent = text || '';
    }
  }

  function load(reset) {
    var query = searchInput.value.trim();

    if (reset) {
      page = 1;
      resultsList.textContent = '';
    }

    if (controller) {
      controller.abort();
    }

    controller = window.AbortController ? new AbortController() : null;
    setStatus(msg('searching'));

    fetch(url + '?q=' + encodeURIComponent(query) + '&page=' + page, {
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
      signal: controller ? controller.signal : undefined
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error('HTTP ' + response.status);
        }
        return response.json();
      })
      .then(function (data) {
        lastQuery = query;
        appendResults(data.results || []);
        hasNext = !!data.has_next;

        if (moreButton) {
          moreButton.hidden = !hasNext;
        }

        setStatus(resultsList.children.length ? '' : msg('empty'));
      })
      .catch(function (error) {
        if (error && error.name === 'AbortError') {
          return;
        }

        setStatus(msg('error'));
      });
  }

  searchInput.addEventListener('input', function () {
    // Las elegidas se filtran al momento; las disponibles, tras una pausa.
    renderSelected();

    window.clearTimeout(timer);
    timer = window.setTimeout(function () { load(true); }, 300);
  });

  // Enter dentro del buscador busca; no envia el formulario entero.
  searchInput.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') {
      event.preventDefault();
      window.clearTimeout(timer);
      load(true);
    }
  });

  if (moreButton) {
    moreButton.addEventListener('click', function () {
      if (hasNext) {
        page += 1;
        load(false);
      }
    });
  }

  // Los resultados se piden la primera vez que se abre el paso, no al cargar
  // la pagina: casi nadie emite para un titular, y la peticion sobra.
  var loadedOnce = false;

  function loadFirst() {
    if (!loadedOnce && root.offsetParent !== null) {
      loadedOnce = true;
      load(true);
    }
  }

  document.addEventListener('gea:step-shown', loadFirst);
  searchInput.addEventListener('focus', function () {
    if (lastQuery === null) {
      loadedOnce = true;
      load(true);
    }
  });

  // Un borrador restaurado (`code_generator_draft.js`) devuelve las elegidas.
  document.addEventListener('gea:holders-set', function (event) {
    select.textContent = '';

    (event.detail || []).forEach(function (holder) {
      var option = document.createElement('option');
      option.value = holder.id;
      option.textContent = holder.label;
      option.selected = true;
      select.appendChild(option);
    });

    renderSelected();
    markResults();
  });

  renderSelected();
}());
