#!/usr/bin/env python3
"""La app del mercado del arte: una carpeta estatica, pensada primero para movil.

Es el unico renderer del informe. Antes habia dos (Plotly local + este) y vivian
divergiendo: uno decia "las tres casas" con cuatro, el otro imprimia codigos
ISO. Se quedo este porque no depende de ningun CDN: funciona igual publicado
como Artifact de Claude (CSP que bloquea todo host externo) que servido desde
Vercel o cualquier hosting estatico.

Salida (data/gold/app/):
  - index.html  la app: CSS, JS y graficos SVG inline. Ligera a proposito.
  - lots.json   detalle lote a lote para el CSV de "Lotes". Se pide al abrir
                el menu de descargas, no al cargar: son ~7 MB que el 99% de
                las visitas desde el movil no necesitan.
  - cards.json  las fichas de artista ya renderizadas en Python. Se pide al
                entrar en Artistas. Iban inline (1.292 fichas, ~4 MB de DOM
                oculto) y eran la mitad del peso del fichero.

fetch() no funciona abriendo index.html con file://. En local:
    python -m http.server -d data/gold/app

Graficos: SVG generado en Python, sin libreria en el cliente. Cada marca lleva
data-x/data-l/data-v y un unico manejador de puntero escribe su valor en una
lectura encima del grafico: en una pantalla tactil el <title> del SVG no sale
nunca, asi que sin esto las cifras exactas eran inaccesibles desde el movil.

Uso:
    python -m pipelines.analytics.build_artifact
    python -m pipelines.analytics.build_artifact --out ruta/a/carpeta
"""

from __future__ import annotations

import argparse
import html
import hashlib
import json
import math
import unicodedata
from pathlib import Path

from pipelines.analytics.narrative import (
    CAVEAT_COUNTRY_IS_HOUSE,
    CAVEAT_FX_TIMESERIES,
    CAVEAT_GENERATIONS_COVERAGE,
    CAVEAT_MIN_LOTS,
    CAVEAT_PARETO_SCOPE,
    CAVEAT_SCATTER_LOWN,
    country_metrics_caveat,
    generation_bars,
    generation_coverage,
    heatmap_matrix,
    multi_house_kind,
    nationalities_es,
    pareto_points,
    scatter_points,
)
from pipelines.analytics.render_html import (
    HOUSE_COUNTRY,
    HOUSE_LABELS,
    MONTH_LABELS,
    _rank_selection,
    pack_lot_details,
)
from pipelines.shared.fx import fx_note
from pipelines.shared.schema import extract_month
from scraping.common.atomic import atomic_write
from pipelines.analytics.app.format import (
    esc,
    num,
    eur,
    pct,
    money,
    short_house,
    notes,
)
from pipelines.analytics.app.world_map import (
    WORLD_PATH,
    MAP_BINS,
    MAP_VIEWS,
    map_bin,
    world_map,
)
from pipelines.analytics.app.charts import (
    CH_W,
    CH_H,
    CH_PAD_B,
    CH_PAD_T,
    PLOT_H,
    bar_chart,
    bar_line_chart,
    SC_W,
    SC_H,
    SC_PAD_L,
    SC_PAD_B,
    SC_PAD_T,
    SC_PAD_R,
    scatter_chart,
    heatmap_chart,
    SERIES_COLORS,
    series_color,
    HOUSE_SERIES,
    house_color,
    stacked_chart,
    house_legend,
    chart_card,
    peak,
)
from pipelines.analytics.app.ui import (
    TEMPLATES,
    CSS,
    ICONS,
    ICON_MOON,
    ICON_SUN,
    ICON_ALERT,
    ICON_MORE,
    ICON_DL,
    ICON_CLOSE,
    ICON_GAVEL,
    TABS,
    dl_menu,
    totals_block,
    critical_alerts,
    build_flags,
    JS,
)

ROOT = Path(__file__).resolve().parents[2]
GOLD_ROOT = ROOT / "data" / "gold"
DEFAULT_OUT = GOLD_ROOT / "app"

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


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_kpis(rep: dict) -> str:
    s = rep["summary"]
    dist = rep.get("price_distribution") or {}
    est = rep.get("estimate_accuracy") or {}
    cov = rep.get("artist_coverage") or {}
    # El volumen no esta aqui: es la cifra de la cabecera.
    cards = [
        ("Lotes vendidos", num(s["total_sold"]),
         f"{pct(s['sell_through_pct'])} de {num(s['total_lots'])} ofertados"),
        ("Precio mediano", eur(dist.get("median")),
         f"La media ({eur(s.get('avg_sold_price_eur'))}) la infla la cola alta"),
        ("Superan la estimación", pct(est.get("pct_above")),
         f"De {num(est.get('total_with_estimate'))} lotes con estimación"),
        ("Subastas", num(len(rep.get("by_auction", []))),
         f"En {s['total_houses']} casas"),
        ("Artistas con país", num(cov.get("artists_with_country")),
         f"De {num(cov.get('artists_ranked'))} en el ranking, {cov.get('countries', 0)} países"),
    ]
    out = "".join(
        f"<article class='kpi'><span class='kpi-l'>{esc(label)}</span>"
        f"<span class='kpi-v'>{esc(value)}</span>"
        f"<span class='kpi-n'>{esc(note)}</span></article>"
        for label, value, note in cards
    )
    return f"<div class='rail'>{out}</div>"


# Cardinales para el titulo de la pantalla de casas. Solo hasta seis: si el
# proyecto pasa de ahi, sale el numero y no una palabra inventada.
_CARDINAL = {1: "una", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis"}


def house_order(houses: list[dict]) -> list[str]:
    """Orden de las casas por volumen, para pintarlas en ese orden. NO decide su
    color: eso es house_color(), fijo por casa (ver HOUSE_SERIES)."""
    return [h["house_slug"] for h in sorted(houses, key=lambda r: -(r.get("revenue_eur") or 0))]


def build_houses(houses: list[dict], flags: list[dict] | None = None) -> str:
    order = house_order(houses)
    by_slug = {h["house_slug"]: h for h in houses}
    cards = []
    for slug in order:
        h = by_slug[slug]
        cur = h.get("currency") or "?"
        st = (h.get("sell_through_rate") or 0) * 100
        cards.append(
            "<article class='house'>"
            f"<div class='house-head'><i class='dot {house_color(slug)}'></i>"
            f"<h3>{esc(HOUSE_LABELS.get(slug, slug))}</h3>"
            f"<span class='where'>{esc(HOUSE_COUNTRY.get(slug, ''))}, {esc(cur)}</span></div>"
            f"<p class='house-v'>{esc(money(h.get('revenue_eur')))}</p>"
            f"<p class='house-native'>{num(h.get('revenue_native'))} {esc(cur)} en su moneda</p>"
            f"<div class='meter' role='img' aria-label='{esc(pct(st))} vendido'>"
            f"<span style='width:{min(100.0, st):.1f}%'></span></div>"
            "<dl>"
            f"<div><dt>Vendido</dt><dd>{pct(st)}</dd></div>"
            f"<div><dt>Lotes</dt><dd>{num(h.get('lots_sold'))} de {num(h.get('lots_offered'))}</dd></div>"
            f"<div><dt>Precio medio</dt><dd>{esc(eur(h.get('avg_sold_price_eur')))}</dd></div>"
            + (f"<div><dt>En {esc(cur)}</dt><dd>{num(h.get('avg_sold_price_native'))}</dd></div>"
               if cur != "EUR" else "") +
            "</dl></article>"
        )
    # El titulo se deriva del dato: estuvo escrito como "Las tres casas" cuando
    # ya eran cuatro, y un numero equivocado en un titulo desacredita todo.
    title = f"Las {_CARDINAL.get(len(cards), len(cards))} casas"
    return (
        f"<h2 class='large'>{esc(title)}</h2>"
        "<p class='lead'>Cada casa cotiza en su moneda. La cifra grande está en euros, "
        "la única comparable entre casas; debajo, la exacta en su moneda.</p>"
        # La tasa de venta de cada casa se lee aqui: su salvedad tiene que
        # estar al lado, no solo en Resumen.
        + critical_alerts(flags or [])
        + f"<div class='houses'>{''.join(cards)}</div>"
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


def lot_date(raw) -> str:
    """Fecha legible del lote. Bogota guarda ISO ("2024-06-07T19:00") y Duran
    texto ("Octubre 2020"): cortar todo a 10 caracteres dejaba "Octubre 20"."""
    raw = (raw or "").strip()
    if len(raw) >= 10 and raw[4] == "-" and raw[:4].isdigit():
        return raw[:10]
    return raw or "—"


def _lot_rows(lots: list[dict], where) -> list[str]:
    """Filas de lote de las fichas (artista y subasta). where(l) es la linea
    pequenia de debajo del titulo: fecha y casa en el artista, numero y autor
    en la subasta."""
    rows = []
    for l in lots:
        title = (
            f"<a href='{esc(l.get('lot_url'))}' target='_blank' rel='noopener'>"
            f"{esc(l.get('lot_title') or 'Ver lote')}</a>"
            if l.get("lot_url") else esc(l.get("lot_title") or "")
        )
        if l.get("price_sold"):
            price = f"{num(l['price_sold'])} {esc(l.get('currency') or '')}"
            if l.get("price_sold_eur") and l.get("currency") != "EUR":
                price += f"<span class='sub'>= {esc(eur(l['price_sold_eur']))}</span>"
        else:
            price = "<span class='none'>no vendido</span>"
        house = HOUSE_LABELS.get(l.get("house_slug"), l.get("house_slug") or "")
        rows.append(
            f"<tr><td>{esc(where(l))}</td><td>{esc(house)}</td>"
            f"<td>{title}</td><td class='n'>{price}</td></tr>"
        )
    return rows


def auction_key(a: dict) -> str:
    """Clave de la ficha de subasta en cards.json. Prefijo propio: no puede
    chocar con la clave de un artista. auction_id solo no basta, se repite
    entre casas."""
    return f"subasta:{a.get('house_slug')}|{a.get('auction_id')}"


def _auction_when(a: dict) -> str:
    raw = a.get("auction_start_date")
    if raw:
        return lot_date(raw)
    month, _ = extract_month(None, a.get("auction_id"))
    return month or "Sin fecha"


def auction_card(a: dict, lots: list[dict]) -> str:
    """Ficha de una subasta. Las cifras salen de agg_auction_metrics (todos los
    lotes); la lista de lotes, de lot_details, que solo trae los de artistas
    del ranking. Por eso se dice cuantos de cuantos se ven."""
    slug = a.get("house_slug") or ""
    cur = a.get("currency") or ""
    st = a.get("sell_through_pct") or 0
    stats = [
        ("Lotes vendidos",
         f"{num(a.get('sold'))}<span class='sub'>de {num(a.get('lots'))}</span>"),
        ("Tasa de venta", pct(st)),
        ("Volumen", esc(eur(a.get("revenue_eur")))),
    ]
    if cur and cur != "EUR":
        stats.append((f"En {cur}", num(a.get("revenue_native"))))
    ministats = "".join(
        f"<div class='ministat'><span class='ministat-label'>{esc(k)}</span>"
        f"<span class='ministat-value'>{v}</span></div>"
        for k, v in stats
    )

    sold = [l for l in lots if l.get("price_sold")]
    top = sorted(sold, key=lambda l: -(l.get("price_sold_eur") or 0))[:10]
    rows = _lot_rows(top, lambda l: " · ".join(
        x for x in (f"Lote {l['lot_number']}" if l.get("lot_number") else "",
                    l.get("artist_name") or "") if x
    ))
    if rows:
        lot_block = (
            "<p class='acard-note'>Los lotes más caros con artista atribuido.</p>"
            "<div class='acard-lots'><table><thead><tr><th>Lote</th><th>Casa</th>"
            f"<th>Título</th><th>Precio</th></tr></thead><tbody>{''.join(rows)}"
            "</tbody></table></div>"
            f"<p class='caveat'>Se listan {len(top)} de los {num(a.get('sold'))} lotes "
            "vendidos: solo hay detalle de los lotes de artistas del ranking. Las cifras "
            "de arriba sí cuentan todos.</p>"
        )
    else:
        lot_block = (
            "<p class='caveat'>No hay detalle de lotes de esta subasta: solo se guardan "
            "los de artistas del ranking"
            + (", y Zorrilla vende joyería, sin artista." if slug == "zorrilla_subastas"
               else ".") + " Las cifras de arriba sí cuentan todos sus lotes.</p>"
        )

    # Misma salvedad que en Casas: Bogota solo publica lo vendido.
    bogota = (
        "<p class='caveat'>Bogotá publica casi solo los lotes vendidos, así que su tasa "
        "de venta ronda el 100% y no se compara con las otras casas.</p>"
        if slug == "bogota_auctions" else ""
    )
    return (
        f"<div class='acard' role='region' aria-label='Subasta {esc(a.get('auction_title'))}'>"
        f"<div class='acard-head'><h4>{esc(a.get('auction_title') or a.get('auction_id'))}</h4>"
        f"<span class='acard-res'><i class='dot {house_color(slug)}'></i> "
        f"{esc(HOUSE_LABELS.get(slug, slug))} · {esc(_auction_when(a))}</span></div>"
        f"<div class='ministats'>{ministats}</div>"
        + lot_block + bogota
        + "<p class='caveat'>Los importes en euros usan la tasa del mes de la subasta; "
          "el precio en la moneda de la casa es el exacto.</p>"
        "</div>"
    )


def _fold(s: str) -> str:
    """Minusculas y sin tildes, como fold() del JS: 'Bogota' encuentra 'Bogotá'."""
    return "".join(c for c in unicodedata.normalize("NFD", s.lower())
                   if not unicodedata.combining(c))


def _auction_sort_key(a: dict) -> tuple:
    """Mas reciente primero (con reverse=True); las sin fecha, al final. Con
    una clave de texto, "|" ordenaba por encima de "2026" y las sin fecha
    salian las primeras."""
    month, _ = extract_month(a.get("auction_start_date"), a.get("auction_id"))
    return (month is not None, month or "", a.get("auction_start_date") or "")


def build_auction_list(auctions: list[dict]) -> str:
    """Lista de subastas (Casas). Cada una abre su ficha en la hoja."""
    if not auctions:
        return ""
    shown = sorted(auctions, key=_auction_sort_key, reverse=True)
    houses = sorted({a.get("house_slug") for a in shown if a.get("house_slug")},
                    key=lambda h: HOUSE_LABELS.get(h, h))
    options = "".join(
        f"<option value='{esc(h)}'>{esc(HOUSE_LABELS.get(h, h))}</option>" for h in houses
    )
    items = []
    for a in shown:
        slug = a.get("house_slug") or ""
        title = a.get("auction_title") or a.get("auction_id") or ""
        when = _auction_when(a)
        name = _fold(f"{title} {when} {HOUSE_LABELS.get(slug, slug)} {a.get('auction_id')}")
        items.append(
            f"<li data-card='{esc(auction_key(a))}' data-house='{esc(slug)}' "
            f"data-name='{esc(name)}'>"
            "<button type='button' class='auction-toggle' aria-haspopup='dialog' "
            "aria-controls='sheet'>"
            f"<i class='dot {house_color(slug)}'></i>"
            f"<span class='au-main'><span class='name'>{esc(title)}</span>"
            f"<span class='meta'>{esc(HOUSE_LABELS.get(slug, slug))} · {esc(when)}</span></span>"
            f"<span class='au-num'>{esc(money(a.get('revenue_eur')))}"
            f"<span class='sub'>{num(a.get('sold'))} de {num(a.get('lots'))}</span></span>"
            "</button></li>"
        )
    return (
        "<h2 class='large'>Las subastas</h2>"
        f"<p class='lead'>Las {num(len(shown))} subastas, de la más reciente a la más "
        "antigua; las que no tienen fecha, al final. Toca una para ver su ficha.</p>"
        "<div class='controls'>"
        "<label class='search'>Buscar<input type='search' id='auction-search' "
        "placeholder='Arte moderno, 2024…' autocomplete='off' enterkeyhint='search'></label>"
        "<label>Casa<select id='auction-house'><option value=''>Todas</option>"
        f"{options}</select></label></div>"
        "<p class='acard-note' id='auction-count' aria-live='polite'></p>"
        f"<ul class='auctions' id='auction-list'>{''.join(items)}</ul>"
    )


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
        + "<p class='caveat'>Los importes en euros usan la tasa del mes de la subasta; "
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
    options = "".join(f"<option value='{esc(c)}'>{esc(l)}</option>" for c, l in pares)
    if any(not a.get("country_birth") for a in shown):
        options += "<option value='__none__'>Sin país informado</option>"
    house_options = "".join(
        f"<option value='{esc(h)}'>{esc(HOUSE_LABELS.get(h, h))}</option>"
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
        "<label>País de nacimiento<select id='country-filter'>"
        f"<option value=''>Todos</option>{options}</select></label>"
        # Sin desglose por casa en Gold (build_insights viejo) no se ofrece:
        # un filtro que vacia la lista parece un fallo.
        + (f"<label>Casa<select id='house-filter'><option value=''>Todas</option>"
           f"{house_options}</select></label>" if house_options else "")
        # Presencia en varias casas. "Mismo mercado" y "cruza mercados" van
        # separados porque Bogota y Lefebre son las dos colombianas.
        + "<label>Presencia<select id='kind-filter'>"
        "<option value=''>Todos</option>"
        "<option value='multi'>En más de una casa</option>"
        "<option value='cross_market'>· cruzando mercados</option>"
        "<option value='same_market'>· en el mismo mercado</option>"
        "<option value='single'>En una sola casa</option>"
        "</select></label>"
        "<button type='button' class='btn' id='artist-reset'>Limpiar</button>"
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


def build_country_table(countries: list[dict],
                        country_year: list[dict] | None = None,
                        gap: int = 0, donut: str = "") -> str:
    known = [c for c in countries if c.get("country")]
    unknown = next((c for c in countries if not c.get("country")), None)
    if not known:
        return ""
    top_rev = max((c.get("revenue_eur") or 0) for c in known) or 1
    rows = []
    for i, c in enumerate(known, 1):
        st = (c.get("sell_through_rate") or 0) * 100
        name = c.get("country_es") or c.get("country")
        rows.append(
            f"<tr data-name='{esc((name or '').lower())}' "
            f"data-code='{esc(c.get('country') or '')}' "
            f"data-artists='{c.get('artists') or 0}' "
            f"data-sold='{c.get('lots_sold') or 0}' "
            f"data-offered='{c.get('lots_offered') or 0}' "
            f"data-revenue='{c.get('revenue_eur') or 0}' "
            f"style='--w:{(c.get('revenue_eur') or 0) / top_rev:.4f}'>"
            f"<td class='rank'>{i}</td>"
            f"<th scope='row'><span class='name'>{esc(name)}</span>"
            f"<span class='meta'>{num(c.get('artists'))} artistas</span></th>"
            f"<td class='n'>{num(c.get('lots_sold'))}"
            f"<span class='sub'>de {num(c.get('lots_offered'))}</span></td>"
            f"<td class='n'>{pct(st)}</td>"
            f"<td class='n strong'>{esc(eur(c.get('revenue_eur')))}</td>"
            f"<td>{esc(c.get('top_artist') or '')}</td></tr>"
        )
    paras = [
        "Se agrupa por país de <strong>nacimiento</strong>, así que cada lote cuenta una "
        "sola vez. Un artista con doble nacionalidad aparece en un solo país aquí; sus "
        "otras nacionalidades se ven junto a su nombre.",
        "Ojo al comparar países: solo 66 de unos 15.000 nombres coinciden entre Durán "
        "(mercado español) y Bogotá (colombiano), así que el país del artista va casi "
        "calcado al de la casa. Un gráfico “España vs Colombia” está, en buena medida, "
        "comparando esas dos casas.",
        "<strong>Zorrilla no entra en este ranking</strong>: su fuente no publica un "
        "campo de artista separado, así que sus lotes no tienen autor que atribuir.",
    ]
    if unknown and unknown.get("lots_offered"):
        paras.append(
            f"Quedan {num(unknown.get('lots_offered'))} lotes de artistas sin país en el "
            "maestro. No se reparten entre los países conocidos: se dejan fuera para no "
            "inflar ninguno."
        )
    # Los totales por pais no aplican el corte del ranking y la lista de
    # artistas si: sin decirlo, la diferencia parece un error de suma.
    if gap:
        paras.append(country_metrics_caveat(gap))
    heat = heatmap_matrix(country_year or [])
    heat_block = ""
    if heat.get("rows"):
        heat_block = chart_card(
            heatmap_chart(heat),
            f"{len(heat['rows'])} países",
            "Toca una celda para ver ese país en ese año.",
            title="Doce años, país por país",
            extra=notes(CAVEAT_COUNTRY_IS_HOUSE, CAVEAT_FX_TIMESERIES),
        )
    map_svg, unmapped = world_map(known)
    map_block = ""
    if map_svg:
        mapped_rev = sum(c.get("revenue_eur") or 0 for c in known)
        map_block = chart_card(
            map_svg,
            money(mapped_rev),
            f"vendido por artistas nacidos en {len(known)} países. Toca uno para ver el suyo.",
            title="El mapa del dinero",
            extra=notes(
                "Cada país se pinta por lo que han vendido los artistas que nacieron en él, "
                "no por dónde está la casa de subastas. Gris es que ningún artista nacido "
                "allí aparece en el ranking, que no es lo mismo que no tener arte.",
                CAVEAT_COUNTRY_IS_HOUSE,
                # Se declara en vez de repartirlo: asignarlo a Chequia o a
                # Eslovaquia seria inventar un pais de nacimiento.
                (f"Sin forma en el mapa actual: {esc(', '.join(unmapped))}. Su volumen "
                 "está en la lista de abajo y no se reparte entre los países de hoy."
                 if unmapped else ""),
            ),
        )
    return (
        "<h2 class='large'>De dónde viene el arte</h2>"
        "<p class='lead'>Volumen adjudicado por país de nacimiento del artista.</p>"
        + donut
        + map_block
        + heat_block
        + "<h3 class='group'>País por país</h3>"
        "<div class='controls'>"
        "<label class='search'>Buscar país<input type='search' id='country-search' "
        "placeholder='Colombia, España…' autocomplete='off' enterkeyhint='search'></label>"
        + dl_menu("country") + "</div>"
        + totals_block("country-totals", [
            ("c-countries", "Países", ""), ("c-revenue", "Volumen", "hi"),
            ("c-artists", "Artistas", ""), ("c-sold", "Vendidos", "note"),
            ("c-rate", "Tasa de venta", ""),
        ])
        + "<table class='list' id='country-table'><thead><tr><th>#</th>"
        "<th>País</th><th>Vendidos</th><th>Tasa venta</th><th>Volumen</th>"
        f"<th>Artista destacado</th></tr></thead><tbody>{''.join(rows)}</tbody>"
        "</table>"
        "<p class='empty' id='country-empty' hidden>Ningún país coincide con la búsqueda.</p>"
        f"<div class='box-notes'>{notes(*paras, summary='Cómo leer los países')}</div>"
    )


DONUT_TOP = 5  # paises con color propio; el resto va a "Otros" (gris)


def country_donut_data(artists: list[dict]) -> dict:
    """Artistas por pais de nacimiento, agrupados por (pais, mascara de casas).

    Un artista que vende en dos casas cuenta UNA vez al marcar las dos: por eso
    no se manda pais x casa (sumaria dos veces) sino la combinacion de casas.
    Las 5 primeras de color son las del total y NO cambian con el filtro: el
    color sigue al pais, no a su puesto.
    """
    houses = sorted({h for a in artists for h in (a.get("by_house") or {})},
                    key=lambda h: (list(HOUSE_SERIES).index(h) if h in HOUSE_SERIES else 99, h))
    bit = {h: 1 << i for i, h in enumerate(houses)}
    groups: dict[tuple, int] = {}
    # Ventas EUR por casa de cada grupo: la nota mide la cobertura por dinero,
    # no solo por personas (el 87% "sin pais" de Bogota es el 8% de lo vendido).
    revs: dict[tuple, list[float]] = {}
    names: dict[str, str] = {}
    known: dict[str, int] = {}
    for a in artists:
        bh = a.get("by_house") or {}
        m = sum(bit[h] for h in bh if h in bit)
        if not m:
            continue
        code = a.get("country_birth")
        groups[(code, m)] = groups.get((code, m), 0) + 1
        r = revs.setdefault((code, m), [0.0] * len(houses))
        for h, v in bh.items():
            if h in bit:
                r[houses.index(h)] += (v or {}).get("revenue_eur") or 0
        if code:
            names[code] = a.get("country_birth_es") or code
            known[code] = known.get(code, 0) + 1
    top = sorted(known, key=lambda c: (-known[c], c))[:DONUT_TOP]
    return {"houses": houses, "top": top, "names": names,
            "rows": [[c, m, n, [round(x) for x in revs[(c, m)]]]
                     for (c, m), n in groups.items()]}


def build_country_donut(data: dict, p: str = "cd") -> str:
    """Donut de paises con chips de casas; lo pinta el JS desde DONUT.

    p: prefijo de ids. Va en Paises y en Artistas, cada uno con su filtro."""
    if not data.get("rows"):
        return ""
    chips = "".join(f"<label class='chip'><input type='checkbox' value='{esc(h)}'>"
                    f"{esc(short_house(h))}</label>" for h in data["houses"])
    svg = (f"<svg class='chart donut' id='{p}-svg' viewBox='0 0 200 200' role='img' "
           "aria-label='Artistas por país de nacimiento'></svg>")
    return (
        "<h3 class='group'>Cuántos artistas de cada país, casa por casa</h3>"
        f"<div class='controls inline' data-donut='{p}'><div class='chips' id='{p}-house' role='group' "
        f"aria-label='Casas (ninguna marcada = todas)'>{chips}</div>"
        f"<button type='button' class='btn' id='{p}-dl' aria-label='Descargar en CSV'>"
        f"{ICON_DL}<span>CSV</span></button></div>"
        + chart_card(
            svg, "", "", title="Artistas por país de nacimiento",
            extra=f"<div class='cd-legend' id='{p}-legend'></div>"
                  f"<p class='kpi-n' id='{p}-none'></p>"
            + notes(
                "Cuenta <strong>artistas distintos</strong>, no lotes ni dinero: quien vende "
                "en dos de las casas elegidas cuenta una vez.",
                "Los artistas sin país en el maestro no entran en el donut (no se reparten "
                "entre los conocidos); su número va debajo y en el CSV.",
                CAVEAT_COUNTRY_IS_HOUSE,
            ),
        )
    )


def _dated(rows: list[dict]) -> tuple[list[dict], float]:
    """Separa las filas con anio real de las 'unknown'. Un eje temporal con una
    barra 'unknown' al final la presenta como el anio mas reciente."""
    dated = [r for r in rows if str(r.get("year", "")).isdigit()]
    undated = sum(r.get("revenue_eur") or 0 for r in rows if not str(r.get("year", "")).isdigit())
    return dated, undated


def house_home(rep: dict, slug: str) -> str:
    """Resumen de UNA casa (filtro de la portada). Sin precio mediano ni
    artistas con pais: Gold solo los tiene globales, y se dice el precio
    medio, que si esta por casa, antes que inventar un mediano."""
    h = next((x for x in rep.get("by_house", []) if x.get("house_slug") == slug), None)
    if not h:
        return ""
    label = HOUSE_LABELS.get(slug, slug)
    cur = h.get("currency") or ""
    rows, undated = _dated([r for r in rep.get("by_year_by_house", [])
                            if r.get("house_slug") == slug])
    years = [r["year"] for r in rows]
    span = f"entre {min(years)} y {max(years)}" if years else "en todo el histórico"
    rev = h.get("revenue_eur") or 0
    hero = chart_card(
        stacked_chart(rows, [slug]),
        money(rev),
        f"Vendido por {label} {span}, en {num(h.get('lots_sold'))} lotes.",
        cls="hero", n=rev,
        extra=notes(
            "Volumen adjudicado convertido a euros con la tasa del mes de cada subasta.",
            (f"{esc(money(undated))} corresponden a lotes sin año y no están en el gráfico; "
             "sí en el total." if undated else ""),
        ),
    ) or (f"<figure class='card hero'><p class='ro'><span class='ro-v'>{esc(money(rev))}</span>"
          f"<span class='ro-l'>Vendido por {esc(label)}.</span></p></figure>")
    est = next((e for e in (rep.get("estimate_accuracy") or {}).get("by_house", [])
                if e.get("house_slug") == slug), None)
    st = (h.get("sell_through_rate") or 0) * 100
    cards = [
        ("Lotes vendidos", num(h.get("lots_sold")),
         f"{pct(st)} de {num(h.get('lots_offered'))} ofertados"),
        ("Precio medio", eur(h.get("avg_sold_price_eur")),
         f"{num(h.get('avg_sold_price_native'))} {cur}" if cur != "EUR" else "Por lote vendido"),
    ]
    if est and est.get("total"):
        cards.append(("Superan la estimación", pct(est["above"] / est["total"] * 100),
                      f"De {num(est['total'])} lotes con estimación"))
    cards += [
        ("Subastas", num(sum(1 for a in rep.get("by_auction", [])
                             if a.get("house_slug") == slug)),
         "Detalle en la pestaña Subastas"),
        (f"En {cur}" if cur else "En su moneda", num(h.get("revenue_native")),
         "La cifra exacta; la de euros es aproximada" if cur != "EUR" else "Su moneda es el euro"),
    ]
    kpis = "".join(
        f"<article class='kpi'><span class='kpi-l'>{esc(k)}</span>"
        f"<span class='kpi-v'>{esc(v)}</span><span class='kpi-n'>{esc(n)}</span></article>"
        for k, v, n in cards
    )
    return f"<div data-home='{esc(slug)}' hidden>{hero}<div class='rail'>{kpis}</div></div>"


def multi_home(by_yh: list[dict], houses: list[str]) -> str:
    """Portada de VARIAS casas a la vez. Las combinaciones crecen como 2^n, asi
    que no se pintan todas: va el apilado completo y el JS esconde y re-apila
    las casas no elegidas y suma las cifras desde HOME (home_data)."""
    if len(houses) < 3:
        return ""  # con 2 casas, marcar las dos es la portada global
    hero = chart_card(
        stacked_chart(by_yh, houses, grow=True) + house_legend(houses),
        "", "", cls="hero",
        extra="<p class='kpi-n' id='hm-undated'></p>",
    )
    cards = [("hm-sold", "Lotes vendidos"), ("hm-avg", "Precio medio"),
             ("hm-est", "Superan la estimación"), ("hm-auc", "Subastas")]
    kpis = "".join(
        f"<article class='kpi'><span class='kpi-l'>{esc(k)}</span>"
        f"<span class='kpi-v' id='{i}'></span><span class='kpi-n' id='{i}-n'></span></article>"
        for i, k in cards
    )
    return f"<div data-home='*' hidden>{hero}<div class='rail'>{kpis}</div></div>"


def home_data(rep: dict) -> dict:
    """Cifras por casa y por anio-casa para sumar en el navegador (filtro
    multicasa) y para el CSV de la portada. Solo euros: es lo unico sumable."""
    est = {e.get("house_slug"): e for e in (rep.get("estimate_accuracy") or {}).get("by_house", [])}
    auctions: dict[str, int] = {}
    for a in rep.get("by_auction", []):
        auctions[a.get("house_slug")] = auctions.get(a.get("house_slug"), 0) + 1
    return {
        "ph": PLOT_H,
        "houses": {
            h["house_slug"]: {
                "label": HOUSE_LABELS.get(h["house_slug"], h["house_slug"]),
                "sold": h.get("lots_sold") or 0, "offered": h.get("lots_offered") or 0,
                "rev": h.get("revenue_eur") or 0, "auctions": auctions.get(h["house_slug"], 0),
                "above": (est.get(h["house_slug"]) or {}).get("above") or 0,
                "est": (est.get(h["house_slug"]) or {}).get("total") or 0,
            }
            for h in rep.get("by_house", [])
        },
        "years": [
            {"h": r.get("house_slug"), "y": str(r.get("year")), "offered": r.get("lots_offered") or 0,
             "sold": r.get("lots_sold") or 0, "rev": r.get("revenue_eur") or 0}
            for r in rep.get("by_year_by_house", [])
        ],
    }


def build_summary(rep: dict, span: str, dek: str, houses: list[str]) -> str:
    s = rep["summary"]
    by_yh, undated = _dated(rep.get("by_year_by_house", []))
    hero = chart_card(
        stacked_chart(by_yh, houses, grow=True) + house_legend(houses),
        money(s["total_revenue_eur"]),
        f"Vendido {span}, en {num(s['total_sold'])} lotes. Desliza el dedo por los años.",
        cls="hero", n=s["total_revenue_eur"],
        extra=notes(
            "Volumen adjudicado convertido a euros con la tasa del mes de cada subasta. "
            "Es la única cifra que se puede sumar entre casas.",
            (f"{esc(money(undated))} corresponden a lotes sin año y no están en el gráfico; "
             "sí en el total." if undated else ""),
        ),
    )
    picker = (
        "<div class='controls'><div class='chips' id='home-house' role='group' "
        "aria-label='Casas (ninguna marcada = todas)'>"
        + "".join(f"<label class='chip'><input type='checkbox' value='{esc(h)}'>"
                  f"{esc(short_house(h))}</label>" for h in houses)
        + "</div>"
        f"<button type='button' class='btn' id='home-dl' aria-label='Descargar en CSV'>"
        f"{ICON_DL}<span>CSV</span></button></div>"
    ) if houses else ""
    return (
        "<h1 class='large'>Qué se vende, a quién y por cuánto</h1>"
        + picker
        + "<div data-home=''>"
        + hero
        + f"<p class='insight'>{esc(dek)}</p>"
        + build_kpis(rep)
        + "</div>"
        # Una portada por casa, pintada en Python y oculta: el JS solo cambia
        # cual se ve, asi las cifras salen del mismo formateador que la global.
        + "".join(house_home(rep, h) for h in houses)
        + multi_home(by_yh, houses)
        + build_flags(rep.get("quality_flags", []))
        + "<div class='box-notes'>"
        + notes(
            f"<strong>Conversión de moneda.</strong> {esc(fx_note())}",
            "<strong>Procedencia.</strong> Datos extraídos de las webs públicas de las casas "
            "de subastas y refinados por una cadena bronze → silver → gold. Esta app lee "
            "únicamente la capa Gold.",
            "<strong>Verificación.</strong> Las descargas de Artistas y Países bajan en CSV "
            "exactamente lo filtrado, con el enlace al lote original en la web de la casa. "
            "Las cifras no hay que creérselas: se comprueban.",
            summary="De dónde salen estos datos",
        )
        + "</div>"
    )


MONTH_FULL = {
    "01": "enero", "02": "febrero", "03": "marzo", "04": "abril", "05": "mayo",
    "06": "junio", "07": "julio", "08": "agosto", "09": "septiembre",
    "10": "octubre", "11": "noviembre", "12": "diciembre",
}


def build_market(rep: dict) -> str:
    by_year, undated = _dated(rep.get("by_year", []))
    by_month = [
        {"label": MONTH_LABELS.get(m["month"], m["month"]),
         "full": MONTH_FULL.get(m["month"], m["month"]),
         "revenue_eur": m.get("revenue_eur", 0)}
        for m in rep.get("by_month", [])
    ]
    yv, yl = peak(by_year, "revenue_eur", "year")
    mv, ml = peak(by_month, "revenue_eur", "full")
    return (
        "<h2 class='large'>Cómo se mueve el mercado</h2>"
        "<p class='lead'>Volumen adjudicado en euros. Desliza el dedo por un gráfico "
        "para leer cada barra.</p>"
        "<div class='pair'>"
        + chart_card(
            bar_chart(by_year, "revenue_eur", "year", label="Volumen por año"),
            yv, yl, title="Por año",
            extra=notes(
                "Todo el periodo cubierto. Las casas no entran todas a la vez: Durán "
                "arranca en 2014 y Bogotá en 2019, así que los primeros años son solo España.",
                (f"{esc(money(undated))} son de lotes sin año y quedan fuera del eje."
                 if undated else ""),
            ),
        )
        + chart_card(
            bar_chart(by_month, "revenue_eur", "label", label="Volumen por mes del año"),
            mv, ml, title="Por mes del año",
            extra=notes("Estacionalidad: suma todos los años, y solo cuenta lotes con fecha real."),
        )
        + "</div>"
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


def build(rep: dict, data_version: dict[str, str] | None = None) -> str:
    """index.html completo. Sin datos de lotes inline: van en lots.json/cards.json.

    data_version: huella del contenido de cada JSON ({"cards": ..., "lots": ...}).
    Va en la URL del fetch para que un dato nuevo no se lea de una copia vieja
    de la cache del navegador (ver write_app).
    """
    s = rep["summary"]
    dist = rep.get("price_distribution") or {}
    years = [r["year"] for r in rep.get("by_year", []) if str(r.get("year", "")).isdigit()]
    span = f"entre {min(years)} y {max(years)}" if years else "en todo el histórico"

    bands = dist.get("bands") or []
    if bands:
        tl = sum(b["lots"] for b in bands) or 1
        tr = sum(b["revenue_eur"] for b in bands) or 1
        top = bands[-1]
        dek = (
            f"El {top['lots'] / tl * 100:.1f}% más caro de lo vendido concentra "
            f"el {top['revenue_eur'] / tr * 100:.0f}% del dinero."
        ).replace(".", ",", 1)
    else:
        dek = f"{num(s['total_lots'])} lotes de {s['total_houses']} casas, {span}."

    houses = house_order(rep.get("by_house", []))
    donut = country_donut_data(rep.get("by_artist", []))
    screens = {
        "resumen": build_summary(rep, span, dek, houses),
        "mercado": build_market(rep),
        "casas": build_houses(rep.get("by_house", []), rep.get("quality_flags", [])),
        # Pestania propia: al final de Casas quedaba debajo de cinco tarjetas
        # y en el movil no se encontraba.
        "subastas": build_auction_list(rep.get("by_auction", [])),
        "artistas": build_artist_table(rep.get("by_artist", []),
                                       rep.get("artist_coverage") or {},
                                       rep.get("by_generation") or [])
                     + build_country_donut(donut, "ad"),
        "paises": build_country_table(rep.get("by_country", []),
                                      rep.get("by_country_year") or [],
                                      rep.get("country_lots_below_rank_cutoff") or 0,
                                      donut=build_country_donut(donut)),
    }
    sections = "".join(
        f"<section class='screen' id='{sid}' aria-label='{esc(name)}'>{screens[sid]}</section>"
        for sid, name in TABS
    )
    nav = "".join(
        f"<a href='#{sid}' data-tab='{sid}'>{ICONS[sid]}<span>{esc(name)}</span></a>"
        for sid, name in TABS
    )
    return (
        "<!doctype html><html lang='es'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1,viewport-fit=cover'>"
        "<meta name='theme-color' content='#EDF1F5' media='(prefers-color-scheme: light)'>"
        "<meta name='theme-color' content='#0A1119' media='(prefers-color-scheme: dark)'>"
        "<title>Mercado del arte</title>"
        f"<style>{CSS}</style></head><body>"
        "<div class='app'>"
        f"<header class='bar'><span class='brand'>{ICON_GAVEL}Mercado del arte</span>"
        f"<button type='button' class='icon-btn' id='theme' aria-label='Modo oscuro'>{ICON_MOON}</button>"
        "</header>"
        f"<main>{sections}</main></div>"
        f"<nav class='tabs' aria-label='Secciones'>{nav}</nav>"
        "<dialog class='sheet' id='sheet' aria-label='Ficha'>"
        "<div class='sheet-top'><form method='dialog'>"
        f"<button class='icon-btn' aria-label='Cerrar la ficha'>{ICON_CLOSE}</button>"
        "</form></div><div class='sheet-body'></div></dialog>"
        "<div class='toast' id='toast' role='status' aria-live='polite'></div>"
        f"<template id='ic-moon'>{ICON_MOON}</template><template id='ic-sun'>{ICON_SUN}</template>"
        f"<script>var DATA_V = {json.dumps(data_version or {})};"
        f"var HOME = {json.dumps(home_data(rep), ensure_ascii=False).replace('</', '<\\/')};"
        f"var DONUT = {json.dumps(donut, ensure_ascii=False).replace('</', '<\\/')};"
        f"{JS}</script></body></html>"
    )


def write_app(rep: dict, details: list[dict], out: Path) -> None:
    """Escribe los tres ficheros. Los JSON primero: index.html lleva su huella."""
    out.mkdir(parents=True, exist_ok=True)
    payloads = {
        "lots": json.dumps(pack_lot_details(details), ensure_ascii=False, separators=(",", ":")),
        "cards": json.dumps(build_cards(rep, details), ensure_ascii=False, separators=(",", ":")),
    }
    versions = {}
    for name, text in payloads.items():
        data = text.encode("utf-8")
        # Atomico: la app publicada nunca sirve un JSON a medias.
        with atomic_write(out / f"{name}.json") as f:
            f.write(data)
        versions[name] = hashlib.sha256(data).hexdigest()[:12]
    with atomic_write(out / "index.html", "w", encoding="utf-8") as f:
        f.write(build(rep, versions))


def main() -> None:
    ap = argparse.ArgumentParser(description="Genera la app (carpeta estatica).")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    report_path = GOLD_ROOT / "analytics_report.json"
    if not report_path.exists():
        raise SystemExit(
            f"No encontrado: {report_path}. Ejecuta antes "
            "python -m pipelines.analytics.report_gold"
        )
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    details_path = GOLD_ROOT / "lot_details.jsonl"
    # Obligatorio: sin el, load_jsonl devolvia [] y se publicaba una app con 0
    # lotes y sin fichas de artista.
    if not details_path.exists():
        raise SystemExit(
            f"No encontrado: {details_path}. Ejecuta antes "
            "python -m pipelines.gold.build_insights"
        )
    details = load_jsonl(details_path)

    write_app(rep, details, args.out)
    for name in ("index.html", "cards.json", "lots.json"):
        size = (args.out / name).stat().st_size / 1024
        print(f"[app] {args.out / name}  ({size:,.0f} KB)")
    print(f"[app] {len(details):,} lotes de detalle. Sirvela con: "
          f"python -m http.server -d {args.out}")


if __name__ == "__main__":
    main()
