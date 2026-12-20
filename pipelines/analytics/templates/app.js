
(function () {
  var root = document.documentElement;
  root.classList.add('js');
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // --- Tema --------------------------------------------------------------
  var toggle = document.getElementById('theme');
  function isDark() {
    var t = root.getAttribute('data-theme');
    if (t) return t === 'dark';
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  }
  function label() {
    var dark = isDark();
    toggle.setAttribute('aria-label', dark ? 'Modo claro' : 'Modo oscuro');
    toggle.innerHTML = document.getElementById(dark ? 'ic-sun' : 'ic-moon').innerHTML;
  }
  toggle.addEventListener('click', function () {
    root.setAttribute('data-theme', isDark() ? 'light' : 'dark');
    label();
  });
  label();

  // --- Moneda: cada una es otra pagina; se lleva la pestania abierta --------
  var curNav = document.getElementById('cur');
  if (curNav) curNav.addEventListener('click', function (e) {
    var a = e.target.closest('a[href]');
    if (a) a.href = a.getAttribute('href').split('#')[0] + location.hash;
  });

  // --- Formatos ----------------------------------------------------------
  // Se pliegan los acentos para que buscar "tapies" encuentre "Tàpies".
  function fold(s) {
    return (s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '')
      .toLowerCase().trim();
  }
  var nf = new Intl.NumberFormat('es-ES');
  // En espaniol Intl deja "6190" sin punto de millar (es la norma ortografica),
  // pero en una columna de dinero se lee mal.
  function miles(v) {
    var s = nf.format(v);
    return /^\d{4}$/.test(s) ? s.slice(0, 1) + '.' + s.slice(1) : s;
  }
  // Mismo formato que money() en Python: la cabecera la escribe Python y la
  // reanima este script.
  // CUR lo escribe Python (app/currency.py): index.html en euros, usd.html en
  // dolares. Si falta (un build viejo), euros.
  var C = (typeof CUR === 'object' && CUR) || {code: 'EUR', sym: ' €', big: ' M€',
                                              kilo: ' k€', word: 'euros', cards: 'cards'};
  function money(v) {
    if (v >= 1e6) return nf.format(Math.round(v / 1e4) / 100) + C.big;
    if (v >= 1e4) return miles(Math.round(v / 1e3)) + C.kilo;
    return miles(Math.round(v)) + C.sym;
  }
  // El precio medio es un importe unitario: "11 k€" esconde si son 11.000 o 11.400.
  function unit(v) { return v >= 1e6 ? money(v) : miles(Math.round(v)) + C.sym; }
  function set(id, t) { var e = document.getElementById(id); if (e) e.textContent = t; }

  // --- Datos bajo demanda ------------------------------------------------
  // lots.json y cards.json viven junto a index.html. No van inline: eran 12 MB
  // que el movil descargaba y parseaba para enseñar una cabecera.
  // ?v=<huella del contenido>: si el dato cambia, cambia la URL y el navegador
  // no sirve una copia vieja. Sin huella (tests, build suelto) va la URL pelada.
  function dataUrl(name) {
    var v = (typeof DATA_V === 'object' && DATA_V && DATA_V[name]) || '';
    return name + '.json' + (v ? '?v=' + v : '');
  }
  function loadJSON(url) {
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error(url + ' ' + r.status);
      return r.json();
    });
  }
  var cardsP = null, lotsP = null;
  function cards() {
    return cardsP || (cardsP = loadJSON(dataUrl(C.cards)).catch(function (e) {
      cardsP = null; throw e;
    }));
  }
  function lots() {
    return lotsP || (lotsP = loadJSON(dataUrl('lots')).then(function (p) {
      if (!p || !p.rows) return [];
      return p.rows.map(function (r) {
        var o = {};
        p.cols.forEach(function (c, i) { o[c] = p.dict[c] ? p.dict[c][r[i]] : r[i]; });
        return o;
      });
    }).catch(function (e) { lotsP = null; throw e; }));
  }

  // --- Navegacion por pestanias -------------------------------------------
  var screens = [].slice.call(document.querySelectorAll('.screen'));
  var tabs = [].slice.call(document.querySelectorAll('.tabs a'));
  var pos = {}, current = null;
  var tabMore = document.querySelector('.tabmore');
  // Tocar fuera del menu, o una de sus opciones (aunque ya este abierta), lo cierra.
  document.addEventListener('click', function (e) {
    if (tabMore && tabMore.open && (!tabMore.contains(e.target) || e.target.closest('.tabmenu a')))
      tabMore.open = false;
  });
  function go(id) {
    if (!screens.some(function (s) { return s.id === id; })) id = 'resumen';
    if (current) pos[current] = window.scrollY;
    screens.forEach(function (s) { s.hidden = s.id !== id; });
    tabs.forEach(function (t) {
      if (t.dataset.tab === id) t.setAttribute('aria-current', 'page');
      else t.removeAttribute('aria-current');
    });
    // "Más" se marca si la pestania abierta vive dentro, y se cierra al elegir.
    if (tabMore) {
      tabMore.open = false;
      tabMore.classList.toggle('on', !!tabMore.querySelector('[data-tab="' + id + '"]'));
    }
    current = id;
    // Cada pestania recuerda donde se quedo: volver a Artistas tras mirar una
    // casa no puede devolverte al principio de 1.300 filas.
    window.scrollTo(0, pos[id] || 0);
    // La ficha se pide al entrar en Artistas, antes del primer toque.
    if (id === 'artistas' || id === 'subastas') cards().catch(function () {});
  }
  window.addEventListener('hashchange', function () { go(location.hash.slice(1)); });
  go(location.hash.slice(1));

  // --- Lectura de graficos (arrastrar el dedo) ------------------------------
  var NS = 'http://www.w3.org/2000/svg';
  var scrubbers = [];
  [].slice.call(document.querySelectorAll('svg.scrub')).forEach(function (svg) {
    var card = svg.closest('.card');
    var ro = card && card.querySelector('.ro');
    if (!ro) return;
    var rv = ro.querySelector('.ro-v'), rl = ro.querySelector('.ro-l');
    var marks = [].slice.call(svg.querySelectorAll('[data-l]'));
    if (!marks.length) return;
    marks.forEach(function (m) { m._x = +m.dataset.x; m._y = +(m.dataset.y || 0); });
    var xy = svg.getAttribute('data-mode') === 'xy';
    var guide = null;
    if (!xy) {
      guide = document.createElementNS(NS, 'line');
      guide.setAttribute('class', 'guide');
      guide.setAttribute('y1', '0');
      guide.setAttribute('y2', svg.getAttribute('data-base'));
      svg.appendChild(guide);
    }
    var cur = null, lit = [];
    function show(m) {
      if (!m || m === cur) return;
      lit.forEach(function (e) { e.classList.remove('on'); });
      cur = m;
      var col = m.dataset.col;
      lit = col ? [].slice.call(svg.querySelectorAll('[data-col="' + col + '"]')) : [m];
      lit.forEach(function (e) { e.classList.add('on'); });
      // En el mapa el pais va al frente, o sus vecinos le tapan el borde.
      if (svg.classList.contains('map')) m.parentNode.appendChild(m);
      svg.classList.add('scrubbing');
      rv.textContent = m.dataset.v;
      rl.textContent = m.dataset.l + (m.dataset.d ? ': ' + m.dataset.d : '');
      if (guide) {
        guide.setAttribute('x1', m._x); guide.setAttribute('x2', m._x);
        guide.style.opacity = '1';
      }
    }
    function reset() {
      if (!cur) return;
      lit.forEach(function (e) { e.classList.remove('on'); });
      cur = null; lit = [];
      svg.classList.remove('scrubbing');
      rv.textContent = rv.dataset.d;
      rl.textContent = rl.dataset.d;
      if (guide) guide.style.opacity = '0';
    }
    function pick(ev) {
      // Lo que hay bajo el dedo manda. El centro mas cercano es solo el plan B
      // para el hueco entre barras o el mar: en el mapa, tocar el borde de
      // Brasil no puede seleccionar Paraguay porque su centro quede mas cerca.
      var hit = ev.target.closest && ev.target.closest('[data-l]');
      if (hit && svg.contains(hit)) { show(hit); return; }
      var ctm = svg.getScreenCTM();
      if (!ctm) return;
      var p = svg.createSVGPoint();
      p.x = ev.clientX; p.y = ev.clientY;
      p = p.matrixTransform(ctm.inverse());
      var best = null, bd = Infinity;
      for (var i = 0; i < marks.length; i++) {
        var dx = marks[i]._x - p.x, dy = xy ? marks[i]._y - p.y : 0;
        var d = dx * dx + dy * dy;
        if (d < bd) { bd = d; best = marks[i]; }
      }
      show(best);
    }
    svg.addEventListener('pointerdown', pick);
    svg.addEventListener('pointermove', pick);
    // Con raton la lectura vuelve al soltar; con el dedo se queda hasta tocar
    // fuera, para poder leerla sin tapar el grafico con la mano.
    svg.addEventListener('pointerleave', function (ev) {
      if (ev.pointerType === 'mouse') reset();
    });
    svg.addEventListener('keydown', function (ev) {
      if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft' && ev.key !== 'Escape') return;
      ev.preventDefault();
      if (ev.key === 'Escape') { reset(); return; }
      var i = cur ? marks.indexOf(cur) : -1;
      i += ev.key === 'ArrowRight' ? 1 : -1;
      show(marks[Math.max(0, Math.min(marks.length - 1, i))]);
    });
    svg.addEventListener('blur', reset);
    scrubbers.push({svg: svg, reset: reset});
  });
  document.addEventListener('pointerdown', function (ev) {
    scrubbers.forEach(function (s) { if (!s.svg.contains(ev.target)) s.reset(); });
  });

  // Zoom del mapa: se anima el viewBox para que se vea de donde a donde va.
  [].slice.call(document.querySelectorAll('.zoom')).forEach(function (group) {
    var svg = group.closest('.card').querySelector('svg.map');
    if (!svg) return;
    var anim = null;
    group.addEventListener('click', function (ev) {
      var btn = ev.target.closest('button');
      if (!btn) return;
      [].slice.call(group.querySelectorAll('button')).forEach(function (b) {
        b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
      });
      var to = btn.dataset.vb.split(' ').map(Number);
      var v = svg.viewBox.baseVal, from = [v.x, v.y, v.width, v.height];
      cancelAnimationFrame(anim);
      if (reduced) { svg.setAttribute('viewBox', to.join(' ')); return; }
      var t0 = null;
      var step = function (t) {
        t0 = t0 || t;
        var k = Math.min(1, (t - t0) / 480), e = 1 - Math.pow(1 - k, 3);
        svg.setAttribute('viewBox', from.map(function (f, i) {
          return f + (to[i] - f) * e;
        }).join(' '));
        if (k < 1) anim = requestAnimationFrame(step);
      };
      anim = requestAnimationFrame(step);
    });
  });

  // La cifra de la cabecera cuenta hasta su valor una vez, al abrir.
  var hv = document.querySelector('.hero .ro-v');
  if (hv && hv.dataset.n && !reduced) {
    var target = +hv.dataset.n, t0 = null;
    var step = function (t) {
      t0 = t0 || t;
      var k = Math.min(1, (t - t0) / 1100);
      hv.textContent = k < 1 ? money(target * (1 - Math.pow(1 - k, 3))) : hv.dataset.d;
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  // --- CSV ---------------------------------------------------------------
  // Separador ';' y BOM: es lo que abre bien el Excel en espaniol. Con ',' mete
  // toda la fila en una celda, y sin BOM se rompen los acentos.
  function csv(head, rows) {
    function cell(v) {
      if (v === null || v === undefined) return '';
      var s = String(v);
      return /[";\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    }
    return '﻿' + [head].concat(rows).map(function (r) {
      return r.map(cell).join(';');
    }).join('\r\n');
  }
  // Aviso propio: en el iframe de un Artifact, alert() puede estar bloqueado y
  // si lanza se lleva por delante el resto del manejador.
  function say(msg, bad) {
    var box = document.getElementById('toast');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast show' + (bad ? ' bad' : '');
    clearTimeout(box._t);
    box._t = setTimeout(function () { box.className = 'toast'; }, 5000);
  }

  // La descarga se intenta por tres vias. Un Artifact corre en un iframe con
  // sandbox, donde <a download> sobre un blob puede quedar bloqueado sin avisar:
  // por eso hay plan B (abrir en pestania) y plan C (copiar al portapapeles),
  // y el usuario siempre recibe una confirmacion de lo que ha pasado.
  //
  // Dentro de un Artifact de Claude hay una via mejor: la capacidad
  // "downloads" (window.claude.use). Solo existe ahi; en Vercel o con
  // http.server window.claude no esta y se sigue con las tres vias de abajo.
  var DL = null;
  try {
    if (window.claude && window.claude.use) {
      window.claude.use('downloads').then(function (d) { DL = d; }, function () {});
    }
  } catch (e) {}

  function save(name, text, filas) {
    if (!DL) { saveLegacy(name, text, filas); return; }
    DL.save({filename: name, data: text}).then(function () {
      say('Descargado ' + name + ', ' + filas + ' filas');
    }, function (err) {
      var code = err && err.code;
      if (code === 'declined') { say('Descarga cancelada.'); return; }
      if (code === 'rate_limited') { say('Ya hay una descarga pendiente: acéptala o espera un momento.', true); return; }
      saveLegacy(name, text, filas);
    });
  }

  function saveLegacy(name, text, filas) {
    var ok = false;
    try {
      var blob = new Blob([text], {type: 'text/csv;charset=utf-8;'});
      if (navigator.msSaveBlob) {                       // Edge antiguo
        navigator.msSaveBlob(blob, name);
        ok = true;
      } else {
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a');
        if ('download' in a) {
          a.href = url; a.download = name;
          a.style.display = 'none';
          document.body.appendChild(a);
          a.click();
          document.body.removeChild(a);
          ok = true;
        }
        setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
      }
    } catch (e) { ok = false; }

    if (ok) { say('Descargado ' + name + ', ' + filas + ' filas'); return; }

    // Plan B: abrir el CSV en una pestania para guardarlo a mano.
    try {
      var w = window.open('', '_blank');
      if (w) {
        w.document.write('<pre>' + text.replace(/[<&]/g, function (c) {
          return c === '<' ? '&lt;' : '&amp;';
        }) + '</pre>');
        w.document.close();
        say('Tu navegador bloqueó la descarga directa: el CSV se ha abierto en ' +
            'otra pestaña para que lo guardes.');
        return;
      }
    } catch (e) {}

    // Plan C: al portapapeles.
    try {
      navigator.clipboard.writeText(text).then(function () {
        say('Descarga bloqueada aquí. El CSV (' + filas + ' filas) está en el ' +
            'portapapeles: pégalo en un fichero .csv.');
      }, function () {
        say('Este visor no permite descargar. Abre la app en el navegador ' +
            'para guardar el CSV.', true);
      });
    } catch (e) {
      say('Este visor no permite descargar. Abre la app en el navegador ' +
          'para guardar el CSV.', true);
    }
  }
  function slug(s) {
    return fold(s).replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'todo';
  }

  var LOT_HEAD = ['Artista', 'Pais', 'Casa', 'Subasta', 'Fecha', 'Lote', 'Titulo',
                  'Estado', 'Vendido', 'Precio', 'Moneda', 'Precio EUR', 'Precio USD', 'URL',
                  'Clave artista'];
  function lotLine(l) {
    return [l.artist_name, l.country, l.house_slug, l.auction_id, l.auction_start_date,
            l.lot_number, l.lot_title, l.status, l.sold ? 'si' : 'no', l.price_sold,
            l.currency, l.price_sold_eur, l.price_sold_usd, l.lot_url, l.artist_key];
  }

  // --- Listas filtrables -------------------------------------------------
  // "desde:hasta" con extremos abiertos; lo usan periodo y precio. Precio
  // medio 4999,5 cae entre ":4999" y "5000:" sin tocar ninguna: se compara
  // contra el inicio de la siguiente franja.
  function inRangeG(v, spec) {
    var p = spec.split(':');
    return (p[0] === '' || v >= +p[0]) && (p[1] === '' || v < +p[1] + 1);
  }

  function wire(cfg) {
    var table = document.getElementById(cfg.table);
    if (!table) return;
    var rows = [].slice.call(table.tBodies[0].rows);
    var empty = document.getElementById(cfg.empty);
    var totals = document.getElementById(cfg.totals);
    var inputs = cfg.inputs.map(function (id) { return document.getElementById(id); })
      .filter(Boolean);
    var reset = document.getElementById(cfg.reset);

    function visible() {
      // dataset.match, no !hidden: con la paginacion hidden solo dice si la
      // fila cae en la pagina actual, y descargar "lo que se ve" tiene que
      // seguir significando todo lo filtrado.
      return rows.filter(function (r) { return r.dataset.match; });
    }

    // Filtro por casa: la fila pasa a ensenar las cifras de ESA casa (vendidos,
    // tasa, volumen), y los totales y el CSV las heredan porque leen dataset.
    // Sin esto, filtrar Duran sumaria lo que Botero vendio en Bogota.
    // Desplegables multiseleccion (<details class='ms'>): ninguna casilla
    // marcada = todas, como los chips de la portada.
    var ms = (cfg.ms || []).map(function (id) { return document.getElementById(id); })
      .filter(Boolean);
    function picked(id) {
      var el = document.getElementById(id);
      return el ? [].slice.call(el.querySelectorAll('input:checked'))
        .map(function (i) { return i.value; }) : [];
    }
    function houseValue() { return cfg.house ? picked(cfg.house) : []; }
    function showHouse(row, houses) {
      if (!row._all) {
        row._all = {sold: row.dataset.sold, offered: row.dataset.offered,
                    revenue: row.dataset.revenue,
                    c2: row.cells[2].innerHTML, c3: row.cells[3].innerHTML,
                    c4: row.cells[4].innerHTML};
        row._h = {};
        (row.dataset.houses || '').split(',').forEach(function (p) {
          var f = p.split(':');
          if (f.length === 4) row._h[f[0]] = {offered: f[1], sold: f[2], revenue: f[3]};
        });
      }
      // Varias casas marcadas: se suman las cifras de esas casas.
      var a = row._all, h = null;
      houses.forEach(function (k) {
        var x = row._h[k];
        if (!x) return;
        h = h || {sold: 0, offered: 0, revenue: 0};
        h.sold += +x.sold; h.offered += +x.offered; h.revenue += +x.revenue;
      });
      var v = h || a;
      row.dataset.sold = v.sold; row.dataset.offered = v.offered;
      row.dataset.revenue = v.revenue;
      if (h) {
        row.cells[2].innerHTML = miles(+h.sold) + "<span class='sub'>de " +
          miles(+h.offered) + '</span>';
        row.cells[3].textContent = +h.offered
          ? (h.sold / h.offered * 100).toFixed(1).replace('.', ',') + '%' : '—';
        row.cells[4].textContent = miles(Math.round(+h.revenue)) + C.sym;
      } else {
        row.cells[2].innerHTML = a.c2; row.cells[3].innerHTML = a.c3;
        row.cells[4].innerHTML = a.c4;
      }
      return !houses.length || !!h;
    }

    // Resumen de cada desplegable: "Todos", el unico elegido, la region si es
    // exactamente una entera, o "3 elegidos".
    function summarize(el) {
      var on = [].slice.call(el.querySelectorAll('input:checked'));
      var region = [].slice.call(el.querySelectorAll('.ms-group')).filter(function (g) {
        var n = g.querySelectorAll('input').length;
        return n === on.length && n === g.querySelectorAll('input:checked').length;
      })[0];
      el.querySelector('.ms-v').textContent = !on.length ? el.dataset.all
        : on.length === 1 ? on[0].nextSibling.textContent.trim()
        : region ? region.querySelector('.ms-all').textContent
        : on.length + ' elegidos';
      el.classList.toggle('on', on.length > 0);
    }

    function apply() {
      ms.forEach(summarize);
      var house = houseValue();
      // Sin casa elegida, devolver a cada fila sus cifras globales.
      if (!house.length) rows.forEach(function (r) { if (r._all) showHouse(r, []); });
      var q = fold(cfg.search ? (document.getElementById(cfg.search) || {}).value : '');
      var n = 0, sold = 0, offered = 0, revenue = 0, artists = 0, dated = 0;
      var tests = cfg.tests || {};
      var active = Object.keys(tests).map(function (id) { return [tests[id], picked(id)]; })
        .filter(function (t) { return t[1].length; });
      rows.forEach(function (row) {
        // Las cifras de la casa primero: el filtro de precio lee las de la fila.
        var okHouse = !house.length || showHouse(row, house);
        var ok = okHouse && (!q || fold(row.dataset.name).indexOf(q) >= 0) &&
          active.every(function (t) { return t[0](row, t[1]); });
        row.dataset.match = ok ? '1' : '';
        row.hidden = !ok;
        if (!ok) return;
        n++;
        sold += Number(row.dataset.sold) || 0;
        offered += Number(row.dataset.offered) || 0;
        revenue += Number(row.dataset.revenue) || 0;
        artists += Number(row.dataset.artists) || 0;
        // Basta el anio de nacimiento: exigir los dos dejaria fuera a los
        // artistas vivos, que no son un hueco de datos.
        if (row.dataset.birth) dated++;
      });
      // La tasa se recalcula sobre los totales. Promediar las tasas de cada fila
      // da un numero distinto y equivocado cuando las filas tienen tamanios
      // diferentes.
      set(cfg.ids.count, miles(n));
      if (cfg.ids.artists) set(cfg.ids.artists, miles(artists));
      set(cfg.ids.sold, miles(sold));
      set(cfg.ids.sold + '-n', offered ? 'de ' + miles(offered) : '');
      set(cfg.ids.rate, offered ? (sold / offered * 100).toFixed(1).replace('.', ',') + '%' : '—');
      set(cfg.ids.revenue, money(revenue));
      if (cfg.ids.avg) set(cfg.ids.avg, sold ? unit(revenue / sold) : '—');
      if (cfg.ids.dated) {
        set(cfg.ids.dated, n ? (dated / n * 100).toFixed(0) + '%' : '—');
        set(cfg.ids.dated + '-n', n ? miles(dated) + ' de ' + miles(n) : '');
      }
      empty.hidden = n !== 0;
      totals.classList.toggle('on', n !== rows.length);
      paginate();
    }

    // Paginacion: solo afecta a lo que se pinta. Los totales ya estan sumados
    // sobre todo lo filtrado y visible() lee dataset.match, asi que cambiar de
    // pagina no mueve ni un KPI ni un CSV.
    var PAGE_SIZE = 50;
    var page = 0;
    var pgr = document.getElementById(cfg.table.replace('-table', '-pager'));
    var pinf = document.getElementById(cfg.table.replace('-table', '-page-info'));
    var pprv = document.getElementById(cfg.table.replace('-table', '-page-prev'));
    var pnxt = document.getElementById(cfg.table.replace('-table', '-page-next'));

    function paginate() {
      var matched = rows.filter(function (r) { return r.dataset.match; });
      var pages = Math.max(1, Math.ceil(matched.length / PAGE_SIZE));
      if (page >= pages) page = pages - 1;
      if (page < 0) page = 0;
      matched.forEach(function (r, i) {
        r.hidden = !(i >= page * PAGE_SIZE && i < (page + 1) * PAGE_SIZE);
      });
      if (!pgr) return;
      pgr.hidden = matched.length <= PAGE_SIZE;
      if (pinf) {
        var desde = matched.length ? page * PAGE_SIZE + 1 : 0;
        var hasta = Math.min((page + 1) * PAGE_SIZE, matched.length);
        pinf.textContent = desde + '–' + hasta + ' de ' + miles(matched.length);
      }
      if (pprv) pprv.disabled = page === 0;
      if (pnxt) pnxt.disabled = page >= pages - 1;
    }

    function goPage(d) {
      page += d;
      paginate();
      table.scrollIntoView({block: 'start', behavior: reduced ? 'auto' : 'smooth'});
    }
    if (pprv) pprv.addEventListener('click', function () { goPage(-1); });
    if (pnxt) pnxt.addEventListener('click', function () { goPage(1); });

    // Un filtro nuevo empieza por la pagina 1: quedarse en la 4 tras filtrar
    // a 12 resultados enseñaria una lista vacia.
    function refresh() { page = 0; apply(); }
    inputs.forEach(function (el) { el.addEventListener('input', refresh); });
    ms.forEach(function (el) {
      el.addEventListener('change', refresh);
      // El titulo de la region marca o desmarca todos sus paises.
      el.addEventListener('click', function (e) {
        var b = e.target.closest('.ms-all');
        if (!b) return;
        var boxes = [].slice.call(b.closest('.ms-group').querySelectorAll('input'));
        var all = boxes.every(function (i) { return i.checked; });
        boxes.forEach(function (i) { i.checked = !all; });
        refresh();
      });
      // Un desplegable abierto cada vez: abrir otro cierra el anterior.
      el.addEventListener('toggle', function () {
        if (el.open) ms.forEach(function (o) { if (o !== el) o.open = false; });
      });
    });
    document.addEventListener('click', function (e) {
      ms.forEach(function (o) { if (o.open && !o.contains(e.target)) o.open = false; });
    });
    if (reset) reset.addEventListener('click', function () {
      inputs.forEach(function (el) { el.value = ''; });
      ms.forEach(function (el) {
        el.open = false;
        el.querySelectorAll('input').forEach(function (i) { i.checked = false; });
      });
      refresh();
    });

    function tag() {
      return inputs.map(function (el) { return el.value; })
        .concat(ms.map(function (el) { return picked(el.id).join('+'); }))
        .filter(Boolean).join('-');
    }
    var more = document.getElementById(cfg.prefix === 'artistas' ? 'artist-more' : 'country-more');
    function closeMenu() { if (more) more.open = false; }
    // Abrir el menu ya pide lots.json: cuando llega el toque en "lotes", el
    // fichero suele estar en memoria y la descarga sigue dentro del gesto, que
    // es lo que Safari exige para no bloquearla.
    if (more) more.addEventListener('toggle', function () {
      if (more.open) lots().catch(function () {});
    });
    var dv = document.getElementById(cfg.dlView);
    if (dv) dv.addEventListener('click', function () {
      closeMenu();
      var vis = visible();
      if (!vis.length) { say('No hay filas que descargar con este filtro.', true); return; }
      save(cfg.prefix + '-' + slug(tag()) + '.csv',
           csv(cfg.viewHead, vis.map(cfg.viewLine)), vis.length);
    });
    var dl = document.getElementById(cfg.dlLots);
    if (dl) dl.addEventListener('click', function () {
      closeMenu();
      var keys = {};
      visible().forEach(function (r) { keys[cfg.matchKey(r)] = 1; });
      lots().then(function (all) {
        var house = houseValue();
        var sel = all.filter(function (l) {
          return keys[cfg.lotKey(l)] && (!house.length || house.indexOf(l.house_slug) >= 0);
        });
        if (!sel.length) {
          say('No hay detalle de lotes para esta selección: solo se exportan los ' +
              'lotes de artistas con país en el maestro.', true);
          return;
        }
        save(cfg.prefix + '-lotes-' + slug(tag()) + '.csv',
             csv(LOT_HEAD, sel.map(lotLine)), sel.length);
      }, function () {
        say('No se pudo cargar el detalle de lotes. Comprueba la conexión y vuelve ' +
            'a intentarlo.', true);
      });
    });

    apply();
  }

  function rate(row) {
    return row.dataset.offered > 0
      ? (row.dataset.sold / row.dataset.offered * 100).toFixed(1) : '';
  }

  wire({
    table: 'artist-table', empty: 'artist-empty', totals: 'artist-totals',
    search: 'artist-search', reset: 'artist-reset', house: 'house-filter',
    inputs: ['artist-search'],
    ms: ['country-filter', 'period-filter', 'house-filter', 'price-filter', 'kind-filter'],
    // Cada filtro: la fila pasa si cumple ALGUNA de las opciones marcadas
    // (O dentro de un filtro, Y entre filtros).
    tests: {
      'country-filter': function (row, v) { return v.indexOf(row.dataset.country) >= 0; },
      'kind-filter': function (row, v) { return v.indexOf(row.dataset.kind) >= 0; },
      'period-filter': function (row, v) {
        var b = row.dataset.birth;
        return v.some(function (s) { return s === 'none' ? !b : !!b && inRangeG(+b, s); });
      },
      // Precio medio sobre las cifras que ensena la fila: con casas marcadas,
      // el de esas casas.
      'price-filter': function (row, v) {
        var s = +row.dataset.sold;
        return !!s && v.some(function (r) { return inRangeG(row.dataset.revenue / s, r); });
      },
    },
    ids: {count: 't-artists', sold: 't-sold', rate: 't-rate',
          revenue: 't-revenue', avg: 't-avg', dated: 't-dated'},
    dlView: 'artist-dl-view', dlLots: 'artist-dl-lots', prefix: 'artistas',
    viewHead: ['Artista', 'Pais nacimiento', 'Nacimiento', 'Muerte',
               'Nacionalidades', 'Lotes vendidos',
               'Lotes ofertados', 'Tasa venta', 'Volumen ' + C.code, 'Record ' + C.code],
    viewLine: function (row) {
      return [row.cells[1].querySelector('.name').textContent,
              row.dataset.country === '__none__' ? '' : row.dataset.country,
              // Columnas propias: dentro de .meta acabarian en "Nacionalidades".
              row.dataset.birth || '', row.dataset.death || '',
              row.cells[1].querySelector('.meta').textContent,
              row.dataset.sold, row.dataset.offered, rate(row),
              row.dataset.revenue, row.cells[5].textContent.trim()];
    },
    // Por la clave del pipeline, no por el nombre plegado: el fold junta a dos
    // personas distintas que se llaman igual.
    matchKey: function (row) { return row.dataset.key; },
    lotKey: function (l) { return l.artist_key; },
  });

  wire({
    table: 'country-table', empty: 'country-empty', totals: 'country-totals',
    search: 'country-search', inputs: ['country-search'],
    ids: {count: 'c-countries', artists: 'c-artists', sold: 'c-sold',
          rate: 'c-rate', revenue: 'c-revenue'},
    dlView: 'country-dl-view', dlLots: 'country-dl-lots', prefix: 'paises',
    viewHead: ['Pais', 'Artistas', 'Lotes vendidos', 'Lotes ofertados', 'Tasa venta',
               'Volumen ' + C.code, 'Artista destacado'],
    viewLine: function (row) {
      return [row.cells[1].querySelector('.name').textContent, row.dataset.artists,
              row.dataset.sold, row.dataset.offered, rate(row),
              row.dataset.revenue, row.cells[5].textContent.trim()];
    },
    // El detalle guarda el codigo ISO ("CO"), la lista muestra "Colombia":
    // se cruza por el codigo, que es la clave real.
    matchKey: function (row) { return row.dataset.code; },
    lotKey: function (l) { return l.country; },
  });

  // --- Ficha de artista en hoja inferior -----------------------------------
  (function () {
    // Un solo manejador para fichas de artista y de subasta: las dos viven en
    // cards.json y se abren en la misma hoja.
    var main = document.querySelector('main');
    var sheet = document.getElementById('sheet');
    if (!main || !sheet || !sheet.showModal) return;
    var body = sheet.querySelector('.sheet-body');
    main.addEventListener('click', function (ev) {
      var btn = ev.target.closest && ev.target.closest('.artist-toggle, .auction-toggle');
      if (!btn) return;
      var id = btn.closest('[data-card]').dataset.card;
      body.innerHTML = "<p class='loading'>Cargando la ficha…</p>";
      body.scrollTop = 0;
      sheet.showModal();
      cards().then(function (c) {
        body.innerHTML = c[id] || "<p class='loading'>Esta ficha no está disponible.</p>";
      }, function () {
        body.innerHTML = "<p class='loading'>No se pudo cargar la ficha. Comprueba la " +
          "conexión y vuelve a tocar el nombre.</p>";
      });
    });
    // Tocar el fondo cierra, como en cualquier hoja del sistema.
    sheet.addEventListener('click', function (ev) { if (ev.target === sheet) sheet.close(); });
  })();

  // --- Filtro de casas de la portada (multiseleccion) + CSV -----------------
  // Ninguna o todas: la portada global. Una: su bloque pintado en Python (trae
  // su moneda). Varias: el bloque '*', que se suma aqui desde HOME.
  (function () {
    var box = document.getElementById('home-house');
    if (!box || typeof HOME !== 'object') return;
    var checks = [].slice.call(box.querySelectorAll('input'));
    var blocks = [].slice.call(document.querySelectorAll('[data-home]'));
    var multi = document.querySelector("[data-home='*']");
    function all() { return checks.map(function (c) { return c.value; }); }
    function chosen() {
      var on = checks.filter(function (c) { return c.checked; })
        .map(function (c) { return c.value; });
      return on.length === checks.length ? [] : on;
    }
    function pc(a, b) { return b ? (a / b * 100).toFixed(1).replace('.', ',') + '%' : '—'; }
    function restack(svg, on) {
      var base = +svg.dataset.base, cols = {}, top = 0, c;
      [].slice.call(svg.querySelectorAll('rect.bar')).forEach(function (r) {
        (cols[r.dataset.col] = cols[r.dataset.col] || []).push(r);
      });
      function inSel(r) { return on.indexOf(r.dataset.h) >= 0; }
      for (c in cols) {
        top = Math.max(top, cols[c].filter(inSel)
          .reduce(function (s, r) { return s + +r.dataset.n; }, 0));
      }
      top = top || 1;
      for (c in cols) {
        var acc = 0, tot = 0, parts = [];
        cols[c].forEach(function (r) {
          var ok = inSel(r);
          r.style.display = ok ? '' : 'none';
          if (!ok) return;
          var bh = +r.dataset.n / top * HOME.ph;
          acc += bh; tot += +r.dataset.n; parts.push(r.dataset.s);
          r.setAttribute('y', (base - acc).toFixed(2));
          r.setAttribute('height', Math.max(0.6, bh - 1.5).toFixed(2));
        });
        var hit = svg.querySelector('.hit[data-col="' + c + '"]');
        if (hit) { hit.dataset.v = money(tot); hit.dataset.d = parts.join(', '); }
      }
    }
    // Anios marcados tocando las barras (vacio = todos). Los filtra todo lo
    // de debajo: titular y tarjetas se suman desde HOME.years en el bloque '*',
    // tambien con una sola casa, porque los bloques por casa vienen fijos de Python.
    var years = [];
    var ybtn = document.getElementById('home-years');
    function inYears(y) { return !years.length || years.indexOf(y) >= 0; }
    function and(xs) {
      return xs.length < 2 ? xs.join('') : xs.slice(0, -1).join(', ') + ' y ' + xs[xs.length - 1];
    }
    function fill(on) {
      var t = {sold: 0, offered: 0, rev: 0, auctions: 0, above: 0, est: 0}, k;
      var dated = [], undated = 0;
      if (years.length) {
        HOME.years.forEach(function (r) {
          if (on.indexOf(r.h) < 0 || years.indexOf(r.y) < 0) return;
          t.sold += r.sold; t.offered += r.offered; t.rev += r.rev; t.auctions += r.auc;
        });
      } else {
        on.forEach(function (h) { for (k in t) t[k] += (HOME.houses[h] || {})[k] || 0; });
        HOME.years.forEach(function (r) {
          if (on.indexOf(r.h) < 0) return;
          if (/^\d+$/.test(r.y)) dated.push(+r.y); else undated += r.rev;
        });
      }
      var names = on.length === all().length ? [] :
        on.map(function (h) { return (HOME.houses[h] || {}).label || h; });
      var when = years.length ? ' en ' + and(years.slice().sort()) : dated.length
        ? ' entre ' + Math.min.apply(null, dated) + ' y ' + Math.max.apply(null, dated) : '';
      var rv = multi.querySelector('.ro-v'), rl = multi.querySelector('.ro-l');
      rv.textContent = rv.dataset.d = money(t.rev);
      rl.textContent = rl.dataset.d = 'Vendido' + (names.length ? ' por ' + and(names) : '') +
        when + ', en ' + miles(t.sold) + ' lotes.';
      set('hm-undated', undated ? money(undated) + ' corresponden a lotes sin año y no ' +
          'están en el gráfico; sí en el total.' : '');
      set('hm-sold', miles(t.sold));
      set('hm-sold-n', pc(t.sold, t.offered) + ' de ' + miles(t.offered) + ' ofertados');
      set('hm-avg', t.sold ? unit(t.rev / t.sold) : '—');
      set('hm-avg-n', 'Por lote vendido, en ' + C.word);
      // Gold no desglosa la estimacion por anio: se oculta antes que mentir.
      var est = document.getElementById('hm-est').closest('.kpi');
      est.hidden = years.length > 0;
      set('hm-est', pc(t.above, t.est));
      set('hm-est-n', 'De ' + miles(t.est) + ' lotes con estimación');
      set('hm-auc', miles(t.auctions));
      set('hm-auc-n', 'En ' + on.length + (on.length === 1 ? ' casa' : ' casas'));
      var svg = multi.querySelector('svg');
      if (svg) restack(svg, on);
      [].slice.call(multi.querySelectorAll('.key[data-h]')).forEach(function (k) {
        k.hidden = on.indexOf(k.dataset.h) < 0;
      });
    }
    // Atenua las columnas de los anios no elegidos, en todas las portadas.
    function mark() {
      blocks.forEach(function (b) {
        var svg = b.querySelector('svg');
        if (!svg) return;
        var col = {};
        [].slice.call(svg.querySelectorAll('.hit')).forEach(function (h) { col[h.dataset.col] = h.dataset.l; });
        [].slice.call(svg.querySelectorAll('rect.bar')).forEach(function (r) {
          r.classList.toggle('off', !inYears(col[r.dataset.col]));
        });
      });
      if (ybtn) {
        ybtn.hidden = !years.length;
        ybtn.textContent = and(years.slice().sort()) + ' ✕';
        ybtn.setAttribute('aria-label', 'Quitar el filtro de años');
      }
    }
    function update() {
      var on = chosen();
      var key = years.length && multi ? '*' :
        on.length === 0 ? '' : on.length === 1 ? on[0] : '*';
      blocks.forEach(function (b) { b.hidden = b.dataset.home !== key; });
      if (key === '*') fill(on.length ? on : all());
      mark();
    }
    box.addEventListener('change', update);
    // Un toque (no un arrastre) en una columna marca o desmarca su anio.
    blocks.forEach(function (b) {
      var svg = b.querySelector('svg');
      if (!svg || !multi) return;
      svg.addEventListener('click', function (ev) {
        var hit = ev.target.closest && ev.target.closest('.hit');
        var y = hit && hit.dataset.l;
        if (!y || !/^\d+$/.test(y)) return;
        var i = years.indexOf(y);
        if (i >= 0) years.splice(i, 1); else years.push(y);
        update();
      });
    });
    if (ybtn) ybtn.addEventListener('click', function () { years = []; update(); });
    // CSV de la portada: anio x casa de lo elegido (todas si no hay eleccion).
    var dl = document.getElementById('home-dl');
    if (dl) dl.addEventListener('click', function () {
      var on = chosen();
      var tag = (on.length ? on.join('-') : 'todas') + (years.length ? '-' + years.sort().join('-') : '');
      if (!on.length) on = all();
      var rows = HOME.years.filter(function (r) { return on.indexOf(r.h) >= 0 && inYears(r.y); })
        .map(function (r) {
          return [(HOME.houses[r.h] || {}).label || r.h, r.y, r.offered, r.sold,
                  r.offered ? (r.sold / r.offered * 100).toFixed(1) : '', r.rev];
        });
      if (!rows.length) { say('No hay filas que descargar.', true); return; }
      save('resumen-' + slug(tag) + '.csv',
           csv(['Casa', 'Anio', 'Lotes ofertados', 'Lotes vendidos', 'Tasa venta',
                'Volumen ' + C.code], rows), rows.length);
    });
  })();

  // --- Donut de paises de los artistas, por casas + CSV ---------------------
  [].slice.call(document.querySelectorAll('[data-donut]')).forEach(function (el) {
    var p = el.dataset.donut;
    var box = document.getElementById(p + '-house');
    if (!box || typeof DONUT !== 'object') return;
    var svg = document.getElementById(p + '-svg'), leg = document.getElementById(p + '-legend');
    var card = svg.closest('.card'), rv = card.querySelector('.ro-v'), rl = card.querySelector('.ro-l');
    var checks = [].slice.call(box.querySelectorAll('input'));
    var R = 74, C = 2 * Math.PI * R;
    function chosen() {
      return checks.filter(function (c) { return c.checked; }).map(function (c) { return c.value; });
    }
    function mask(on) {
      if (!on.length) return (1 << DONUT.houses.length) - 1;
      return on.reduce(function (m, h) { return m | (1 << DONUT.houses.indexOf(h)); }, 0);
    }
    function tally(m) {
      var by = {}, none = 0, tot = 0, eurK = 0, eurN = 0;
      DONUT.rows.forEach(function (r) {
        if (!(r[1] & m)) return;
        // solo las ventas de las casas marcadas, no todas las del artista
        var eur = r[3].reduce(function (s, v, i) { return s + (m & (1 << i) ? v : 0); }, 0);
        if (r[0] === null) { none += r[2]; eurN += eur; return; }
        by[r[0]] = (by[r[0]] || 0) + r[2]; tot += r[2]; eurK += eur;
      });
      return {by: by, none: none, tot: tot, eurK: eurK, eurN: eurN};
    }
    function pc(n, t) { return t ? (n / t * 100).toFixed(1).replace('.', ',') + '%' : '—'; }
    function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); }
    var base = ['', ''];
    function rest() { rv.textContent = base[0]; rl.textContent = base[1]; svg.classList.remove('scrubbing'); }
    function draw() {
      var on = chosen(), t = tally(mask(on));
      var parts = DONUT.top.map(function (c, i) {
        return {name: DONUT.names[c] || c, n: t.by[c] || 0, cls: 's' + i};
      }).filter(function (p) { return p.n; });
      var shown = parts.reduce(function (s, p) { return s + p.n; }, 0);
      var others = Object.keys(t.by).length - parts.length;
      if (t.tot > shown) parts.push({name: 'Otros (' + others + ' países)', n: t.tot - shown, cls: 'none'});
      var acc = 0, html = '';
      parts.forEach(function (p) {
        var len = p.n / t.tot * C, gap = parts.length > 1 ? Math.min(2, len / 2) : 0;
        html += "<circle cx='100' cy='100' r='" + R + "' class='" + p.cls + "'" +
          (p.cls === 'none' ? '' : " style='stroke:var(--" + p.cls + ")'") +
          " stroke-dasharray='" + (len - gap).toFixed(2) + ' ' + (C - len + gap).toFixed(2) + "'" +
          " stroke-dashoffset='" + (-acc).toFixed(2) + "' transform='rotate(-90 100 100)'" +
          " data-v='" + miles(p.n) + ' artistas · ' + pc(p.n, t.tot) + "' data-l='" + esc(p.name) + "'></circle>";
        acc += len;
      });
      svg.innerHTML = html;
      leg.innerHTML = parts.map(function (p) {
        return "<span class='key'><i class='" + p.cls + "'></i></span><span>" + esc(p.name) +
          "</span><span class='n'>" + miles(p.n) + "</span><span class='p'>" + pc(p.n, t.tot) + '</span>';
      }).join('');
      var names = on.length ? on.map(function (h) { return (HOME.houses[h] || {}).label || h; }).join(', ')
                            : 'todas las casas';
      base = [miles(t.tot) + ' artistas', 'con país conocido, en ' + names + '. Toca un color.'];
      rest();
      set(p + '-none', t.none ? 'Los artistas con país identificado suman el ' +
          pc(t.eurK, t.eurK + t.eurN) + ' del dinero vendido. Quedan fuera del gráfico ' +
          miles(t.none) + ' sin país en el maestro: son el ' + pc(t.none, t.tot + t.none) +
          ' de los artistas, pero solo el ' + pc(t.eurN, t.eurK + t.eurN) + ' de lo vendido.' : '');
    }
    function pick(ev) {
      var m = ev.target.closest('circle');
      if (!m) return;
      [].slice.call(svg.children).forEach(function (c) { c.classList.toggle('on', c === m); });
      svg.classList.add('scrubbing');
      rv.textContent = m.dataset.v; rl.textContent = m.dataset.l;
    }
    svg.addEventListener('pointerover', pick);
    svg.addEventListener('click', pick);
    svg.addEventListener('pointerleave', rest);
    box.addEventListener('change', draw);
    draw();
    document.getElementById(p + '-dl').addEventListener('click', function () {
      var on = chosen(), t = tally(mask(on));
      var rows = Object.keys(t.by).sort(function (a, b) { return t.by[b] - t.by[a]; })
        .map(function (c) { return [DONUT.names[c] || c, c, t.by[c], (t.by[c] / t.tot * 100).toFixed(1)]; });
      if (t.none) rows.push(['Sin país en el maestro', '', t.none, '']);
      if (!rows.length) { say('No hay filas que descargar.', true); return; }
      save('paises-artistas-' + slug(on.length ? on.join('-') : 'todas') + '.csv',
           csv(['Pais', 'Codigo ISO', 'Artistas', '% de los que tienen pais'], rows), rows.length);
    });
  });

  // --- Lista de subastas: buscar y filtrar por casa -------------------------
  (function () {
    var list = document.getElementById('auction-list');
    if (!list) return;
    var q = document.getElementById('auction-search');
    var h = document.getElementById('auction-house');
    var count = document.getElementById('auction-count');
    var items = [].slice.call(list.children);
    // ponytail: tope fijo de filas visibles; paginar si 60 se queda corto.
    var MAX = 60;
    function norm(s) {
      return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
    }
    function apply() {
      var t = norm(q.value.trim()), hv = h.value, n = 0;
      items.forEach(function (li) {
        var ok = (!hv || li.dataset.house === hv) && (!t || li.dataset.name.indexOf(t) >= 0);
        li.hidden = !ok || n >= MAX;
        if (ok) n++;
      });
      count.textContent = n > MAX
        ? 'Se ven ' + MAX + ' de ' + n + ' subastas. Busca o filtra por casa para ver el resto.'
        : n + (n === 1 ? ' subasta.' : ' subastas.');
    }
    q.addEventListener('input', apply);
    h.addEventListener('change', apply);
    apply();
  })();
})();
