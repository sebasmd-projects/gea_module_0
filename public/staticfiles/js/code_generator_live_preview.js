/*
 * code_generator_live_preview.js — la tarjeta «Preview» del paso Codigos de
 * /generate/code/ dibuja lo que se esta configurando, no una muestra generica.
 *
 *   - Codigo de barras, con su texto legible debajo.
 *   - Texto visible: el que lleva el barcode, con su longitud real contra el
 *     maximo de Code128 (`BARCODE_MAX_LENGTH`) y el recomendado.
 *   - QR: su imagen —con el logo elegido, dibujada por el servidor—, el
 *     contenido textual que codifica, los segmentos que lo componen y de donde
 *     sale cada valor dinamico.
 *
 * Lo que se puede reflejar exacto se refleja exacto (texto propio, URL propia,
 * fecha). Lo que solo sabe el servidor —la secuencia y el aleatorio, que se
 * reservan al generar; el hash, que sale del archivo— se aproxima con un
 * relleno de la **longitud final** del segmento, que es lo que importa para
 * contar caracteres. Espejo de `services.codes.build_code_payload`.
 *
 * Publica `GEACodeForm.preview` para el paso de revision.
 */
(function () {
  'use strict';

  var card = document.getElementById('symbolPreviewCard');

  if (!card) {
    return;
  }

  var api = window.GEACodeForm = window.GEACodeForm || {};

  var symbolsUrl = card.getAttribute('data-symbols-url') || '';
  var companyNit = card.getAttribute('data-company-nit') || '';
  var sequencePad = parseInt(card.getAttribute('data-sequence-pad'), 10) || 8;
  var barcodeMax = parseInt(card.getAttribute('data-barcode-max'), 10) || 80;
  var barcodeRecommended = parseInt(card.getAttribute('data-barcode-recommended'), 10) || 48;
  var verificationUrl = card.getAttribute('data-verification-url') || '';

  var msg = function (name) { return card.getAttribute('data-msg-' + name) || ''; };

  var barcodeWrap = document.getElementById('barcodePreviewWrap');
  var visibleTextWrap = document.getElementById('visibleTextWrap');
  var visibleText = document.getElementById('visibleTextPreview');
  var visibleCount = document.getElementById('visibleTextCount');
  var visibleNote = document.getElementById('visibleTextNote');
  var barcodeCaption = document.getElementById('barcodePreviewCaption');
  var qrWrap = document.getElementById('qrPreviewWrap');
  var barcodeImg = document.getElementById('barcodePreviewImg');
  var qrImg = document.getElementById('qrPreviewImg');
  var qrOverlay = document.getElementById('qrLogoOverlay');
  var qrContentText = document.getElementById('qrContentText');
  var qrSegmentsList = document.getElementById('qrSegmentsList');
  var qrLogoLabel = document.getElementById('qrLogoLabel');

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

  function certifying() {
    return !!(api.certifying && api.certifying());
  }

  function stripAccents(value) {
    return (value || '').normalize('NFKD').replace(/[̀-ͯ]/g, '');
  }

  // Espejo de `services.codes.derive_initials`.
  function deriveInitials(reference, maxLength) {
    maxLength = maxLength || 6;

    var words = stripAccents(reference).toUpperCase().split(/[^A-Z0-9]+/).filter(Boolean);

    if (!words.length) {
      return '';
    }

    if (words.length === 1) {
      return words[0].slice(0, maxLength);
    }

    return words.map(function (word) { return word[0]; }).join('').slice(0, maxLength);
  }

  function filler(length, char) {
    return new Array(Math.max(0, length || 0) + 1).join(char || 'X');
  }

  function todayDDMMYYYY() {
    var now = new Date();
    var day = String(now.getDate()).padStart(2, '0');
    var month = String(now.getMonth() + 1).padStart(2, '0');
    return day + month + now.getFullYear();
  }

  function text(value) {
    return (window.GEACodeText ? window.GEACodeText.normalizeTitle(value) : value);
  }

  // ------------------------------------------------------------------
  // Segmentos y texto compuesto
  // ------------------------------------------------------------------
  // Cada segmento dice que es, su valor y de donde sale: `kind` es 'fixed'
  // (se conoce ya), 'dynamic' (se reserva al generar) o 'file' (sale del
  // archivo). El payload une los valores en el orden canonico, y iniciales y
  // secuencia forman un solo segmento unido por «_».
  function segments() {
    var list = [];

    if (fieldChecked('id_include_nit') && companyNit) {
      list.push({ key: 'nit', label: msg('seg-nit'), value: companyNit, kind: 'fixed' });
    }

    var initials = fieldChecked('id_include_initials')
      ? (fieldValue('id_initials') || deriveInitials(text(fieldValue('id_reference'))))
      : '';
    var sequence = fieldChecked('id_include_sequence') ? filler(sequencePad, '0') : '';

    if (initials) {
      list.push({ key: 'initials', label: msg('seg-initials'), value: initials, kind: 'fixed', joined: true });
    }

    if (sequence) {
      list.push({ key: 'sequence', label: msg('seg-sequence'), value: sequence, kind: 'dynamic', joined: true });
    }

    if (fieldChecked('id_include_document_hash') && certifying()) {
      var hashLength = parseInt(fieldValue('id_hash_fragment_length'), 10) || 16;
      list.push({ key: 'hash', label: msg('seg-hash'), value: filler(hashLength), kind: 'file' });
    }

    if (fieldChecked('id_include_date')) {
      list.push({ key: 'date', label: msg('seg-date'), value: todayDDMMYYYY(), kind: 'fixed' });
    }

    if (fieldChecked('id_include_random_code')) {
      var randomLength = parseInt(fieldValue('id_random_code_length'), 10) || 12;
      list.push({ key: 'random', label: msg('seg-random'), value: filler(randomLength), kind: 'dynamic' });
    }

    return list;
  }

  function composed(list) {
    var parts = [];
    var identity = [];

    list.forEach(function (segment) {
      if (segment.joined) {
        identity.push(segment.value);
        return;
      }

      if (identity.length && segment.key !== 'nit') {
        parts.push(identity.join('_'));
        identity = [];
      }

      parts.push(segment.value);
    });

    if (identity.length) {
      parts.push(identity.join('_'));
    }

    return parts.join(' ').trim();
  }

  // ------------------------------------------------------------------
  // Que se codifica en cada simbolo
  // ------------------------------------------------------------------
  function state() {
    var list = segments();
    var code = composed(list);

    var barcodeEnabled = fieldChecked('id_generate_barcode');
    var barcodeContent = radioValue('barcode_content') || 'COMPOSED';
    var barcodeText = '';

    if (barcodeEnabled) {
      // Certificar siempre estampa el codigo compuesto, nunca un texto propio.
      barcodeText = (barcodeContent === 'CUSTOM' && !certifying())
        ? fieldValue('id_barcode_custom_value')
        : code;
    }

    var qrEnabled = fieldChecked('id_generate_qr');
    var qrContent = radioValue('qr_content') || 'VERIFICATION';
    var qrText = '';
    var qrSegments = [];

    if (qrEnabled) {
      if (qrContent === 'CUSTOM') {
        qrText = fieldValue('id_qr_custom_value');
        qrSegments = [{ label: msg('seg-custom'), value: qrText || '—', kind: 'fixed' }];
      } else if (qrContent === 'CODE') {
        qrText = code;
        qrSegments = list;
      } else {
        qrText = verificationUrl.replace('{id}', msg('id-placeholder'));
        qrSegments = [{ label: msg('seg-url'), value: qrText, kind: 'dynamic', partial: true }];
      }
    }

    return {
      segments: list,
      composed: code,
      barcodeEnabled: barcodeEnabled,
      barcodeText: barcodeText,
      qrEnabled: qrEnabled,
      qrContent: qrContent,
      qrText: qrText,
      qrSegments: qrSegments,
      logo: logoState()
    };
  }

  // El logo elegido: lo que se pide al servidor y como se llama.
  var customLogo = { key: '', url: '' };

  function logoState() {
    var mode = radioValue('qr_logo_mode') || 'DEFAULT';
    var result = { mode: mode, param: 'gea', label: msg('logo-gea'), overlay: '' };

    if (mode === 'NONE') {
      result.param = 'none';
      result.label = msg('logo-none');
    } else if (mode === 'CUSTOM') {
      result.param = 'none';
      result.label = msg('logo-custom');
      result.overlay = customLogo.url;
    } else if (mode === 'ISSUER') {
      var chosen = fieldValue('id_qr_logo_issuer_logo');
      result.label = msg('logo-issuer');

      if (chosen) {
        result.param = chosen;
      }
    }

    return result;
  }

  // Imagen propia aun sin subir: se lee en el navegador y se superpone. El
  // servidor no la tiene hasta que se envia el formulario.
  var fileInput = byId('id_qr_logo_image');

  function readCustomLogo() {
    var file = fileInput && fileInput.files && fileInput.files[0];

    if (!file) {
      customLogo = { key: '', url: '' };
      return;
    }

    var key = [file.name, file.size, file.lastModified].join('|');

    if (key === customLogo.key) {
      return;
    }

    customLogo = { key: key, url: '' };

    var reader = new FileReader();

    reader.onload = function () {
      if (customLogo.key === key) {
        customLogo.url = String(reader.result || '');
        render(state());
      }
    };

    reader.readAsDataURL(file);
  }

  // ------------------------------------------------------------------
  // Pintado inmediato (no depende de la red)
  // ------------------------------------------------------------------
  function interpolate(template, values) {
    return String(template || '').replace(/\{(\w+)\}/g, function (all, name) {
      return Object.prototype.hasOwnProperty.call(values, name) ? values[name] : all;
    });
  }

  function dynamicNote(segment) {
    if (segment.kind === 'dynamic') {
      return msg('dynamic');
    }
    if (segment.kind === 'file') {
      return msg('from-file');
    }
    return msg('fixed');
  }

  function renderSegments(items) {
    if (!qrSegmentsList) {
      return;
    }

    qrSegmentsList.textContent = '';

    items.forEach(function (segment) {
      var li = document.createElement('li');

      var label = document.createElement('span');
      label.className = 'fw-semibold';
      label.textContent = segment.label;

      var value = document.createElement('code');
      value.textContent = segment.value + ' (' + String(segment.value).length + ')';

      var note = document.createElement('span');
      note.className = 'text-muted';
      note.textContent = '· ' + dynamicNote(segment);

      li.appendChild(label);
      li.appendChild(value);
      li.appendChild(note);
      qrSegmentsList.appendChild(li);
    });
  }

  function render(current) {
    if (barcodeWrap) {
      barcodeWrap.classList.toggle('d-none', !current.barcodeEnabled);
    }
    if (visibleTextWrap) {
      visibleTextWrap.classList.toggle('d-none', !current.barcodeEnabled);
    }
    if (qrWrap) {
      qrWrap.classList.toggle('d-none', !current.qrEnabled);
    }

    // Texto legible y texto exacto: lo mismo que lleva el barcode, al momento.
    if (barcodeCaption) {
      barcodeCaption.textContent = current.barcodeText;
    }

    if (visibleText) {
      visibleText.textContent = current.barcodeText || '—';
    }

    var length = current.barcodeText.length;

    if (visibleCount) {
      visibleCount.textContent = length + ' / ' + barcodeMax;
      visibleCount.className = 'small ' + (
        length > barcodeMax ? 'text-danger fw-bold'
          : (length > barcodeRecommended ? 'text-warning-emphasis fw-semibold' : 'text-muted')
      );
    }

    if (visibleNote) {
      var note = '';

      if (length > barcodeMax) {
        note = '✖ ' + interpolate(msg('over'), { max: barcodeMax });
        visibleNote.className = 'small mt-1 text-danger';
      } else if (length > barcodeRecommended) {
        note = '⚠ ' + interpolate(msg('wide'), { rec: barcodeRecommended });
        visibleNote.className = 'small mt-1 text-warning-emphasis';
      }

      visibleNote.textContent = note;
    }

    if (qrContentText) {
      qrContentText.textContent = current.qrText || '—';
    }

    renderSegments(current.qrSegments);

    if (qrLogoLabel) {
      qrLogoLabel.textContent = current.logo.label;
    }

    if (qrOverlay) {
      var overlay = current.logo.overlay;
      qrOverlay.hidden = !overlay;

      if (overlay) {
        qrOverlay.src = overlay;
      }
    }
  }

  // ------------------------------------------------------------------
  // Simbolos: los dibuja el servidor (con el mismo QR que al certificar)
  // ------------------------------------------------------------------
  var pending = null;
  var sequence = 0;

  function schedule() {
    readCustomLogo();

    var current = state();
    render(current);

    if (pending) {
      window.clearTimeout(pending);
    }

    pending = window.setTimeout(function () {
      pending = null;

      var token = ++sequence;
      var query = ['text=0'];

      if (current.barcodeText) {
        query.push('payload=' + encodeURIComponent(current.barcodeText));
      }
      if (current.qrText && current.qrContent !== 'VERIFICATION') {
        query.push('qr_payload=' + encodeURIComponent(current.qrText));
      }

      query.push('logo=' + encodeURIComponent(current.logo.param));

      fetch(symbolsUrl + '?' + query.join('&'), {
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
        credentials: 'same-origin'
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error('HTTP ' + response.status);
          }
          return response.json();
        })
        .then(function (data) {
          var symbols = data && data.symbols;

          // Llego una peticion mas nueva: esta ya no vale.
          if (!symbols || token !== sequence) {
            return;
          }

          if (barcodeImg && symbols.BARCODE) {
            barcodeImg.src = symbols.BARCODE.src;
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

  api.preview = {
    state: state,
    barcodeMax: barcodeMax,
    barcodeRecommended: barcodeRecommended
  };

  var form = card.closest('form') || document;

  form.addEventListener('input', schedule);
  form.addEventListener('change', schedule);
  document.addEventListener('gea:logo-changed', schedule);
  document.addEventListener('gea:certify-changed', schedule);

  schedule();
}());
