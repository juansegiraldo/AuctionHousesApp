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
from pipelines.analytics.app.houses import (
    house_order,
    build_houses,
    lot_date,
    _lot_rows,
    auction_key,
    auction_card,
    build_auction_list,
)
from pipelines.analytics.app.summary import (
    build_kpis,
    house_home,
    multi_home,
    home_data,
    build_summary,
    MONTH_FULL,
    build_market,
)
from pipelines.analytics.app.artists import (
    ARTIST_LIMIT,
    SCATTER_LIMIT,
    generation_coverage_block,
    RESOLUTION_LABEL,
    KIND_NOTE,
    artist_card,
    build_artist_charts,
    by_house_attr,
    build_artist_table,
    build_cards,
    card_key,
)

ROOT = Path(__file__).resolve().parents[2]
GOLD_ROOT = ROOT / "data" / "gold"
DEFAULT_OUT = GOLD_ROOT / "app"


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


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
