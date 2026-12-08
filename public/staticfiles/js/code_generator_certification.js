/*
 * code_generator_certification.js — el paso «Certificacion del documento» de
 * /generate/code/.
 *
 *   - «Quitar» limpia el archivo elegido y avisa a la vista previa de las
 *     posiciones, que lee ese mismo `<input>`.
 *   - El titulo del documento es opcional: mientras se escribe la referencia y
 *     se elige el archivo, su `placeholder` muestra el que pondra el servidor
 *     (`referencia-nombre-corto-del-archivo`).
 *   - El desplegable de emisor solo cuenta con el tipo «Documento generico»:
 *     con el otro se deshabilita, para que no viaje en el envio.
 *   - «Agregar emisor» manda un alta rapida a `code_gen:issuer_create` desde un
 *     modal y deja el emisor elegido. Sin clave: se genera desde el admin.
 */
(function () {
  'use strict';

  function byId(id) {
    return document.getElementById(id);
  }

  function fire(el, type) {
    el.dispatchEvent(new Event(type || 'change', { bubbles: true }));
  }

  // ------------------------------------------------------------------
  // Archivo: quitarlo
  // ------------------------------------------------------------------
  var fileInput = byId('id_source_file');
  var clearButton = byId('clearSourceFile');

  function syncClear() {
    if (clearButton && fileInput) {
      clearButton.hidden = !(fileInput.files && fileInput.files.length);
    }
  }

  if (fileInput && clearButton) {
    clearButton.addEventListener('click', function () {
      fileInput.value = '';
      // El `change` es lo que escucha la vista previa de posiciones para
      // soltar el PDF que tenia dibujado.
      fire(fileInput);
      fileInput.focus();
    });

    fileInput.addEventListener('change', syncClear);
    syncClear();
  }

  // ------------------------------------------------------------------
  // Titulo por defecto, como placeholder
  // ------------------------------------------------------------------
  var reference = byId('id_reference');
  var title = byId('id_document_title');

  function stripAccents(value) {
    return (value || '').normalize('NFKD').replace(/[̀-ͯ]/g, '');
  }

  // Espejo de `services.codes.short_file_name`.
  function shortFileName(filename) {
    var stem = String(filename || '').replace(/\\/g, '/').split('/').pop();
    var dot = stem.lastIndexOf('.');

    if (dot > 0) {
      stem = stem.slice(0, dot);
    }

    return stripAccents(stem)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 40)
      .replace(/-+$/g, '');
  }

  function syncTitlePlaceholder() {
    if (!title) {
      return;
    }

    var file = fileInput && fileInput.files && fileInput.files[0];
    var parts = [
      reference ? reference.value.trim() : '',
      file ? shortFileName(file.name) : ''
    ].filter(Boolean);

    if (!parts.length) {
      parts = [title.getAttribute('data-default-placeholder') || ''];
    }

    title.placeholder = parts.join('-').slice(0, 200);
  }

  if (title) {
    title.setAttribute('data-default-placeholder', title.placeholder || '');

    if (reference) {
      reference.addEventListener('input', syncTitlePlaceholder);
    }

    if (fileInput) {
      fileInput.addEventListener('change', syncTitlePlaceholder);
    }

    syncTitlePlaceholder();
  }

  // ------------------------------------------------------------------
  // Emisor externo: solo con el tipo generico
  // ------------------------------------------------------------------
  var issuerSelect = byId('id_external_issuer');

  function syncIssuer() {
    if (!issuerSelect) {
      return;
    }

    var type = document.querySelector('input[name="certificate_type"]:checked');
    issuerSelect.disabled = !(type && type.value === 'GENERIC');
  }

  Array.prototype.forEach.call(
    document.querySelectorAll('input[name="certificate_type"]'),
    function (radio) {
      radio.addEventListener('change', syncIssuer);
    }
  );

  syncIssuer();

  // ------------------------------------------------------------------
  // Alta rapida de un emisor
  // ------------------------------------------------------------------
  var modalElement = byId('issuerModal');

  if (!modalElement || !issuerSelect) {
    return;
  }

  var nameInput = byId('issuerName');
  var slugInput = byId('issuerSlug');
  var kindInput = byId('issuerKind');
  var emailInput = byId('issuerEmail');
  var errorBox = byId('issuerError');
  var saveButton = byId('issuerSave');
  var slugTouched = false;

  function csrfToken() {
    var input = document.querySelector('[name=csrfmiddlewaretoken]');
    return input ? input.value : '';
  }

  function slugify(value) {
    return stripAccents(value)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 40);
  }

  function showError(lines) {
    errorBox.textContent = '';

    lines.forEach(function (line) {
      var item = document.createElement('div');
      item.textContent = line;
      errorBox.appendChild(item);
    });

    errorBox.hidden = !lines.length;
  }

  slugInput.addEventListener('input', function () {
    slugTouched = !!slugInput.value;
  });

  nameInput.addEventListener('input', function () {
    if (!slugTouched) {
      slugInput.value = slugify(nameInput.value);
    }
  });

  modalElement.addEventListener('show.bs.modal', function () {
    showError([]);
    slugTouched = false;
  });

  modalElement.addEventListener('shown.bs.modal', function () {
    nameInput.focus();
  });

  saveButton.addEventListener('click', function () {
    showError([]);
    saveButton.disabled = true;

    fetch(modalElement.getAttribute('data-create-url'), {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken(),
        'X-Requested-With': 'XMLHttpRequest'
      },
      body: JSON.stringify({
        name: nameInput.value.trim(),
        slug: slugInput.value.trim(),
        kind: kindInput.value,
        contact_email: emailInput.value.trim()
      })
    })
      .then(function (response) {
        return response.json().catch(function () { return {}; })
          .then(function (data) { return { ok: response.ok, data: data }; });
      })
      .then(function (result) {
        saveButton.disabled = false;

        if (!result.ok) {
          var lines = [];
          var errors = result.data.errors || {};

          Object.keys(errors).forEach(function (field) {
            errors[field].forEach(function (message) { lines.push(message); });
          });

          showError(lines.length ? lines : [result.data.detail || '—']);
          return;
        }

        var option = document.createElement('option');
        option.value = result.data.slug;
        option.textContent = result.data.label;
        issuerSelect.appendChild(option);
        issuerSelect.value = result.data.slug;
        fire(issuerSelect);

        nameInput.value = slugInput.value = emailInput.value = '';

        var instance = window.bootstrap &&
          window.bootstrap.Modal.getOrCreateInstance(modalElement);

        if (instance) {
          instance.hide();
        }

        issuerSelect.focus();
      })
      .catch(function () {
        saveButton.disabled = false;
        showError([modalElement.getAttribute('data-msg-network') || '—']);
      });
  });
}());
