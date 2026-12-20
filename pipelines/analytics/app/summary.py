"""Pestanias Resumen y Mercado: KPIs, portada por casa o multicasa (con sus datos para el JS) y estacionalidad."""

from __future__ import annotations

from pipelines.analytics.app import currency
from pipelines.analytics.app.charts import (
    PLOT_H,
    bar_chart,
    chart_card,
    house_legend,
    peak,
    stacked_chart,
)
from pipelines.analytics.app.format import (
    esc,
    eur,
    money,
    notes,
    num,
    pct,
    short_house,
)
from pipelines.analytics.app.ui import (
    ICON_DL,
    build_flags,
)
from pipelines.analytics.render_html import (
    HOUSE_LABELS,
    MONTH_LABELS,
)
from pipelines.shared.fx import fx_note
from pipelines.shared.schema import extract_year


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
            f"Volumen adjudicado convertido a {currency.CUR.word} con la tasa del mes de cada subasta.",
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
         f"{num(h.get('avg_sold_price_native'))} {cur}" if cur != currency.CUR.code else "Por lote vendido"),
    ]
    if est and est.get("total"):
        cards.append(("Superan la estimación", pct(est["above"] / est["total"] * 100),
                      f"De {num(est['total'])} lotes con estimación"))
    cards += [
        ("Subastas", num(sum(1 for a in rep.get("by_auction", [])
                             if a.get("house_slug") == slug)),
         "Detalle en la pestaña Subastas"),
        (f"En {cur}" if cur else "En su moneda", num(h.get("revenue_native")),
         f"La cifra exacta; la de {currency.CUR.word} es aproximada" if cur != currency.CUR.code
         else f"Su moneda es el {currency.CUR.noun}"),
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
    # Subastas por casa y anio, para el filtro de anios de la portada.
    auc_year: dict[tuple, int] = {}
    for a in rep.get("by_auction", []):
        auctions[a.get("house_slug")] = auctions.get(a.get("house_slug"), 0) + 1
        k = (a.get("house_slug"), extract_year(a.get("auction_start_date"), a.get("auction_id"))[0])
        auc_year[k] = auc_year.get(k, 0) + 1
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
             "sold": r.get("lots_sold") or 0, "rev": r.get("revenue_eur") or 0,
             "auc": auc_year.get((r.get("house_slug"), str(r.get("year"))), 0)}
            for r in rep.get("by_year_by_house", [])
        ],
    }


def build_summary(rep: dict, span: str, dek: str, houses: list[str]) -> str:
    s = rep["summary"]
    by_yh, undated = _dated(rep.get("by_year_by_house", []))
    hero = chart_card(
        stacked_chart(by_yh, houses, grow=True) + house_legend(houses),
        money(s["total_revenue_eur"]),
        f"Vendido {span}, en {num(s['total_sold'])} lotes. Desliza el dedo por los años; toca uno o varios para filtrar.",
        cls="hero", n=s["total_revenue_eur"],
        extra=notes(
            f"Volumen adjudicado convertido a {currency.CUR.word} con la tasa del mes de cada subasta. "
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
        # Anios marcados tocando las barras; este boton los quita.
        "<button type='button' class='btn' id='home-years' hidden></button>"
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
        f"<p class='lead'>Volumen adjudicado en {currency.CUR.word}. Desliza el dedo por un gráfico "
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
