"""Pestania Artistas y cards.json: ranking, graficos de artistas y las fichas, con la misma seleccion en la tabla y en las fichas."""

from __future__ import annotations

from pipelines.analytics.app import currency
from pipelines.analytics.app.charts import (
    bar_chart,
    bar_line_chart,
    chart_card,
    peak,
    scatter_chart,
)
from pipelines.analytics.app.format import (
    esc,
    eur,
    money,
    notes,
    num,
    pct,
)
from pipelines.analytics.app.houses import (
    _lot_rows,
    auction_card,
    auction_key,
    lot_date,
)
from pipelines.analytics.app.ui import (
    dl_menu,
    totals_block,
)
from pipelines.analytics.narrative import (
    CAVEAT_GENERATIONS_COVERAGE,
    CAVEAT_MIN_LOTS,
    CAVEAT_PARETO_SCOPE,
    CAVEAT_SCATTER_LOWN,
    generation_bars,
    generation_coverage,
    multi_house_kind,
    nationalities_es,
    pareto_points,
    scatter_points,
)
from pipelines.analytics.render_html import (
    HOUSE_LABELS,
    _rank_selection,
)


# Cuantos artistas se listan. Mas alla el HTML crece sin que nadie los lea:
# el detalle completo se descarga en CSV.
ARTIST_LIMIT = 200

# Cuantos puntos entran en el scatter SVG. A 320 unidades de ancho la cola larga
# se solapa en una mancha sin informacion, y cada circulo pesa. El recorte se
# declara al pie del grafico, con el volumen que deja fuera.
SCATTER_LIMIT = 600


def generation_coverage_block(generations: list[dict]) -> str:
    """Banda de cobertura: la ausencia de fecha queda visible, fuera del eje."""
    cov = generation_coverage(generations)
    if not cov["total_revenue_eur"] and not cov["total_artists"]:
        return ""
    dated_w = min(100.0, max(0.0, cov["dated_revenue_pct"]))
    missing_w = min(100.0, max(0.0, cov["missing_revenue_pct"]))
    return (
        "<div class='generation-coverage'>"
        "<div class='generation-coverage-head'>"
        "<span>Cobertura de fechas del ranking completo</span>"
        f"<strong>{esc(pct(cov['dated_revenue_pct']))} del volumen con década</strong>"
        "</div>"
        "<div class='generation-track' aria-hidden='true'>"
        f"<span class='generation-dated' style='width:{dated_w:.1f}%'></span>"
        f"<span class='generation-missing' style='width:{missing_w:.1f}%'></span>"
        "</div>"
        "<div class='generation-legend'>"
        "<span><i class='generation-key generation-key-dated'></i>"
        f"<strong>Con década</strong> {esc(eur(cov['dated_revenue_eur']))}, "
        f"{esc(num(cov['dated_artists']))} artistas</span>"
        "<span><i class='generation-key generation-key-missing'></i>"
        f"<strong>Sin fecha</strong> {esc(eur(cov['missing_revenue_eur']))}, "
        f"{esc(num(cov['missing_artists']))} artistas "
        f"({esc(pct(cov['missing_artists_pct']))})</span>"
        "</div></div>"
    )


RESOLUTION_LABEL = {
    "master": "Ficha del maestro de artistas",
    "fold_only": "Agrupado por nombre, sin ficha en el maestro",
}
KIND_NOTE = {
    "cross_market": "Vende en casas de países distintos: cruza mercados.",
    "same_market": "Vende en varias casas del mismo mercado.",
    "single": "",
}


def artist_card(a: dict, lots: list[dict]) -> str:
    """Ficha de un artista, con sus lotes y su actividad. Va a cards.json."""
    houses = a.get("houses") or []
    chips = "".join(
        f"<span class='chip'>{esc(HOUSE_LABELS.get(h, h))}</span>" for h in houses
    )
    kind = multi_house_kind(houses)
    stats = [
        ("Lotes vendidos",
         f"{num(a.get('lots_sold'))}<span class='sub'>de {num(a.get('lots_offered'))}</span>"),
        ("Tasa de venta", pct((a.get("sell_through_rate") or 0) * 100)),
        ("Volumen", esc(eur(a.get("revenue_eur")))),
        ("Precio medio", esc(eur(a.get("avg_sold_price_eur")))),
    ]
    ministats = "".join(
        f"<div class='ministat'><span class='ministat-label'>{esc(k)}</span>"
        f"<span class='ministat-value'>{v}</span></div>"
        for k, v in stats
    )

    activity = ""
    if a.get("first_year"):
        years = a.get("years_active") or 0
        activity = (
            f"<p class='acard-note'>En subasta entre {esc(a['first_year'])} y "
            f"{esc(a.get('last_year'))}, {num(years)} "
            f"{'año' if years == 1 else 'años'} con lotes.</p>"
        )

    top = sorted(lots, key=lambda l: -(l.get("price_sold_eur") or 0))[:10]
    lot_rows = _lot_rows(top, lambda l: (
        f"{lot_date(l.get('auction_start_date'))}, "
        f"{HOUSE_LABELS.get(l.get('house_slug'), l.get('house_slug') or '')}"
    ))
    lot_table = ""
    if lot_rows:
        more = (
            f"<p class='caveat'>Los {len(top)} lotes más caros de "
            f"{num(len(lots))}. El resto está en la descarga de lotes.</p>"
            if len(lots) > len(top) else ""
        )
        lot_table = (
            "<div class='acard-lots'><table><thead><tr><th>Fecha</th><th>Casa</th>"
            "<th>Lote</th><th>Precio</th></tr></thead>"
            f"<tbody>{''.join(lot_rows)}</tbody></table></div>{more}"
        )

    # Un artista sin ficha no recibe pais: se explica por que, en vez de dejar
    # el hueco y que parezca un fallo de datos.
    fold_note = (
        "<p class='caveat'>Este artista no está en el maestro curado, así que no consta "
        "su país ni sus fechas. Sus lotes se agrupan por una clave determinista del "
        "nombre, que <strong>agrupa pero no identifica</strong>: dos personas distintas "
        "con el mismo nombre compartirían esta ficha.</p>"
        if a.get("resolution") == "fold_only" else ""
    )

    return (
        f"<div class='acard' role='region' aria-label='Ficha de {esc(a.get('artist_name'))}'>"
        f"<div class='acard-head'><h4>{esc(a.get('artist_name'))}</h4>"
        f"<span class='acard-res'>{esc(RESOLUTION_LABEL.get(a.get('resolution'), ''))}</span></div>"
        f"<div class='ministats'>{ministats}</div>"
        f"{activity}"
        + (f"<p class='acard-note'>{chips} {esc(KIND_NOTE.get(kind, ''))}</p>" if chips else "")
        + lot_table
        + fold_note
        + f"<p class='caveat'>Los importes en {currency.CUR.word} usan la tasa del mes de la subasta; "
          "el precio en la moneda de la casa es el exacto.</p>"
        "</div>"
    )


def build_artist_charts(artists: list[dict], generations: list[dict]) -> str:
    """Los tres graficos de artistas. El calculo va por narrative.py."""
    if not artists:
        return ""
    pareto = pareto_points(artists)
    bars, line, labels, prev, prev_n = [], [], [], 0.0, 0
    for p in pareto:
        labels.append(f"{prev_n + 1}–{p['n']}" if prev_n else f"Top {p['n']}")
        bars.append({"value": p["revenue_eur"] - prev, "label": labels[-1]})
        line.append(p["share_pct"])
        prev, prev_n = p["revenue_eur"], p["n"]
    marks = [
        (i, f"Top {p['n']}: {p['share_pct']:.0f}%")
        for i, p in enumerate(pareto)
        if p["n"] in (25, 200)
    ]
    head = next((p for p in pareto if p["n"] == 25), pareto[0] if pareto else None)

    gens = generation_bars(generations or [])
    # ``decade=None`` permanece en la banda de cobertura; no se dibuja como si
    # fuera una generacion real.
    gen_items = [
        {"label": g["label"], "revenue_eur": g["revenue_eur"]}
        for g in gens
        if not g["is_sentinel"]
    ]

    all_pts = scatter_points(artists)
    pts = all_pts[:SCATTER_LIMIT]
    total_size = sum(p["size"] for p in all_pts) or 1
    tail_pct = sum(p["size"] for p in all_pts[SCATTER_LIMIT:]) / total_size * 100

    out = ["<h3 class='group'>Cómo se reparte el dinero</h3>"]
    if head:
        out.append(chart_card(
            bar_line_chart(bars, line, labels=labels, notes=marks),
            f"{head['share_pct']:.0f}%".replace(".", ","),
            f"del volumen va a los {head['n']} primeros artistas",
            title="Un puñado de nombres concentra el dinero",
            extra=notes(CAVEAT_PARETO_SCOPE),
        ))
    if pts:
        out.append(chart_card(
            scatter_chart(pts),
            pts[0]["name"] or "—",
            f"El de mayor volumen: {money(pts[0]['size'])}. Toca una burbuja.",
            title="Vender caro o vender mucho",
            extra=notes(
                "Cada burbuja es un artista: a la derecha los que venden muchos lotes, "
                "arriba los que los venden caros, y el tamaño es el volumen total.",
                CAVEAT_SCATTER_LOWN,
                # El recorte se declara: un grafico que dice "los artistas" habiendo
                # dibujado la mitad es un grafico que miente por omision.
                (f"Se dibujan los {len(pts)} artistas de mayor volumen de "
                 f"{len(all_pts)}. Los restantes aportan menos del "
                 f"{tail_pct:.1f}% del total y a este tamaño se solapan en un borrón; "
                 "están todos en el ranking y en la descarga."
                 if len(pts) < len(all_pts) else ""),
            ),
        ))
    if gens:
        v, lab = peak(gen_items, "revenue_eur", "label")
        out.append(chart_card(
            bar_chart(gen_items, "revenue_eur", "label",
                      label="Volumen por década de nacimiento del artista"),
            v, f"{lab}, por década de nacimiento",
            title="La generación que mueve el mercado",
            extra=generation_coverage_block(gens) + notes(CAVEAT_GENERATIONS_COVERAGE),
        ))
    return "".join(out)


def by_house_attr(a: dict) -> str:
    """'casa:ofertados:vendidos:volumen,...' para el filtro por casa del JS."""
    return ",".join(
        f"{h}:{v.get('lots_offered') or 0}:{v.get('lots_sold') or 0}:{v.get('revenue_eur') or 0}"
        for h, v in (a.get("by_house") or {}).items()
    )


# Filtros pensados como filtra el mercado del arte, no como esta guardado el
# dato. Las regiones agrupan paises porque nadie busca "Colombia, Mexico,
# Venezuela..." uno a uno: busca "arte latinoamericano", que es el
# departamento que tienen las grandes casas. Un pais que no este aqui cae en
# "Otros", nunca se pierde.
REGIONS = [
    ("Latinoamérica", "AR BO BR CL CO CR CU DO EC GT HN MX NI PA PE PR PY SV UY VE"),
    ("España y Portugal", "ES PT"),
    ("Resto de Europa", "AT BE BG BY CH CS CZ DE DK FI FR GB GE GR HR HU IE IT LT LV "
                        "NL NO PL RO RS RU SE SI SK UA"),
    ("Norteamérica", "CA US"),
    ("Asia, África y Oceanía", "AU BH CN EG IL IN IQ IR JP KR MA NZ PH SD TN TW"),
]

# Periodos por ANIO DE NACIMIENTO con los cortes de los departamentos de
# subasta (Old Masters, siglo XIX, Impressionist & Modern, Post-War,
# Contemporary, Ultra-contemporary = nacidos desde 1975). Se escriben los anios
# en la etiqueta: el corte es una convencion y el usuario tiene que verla.
# Valor "desde:hasta", el JS lo lee igual que las franjas de precio.
PERIODS = [
    (":1799", "Maestros antiguos", "antes de 1800"),
    ("1800:1869", "Siglo XIX", "1800–1869"),
    ("1870:1919", "Moderno", "1870–1919"),
    ("1920:1944", "Posguerra", "1920–1944"),
    ("1945:1974", "Contemporáneo", "1945–1974"),
    ("1975:", "Ultracontemporáneo", "desde 1975"),
    ("none", "Sin fecha", "no consta"),
]

# Franjas de precio medio de adjudicacion, en la moneda de la pagina. Se mide
# el precio MEDIO y no el record: un record es un lote, el medio es el nivel
# del artista. Con casas marcadas se recalcula sobre lo vendido en ellas.
PRICE_BANDS = [
    (":4999", "Hasta 5.000"),
    ("5000:24999", "5.000–25.000"),
    ("25000:99999", "25.000–100.000"),
    ("100000:", "Más de 100.000"),
]


def _chip(value: str, label: str, sub: str = "") -> str:
    sub = f"<small>{esc(sub)}</small>" if sub else ""
    return (f"<label class='chip'><input type='checkbox' value='{esc(value)}'>"
            f"{esc(label)}{sub}</label>")


def multiselect(fid: str, label: str, body: str, all_label: str = "Todos") -> str:
    """Desplegable de casillas. Ninguna marcada = todas, como en la portada.

    <details> y no <select multiple>: en escritorio el multiple obliga a
    Ctrl+clic y nadie lo descubre; las casillas se entienden en los dos.
    """
    return (
        f"<details class='ms' id='{fid}' data-all='{esc(all_label)}'>"
        f"<summary><span class='ms-l'>{esc(label)}</span>"
        f"<span class='ms-v'>{esc(all_label)}</span></summary>"
        f"<div class='ms-panel' role='group' aria-label='{esc(label)}'>{body}</div>"
        "</details>"
    )


def country_groups(pairs: list[tuple[str, str]], with_none: bool) -> str:
    """Paises agrupados por region; el titulo de la region marca todo el grupo."""
    region_of = {c: r for r, codes in REGIONS for c in codes.split()}
    groups: dict[str, list[tuple[str, str]]] = {}
    for code, label in pairs:
        groups.setdefault(region_of.get(code, "Otros"), []).append((code, label))
    order = [r for r, _ in REGIONS] + ["Otros"]
    out = []
    for region in order:
        items = groups.get(region)
        if not items:
            continue
        out.append(
            f"<fieldset class='ms-group'><legend><button type='button' class='ms-all'>"
            f"{esc(region)}</button></legend><div class='chips'>"
            + "".join(_chip(c, l) for c, l in items) + "</div></fieldset>"
        )
    if with_none:
        out.append("<div class='chips'>" + _chip("__none__", "Sin país informado") + "</div>")
    return "".join(out)


def build_artist_table(artists: list[dict], cov: dict,
                       generations: list[dict] | None = None) -> str:
    if not artists:
        return ""
    # Misma seleccion que cards.json (build_cards): top global MAS top por pais.
    # Si las dos divergieran, data-card apuntaria a la ficha de otro artista.
    shown = _rank_selection(artists, ARTIST_LIMIT)
    pares = sorted(
        {(a.get("country_birth"), a.get("country_birth_es") or a.get("country_birth"))
         for a in shown if a.get("country_birth")},
        key=lambda t: t[1] or "",
    )
    countries = country_groups(pares, any(not a.get("country_birth") for a in shown))
    house_options = "".join(
        _chip(h, HOUSE_LABELS.get(h, h))
        for h in sorted({h for a in shown for h in (a.get("by_house") or {})},
                        key=lambda h: HOUSE_LABELS.get(h, h))
    )

    top_rev = max((a.get("revenue_eur") or 0) for a in shown) or 1
    rows = []
    for i, a in enumerate(shown, 1):
        st = (a.get("sell_through_rate") or 0) * 100
        code = a.get("country_birth")
        label = a.get("country_birth_es") or code
        extra = [n for n in (a.get("nationalities") or []) if n != code]
        meta = label or "Sin país informado"
        if extra:
            meta += " · tb. " + nationalities_es(extra)
        # Fechas del maestro: si solo hay una, se dice cual es ("n." / "m."),
        # nunca "1954-", que afirmaria que sigue vivo.
        life = a.get("life_years")
        if life:
            meta += f" · {life}"
        url = a.get("top_lot_url")
        rec = money(a.get("top_price_eur"))
        rec_cell = (
            f"<a href='{esc(url)}' target='_blank' rel='noopener' "
            f"title='{esc(a.get('top_lot_title') or '')}'>{esc(rec)}</a>"
            if url else esc(rec)
        )
        rows.append(
            f"<tr data-country='{esc(code or '__none__')}' "
            f"data-name='{esc((a.get('artist_name') or '').lower())}' "
            f"data-key='{esc(a.get('artist_key') or '')}' "
            f"data-card='{esc(card_key(a, i))}' "
            f"data-kind='{esc(multi_house_kind(a.get('houses') or []))}' "
            # casa:ofertados:vendidos:volumen. El filtro por casa cambia las
            # cifras de la fila por las de esa casa, no solo la oculta.
            f"data-houses='{esc(by_house_attr(a))}' "
            f"data-sold='{a.get('lots_sold') or 0}' "
            f"data-offered='{a.get('lots_offered') or 0}' "
            f"data-birth='{a.get('birth_year') or ''}' "
            f"data-death='{a.get('death_year') or ''}' "
            f"data-revenue='{a.get('revenue_eur') or 0}' "
            f"style='--w:{(a.get('revenue_eur') or 0) / top_rev:.4f}'>"
            f"<td class='rank'>{i}</td>"
            # Boton y no fila clicable: la fila ya lleva un enlace y un <tr> no
            # recibe foco.
            f"<th scope='row'>"
            f"<button type='button' class='artist-toggle' aria-haspopup='dialog' "
            f"aria-controls='sheet'>"
            f"<span class='name'>{esc(a['artist_name'])}</span>"
            f"<span class='meta{'' if label else ' none'}'>{esc(meta)}</span>"
            f"</button></th>"
            f"<td class='n'>{num(a.get('lots_sold'))}"
            f"<span class='sub'>de {num(a.get('lots_offered'))}</span></td>"
            f"<td class='n'>{pct(st)}</td>"
            f"<td class='n strong'>{esc(eur(a.get('revenue_eur')))}</td>"
            f"<td class='n'>{rec_cell}</td></tr>"
        )

    con, tot = cov.get("artists_with_country") or 0, cov.get("artists_ranked") or 0
    paras = [
        # El corte sale de la constante del pipeline: estaba escrito a mano y
        # cambiarlo dejaba mintiendo al texto.
        CAVEAT_MIN_LOTS,
        "El récord enlaza al lote original en la web de la casa: cada cifra se puede "
        "comprobar en la fuente.",
        f"Los totales suman lo filtrado, que son los {num(len(shown))} primeros artistas "
        f"de {num(tot)} en el ranking. No son el total del mercado: ese está en Resumen.",
        f"Tienen país informado {num(con)} de {num(tot)} artistas "
        f"({pct(cov.get('country_coverage_pct'))}). El resto aparece como “sin país "
        "informado”: la nacionalidad sale de un maestro curado a mano, nunca se deduce "
        "del país de la casa de subastas.",
    ]
    # Las dos coberturas de fechas: la de la lista visible y la del ranking
    # entero. Publicar solo la primera daria una idea falsa del maestro, porque
    # la curaduria se prioriza por facturacion y la cola queda peor cubierta.
    dated_shown = sum(1 for a in shown if a.get("birth_year"))
    dated_tot = sum(1 for a in artists if a.get("birth_year"))
    if shown and tot:
        paras.append(
            f"Las fechas salen del mismo maestro: las tienen {num(dated_shown)} de los "
            f"{num(len(shown))} artistas de esta lista "
            f"({pct(dated_shown / len(shown) * 100)}), pero solo {num(dated_tot)} de "
            f"{num(tot)} en el ranking completo ({pct(dated_tot / tot * 100)}): la "
            "curaduría se ha priorizado por facturación."
        )
        paras.append(
            "“n. 1954” significa <strong>nacido en 1954 y sin año de muerte "
            "registrado</strong>, que no es lo mismo que estar vivo: puede ser una ficha "
            "incompleta. Cuando el artista tendría más de 105 años se marca “n. 1905 (?)”, "
            "porque ahí el hueco es casi seguro un dato que falta."
        )
    return (
        "<h2 class='large'>Quién mueve el dinero</h2>"
        f"<p class='lead'>Los {num(len(shown))} artistas con más volumen adjudicado. "
        "Toca un nombre para abrir su ficha.</p>"
        "<div class='controls'>"
        "<label class='search'>Buscar artista<input type='search' id='artist-search' "
        "placeholder='Botero, Sorolla…' autocomplete='off' enterkeyhint='search'></label>"
        + multiselect("country-filter", "Origen", countries)
        + multiselect("period-filter", "Período", "<div class='chips'>" + "".join(
            _chip(v, l, s) for v, l, s in PERIODS) + "</div>")
        # Sin desglose por casa en Gold (build_insights viejo) no se ofrece:
        # un filtro que vacia la lista parece un fallo.
        + (multiselect("house-filter", "Casa", f"<div class='chips'>{house_options}</div>",
                       "Todas") if house_options else "")
        + multiselect("price-filter", "Precio medio", "<div class='chips'>" + "".join(
            _chip(v, f"{l} {currency.CUR.sym}".strip()) for v, l in PRICE_BANDS) + "</div>")
        # Presencia en varias casas. "Mismo mercado" y "cruza mercados" van
        # separados porque Bogota y Lefebre son las dos colombianas.
        + multiselect("kind-filter", "Mercado", "<div class='chips'>"
                      + _chip("single", "Una sola casa")
                      + _chip("same_market", "Varias casas, un país")
                      + _chip("cross_market", "Varias casas, varios países")
                      + "</div>")
        + "<button type='button' class='btn' id='artist-reset'>Limpiar</button>"
        + dl_menu("artist") + "</div>"
        + totals_block("artist-totals", [
            ("t-artists", "Artistas", ""), ("t-revenue", "Volumen", "hi"),
            ("t-sold", "Vendidos", "note"), ("t-rate", "Tasa de venta", ""),
            ("t-avg", "Precio medio", ""),
            # Cobertura del maestro: sin esta tarjeta, "200 artistas" se lee
            # como 200 fichas completas.
            ("t-dated", "Con fechas", "note"),
        ])
        + "<table class='list' id='artist-table'><thead><tr><th>#</th>"
        "<th>Artista</th><th>Vendidos</th><th>Tasa venta</th><th>Volumen</th>"
        f"<th>Récord</th></tr></thead><tbody>{''.join(rows)}</tbody></table>"
        "<p class='empty' id='artist-empty' hidden>Ningún artista coincide con el filtro. "
        "Prueba con otro nombre o pulsa Limpiar.</p>"
        # La lista ronda las 1.300 filas y filtrar un pais grande devuelve 200.
        "<div class='pager' id='artist-pager' hidden>"
        "<button type='button' id='artist-page-prev' class='pager-btn'>Anterior</button>"
        "<span class='pager-info' id='artist-page-info' aria-live='polite'></span>"
        "<button type='button' id='artist-page-next' class='pager-btn'>Siguiente</button>"
        "</div>"
        f"<div class='box-notes'>{notes(*paras, summary='Cómo leer el ranking')}</div>"
        + build_artist_charts(artists, generations or [])
    )


def _lots_by_artist(details: list[dict]) -> dict[str, list[dict]]:
    # Se indexa una vez: buscarlos por artista dentro del bucle seria
    # O(artistas x lotes) sobre 22.888 filas.
    out: dict[str, list[dict]] = {}
    for d in details:
        key = d.get("artist_key")
        if key:
            out.setdefault(key, []).append(d)
    return out


def build_cards(rep: dict, details: list[dict]) -> dict[str, str]:
    """Fichas de artista para cards.json, con las mismas claves que data-card.

    Usa la misma seleccion que build_artist_table: si divergieran, tocar un
    nombre abriria la ficha de otro.
    """
    by_artist = _lots_by_artist(details)
    shown = _rank_selection(rep.get("by_artist", []), ARTIST_LIMIT)
    out = {
        card_key(a, i): artist_card(a, by_artist.get(a.get("artist_key")) or [])
        for i, a in enumerate(shown, 1)
    }
    # Fichas de subasta: mismo fichero, clave con prefijo "subasta:".
    by_auction: dict[str, list[dict]] = {}
    for d in details:
        by_auction.setdefault(auction_key(d), []).append(d)
    for a in rep.get("by_auction", []):
        out[auction_key(a)] = auction_card(a, by_auction.get(auction_key(a)) or [])
    return out


def card_key(a: dict, position: int) -> str:
    """Clave de la ficha en cards.json: el ARTISTA, no su puesto.

    Era "ficha-<puesto>". Un navegador con cards.json de un build anterior en
    cache y el index.html nuevo abria la ficha de otro: al entrar Morton cambio
    el ranking y el puesto 7 ya no era Tamayo sino Obregon. Con la clave del
    artista, mezclar ficheros de dos builds abre como mucho una ficha vieja de
    la MISMA persona. La posicion queda solo de respaldo si faltara la clave.
    """
    return a.get("artist_key") or f"ficha-{position}"
