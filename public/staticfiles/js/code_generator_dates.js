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
 * Las dos fechas son opcionales. Vaciar el vencimiento es decir «no vence»
 * y cuenta como edicion manual: cambiar luego la emision no lo vuelve a
 * rellenar, y el servidor tampoco (`CodeGeneratorForm.clean()`).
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

  // Un vencimiento distinto del calculado, o vacio habiendo emision, lo
  // decidio una persona (o el servidor lo devuelve asi tras un error).
  function decideManual() {
    if (!issued.value) {
      return;
    }
    setManual(!expires.value || expires.value !== text.addOneYear(issued.value));
  }

  decideManual();

  // Este script solo dispara `change` sobre el vencimiento, nunca `input`: un
  // `input` es siempre de quien lo edita.
  expires.addEventListener('input', function () {
    // Vaciarlo es «sin vencimiento»: manual, y no se vuelve a rellenar.
    // Escribir justo el calculado devuelve el control al calculo.
    setManual(!expires.value || expires.value !== text.addOneYear(issued.value));
  });

  // Tras restaurar un borrador, se vuelve a decidir si el vencimiento es manual.
  document.addEventListener('gea:draft-restored', function () {
    if (!isManual()) {
      decideManual();
    }
  });

  issued.addEventListener('input', recompute);
  issued.addEventListener('change', recompute);

}());
