/*
 * code_generator_review.js — el paso final («Disposicion») de /generate/code/:
 * un resumen de solo lectura de todo lo elegido, con un enlace por bloque al
 * paso donde se cambia.
 *
 * Lee el propio formulario al entrar en el paso, no una copia: asi lo que se
 * ve aqui es exactamente lo que va a viajar. El texto visible y el contenido
 * del QR salen de `GEACodeForm.preview` (`code_generator_live_preview.js`),
 * con los segmentos dinamicos a su longitud final.
 *
 * Todo se escribe con `textContent`: lo que hay aqui lo teclea una persona.
 */
(function () {
  'use strict';

  var root = document.getElementById('reviewRoot');

  if (!root) {
    return;
  }

  var api = window.GEACodeForm = window.GEACodeForm || {};
  var msg = function (name) { return root.getAttribute('data-msg-' + name) || ''; };

  function byId(id) {
    return document.getElementById(id);
  }

  function value(id) {
    var field = byId(id);
    return field ? (field.value || '').trim() : '';
  }

  function checked(id) {
    var field = byId(id);
    return !!(field && field.checked);
  }

  function selectedText(id) {
    var select = byId(id);
    var option = select && select.options[select.selectedIndex];

    return option && option.value ? option.textContent.trim() : '';
  }

  function checkedRadioLabel(name) {
    var radio = document.querySelector('input[name="' + name + '"]:checked');
    var label = radio && document.querySelector('label[for="' + radio.id + '"]');

    return label ? label.textContent.trim() : '';
  }

  function yesNo(flag) {
    return flag ? msg('yes') : msg('no');
  }

  function block(title, step, rows) {
    var section = document.createElement('section');
    section.className = 'gea-review__block';

    var head = document.createElement('div');
    head.className = 'd-flex justify-content-between align-items-center gap-2';

    var heading = document.createElement('h3');
    heading.textContent = title;
    head.appendChild(heading);

    var edit = document.createElement('button');
    edit.type = 'button';
    edit.className = 'btn btn-outline-secondary btn-sm';
    edit.setAttribute('data-review-edit', step);
    edit.setAttribute('aria-label', msg('edit') + ': ' + title);

    var icon = document.createElement('i');
    icon.className = 'bi bi-pencil me-1';
    icon.setAttribute('aria-hidden', 'true');
    edit.appendChild(icon);
    edit.appendChild(document.createTextNode(msg('edit')));
    head.appendChild(edit);

    section.appendChild(head);

    var list = document.createElement('dl');
    list.className = 'gea-review__list';

    rows.forEach(function (row) {
      var term = document.createElement('dt');
      term.textContent = row[0];

      var detail = document.createElement('dd');

      if (Array.isArray(row[1])) {
        var ul = document.createElement('ul');
        ul.className = 'mb-0 ps-3';

        row[1].forEach(function (line) {
          var li = document.createElement('li');
          li.textContent = line;
          ul.appendChild(li);
        });

        detail.appendChild(ul);
      } else {
        detail.textContent = row[1] || msg('none');
      }

      list.appendChild(term);
      list.appendChild(detail);
    });

    section.appendChild(list);
    return section;
  }

  function build() {
    var certifying = !!(api.certifying && api.certifying());
    var preview = api.preview ? api.preview.state() : null;
    var title = byId('id_document_title');
    var file = byId('id_source_file');
    var holders = Array.prototype.map.call(
      document.querySelectorAll('#holdersPicker select[name="holders"] option'),
      function (option) { return option.textContent.trim(); }
    );

    root.textContent = '';

    root.appendChild(block(msg('reference'), 'reference', [
      [msg('reference'), window.GEACodeText
        ? window.GEACodeText.normalizeTitle(value('id_reference'))
        : value('id_reference')],
      [msg('description'), value('id_description')],
      [msg('certify'), yesNo(certifying)]
    ]));

    if (certifying) {
      root.appendChild(block(msg('information'), 'information', [
        [msg('type'), checkedRadioLabel('certificate_type')],
        [msg('file'), file && file.files && file.files[0] ? file.files[0].name : ''],
        [msg('title'), (title && (title.value.trim() || title.placeholder)) || ''],
        [msg('issued'), value('id_issued_at')],
        [msg('expires'), value('id_expires_at')],
        [msg('issuer'), byId('id_external_issuer') && !byId('id_external_issuer').disabled
          ? selectedText('id_external_issuer') : ''],
        [msg('holders'), holders.length ? holders : '']
      ]));
    }

    if (preview) {
      var identifiers = preview.segments
        .filter(function (segment) {
          return ['sequence', 'random', 'hash'].indexOf(segment.key) !== -1;
        })
        .map(function (segment) { return segment.label; });

      root.appendChild(block(msg('codes'), 'codes', [
        [msg('identifiers'), identifiers.length ? identifiers : ''],
        [msg('visible'), preview.barcodeEnabled
          ? preview.barcodeText + ' (' + preview.barcodeText.length + ' ' + msg('count') + ')'
          : msg('off')],
        [msg('qr'), preview.qrEnabled ? yesNo(true) : msg('off')],
        [msg('qr-encodes'), preview.qrEnabled ? preview.qrText : msg('off')],
        [msg('qr-logo'), preview.qrEnabled ? preview.logo.label : msg('off')]
      ]));
    }

    if (certifying) {
      var layout = selectedText('id_stamp_layout') || msg('default-layout');
      var placements = Array.prototype.map.call(
        document.querySelectorAll('#placementRows [data-placement-summary]'),
        function (el) { return el.textContent.trim(); }
      );

      root.appendChild(block(msg('document'), 'document', [
        [msg('layout'), layout],
        [msg('placements'), placements.length ? placements : msg('no-placements')]
      ]));
    }
  }

  root.addEventListener('click', function (event) {
    var button = event.target.closest('[data-review-edit]');

    if (button && api.goToStep) {
      api.goToStep(button.getAttribute('data-review-edit'));
    }
  });

  document.addEventListener('gea:step-shown', function (event) {
    if (event.detail === 'review') {
      build();
    }
  });
}());
