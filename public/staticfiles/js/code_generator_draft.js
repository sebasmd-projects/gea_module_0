/*
 * code_generator_draft.js — el borrador de /generate/code/.
 *
 * Navegar al historial (o recargar, o volver atras) no debe perder lo que se
 * estaba rellenando. El formulario guarda un borrador en `sessionStorage`
 * —el de esta pestana, que muere al cerrarla— con todos los campos **salvo**:
 *
 *   - el archivo: el navegador no deja restaurar un `<input type="file">`, asi
 *     que al volver se avisa de que hay que elegirlo otra vez;
 *   - las contrasenas (no hay ninguna, pero la regla es de aqui);
 *   - el token CSRF y las filas de posiciones (`placements-*`), que se vuelven
 *     a cargar desde la disposicion elegida.
 *
 * Al volver restaura en el mismo paso, avisa («Se restauro el borrador») y deja
 * descartarlo. Se borra al generar con exito: al enviar se anota que hay un
 * envio pendiente, y la carga siguiente decide por como llega la pagina —
 * devuelta por el servidor con errores (`data-bound`) el borrador se conserva;
 * limpia, el envio salio bien y se borra.
 *
 * `sessionStorage` puede no estar (ventana privada, datos bloqueados): todo va
 * envuelto, y sin el el formulario funciona igual que siempre.
 */
(function () {
  'use strict';

  var form = document.getElementById('codeGeneratorForm');

  if (!form) {
    return;
  }

  var api = window.GEACodeForm = window.GEACodeForm || {};
  var KEY = 'gea.codeform.draft.v1';
  var PENDING = 'gea.codeform.pending.v1';

  var notice = document.getElementById('draftNotice');
  var fileNote = document.getElementById('draftFileNote');
  var discardButton = document.getElementById('draftDiscard');
  var holdersSelect = form.querySelector('select[name="holders"]');

  var dirty = false;
  var discarded = false;
  var timer = null;

  function store(action, key, value) {
    try {
      if (action === 'get') {
        return window.sessionStorage.getItem(key);
      }
      if (action === 'set') {
        window.sessionStorage.setItem(key, value);
      } else {
        window.sessionStorage.removeItem(key);
      }
    } catch (error) { /* sin almacenamiento: sin borrador */ }

    return null;
  }

  function skip(el) {
    var name = el.name || '';

    return !name || el.type === 'file' || el.type === 'password' || el.type === 'submit' ||
      el.type === 'button' || name === 'csrfmiddlewaretoken' ||
      name === 'holders' || name === 'issuer_logo_choice' ||
      name.indexOf('placements-') === 0;
  }

  function snapshot() {
    var values = {};

    Array.prototype.forEach.call(form.elements, function (el) {
      if (skip(el)) {
        return;
      }

      if (el.type === 'radio') {
        if (el.checked) {
          values[el.name] = el.value;
        }
      } else if (el.type === 'checkbox') {
        values[el.name] = el.checked;
      } else {
        values[el.name] = el.value;
      }
    });

    var file = document.getElementById('id_source_file');

    return {
      values: values,
      step: api.currentStep ? api.currentStep() : '',
      holders: holdersSelect
        ? Array.prototype.map.call(holdersSelect.options, function (option) {
          return { id: option.value, label: option.textContent };
        })
        : [],
      hadFile: !!(file && file.files && file.files.length),
      manualExpiry: !!(document.getElementById('id_expires_at') &&
        document.getElementById('id_expires_at').getAttribute('data-manual') === '1')
    };
  }

  function save() {
    if (discarded) {
      return;
    }

    store('set', KEY, JSON.stringify(snapshot()));
  }

  function scheduleSave() {
    dirty = true;
    window.clearTimeout(timer);
    timer = window.setTimeout(save, 300);
  }

  function fire(el, type) {
    el.dispatchEvent(new Event(type, { bubbles: true }));
  }

  var hadFile = false;

  function syncFileNote() {
    var file = document.getElementById('id_source_file');

    if (fileNote) {
      fileNote.hidden = !(hadFile && !(file && file.files && file.files.length));
    }
  }

  function restore(draft) {
    var touched = [];

    Array.prototype.forEach.call(form.elements, function (el) {
      if (skip(el) || !Object.prototype.hasOwnProperty.call(draft.values, el.name)) {
        return;
      }

      var saved = draft.values[el.name];

      if (el.type === 'radio') {
        el.checked = el.value === saved;
      } else if (el.type === 'checkbox') {
        el.checked = !!saved;
      } else {
        el.value = saved;
      }

      touched.push(el);
    });

    if (holdersSelect) {
      document.dispatchEvent(new CustomEvent('gea:holders-set', { detail: draft.holders || [] }));
    }

    // Los escuchadores que conocen la pantalla se enteran en el orden del DOM:
    // primero lo que decide que hay (certificar, tipo, emisor), luego el resto.
    touched.forEach(function (el) {
      if (el.type === 'radio' && !el.checked) {
        return;
      }

      fire(el, el.tagName === 'INPUT' && el.type === 'text' ? 'input' : 'change');
    });

    var expires = document.getElementById('id_expires_at');

    if (expires) {
      if (draft.manualExpiry) {
        expires.setAttribute('data-manual', '1');
      }
      document.dispatchEvent(new CustomEvent('gea:draft-restored'));
    }

    if (draft.step && api.restoreStep) {
      api.restoreStep(draft.step);
    }

    if (notice) {
      notice.hidden = false;
    }

    // Algunos navegadores devuelven el archivo solos al volver atras, pero lo
    // hacen despues de cargar la pagina: el aviso se decide de nuevo al
    // terminar la carga y cuando se elige un archivo.
    hadFile = !!draft.hadFile;
    syncFileNote();
    window.addEventListener('load', function () {
      window.setTimeout(syncFileNote, 0);
    });

    dirty = true;
  }

  // ------------------------------------------------------------------
  // Arranque
  // ------------------------------------------------------------------
  var bound = form.getAttribute('data-bound') === '1';
  var pending = store('get', PENDING) === '1';

  store('remove', PENDING);

  if (pending && !bound) {
    // El envio anterior salio bien: ya no hay nada que recuperar.
    store('remove', KEY);
  } else if (!bound) {
    var raw = store('get', KEY);

    if (raw) {
      try {
        restore(JSON.parse(raw));
      } catch (error) {
        store('remove', KEY);
      }
    }
  }

  var sourceFile = document.getElementById('id_source_file');

  if (sourceFile) {
    sourceFile.addEventListener('change', syncFileNote);
  }

  form.addEventListener('input', scheduleSave);
  form.addEventListener('change', scheduleSave);
  document.addEventListener('gea:step-shown', function () {
    if (dirty) {
      scheduleSave();
    }
  });

  window.addEventListener('pagehide', function () {
    if (dirty) {
      save();
    }
  });

  // Solo llega aqui si el envio paso la validacion de los pasos.
  form.addEventListener('submit', function () {
    save();
    store('set', PENDING, '1');
  });

  if (discardButton) {
    discardButton.addEventListener('click', function () {
      discarded = true;
      store('remove', KEY);
      store('remove', PENDING);
      window.location.reload();
    });
  }
}());
