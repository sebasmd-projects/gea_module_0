/*
 * code_generator_text.js — las reglas de texto y de fechas de /generate/code/
 * que el navegador refleja del servidor.
 *
 * Sin DOM a proposito: son funciones puras, y asi una prueba las ejecuta con
 * `node` y compara su salida con la de Python (`services/codes.py`) caso por
 * caso. Si cambias una, cambia la otra:
 *
 *   normalizeTitle   <->  codes.normalize_title
 *   shortFileName    <->  codes.short_file_name
 *   defaultTitle     <->  codes.default_document_title
 *   addOneYear       <->  codes.add_one_year   (29/02 + 1 anio = 28/02)
 */
(function (root) {
  'use strict';

  function stripAccents(value) {
    return String(value || '').normalize('NFKD').replace(/[̀-ͯ]/g, '');
  }

  // Sin espacios en los extremos, los repetidos colapsados y en mayusculas.
  function normalizeTitle(value) {
    return String(value || '').trim().replace(/\s+/g, ' ').toUpperCase();
  }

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

  function defaultTitle(reference, filename) {
    var parts = [normalizeTitle(reference), shortFileName(filename)]
      .filter(Boolean);

    return normalizeTitle(parts.join('-')).slice(0, 200);
  }

  // `value` es 'AAAA-MM-DD' (lo que da un <input type="date">). Devuelve lo
  // mismo, un anio despues; el 29 de febrero cae en el 28.
  function addOneYear(value) {
    var match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ''));

    if (!match) {
      return '';
    }

    var year = parseInt(match[1], 10) + 1;
    var month = parseInt(match[2], 10);
    var day = parseInt(match[3], 10);

    // Dia 0 del mes siguiente = ultimo dia de este.
    var last = new Date(Date.UTC(year, month, 0)).getUTCDate();

    if (day > last) {
      day = last;
    }

    return [
      String(year).padStart(4, '0'),
      String(month).padStart(2, '0'),
      String(day).padStart(2, '0')
    ].join('-');
  }

  var api = {
    normalizeTitle: normalizeTitle,
    shortFileName: shortFileName,
    defaultTitle: defaultTitle,
    addOneYear: addOneYear
  };

  root.GEACodeText = api;

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
}(typeof window !== 'undefined' ? window : globalThis));
