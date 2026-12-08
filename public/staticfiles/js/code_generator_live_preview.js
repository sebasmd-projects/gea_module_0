/*
 * code_generator_live_preview.js — la tarjeta "Preview" de /generate/code/
 * dibuja lo que se esta configurando, no solo una muestra generica, y esta
 * siempre visible: no depende de "Certificar documento".
 *
 * Tres bloques:
 *   - "Barcode": el Code128 con su texto legible debajo;
 *   - "Visible text": el texto exacto que lleva el codigo de barras;
 *   - "QR code".
 *
 * Lo que se puede reflejar exacto, sin pedirle nada al servidor con efectos
 * secundarios:
 *   - el texto del barcode, cuando es "Custom text";
 *   - el contenido del QR, cuando es "Custom URL or text".
 *
 * Lo que compone "Segments" (NIT, iniciales, secuencia, hash del documento,
 * fecha, codigo aleatorio) se aproxima con un relleno del mismo ANCHO que
 * tendra el segmento real -- la secuencia autonoma y el codigo aleatorio no se
 * pueden adelantar sin reservar un valor de verdad en el servidor, y el hash
 * depende de un archivo que puede ni haberse subido todavia. La fecha si es
 * exacta: no depende de nada del servidor.
 */
(function () {
  'use strict';

  var card = document.getElementById('symbolPreviewCard');

  if (!card) {
    return;
  }

  var symbolsUrl = card.getAttribute('data-symbols-url') || '';
  var companyNit = card.getAttribute('data-company-nit') || '';
  var sequencePad = parseInt(card.getAttribute('data-sequence-pad'), 10) || 8;

  var barcodeWrap = document.getElementById('barcodePreviewWrap');
  var visibleTextWrap = document.getElementById('visibleTextWrap');
  var visibleText = document.getElementById('visibleTextPreview');
  var barcodeCaption = document.getElementById('barcodePreviewCaption');
  var qrWrap = document.getElementById('qrPreviewWrap');
  var barcodeImg = document.getElementById('barcodePreviewImg');
  var qrImg = document.getElementById('qrPreviewImg');

  if (!symbolsUrl || (!barcodeImg && !qrImg)) {
    return;
  }

  function byId(id) {
    return document.getElementById(id);
  }

  function fieldValue(id) {
    var field = byId(id);
    return field ? (field.value || '').trim() : '';
  }

  function radioValue(name) {
    var field = document.querySelector('input[name="' + name + '"]:checked');
    return field ? field.value : '';
  }

  function fieldChecked(id) {
    var field = byId(id);
    return !!(field && field.checked);
  }

  function stripAccents(value) {
    return (value || '').normalize('NFKD').replace(/[̀-ͯ]/g, '');
  }

  // Espejo de `services.codes.derive_initials`: solo para aproximar el
  // segmento en la vista previa, nunca lo que de verdad se emite.
  function deriveInitials(reference, maxLength) {
    maxLength = maxLength || 6;

    var cleaned = stripAccents(reference).toUpperCase();
    var words = cleaned.split(/[^A-Z0-9]+/).filter(Boolean);

    if (!words.length) {
      return '';
    }

    if (words.length === 1) {
      return words[0].slice(0, maxLength);
    }

    return words.map(function (word) { return word[0]; }).join('').slice(0, maxLength);
  }

  function filler(length, char) {
    length = Math.max(0, length || 0);
    return new Array(length + 1).join(char || 'X');
  }

  function todayDDMMYYYY() {
    var now = new Date();
    var day = String(now.getDate()).padStart(2, '0');
    var month = String(now.getMonth() + 1).padStart(2, '0');
    return day + month + now.getFullYear();
  }

  // Espejo de `services.codes.build_code_payload`: mismo orden de
  // segmentos, con relleno donde el valor real solo lo sabe el servidor.
  function composedPreviewPayload() {
    var segments = [];

    if (fieldChecked('id_include_nit') && companyNit) {
      segments.push(companyNit);
    }

    // Iniciales y secuencia son dos opciones, pero en el codigo forman un
    // solo segmento unido por "_" (`services.codes.build_code_payload`).
    var initials = fieldChecked('id_include_initials')
      ? (fieldValue('id_initials') || deriveInitials(fieldValue('id_reference')))
      : '';
    var sequence = fieldChecked('id_include_sequence')
      ? filler(sequencePad, '0')
      : '';
    var identity = [initials, sequence].filter(Boolean).join('_');

    if (identity) {
      segments.push(identity);
    }

    if (fieldChecked('id_include_document_hash')) {
      var hashLength = parseInt(fieldValue('id_hash_fragment_length'), 10) || 16;
      segments.push(filler(hashLength));
    }

    if (fieldChecked('id_include_date')) {
      segments.push(todayDDMMYYYY());
    }

    if (fieldChecked('id_include_random_code')) {
      var randomLength = parseInt(fieldValue('id_random_code_length'), 10) || 12;
      segments.push(filler(randomLength));
    }

    return segments.join(' ').trim();
  }

  function computePayloads() {
    var composed = composedPreviewPayload();

    var barcodeEnabled = fieldChecked('id_generate_barcode');
    var barcodeContent = radioValue('barcode_content') || 'COMPOSED';
    var barcodePayload = '';

    if (barcodeEnabled) {
      barcodePayload = barcodeContent === 'CUSTOM'
        ? fieldValue('id_barcode_custom_value')
        : composed;
    }

    var qrEnabled = fieldChecked('id_generate_qr');
    var qrContent = radioValue('qr_content') || 'VERIFICATION';
    var qrPayload = '';

    if (qrEnabled) {
      if (qrContent === 'CUSTOM') {
        qrPayload = fieldValue('id_qr_custom_value');
      } else if (qrContent === 'CODE') {
        qrPayload = composed;
      }
      // "VERIFICATION" no tiene nada que adelantar: no existe hasta
      // certificar, asi que se queda en la muestra por defecto.
    }

    return {
      barcodeEnabled: barcodeEnabled,
      barcodePayload: barcodePayload,
      qrEnabled: qrEnabled,
      qrPayload: qrPayload,
    };
  }

  function applyVisibility(payloads) {
    if (barcodeWrap) {
      barcodeWrap.classList.toggle('d-none', !payloads.barcodeEnabled);
    }
    if (visibleTextWrap) {
      visibleTextWrap.classList.toggle('d-none', !payloads.barcodeEnabled);
    }

    // El texto legible debajo del codigo y el texto exacto son lo mismo que
    // lleva el barcode: se actualizan al momento, sin esperar a la imagen.
    var text = payloads.barcodePayload;

    if (barcodeCaption) {
      barcodeCaption.textContent = text;
    }
    if (visibleText) {
      visibleText.textContent = text || '—';
    }
    if (qrWrap) {
      qrWrap.classList.toggle('d-none', !payloads.qrEnabled);
    }
  }

  var pending = null;

  function scheduleUpdate() {
    var payloads = computePayloads();

    // Mostrar u ocultar cada simbolo no depende de la red: se aplica ya.
    applyVisibility(payloads);

    if (pending) {
      window.clearTimeout(pending);
    }

    pending = window.setTimeout(function () {
      pending = null;

      // Sin el texto dentro de la imagen: se pinta debajo, en HTML.
      var query = ['text=0'];

      if (payloads.barcodePayload) {
        query.push('payload=' + encodeURIComponent(payloads.barcodePayload));
      }
      if (payloads.qrPayload) {
        query.push('qr_payload=' + encodeURIComponent(payloads.qrPayload));
      }

      fetch(symbolsUrl + (query.length ? '?' + query.join('&') : ''), {
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
        credentials: 'same-origin',
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error('HTTP ' + response.status);
          }
          return response.json();
        })
        .then(function (data) {
          var symbols = data && data.symbols;

          if (!symbols) {
            return;
          }

          if (barcodeImg && symbols.BARCODE) {
            barcodeImg.src = symbols.BARCODE.src;

            // Lo que dice el pie es lo que la imagen codifica de verdad: con
            // el texto aun vacio, la muestra con la que se dibuja.
            if (barcodeCaption && symbols.BARCODE.payload) {
              barcodeCaption.textContent = symbols.BARCODE.payload;
            }
          }
          if (qrImg && symbols.QR) {
            qrImg.src = symbols.QR.src;
          }
        })
        .catch(function (error) {
          if (window.console) {
            console.warn('Live preview symbols could not be reloaded', error);
          }
        });
    }, 350);
  }

  // Un solo escuchador sobre el formulario: los radios y las casillas que
  // otros scripts marcan o desmarcan tambien disparan `change`.
  var form = card.closest('form') || document;

  form.addEventListener('input', scheduleUpdate);
  form.addEventListener('change', scheduleUpdate);

  scheduleUpdate();
}());
