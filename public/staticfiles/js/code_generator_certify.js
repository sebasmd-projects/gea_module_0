/*
 * code_generator_certify.js — que cambia en /generate/code/ segun se elija
 * "Certificar documento" en Identificacion.
 *
 * El hash del documento (identificador del codigo) y la URL publica de
 * verificacion (simbolos) no significan nada sin un archivo que certificar.
 * Los pasos de informacion y de documento tampoco, pero esos los quita
 * `code_generator_stepper.js`, que es quien sabe de pasos: este script solo
 * mueve clases y atributos de los campos y publica `GEACodeForm.certifying()`
 * para los demas. La validacion de verdad sigue en
 * `CodeGeneratorForm.clean()`, que exige exactamente lo mismo en el servidor.
 */
(function () {
  'use strict';

  var toggle = document.getElementById('id_certify_document');

  if (!toggle) {
    return;
  }

  var api = window.GEACodeForm = window.GEACodeForm || {};

  api.certifying = function () {
    return toggle.checked;
  };

  var documentHashField = document.getElementById('documentHashField');
  var includeHash = document.getElementById('id_include_document_hash');
  var verificationRow = document.querySelector('[data-verification-option]');
  var verificationInput = verificationRow
    ? verificationRow.querySelector('input[type="radio"]')
    : null;

  function setHidden(el, hidden) {
    if (el) {
      el.classList.toggle('d-none', hidden);
    }
  }

  // Si fue este script quien cambio el QR a "Composed text" al desmarcar la
  // certificacion, volver a marcarla lo devuelve a la URL publica, que es lo
  // que el operador habia elegido (es el valor por defecto del formulario).
  var autoSwitched = false;

  function fire(el) {
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  var hashTouched = !!(includeHash && includeHash.checked);

  if (includeHash) {
    includeHash.addEventListener('change', function (event) {
      if (event.isTrusted) {
        hashTouched = true;
      }
    });
  }

  function sync() {
    var certifying = toggle.checked;

    setHidden(documentHashField, !certifying);

    if (!certifying && includeHash && includeHash.checked) {
      includeHash.checked = false;
      fire(includeHash);
    }

    // Al certificar, el codigo lleva «hash + (secuencia o aleatorio)»: el hash
    // se marca solo, una vez, y si quien emite lo quita no se le vuelve a
    // poner. Es una comodidad de pantalla; el servidor no lo exige.
    if (certifying && includeHash && !hashTouched && !includeHash.checked) {
      includeHash.checked = true;
      fire(includeHash);
    }

    if (verificationRow) {
      // La opcion no vale sin certificar (`CodeGeneratorForm.clean()` la
      // rechaza igual), asi que ni se ofrece: `d-none` la quita de la vista y
      // `disabled` impide dejarla marcada por teclado.
      setHidden(verificationRow, !certifying);

      if (verificationInput) {
        verificationInput.disabled = !certifying;

        if (!certifying && verificationInput.checked) {
          var fallback = document.querySelector(
            'input[name="qr_content"][value="CODE"]'
          );

          if (fallback) {
            fallback.checked = true;
            autoSwitched = true;
            fire(fallback);
          }
        } else if (certifying && autoSwitched) {
          autoSwitched = false;

          var current = document.querySelector('input[name="qr_content"]:checked');

          if (current && current.value === 'CODE') {
            verificationInput.checked = true;
            fire(verificationInput);
          }
        }
      }
    }

    document.dispatchEvent(new CustomEvent('gea:certify-changed'));
  }

  toggle.addEventListener('change', sync);
  sync();
}());
