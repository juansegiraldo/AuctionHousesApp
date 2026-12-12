"""Pestanias Casas y Subastas: tarjeta de cada casa, lista de subastas con su ficha y las filas de lote que comparten las fichas."""

from __future__ import annotations

import unicodedata

from pipelines.analytics.app import currency
from pipelines.analytics.app.charts import house_color
from pipelines.analytics.app.format import (
    esc,
    eur,
    money,
    num,
    pct,
)
from pipelines.analytics.app.ui import critical_alerts
from pipelines.analytics.render_html import (
    HOUSE_COUNTRY,
    HOUSE_LABELS,
)
from pipelines.shared.schema import extract_month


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
               if cur != currency.CUR.code else "") +
            "</dl></article>"
        )
    # El titulo se deriva del dato: estuvo escrito como "Las tres casas" cuando
    # ya eran cuatro, y un numero equivocado en un titulo desacredita todo.
    title = f"Las {_CARDINAL.get(len(cards), len(cards))} casas"
    return (
        f"<h2 class='large'>{esc(title)}</h2>"
        f"<p class='lead'>Cada casa cotiza en su moneda. La cifra grande está en {currency.CUR.word}, "
        "la única comparable entre casas; debajo, la exacta en su moneda.</p>"
        # La tasa de venta de cada casa se lee aqui: su salvedad tiene que
        # estar al lado, no solo en Resumen.
        + critical_alerts(flags or [])
        + f"<div class='houses'>{''.join(cards)}</div>"
    )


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
            if l.get("price_sold_eur") and l.get("currency") != currency.CUR.code:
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
    if cur and cur != currency.CUR.code:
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
        + f"<p class='caveat'>Los importes en {currency.CUR.word} usan la tasa del mes de la subasta; "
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
