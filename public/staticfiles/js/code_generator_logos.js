/*
 * code_generator_logos.js — el logo institucional del emisor en el paso
 * «Codigos» de /generate/code/.
 *
 * Con un emisor elegido (tipo «generico» + emisor, en el paso «Informacion»)
 * aparece la opcion de logo «Logo institucional Emisor»: miniaturas de los
 * logos de ese emisor (hasta 3), con el predeterminado —o, sin predeterminado,
 * el ultimo que se subio— preseleccionado. Se puede elegir otro, subir uno
 * nuevo (si el endpoint lo deja: `code_gen:issuer_logos`) y marcar el elegido
 * como predeterminado (`code_gen:issuer_logo_default`).
 *
 * Lo elegido viaja en `qr_logo_issuer_logo` (un campo oculto) y **el servidor
 * comprueba que el logo sea del emisor elegido**: esto solo es la pantalla.
 * Los botones de subir y marcar solo existen para quien tiene permiso, pero el
 * control esta en el servidor, que responde 404 a los demas.
 */
(function () {
  'use strict';

  var block = document.getElementById('issuerLogoBlock');
  var option = document.getElementById('issuerLogoOption');
  var issuerSelect = document.getElementById('id_external_issuer');
  var hidden = document.getElementById('id_qr_logo_issuer_logo');

  if (!block || !option || !issuerSelect || !hidden) {
    return;
  }

  var list = document.getElementById('issuerLogoList');
  var status = document.getElementById('issuerLogoStatus');
  var fileInput = document.getElementById('issuerLogoFile');
  var uploadButton = document.getElementById('issuerLogoUpload');
  var defaultButton = document.getElementById('issuerLogoMakeDefault');
  var optionRadio = option.querySelector('input[type="radio"]');

  var msg = function (name) { return block.getAttribute('data-msg-' + name) || ''; };
  var max = parseInt(block.getAttribute('data-max'), 10) || 3;
  var canUpload = block.getAttribute('data-can-upload') === '1';

  var logos = [];
  var loadedFor = '';
  var modeTouched = false;

  function csrf() {
    var input = document.querySelector('[name=csrfmiddlewaretoken]');
    return input ? input.value : '';
  }

  function url(template, slug, pk) {
    var out = block.getAttribute(template).replace('__slug__', encodeURIComponent(slug));

    return pk ? out.replace('00000000-0000-0000-0000-000000000000', pk) : out;
  }

  function issuerSlug() {
    return issuerSelect.disabled ? '' : (issuerSelect.value || '');
  }

  function setStatus(text) {
    status.textContent = text || '';
  }

  function modeRadio(value) {
    return document.querySelector('input[name="qr_logo_mode"][value="' + value + '"]');
  }

  function fire(el) {
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function choose(id) {
    hidden.value = id || '';

    Array.prototype.forEach.call(
      list.querySelectorAll('input[type="radio"]'),
      function (radio) { radio.checked = radio.value === hidden.value; }
    );

    if (defaultButton) {
      var current = logos.filter(function (logo) { return logo.id === hidden.value; })[0];
      defaultButton.disabled = !current || current.is_default;
    }

    document.dispatchEvent(new CustomEvent('gea:logo-changed'));
  }

  function renderCount() {
    var text = msg('count').replace('{n}', logos.length).replace('{max}', max);
    var full = logos.length >= max;

    setStatus(logos.length ? text : msg('none'));

    if (uploadButton) {
      uploadButton.disabled = full;
    }

    if (fileInput) {
      fileInput.disabled = full;
      fileInput.title = full ? msg('full') : '';
    }
  }

  function render(selected) {
    list.textContent = '';

    logos.forEach(function (logo, index) {
      var label = document.createElement('label');
      label.className = 'gea-logo-choice';

      var radio = document.createElement('input');
      radio.type = 'radio';
      radio.name = 'issuer_logo_choice';
      radio.value = logo.id;
      radio.addEventListener('change', function () { choose(logo.id); });

      var image = document.createElement('img');
      image.src = logo.url;
      image.alt = msg('logo') + ' ' + (index + 1);

      var caption = document.createElement('span');
      caption.textContent = logo.is_default
        ? msg('default')
        : (logo.is_selected ? msg('last') : '');

      label.appendChild(radio);
      label.appendChild(image);
      label.appendChild(caption);
      list.appendChild(label);
    });

    renderCount();

    // Lo que ya habia elegido (un envio devuelto por el servidor, un borrador)
    // si sigue siendo de este emisor; si no, el que el servidor resuelve.
    var keep = logos.some(function (logo) { return logo.id === (selected || hidden.value); });

    choose(keep ? (selected || hidden.value) : (
      logos.filter(function (logo) { return logo.is_selected; })[0] || {}
    ).id);
  }

  function request(target, options) {
    options = options || {};
    options.credentials = 'same-origin';
    options.headers = Object.assign({
      'X-Requested-With': 'XMLHttpRequest',
      'X-CSRFToken': csrf()
    }, options.headers || {});

    return fetch(target, options).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        return { ok: response.ok, data: data };
      });
    });
  }

  function load(slug) {
    setStatus(msg('loading'));

    return request(url('data-logos-url', slug)).then(function (result) {
      // El emisor cambio mientras se pedia: esta respuesta ya no vale.
      if (slug !== issuerSlug()) {
        return;
      }

      if (!result.ok) {
        logos = [];
        render('');
        setStatus(msg('error'));
        return;
      }

      loadedFor = slug;
      logos = result.data.logos || [];
      render(hidden.value);

      // Sin haber elegido nunca un logo a mano, un emisor con logos lleva el
      // suyo: es lo que se espera de «elegir el emisor».
      if (logos.length && !modeTouched && optionRadio && !optionRadio.checked &&
          !document.getElementById('id_qr_logo_image').files.length) {
        optionRadio.checked = true;
        fire(optionRadio);
      }
    }).catch(function () {
      setStatus(msg('error'));
    });
  }

  function sync() {
    var slug = issuerSlug();
    var available = !!slug;

    option.classList.toggle('d-none', !available);

    if (optionRadio) {
      optionRadio.disabled = !available;
    }

    if (!available) {
      logos = [];
      loadedFor = '';
      choose('');
      render('');

      // Sin emisor no hay logo de emisor: se vuelve al de GEA.
      if (optionRadio && optionRadio.checked) {
        var fallback = modeRadio('DEFAULT');

        if (fallback) {
          fallback.checked = true;
          fire(fallback);
        }
      }

      return;
    }

    if (slug !== loadedFor) {
      if (loadedFor) {
        hidden.value = '';
      }

      load(slug);
    }
  }

  // Una eleccion hecha a mano de modo de logo no se pisa al cambiar de emisor.
  Array.prototype.forEach.call(
    document.querySelectorAll('input[name="qr_logo_mode"]'),
    function (radio) {
      radio.addEventListener('change', function (event) {
        if (event.isTrusted) {
          modeTouched = true;
        }
      });
    }
  );

  issuerSelect.addEventListener('change', sync);
  document.addEventListener('gea:issuer-changed', sync);
  Array.prototype.forEach.call(
    document.querySelectorAll('input[name="certificate_type"]'),
    function (radio) { radio.addEventListener('change', sync); }
  );

  // ------------------------------------------------------------------
  // Subir y marcar como predeterminado
  // ------------------------------------------------------------------
  if (uploadButton && fileInput) {
    uploadButton.addEventListener('click', function () {
      var slug = issuerSlug();
      var file = fileInput.files && fileInput.files[0];

      if (!slug) {
        return;
      }

      if (!file) {
        setStatus(msg('pick-file'));
        fileInput.focus();
        return;
      }

      var body = new FormData();
      body.append('image', file);

      uploadButton.disabled = true;

      request(url('data-logos-url', slug), { method: 'POST', body: body })
        .then(function (result) {
          if (!result.ok) {
            setStatus(result.data.detail || msg('upload-error'));
            renderCount();
            return;
          }

          logos = result.data.logos || [];
          fileInput.value = '';
          render(result.data.uploaded);
          setStatus((result.data.detail || '') + ' ' + status.textContent);
        })
        .catch(function () {
          setStatus(msg('upload-error'));
          renderCount();
        });
    });
  }

  if (defaultButton) {
    defaultButton.addEventListener('click', function () {
      var slug = issuerSlug();
      var chosen = hidden.value;

      if (!slug || !chosen) {
        return;
      }

      request(url('data-default-url', slug, chosen), { method: 'POST' })
        .then(function (result) {
          if (!result.ok) {
            setStatus(result.data.detail || msg('upload-error'));
            return;
          }

          logos = result.data.logos || [];
          render(chosen);
          setStatus((result.data.detail || '') + ' ' + status.textContent);
        })
        .catch(function () { setStatus(msg('upload-error')); });
    });
  }

  sync();
}());
