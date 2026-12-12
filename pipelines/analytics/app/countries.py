"""Pestania Paises: tabla por pais de nacimiento, mapa, mapa de calor por anio y el donut de paises (tambien en Artistas)."""

from __future__ import annotations

from pipelines.analytics.app.charts import (
    HOUSE_SERIES,
    chart_card,
    heatmap_chart,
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
    dl_menu,
    totals_block,
)
from pipelines.analytics.app.world_map import world_map
from pipelines.analytics.narrative import (
    CAVEAT_COUNTRY_IS_HOUSE,
    CAVEAT_FX_TIMESERIES,
    country_metrics_caveat,
    heatmap_matrix,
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
