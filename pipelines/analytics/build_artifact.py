#!/usr/bin/env python3
"""La app del mercado del arte: una carpeta estatica, pensada primero para movil.

Es el unico renderer del informe. Antes habia dos (Plotly local + este) y vivian
divergiendo: uno decia "las tres casas" con cuatro, el otro imprimia codigos
ISO. Se quedo este porque no depende de ningun CDN: funciona igual publicado
como Artifact de Claude (CSP que bloquea todo host externo) que servido desde
Vercel o cualquier hosting estatico.

Salida (data/gold/app/):
  - index.html  la app en euros: CSS, JS y graficos SVG inline. Ligera a proposito.
  - usd.html    la misma app en dolares (+ cards_usd.json). Dos paginas y no un
                interruptor: ver pipelines/analytics/app/currency.py.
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
import hashlib
import json
from pathlib import Path

from pipelines.analytics.app import currency
from pipelines.analytics.render_html import pack_lot_details
from scraping.common.atomic import atomic_write

# Las piezas viven en pipelines/analytics/app/, una por trabajo. Se reexportan
# aqui con su nombre de siempre: los tests y quien las importe siguen usando
# build_artifact.<nombre>. Ojo con monkeypatch: una constante se parchea en el
# modulo que la LEE (p. ej. app.artists.ARTIST_LIMIT), no aqui.
from pipelines.analytics.app.format import esc, eur, money, notes, num, pct, short_house
from pipelines.analytics.app.charts import (
    CH_H, CH_PAD_B, CH_PAD_T, CH_W, HOUSE_SERIES, PLOT_H, SC_H, SC_PAD_B, SC_PAD_L,
    SC_PAD_R, SC_PAD_T, SC_W, SERIES_COLORS, bar_chart, bar_line_chart, chart_card,
    heatmap_chart, house_color, house_legend, peak, scatter_chart, series_color,
    stacked_chart,
)
from pipelines.analytics.app.world_map import MAP_BINS, MAP_VIEWS, WORLD_PATH, map_bin, world_map
from pipelines.analytics.app.ui import (
    CSS, ICON_ALERT, ICON_CLOSE, ICON_DL, ICON_GAVEL, ICON_MOON, ICON_MORE, ICON_SUN,
    ICONS, JS, TABS, TEMPLATES, build_flags, critical_alerts, dl_menu, totals_block,
)
from pipelines.analytics.app.houses import (
    auction_card, auction_key, build_auction_list, build_houses, house_order, lot_date,
)
from pipelines.analytics.app.summary import (
    MONTH_FULL, build_kpis, build_market, build_summary, home_data, house_home, multi_home,
)
from pipelines.analytics.app.artists import (
    ARTIST_LIMIT, KIND_NOTE, RESOLUTION_LABEL, SCATTER_LIMIT, artist_card,
    build_artist_charts, build_artist_table, build_cards, by_house_attr, card_key,
    generation_coverage_block,
)
from pipelines.analytics.app.countries import (
    DONUT_TOP, build_country_donut, build_country_table, country_donut_data,
)

ROOT = Path(__file__).resolve().parents[2]
GOLD_ROOT = ROOT / "data" / "gold"
DEFAULT_OUT = GOLD_ROOT / "app"


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build(rep: dict, data_version: dict[str, str] | None = None,
          cur: currency.Currency = currency.EUR) -> str:
    """index.html (o usd.html) completo. Sin datos de lotes inline: van en
    lots.json/cards.json.

    data_version: huella del contenido de cada JSON ({"cards": ..., "lots": ...}).
    Va en la URL del fetch para que un dato nuevo no se lea de una copia vieja
    de la cache del navegador (ver write_app).

    cur: moneda de la pagina. `rep` llega siempre como lo escribe report_gold
    (con las gemelas _usd); aqui se elige la vista.
    """
    with currency.using(cur):
        return _build(currency.view(rep, cur), data_version, cur)


def _build(rep: dict, data_version: dict[str, str] | None, cur: currency.Currency) -> str:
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
        f"{cur_switch(cur)}"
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
        f"var CUR = {json.dumps(cur.js(), ensure_ascii=False)};"
        f"var HOME = {json.dumps(home_data(rep), ensure_ascii=False).replace('</', '<\\/')};"
        f"var DONUT = {json.dumps(donut, ensure_ascii=False).replace('</', '<\\/')};"
        f"{JS}</script></body></html>"
    )


def cur_switch(cur: currency.Currency) -> str:
    """EUR | USD en la cabecera. Cada moneda es otra pagina: el enlace lleva
    a la otra y app.js le pega la pestania abierta (#artistas...)."""
    links = "".join(
        f"<a aria-current='page'>{c.code}</a>" if c is cur
        else f"<a href='{c.page}' aria-label='Ver en {c.word}'>{c.code}</a>"
        for c in (currency.EUR, currency.USD)
    )
    return f"<nav class='cur' id='cur' aria-label='Moneda'>{links}</nav>"


def _dump(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def write_app(rep: dict, details: list[dict], out: Path) -> None:
    """Escribe las dos paginas y sus JSON. Los JSON primero: cada pagina lleva su huella.

    lots.json es uno solo (trae Precio EUR y Precio USD); las fichas de artista
    se pintan en Python con importes, asi que hay unas por moneda.
    """
    out.mkdir(parents=True, exist_ok=True)

    def put(name: str, data: bytes) -> str:
        # Atomico: la app publicada nunca sirve un JSON a medias.
        with atomic_write(out / f"{name}.json") as f:
            f.write(data)
        return hashlib.sha256(data).hexdigest()[:12]

    lots_v = put("lots", _dump(pack_lot_details(details)))
    for cur in (currency.EUR, currency.USD):
        with currency.using(cur):
            cards = build_cards(currency.view(rep, cur), currency.view(details, cur))
        versions = {"lots": lots_v, cur.cards: put(cur.cards, _dump(cards))}
        with atomic_write(out / cur.page, "w", encoding="utf-8") as f:
            f.write(build(rep, versions, cur))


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
    for name in ("index.html", "usd.html", "cards.json", "cards_usd.json", "lots.json"):
        size = (args.out / name).stat().st_size / 1024
        print(f"[app] {args.out / name}  ({size:,.0f} KB)")
    print(f"[app] {len(details):,} lotes de detalle. Sirvela con: "
          f"python -m http.server -d {args.out}")


if __name__ == "__main__":
    main()
