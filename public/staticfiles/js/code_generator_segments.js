/*
 * code_generator_segments.js — los campos que dependen de otros en
 * /generate/code/ y las reglas del texto compuesto.
 *
 * Tres cosas, todas de pantalla (la validacion de verdad esta en el servidor,
 * en `CodeGeneratorForm.clean()` y `CodeGeneratorView._issue_code`):
 *
 *   1. Mostrar cada opcion solo cuando su casilla o su boton de radio esta
 *      marcado: `data-shown-when="#id"` (una casilla) y
 *      `data-shown-when-radio="nombre=VALOR"` (un radio). Sin JS se ve todo.
 *   2. La secuencia y el codigo aleatorio son excluyentes por defecto,
 *      porque hacen lo mismo (volver unico el codigo): marcar uno desmarca el
 *      otro, salvo con «Permitir varios identificadores». El hash se suma.
 *   3. Las iniciales se rellenan desde la referencia al marcarlas, y siguen
 *      a la referencia mientras nadie las edite a mano.
 *
 * Publica `GEACodeForm.needsComposed()`: si algo va a usar el texto compuesto
 * (certificar, el barcode en "Composed text" o el QR en "Composed text").
 * `code_generator_stepper.js` lo usa para quitar el paso de segmentos cuando
 * no hace falta.
 */
(function () {
  'use strict';

  var api = window.GEACodeForm = window.GEACodeForm || {};

  function byId(id) {
    return document.getElementById(id);
  }

  function checked(id) {
    var field = byId(id);
    return !!(field && field.checked);
  }

  function radioValue(name) {
    var field = document.querySelector('input[name="' + name + '"]:checked');
    return field ? field.value : '';
  }

  function fire(el) {
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  // ------------------------------------------------------------------
  // 1. Visibilidad condicionada
  // ------------------------------------------------------------------
  function syncVisibility() {
    Array.prototype.forEach.call(
      document.querySelectorAll('[data-shown-when]'),
      function (el) {
        var source = document.querySelector(el.getAttribute('data-shown-when'));
        el.classList.toggle('d-none', !(source && source.checked));
      }
    );

    Array.prototype.forEach.call(
      document.querySelectorAll('[data-shown-when-radio]'),
      function (el) {
        var parts = el.getAttribute('data-shown-when-radio').split('=');
        el.classList.toggle('d-none', radioValue(parts[0]) !== parts[1]);
      }
    );
  }

  // ------------------------------------------------------------------
  // 2. Identificadores unicos
  //
  // Los dos de la plataforma —secuencia y aleatorio— son redundantes: marcar
  // uno desmarca el otro, salvo con «Permitir varios identificadores». El hash
  // del documento es aparte y se suma a uno de ellos (hash + secuencia, o
  // hash + aleatorio). Es la misma regla que `CodeGeneratorForm.clean()`.
  // ------------------------------------------------------------------
  var sequenceBox = byId('id_include_sequence');
  var random = byId('id_include_random_code');
  var both = byId('id_allow_hash_and_random');

  function enforceExclusive(changed) {
    if (!sequenceBox || !random || (both && both.checked)) {
      return;
    }

    if (sequenceBox.checked && random.checked) {
      var other = changed === sequenceBox ? random : sequenceBox;
      other.checked = false;
      fire(other);
    }
  }

  if (sequenceBox && random) {
    sequenceBox.addEventListener('change', function () { enforceExclusive(sequenceBox); });
    random.addEventListener('change', function () { enforceExclusive(random); });

    if (both) {
      both.addEventListener('change', function () {
        // Quitar el permiso con los dos marcados deja la secuencia, que es el
        // identificador por defecto; el aleatorio es el que sobra.
        if (!both.checked) {
          enforceExclusive(sequenceBox);
        }
      });
    }
  }

  // Cada mecanismo dice si esta activo con palabras, no solo con color.
  var identifiersCard = byId('identifiersCard');
  var summaryEl = byId('identifiersSummary');

  function syncIdentifierStates() {
    if (!identifiersCard) {
      return;
    }

    var active = [];

    Array.prototype.forEach.call(
      identifiersCard.querySelectorAll('[data-identifier]'),
      function (block) {
        var box = block.querySelector('input[type="checkbox"]');
        var badge = block.querySelector('[data-identifier-state]');
        var visible = !block.classList.contains('d-none');
        var on = !!(box && box.checked && visible);

        if (badge) {
          badge.classList.toggle('is-active', on);
          badge.classList.toggle('is-inactive', !on);
          badge.textContent = (on ? '✓ ' : '○ ') +
            (identifiersCard.getAttribute(on ? 'data-msg-active' : 'data-msg-inactive') || '');
        }

        if (on) {
          var label = block.querySelector('label.fw-semibold');
          active.push(label ? label.textContent.trim() : '');
        }
      }
    );

    if (summaryEl) {
      summaryEl.textContent = active.length
        ? (identifiersCard.getAttribute('data-msg-summary') || '') + ' ' + active.join(' + ')
        : (identifiersCard.getAttribute('data-msg-summary-none') || '');
    }
  }

  // ------------------------------------------------------------------
  // 3. Iniciales por defecto desde la referencia
  // ------------------------------------------------------------------
  var reference = byId('id_reference');
  var includeInitials = byId('id_include_initials');
  var initials = byId('id_initials');
  var edited = !!(initials && initials.value);

  function stripAccents(value) {
    return (value || '').normalize('NFKD').replace(/[̀-ͯ]/g, '');
  }

  // Espejo de `services.codes.derive_initials`.
  function deriveInitials(text, maxLength) {
    maxLength = maxLength || 6;

    var words = stripAccents(text).toUpperCase().split(/[^A-Z0-9]+/).filter(Boolean);

    if (!words.length) {
      return '';
    }

    if (words.length === 1) {
      return words[0].slice(0, maxLength);
    }

    return words.map(function (word) { return word[0]; }).join('').slice(0, maxLength);
  }

  function fillInitials() {
    if (!initials || !includeInitials || !includeInitials.checked || edited) {
      return;
    }

    initials.value = deriveInitials(reference ? reference.value : '');
    initials.dispatchEvent(new Event('input', { bubbles: true }));
  }

  if (initials && includeInitials) {
    initials.addEventListener('input', function (event) {
      // Los `input` que dispara este mismo script no cuentan como edicion.
      if (event.isTrusted) {
        edited = !!initials.value;
      }
    });

    includeInitials.addEventListener('change', fillInitials);

    if (reference) {
      reference.addEventListener('input', fillInitials);
    }
  }

  // ------------------------------------------------------------------
  // Texto compuesto: quien lo necesita
  // ------------------------------------------------------------------
  api.needsComposed = function () {
    if (api.certifying && api.certifying()) {
      return true;
    }

    if (checked('id_generate_barcode') && radioValue('barcode_content') !== 'CUSTOM') {
      return true;
    }

    if (checked('id_generate_qr') && radioValue('qr_content') === 'CODE') {
      return true;
    }

    return false;
  };

  // Los identificadores y los segmentos solo se ofrecen cuando algo va a usar
  // el texto compuesto.
  function syncComposed() {
    Array.prototype.forEach.call(
      document.querySelectorAll('[data-needs-composed]'),
      function (el) {
        // Con un error del servidor dentro se queda a la vista: un error en
        // una seccion escondida no lo veria nadie.
        el.classList.toggle(
          'd-none',
          !api.needsComposed() && !el.querySelector('.invalid-feedback')
        );
      }
    );
  }

  function syncAll() {
    syncVisibility();
    syncComposed();
    syncIdentifierStates();
  }

  document.addEventListener('change', function () {
    syncAll();
    document.dispatchEvent(new CustomEvent('gea:segments-changed'));
  });

  document.addEventListener('gea:certify-changed', syncAll);

  syncAll();
}());
