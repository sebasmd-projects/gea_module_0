/*
 * code_generator_dates.js — las fechas del paso «Informacion» de
 * /generate/code/.
 *
 * La fecha de vencimiento es **un anio despues de la de emision** y sigue
 * siendo editable. Si cambia la emision, el vencimiento se recalcula solo
 * mientras nadie lo haya tocado a mano: un vencimiento personalizado no se
 * sobrescribe. El 29 de febrero + 1 anio cae en el 28 (`addOneYear`, de
 * `code_generator_text.js`, espejo de `services.codes.add_one_year`).
 *
 * El servidor aplica la misma regla si el vencimiento llega vacio y hay
 * emision (`CodeGeneratorForm.clean()`): esto solo evita ir y volver.
 */
(function () {
  'use strict';

  var issued = document.getElementById('id_issued_at');
  var expires = document.getElementById('id_expires_at');
  var text = window.GEACodeText;

  if (!issued || !expires || !text) {
    return;
  }

  // Marca de edicion manual: el vencimiento que no coincide con el calculado.
  // Se guarda en un `data-` para que se vea y para que el borrador la restaure.
  function isManual() {
    return expires.getAttribute('data-manual') === '1';
  }

  function setManual(value) {
    if (value) {
      expires.setAttribute('data-manual', '1');
    } else {
      expires.removeAttribute('data-manual');
    }
  }

  function recompute() {
    if (isManual() || !issued.value) {
      return;
    }

    var next = text.addOneYear(issued.value);

    if (next && expires.value !== next) {
      expires.value = next;
      expires.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }

  // Al cargar: un vencimiento que ya es distinto del calculado lo puso una
  // persona (o el servidor lo devuelve tras un error): se respeta.
  if (expires.value && issued.value) {
    setManual(expires.value !== text.addOneYear(issued.value));
  }

  // Este script solo dispara `change` sobre el vencimiento, nunca `input`: un
  // `input` es siempre de quien lo edita.
  expires.addEventListener('input', function () {
    // Vaciarlo devuelve el control al calculo; cualquier otro valor distinto
    // del calculado es manual.
    setManual(!!expires.value && expires.value !== text.addOneYear(issued.value));

    if (!expires.value) {
      recompute();
    }
  });

  // Tras restaurar un borrador, se vuelve a decidir si el vencimiento es manual.
  document.addEventListener('gea:draft-restored', function () {
    if (expires.value && issued.value && !isManual()) {
      setManual(expires.value !== text.addOneYear(issued.value));
    }
  });

  issued.addEventListener('input', recompute);
  issued.addEventListener('change', recompute);

  if (!expires.value) {
    recompute();
  }
}());
