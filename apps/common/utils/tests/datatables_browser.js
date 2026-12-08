// Lo ejecuta test_datatables_browser.py; no es una prueba por si solo.
//
//   node datatables_browser.js '<json>'
//
// El JSON: { playwright, chromium, cache, base, cookie: {name, value}|null,
//            scenario, block }.
// Imprime UN objeto JSON con lo medido. Los recursos de CDN se sirven desde
// `cache` (los mismos bytes que el `integrity` del parcial, asi que una copia
// distinta fallaria la comprobacion del navegador) y todo lo demas de fuera se
// aborta: la prueba no sale a Internet.
const path = require('path');
const fs = require('fs');

const args = JSON.parse(process.argv[2]);
const { chromium } = require(path.join(args.playwright, 'node_modules', 'playwright'));

const FILES = [
  ['datatables.min.js', 'dt3.js', 'application/javascript'],
  ['datatables.min.css', 'dt3.css', 'text/css'],
  ['pdfmake.min.js', 'pdfmake.js', 'application/javascript'],
  ['vfs_fonts.js', 'vfs.js', 'application/javascript'],
  ['jquery.min.js', 'jq.js', 'application/javascript'],
  ['bootstrap.min.css', 'bootstrap.css', 'text/css'],
  ['bootstrap.bundle.min.js', 'bootstrap.js', 'application/javascript'],
  ['feather.min.js', 'feather.js', 'application/javascript'],
  // pdf.js, para la vista previa del generador. Va antes el worker: la URL
  // de `pdf.min.js` no contiene `pdf.worker.min.js`, pero al reves si.
  ['pdf.worker.min.js', 'pdfjs-worker.js', 'application/javascript'],
  ['pdf.min.js', 'pdfjs.js', 'application/javascript'],
];

function measure(selector) {
  const table = document.querySelector(selector);
  if (!table) return null;
  const container = table.closest('.dt-container');
  const out = { initialised: !!container };
  if (!container) {
    out.visible = table.getClientRects().length > 0;
    out.bodyRows = table.querySelectorAll('tbody tr').length;
    return out;
  }
  const rect = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { top: r.top, bottom: r.bottom, left: r.left, right: r.right };
  };
  out.buttons = Array.from(container.querySelectorAll('.dt-buttons button')).map((b) => b.textContent.trim());
  out.buttonGroupClass = (container.querySelector('.dt-buttons') || {}).className || '';
  out.buttonClass = (container.querySelector('.dt-buttons button') || {}).className || '';
  out.search = !!container.querySelector('.dt-search input');
  out.searchPlaceholder = (container.querySelector('.dt-search input') || {}).placeholder || '';
  out.length = !!container.querySelector('.dt-length select');
  out.lengthValue = (container.querySelector('.dt-length select') || {}).value || null;
  out.searchBuilder = !!container.querySelector('.dtsb-searchBuilder');
  out.rows = container.querySelectorAll('tbody tr').length;
  out.firstRow = (container.querySelector('tbody tr') || { textContent: '' }).textContent.replace(/\s+/g, ' ').trim();
  out.info = (container.querySelector('.dt-info') || { textContent: '' }).textContent.trim();
  out.paging = rect(container.querySelector('.dt-paging'));
  out.info_rect = rect(container.querySelector('.dt-info'));
  out.scrollBody = container.querySelector('.dt-scroll-body')
    ? parseFloat(getComputedStyle(container.querySelector('.dt-scroll-body')).maxHeight) : null;
  out.container = rect(container);
  out.scrollBodyRect = rect(container.querySelector('.dt-scroll-body'));
  out.scrollY = window.scrollY;
  out.viewport = { w: window.innerWidth, h: window.innerHeight };
  out.sortable = Array.from(container.querySelectorAll('.dt-scroll-head thead th, table:not(.dt-scroll-body table) > thead th')).slice(0, 12).map(
    (th) => th.classList.contains('dt-orderable-asc') || th.classList.contains('dt-orderable-desc'));
  out.filters = Array.from(container.parentNode.querySelectorAll('.dt-column-filters select')).map(
    (s) => Array.from(s.options).map((o) => o.value));
  out.emptyText = (container.querySelector('td.dt-empty') || { textContent: null }).textContent;
  out.fallbackHidden = Array.from(container.parentNode.querySelectorAll('[data-dt-fallback]')).map((n) => n.hidden);
  out.bodyRowsText = Array.from(container.querySelectorAll('tbody tr')).map(
    (tr) => tr.textContent.replace(/\s+/g, ' ').trim());
  return out;
}

(async () => {
  const browser = await chromium.launch({ executablePath: args.chromium, args: ['--no-sandbox'] });
  const result = { scenario: args.scenario, runs: {}, errors: [] };

  for (const vp of args.viewports) {
    const context = await browser.newContext({ viewport: { width: vp[0], height: vp[1] }, locale: 'es-ES' });
    if (args.cookie) {
      await context.addCookies([{ name: args.cookie.name, value: args.cookie.value,
        url: args.base }]);
    }
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push('pageerror: ' + e.message));
    page.on('console', (m) => {
      if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errors.push('console: ' + m.text());
    });

    await page.route('**/*', async (route) => {
      const url = route.request().url();
      if (url.startsWith(args.base)) return route.continue();
      if (args.block && args.block.some((b) => url.includes(b))) return route.abort();
      for (const [needle, file, type] of FILES) {
        if (url.includes(needle)) {
          // Un fichero que no esta en la cache se aborta, como lo de fuera:
          // asi una cache sin pdf.js sigue valiendo para las demas pruebas.
          if (!fs.existsSync(path.join(args.cache, file))) return route.abort();
          return route.fulfill({ status: 200, contentType: type,
            headers: { 'access-control-allow-origin': '*' },
            body: fs.readFileSync(path.join(args.cache, file)) });
        }
      }
      return route.abort();
    });

    await page.goto(args.base + args.path, { waitUntil: 'load' });
    await page.waitForTimeout(args.block ? 300 : 800);

    const run = { tables: {} };
    for (const sel of args.tables) {
      if (args.scroll !== false) {
        await page.evaluate((s) => {
          const t = document.querySelector(s);
          if (t) (t.closest('.dt-container') || t).scrollIntoView({ block: 'start' });
        }, sel);
        // Lo que hace girar un movil o cambiar el tamano de la ventana.
        await page.evaluate(() => window.dispatchEvent(new Event('resize')));
        await page.waitForTimeout(500);
      }
      run.tables[sel] = await page.evaluate(measure, sel);
      if (args.shots) {
        const name = (args.path + sel).replace(/[^a-z0-9]+/gi, '_') + '_' + vp.join('x') + '.png';
        await page.screenshot({ path: path.join(args.shots, name) });
        const box = page.locator(sel + ' >> xpath=ancestor-or-self::*[contains(@class,"dt-container")][1]');
        if (await box.count()) await box.first().screenshot({ path: path.join(args.shots, 'el_' + name) });
      }
    }
    if (args.downloads) {
      run.downloads = {};
      for (const sel of args.downloads) {
        const [download] = await Promise.all([
          page.waitForEvent('download', { timeout: 15000 }).catch(() => null),
          page.click(sel),
        ]);
        if (download) {
          const file = await download.path();
          run.downloads[sel] = { name: download.suggestedFilename(), size: fs.statSync(file).size,
            head: fs.readFileSync(file).slice(0, 8).toString('latin1') };
        } else run.downloads[sel] = null;
      }
    }
    const shot = async (suffix) => {
      if (!args.shots) return;
      const name = args.path.replace(/[^a-z0-9]+/gi, '_') + suffix + '_' + vp.join('x') + '.png';
      await page.screenshot({ path: path.join(args.shots, name), fullPage: true });
    };
    // Sin tablas que medir no habria ninguna captura: la de la pagina tal
    // como carga.
    if (!args.tables.length) await shot('_before');
    if (args.after) {
      run.after = await page.evaluate('(' + args.after + ')()');
      await shot('_after');
    }
    result.runs[vp.join('x')] = run;
    result.errors.push(...errors);
    await context.close();
  }

  await browser.close();
  process.stdout.write(JSON.stringify(result));
})().catch((e) => { console.error(e); process.exit(1); });
