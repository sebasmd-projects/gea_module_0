/*
 * code_generator_stepper.js — /generate/code/ por pasos.
 *
 *   Referencia > Informacion > Codigos > Documento > Disposicion (revision)
 *
 * Sigue siendo **un solo formulario y un solo POST**: los pasos son
 * navegacion en el navegador. Sin este script los cinco paneles se ven
 * seguidos y el formulario se envia igual; por eso el indicador y los botones
 * Anterior / Siguiente nacen ocultos (`hidden`) y solo los muestra este script.
 *
 * Que pasos hay depende de lo que se elige: «Informacion» y «Documento» solo
 * existen si se certifica (`GEACodeForm.certifying()`, de
 * `code_generator_certify.js`): sin archivo no hay informacion que pedir ni
 * sobre que colocar nada. El ultimo paso disponible, la revision, es el que
 * lleva el boton de enviar.
 *
 * Cada paso valida lo suyo antes de dejar avanzar, con las mismas reglas que
 * el servidor (`CodeGeneratorForm.clean()`): esto evita ir y volver, no
 * sustituye a nada. Si el servidor devuelve errores, se abre el primer paso
 * que tenga alguno.
 *
 * Accesibilidad: al cambiar de paso el foco va al titulo del paso; el actual
 * lleva `aria-current="step"`; el estado de cada paso tambien se escribe (no
 * solo se colorea); todo se maneja con teclado, y Enter en un campo avanza en
 * vez de enviar el formulario a medias.
 */
(function () {
  'use strict';

  var form = document.getElementById('codeGeneratorForm');

  if (!form) {
    return;
  }

  var ORDER = ['reference', 'information', 'codes', 'document', 'review'];

  var panels = {};
  var items = {};

  ORDER.forEach(function (key) {
    panels[key] = form.querySelector('[data-step="' + key + '"]');
    items[key] = form.querySelector('[data-step-item="' + key + '"]');
  });

  var nav = form.querySelector('[data-stepper-nav]');
  var prevButton = form.querySelector('[data-step-prev]');
  var nextButton = form.querySelector('[data-step-next]');
  var submitButton = form.querySelector('[data-step-submit]');

  if (!nav || !prevButton || !nextButton || ORDER.some(function (key) { return !panels[key]; })) {
    return;
  }

  var api = window.GEACodeForm = window.GEACodeForm || {};
  var msg = function (name) { return form.getAttribute('data-msg-' + name) || ''; };
  var navMsg = function (name) { return nav.getAttribute('data-msg-' + name) || ''; };

  var current = ORDER[0];
  var shown = null;
  var done = {};
  // Pasos con un error que vino del servidor: se quedan disponibles aunque lo
  // que los hacia necesarios ya no este marcado, o el error quedaria oculto.
  var forced = {};

  function $(selector, root) {
    return (root || form).querySelector(selector);
  }

  function checked(id) {
    var el = document.getElementById(id);
    return !!(el && el.checked);
  }

  function radioValue(name) {
    var el = form.querySelector('input[name="' + name + '"]:checked');
    return el ? el.value : '';
  }

  function certifying() {
    return !!(api.certifying && api.certifying());
  }

  function needsComposed() {
    return !!(api.needsComposed && api.needsComposed());
  }

  function available(key) {
    if (forced[key]) {
      return true;
    }

    if (key === 'information' || key === 'document') {
      return certifying();
    }

    return true;
  }

  function availableSteps() {
    return ORDER.filter(available);
  }

  // ------------------------------------------------------------------
  // Validacion por paso. Cada regla devuelve {el, text}.
  // ------------------------------------------------------------------
  function genericProblems(panel) {
    var problems = [];

    Array.prototype.forEach.call(
      panel.querySelectorAll('input, select, textarea'),
      function (el) {
        // Lo que no se ve no se valida: los campos de una opcion no elegida
        // viajan, pero no bloquean.
        if (el.type === 'file' || el.disabled || el.offsetParent === null) {
          return;
        }

        if (!el.checkValidity()) {
          problems.push({ el: el, text: el.validationMessage || msg('required') });
        }
      }
    );

    return problems;
  }

  function expiryProblem() {
    var issued = document.getElementById('id_issued_at');
    var expires = document.getElementById('id_expires_at');

    if (issued && expires && issued.value && expires.value && expires.value < issued.value) {
      return [{ el: expires, text: msg('expiry') }];
    }

    return [];
  }

  var validators = {
    reference: function () {
      var problems = [];
      var reference = document.getElementById('id_reference');

      if (reference && !reference.value.trim()) {
        problems.push({ el: reference, text: msg('required') });
      }

      return problems;
    },

    information: function () {
      var file = document.getElementById('id_source_file');
      var hasFile = !!(file && file.files && file.files.length);

      if (certifying() && !hasFile) {
        return [{ el: file, text: msg('file') }].concat(expiryProblem());
      }

      return expiryProblem();
    },

    codes: function () {
      var problems = [];
      var barcode = checked('id_generate_barcode');
      var qr = checked('id_generate_qr');

      if (!barcode && !qr) {
        problems.push({
          el: document.getElementById('id_generate_barcode'),
          text: msg('symbol')
        });
      }

      if (barcode && radioValue('barcode_content') === 'CUSTOM') {
        var text = document.getElementById('id_barcode_custom_value');

        if (text && !text.value.trim()) {
          problems.push({ el: text, text: msg('barcode-text') });
        }
      }

      if (qr && radioValue('qr_content') === 'CUSTOM') {
        var qrText = document.getElementById('id_qr_custom_value');

        if (qrText && !qrText.value.trim()) {
          problems.push({ el: qrText, text: msg('qr-text') });
        }
      }

      if (qr && radioValue('qr_logo_mode') === 'CUSTOM') {
        var image = document.getElementById('id_qr_logo_image');

        if (image && !(image.files && image.files.length)) {
          problems.push({ el: image, text: msg('qr-logo') });
        }
      }

      if (radioValue('qr_logo_mode') === 'ISSUER') {
        var logo = document.getElementById('id_qr_logo_issuer_logo');

        if (logo && !logo.value) {
          problems.push({
            el: document.querySelector('input[name="qr_logo_mode"][value="ISSUER"]'),
            text: msg('issuer-logo')
          });
        }
      }

      if (needsComposed()) {
        var ids = [
          'id_include_nit', 'id_include_initials', 'id_include_sequence',
          'id_include_document_hash', 'id_include_date', 'id_include_random_code'
        ];

        if (!ids.some(checked)) {
          problems.push({ el: document.getElementById(ids[0]), text: msg('segment') });
        }

        // Los dos identificadores de la plataforma, a la vez, solo con permiso.
        if (checked('id_include_sequence') && checked('id_include_random_code') &&
            !checked('id_allow_hash_and_random')) {
          problems.push({
            el: document.getElementById('id_include_random_code'),
            text: msg('identifiers-many')
          });
        }
      }

      if (api.preview && barcode) {
        var current = api.preview.state();

        if (current.barcodeText.length > api.preview.barcodeMax) {
          problems.push({
            el: document.getElementById('id_generate_barcode'),
            text: msg('too-long')
          });
        }
      }

      return problems;
    },

    document: function () {
      return [];
    },

    review: function () {
      return [];
    }
  };

  function problemsFor(key) {
    var panel = panels[key];

    // Las posiciones tienen campos de coordenadas con paso decimal que el
    // navegador marcaria como erroneos sin serlo: se validan en el servidor.
    var generic = key === 'document' ? [] : genericProblems(panel);
    var specific = validators[key]();

    // Un mismo campo no se cuenta dos veces.
    specific.forEach(function (problem) {
      generic = generic.filter(function (other) { return other.el !== problem.el; });
    });

    return generic.concat(specific);
  }

  function clearErrors(key) {
    var panel = panels[key];
    var box = $('[data-step-errors]', panel);

    if (box) {
      box.hidden = true;
      box.textContent = '';
    }

    Array.prototype.forEach.call(
      panel.querySelectorAll('[aria-invalid="true"]'),
      function (el) {
        el.removeAttribute('aria-invalid');
        el.classList.remove('is-invalid');
      }
    );
  }

  function showErrors(key, problems) {
    var panel = panels[key];
    var box = $('[data-step-errors]', panel);

    clearErrors(key);

    if (box) {
      var title = document.createElement('div');
      title.className = 'fw-semibold mb-1';
      title.textContent = msg('fix');
      box.appendChild(title);

      var list = document.createElement('ul');
      list.className = 'mb-0 ps-3';

      problems.forEach(function (problem) {
        var li = document.createElement('li');
        li.textContent = problem.text;
        list.appendChild(li);
      });

      box.appendChild(list);
      box.hidden = false;
    }

    problems.forEach(function (problem) {
      if (problem.el) {
        problem.el.setAttribute('aria-invalid', 'true');
        problem.el.classList.add('is-invalid');
      }
    });

    var first = problems[0] && problems[0].el;

    if (first && first.focus && first.offsetParent !== null) {
      first.focus();
    }
  }

  // ------------------------------------------------------------------
  // Pintar
  // ------------------------------------------------------------------
  function render(moveFocus) {
    var steps = availableSteps();

    if (steps.indexOf(current) === -1) {
      current = steps[0];
    }

    var index = steps.indexOf(current);

    ORDER.forEach(function (key) {
      var visible = key === current;
      var isAvailable = steps.indexOf(key) !== -1;
      var item = items[key];
      var button = $('button', item);
      var state = $('[data-step-state]', item);

      panels[key].hidden = !visible;
      item.hidden = !isAvailable;

      if (!isAvailable) {
        return;
      }

      var position = steps.indexOf(key);
      var number = $('.gea-step__n', item);

      number.textContent = done[key] && !visible ? '✓' : String(position + 1);
      item.classList.toggle('is-current', visible);
      item.classList.toggle('is-done', !!done[key] && !visible);

      if (visible) {
        button.setAttribute('aria-current', 'step');
        state.textContent = navMsg('current');
      } else {
        button.removeAttribute('aria-current');
        state.textContent = done[key] ? navMsg('done') : navMsg('todo');
      }
    });

    prevButton.hidden = index === 0;
    nextButton.hidden = index === steps.length - 1;
    submitButton.hidden = index !== steps.length - 1;
    nav.hidden = false;

    // Solo al cambiar de paso: `render()` tambien corre con cada cambio de un
    // campo, y repintar la vista previa del PDF en cada tecla sobra.
    if (shown !== current) {
      shown = current;

      if (current === 'document') {
        repaintStampPreview();
      }

      document.dispatchEvent(new CustomEvent('gea:step-shown', { detail: current }));
    }

    if (moveFocus) {
      var title = $('[data-step-title]', panels[current]);

      if (title) {
        title.focus();
      }
    }
  }

  function repaintStampPreview() {
    // El lienzo de la vista previa mide el ancho disponible al construirse
    // (`clientWidth`), y un panel oculto da 0: iniciado mientras el paso
    // estaba oculto se quedaria mas estrecho de lo que le toca. Se repinta ya
    // visible; `requestAnimationFrame` espera a que el navegador aplique el
    // cambio antes de medir.
    var workspace = document.getElementById('layoutWorkspace');
    var root = workspace && workspace.querySelector('[data-gea-preview]');
    var instance = root && window.GEAStampPreview &&
      window.GEAStampPreview.instance(root);

    if (instance) {
      window.requestAnimationFrame(function () { instance.render(); });
    }
  }

  // ------------------------------------------------------------------
  // Navegacion
  // ------------------------------------------------------------------
  function show(key, moveFocus) {
    current = key;
    render(moveFocus);
  }

  /**
   * Va al paso `target`, validando de camino los que se saltan. Si alguno
   * falla se queda en el: nunca se llega a un paso con uno anterior roto.
   * Devuelve true si llego.
   */
  function goTo(target, moveFocus) {
    var steps = availableSteps();
    var from = steps.indexOf(current);
    var to = steps.indexOf(target);

    if (to === -1) {
      return false;
    }

    for (var i = from; i < to; i += 1) {
      var key = steps[i];
      var problems = problemsFor(key);

      if (problems.length) {
        show(key, false);
        showErrors(key, problems);
        return false;
      }

      clearErrors(key);
      done[key] = true;
    }

    show(target, moveFocus !== false);
    return true;
  }

  function step(delta) {
    var steps = availableSteps();
    var target = steps[steps.indexOf(current) + delta];

    if (target) {
      goTo(target);
    }
  }

  prevButton.addEventListener('click', function () { step(-1); });
  nextButton.addEventListener('click', function () { step(1); });

  ORDER.forEach(function (key) {
    var button = $('button', items[key]);

    button.addEventListener('click', function () {
      goTo(key);
    });
  });

  // Enter en un campo: avanza, no envia el formulario a medias. En el ultimo
  // paso deja enviar. Los botones y las cajas de texto largo conservan lo suyo.
  form.addEventListener('keydown', function (event) {
    if (event.key !== 'Enter' || event.defaultPrevented) {
      return;
    }

    var target = event.target;

    if (!target || target.tagName === 'TEXTAREA' || target.tagName === 'BUTTON' ||
        target.type === 'submit' || target.type === 'button' ||
        target.type === 'search') {
      return;
    }

    var steps = availableSteps();

    if (current !== steps[steps.length - 1]) {
      event.preventDefault();
      step(1);
    }
  });

  // Envio: se valida todo, en orden, y se abre el primer paso con un fallo.
  // Va en la fase de captura de `window` para llegar antes que
  // `busy_buttons.js` (captura de `document`), que marcaria el boton como
  // ocupado aunque aqui se cancele el envio.
  window.addEventListener('submit', function (event) {
    if (event.target !== form) {
      return;
    }

    var steps = availableSteps();

    for (var i = 0; i < steps.length; i += 1) {
      var problems = problemsFor(steps[i]);

      if (problems.length) {
        event.preventDefault();
        event.stopImmediatePropagation();
        show(steps[i], false);
        showErrors(steps[i], problems);
        return;
      }
    }
  }, true);

  // Lo que cambia que pasos hay.
  document.addEventListener('gea:certify-changed', function () { render(false); });
  document.addEventListener('gea:segments-changed', function () { render(false); });
  form.addEventListener('change', function () { render(false); });

  // ------------------------------------------------------------------
  // Arranque: el primer paso con un error del servidor, o el primero.
  // ------------------------------------------------------------------
  function firstStepWithServerError() {
    var hinted = form.getAttribute('data-error-step');

    for (var i = 0; i < ORDER.length; i += 1) {
      var key = ORDER[i];

      if (panels[key].querySelector('.invalid-feedback')) {
        forced[key] = true;
      }
    }

    for (var j = 0; j < ORDER.length; j += 1) {
      if (forced[ORDER[j]]) {
        return ORDER[j];
      }
    }

    if (hinted && panels[hinted]) {
      forced[hinted] = true;
      return hinted;
    }

    return null;
  }

  var errorStep = firstStepWithServerError();

  if (errorStep) {
    // Los pasos anteriores se dan por vistos: el usuario ya los relleno.
    ORDER.slice(0, ORDER.indexOf(errorStep)).forEach(function (key) {
      if (available(key)) {
        done[key] = true;
      }
    });

    show(errorStep, true);
  } else {
    render(false);
  }

  api.goToStep = goTo;
  api.currentStep = function () { return current; };

  // Para el borrador: abre un paso sin validar, dando por vistos los anteriores.
  api.restoreStep = function (key) {
    var steps = availableSteps();

    if (steps.indexOf(key) === -1) {
      return;
    }

    steps.slice(0, steps.indexOf(key)).forEach(function (previous) {
      done[previous] = true;
    });

    show(key, false);
  };
  api.availableSteps = availableSteps;
}());
