"""Graficos SVG de la app, generados en Python (sin libreria ni CDN en el cliente), y el color fijo de cada casa."""

from __future__ import annotations

import math

from pipelines.analytics.app import currency
from pipelines.analytics.app.format import (
    esc,
    eur,
    money,
    num,
    short_house,
)
from pipelines.analytics.render_html import HOUSE_LABELS


# ---------------------------------------------------------------------------
# Graficos: SVG generado aqui, sin libreria en el cliente
# ---------------------------------------------------------------------------

# Geometria de los graficos, en unidades del viewBox. NO se usa
# preserveAspectRatio='none': estirar el SVG deforma tambien el texto y las
# etiquetas del eje salen aplastadas y solapadas unas sobre otras.
CH_W, CH_H = 320.0, 188.0
CH_PAD_B, CH_PAD_T = 26.0, 6.0
PLOT_H = CH_H - CH_PAD_B - CH_PAD_T


def _svg(inner: str, *, w: float = CH_W, h: float = CH_H, mode: str = "x",
         extra_cls: str = "", label: str = "") -> str:
    # tabindex: el grafico se recorre con las flechas, no solo con el dedo.
    return (
        f"<svg class='chart scrub {extra_cls}' viewBox='0 0 {w:.0f} {h:.0f}' "
        f"preserveAspectRatio='xMidYMid meet' role='img' tabindex='0' "
        f"data-mode='{mode}' data-base='{h - CH_PAD_B:.1f}' "
        f"aria-label='{esc(label)}'>{inner}</svg>"
    )


def _axis_labels(labels: list[str], n: int, width: float = CH_W,
                 y: float | None = None, x0: float = 0.0) -> str:
    """Etiquetas del eje X, saltando las que no caben.

    width/y/x0 se parametrizan porque el mapa de calor tiene geometria propia:
    con CH_W y CH_H fijos, sus etiquetas de anio saldrian calculadas sobre el
    ancho equivocado y no cuadrarian con las columnas.
    """
    y = CH_H - 9 if y is None else y
    slot = width / n
    # Cada etiqueta necesita ~30 unidades para no tocar a la vecina a 10px.
    step = max(1, int(30 / slot + 0.999))
    out = []
    for idx, lab in enumerate(labels):
        if idx % step and idx != n - 1:
            continue
        out.append(
            f"<text class='axis' x='{x0 + idx * slot + slot / 2:.2f}' "
            f"y='{y:.1f}' text-anchor='middle'>{esc(lab)}</text>"
        )
    return "".join(out)


def bar_chart(items, value_key, label_key, *, fmt=money, label: str = "") -> str:
    """Barras verticales, una serie. Cada barra lleva su lectura en data-*."""
    if not items:
        return ""
    top = max((i.get(value_key) or 0) for i in items) or 1
    n = len(items)
    slot = CH_W / n
    bw = max(2.0, slot * 0.62)
    base = CH_H - CH_PAD_B
    parts = [f"<line class='base' x1='0' y1='{base:.1f}' x2='{CH_W:.0f}' y2='{base:.1f}'/>"]
    for idx, it in enumerate(items):
        v = it.get(value_key) or 0
        h = (v / top) * PLOT_H
        lab = it.get(label_key)
        parts.append(
            f"<rect class='bar' x='{idx * slot + (slot - bw) / 2:.2f}' "
            f"y='{base - h:.2f}' width='{bw:.2f}' height='{h:.2f}' rx='2' "
            f"style='--i:{idx}' data-x='{idx * slot + slot / 2:.2f}' "
            f"data-l='{esc(lab)}' data-v='{esc(fmt(v))}'>"
            f"<title>{esc(lab)}: {esc(fmt(v))}</title></rect>"
        )
    parts.append(_axis_labels([str(i.get(label_key)) for i in items], n))
    return _svg("".join(parts), label=label)


def bar_line_chart(bars: list[dict], line: list[float], *, labels: list[str],
                   notes: list[tuple[int, str]] | None = None) -> str:
    """Barras con una linea de porcentaje acumulado.

    La linea va sobre 0-100 mapeado a la misma altura de trazado: es el Pareto,
    y sin ella las barras solas no dicen cuanto se concentra.
    """
    if not bars:
        return ""
    top = max((b.get("value") or 0) for b in bars) or 1
    n = len(bars)
    slot = CH_W / n
    bw = max(2.0, slot * 0.6)
    base_y = CH_H - CH_PAD_B
    parts = [f"<line class='base' x1='0' y1='{base_y:.1f}' x2='{CH_W:.0f}' y2='{base_y:.1f}'/>"]
    for idx, b in enumerate(bars):
        v = b.get("value") or 0
        h = (v / top) * PLOT_H
        parts.append(
            f"<rect class='bar' x='{idx * slot + (slot - bw) / 2:.2f}' "
            f"y='{base_y - h:.2f}' width='{bw:.2f}' height='{h:.2f}' rx='2' "
            f"data-x='{idx * slot + slot / 2:.2f}' data-l='{esc(b.get('label'))}' "
            f"data-v='{esc(money(v))}' data-d='{line[idx]:.0f}% acumulado'>"
            f"<title>{esc(b.get('label'))}: {esc(eur(v))}</title></rect>"
        )
    pts = " ".join(
        f"{idx * slot + slot / 2:.2f},{base_y - (p / 100.0) * PLOT_H:.2f}"
        for idx, p in enumerate(line)
    )
    parts.append(f"<polyline class='cum' points='{pts}'/>")
    for idx, p in enumerate(line):
        cx = idx * slot + slot / 2
        cy = base_y - (p / 100.0) * PLOT_H
        parts.append(
            f"<circle class='cum-dot' cx='{cx:.2f}' cy='{cy:.2f}' r='2.4'>"
            f"<title>{esc(labels[idx])}: {p:.1f}% acumulado</title></circle>"
        )
    # Las anotaciones son la mitad del mensaje: un Pareto sin cifras escritas
    # es una curva que nadie retiene.
    for idx, text in (notes or []):
        if idx >= len(line):
            continue
        cx = idx * slot + slot / 2
        cy = base_y - (line[idx] / 100.0) * PLOT_H
        anchor = "end" if idx > n / 2 else "start"
        dx = -5 if anchor == "end" else 5
        parts.append(
            f"<text class='note' x='{cx + dx:.2f}' y='{cy - 6:.2f}' "
            f"text-anchor='{anchor}'>{esc(text)}</text>"
        )
    parts.append(_axis_labels(labels, n))
    return _svg("".join(parts), label="Concentración del volumen por tramos del ranking")


# Geometria del scatter: mas alto que las barras porque una nube de puntos
# aplastada no se lee.
SC_W, SC_H = 320.0, 260.0
SC_PAD_L, SC_PAD_B, SC_PAD_T, SC_PAD_R = 34.0, 26.0, 8.0, 6.0


def scatter_chart(points: list[dict]) -> str:
    """Precio medio (y) contra lotes vendidos (x), area = volumen.

    Los dos ejes en logaritmo: en lineal, 9 de cada 10 artistas se apilan en la
    esquina inferior izquierda y el grafico no dice nada.
    """
    if not points:
        return ""
    xs = [p["x"] for p in points if p["x"] > 0]
    ys = [p["y"] for p in points if p["y"] > 0]
    if not xs or not ys:
        return ""
    lx0, lx1 = math.log10(min(xs)), math.log10(max(xs))
    ly0, ly1 = math.log10(min(ys)), math.log10(max(ys))
    if lx1 - lx0 < 1e-9:
        lx1 = lx0 + 1
    if ly1 - ly0 < 1e-9:
        ly1 = ly0 + 1
    pw = SC_W - SC_PAD_L - SC_PAD_R
    ph = SC_H - SC_PAD_B - SC_PAD_T
    max_size = max((p["size"] or 0) for p in points) or 1

    def px(v):
        return SC_PAD_L + (math.log10(v) - lx0) / (lx1 - lx0) * pw

    def py(v):
        return SC_PAD_T + ph - (math.log10(v) - ly0) / (ly1 - ly0) * ph

    parts = [
        f"<line class='base' x1='{SC_PAD_L:.1f}' y1='{SC_PAD_T + ph:.1f}' "
        f"x2='{SC_W - SC_PAD_R:.1f}' y2='{SC_PAD_T + ph:.1f}'/>",
        f"<line class='base' x1='{SC_PAD_L:.1f}' y1='{SC_PAD_T:.1f}' "
        f"x2='{SC_PAD_L:.1f}' y2='{SC_PAD_T + ph:.1f}'/>",
    ]

    # Diagonales de isovolumen: lotes x precio = constante.
    for v, lab in ((1e5, money(1e5)), (1e6, money(1e6))):
        x_a, x_b = min(xs), max(xs)
        y_a, y_b = v / x_a, v / x_b
        if not (min(ys) <= y_a <= max(ys) or min(ys) <= y_b <= max(ys)):
            continue
        y_a = min(max(y_a, min(ys)), max(ys))
        y_b = min(max(y_b, min(ys)), max(ys))
        parts.append(
            f"<line class='iso' x1='{px(x_a):.2f}' y1='{py(y_a):.2f}' "
            f"x2='{px(x_b):.2f}' y2='{py(y_b):.2f}'/>"
        )
        parts.append(
            f"<text class='axis' x='{SC_W - SC_PAD_R:.1f}' y='{py(y_b) - 3:.2f}' "
            f"text-anchor='end'>{esc(lab)}</text>"
        )

    # El color sigue al grupo (pais), por orden de aparicion: la leyenda lee la
    # misma lista para que no puedan desincronizarse.
    groups: list[str] = []
    names: dict[str, str] = {}
    for p in points:
        if p["group"] not in groups:
            groups.append(p["group"])
            names[p["group"]] = (
                "Sin país" if p["group"] == "__none__"
                else "Otros países" if p["group"] == "__other__"
                else (p.get("country_es") or p["group"])
            )
    coloured = [g for g in groups if g != "__none__"]

    def cls_for(g: str) -> str:
        if g == "__none__":
            return "pt none"
        return f"pt {series_color(coloured.index(g))}"

    for p in points:
        if p["x"] <= 0 or p["y"] <= 0:
            continue
        r = max(1.4, (p["size"] / max_size) ** 0.5 * 10)
        cx, cy = px(p["x"]), py(p["y"])
        parts.append(
            f"<circle class='{cls_for(p['group'])}' cx='{cx:.2f}' cy='{cy:.2f}' "
            f"r='{r:.2f}' data-x='{cx:.2f}' data-y='{cy:.2f}' "
            f"data-l='{esc(p['name'])}' data-v='{esc(money(p['size']))}' "
            f"data-d='{esc(p['country_es'] or 'sin país')}, {esc(num(p['x']))} vendidos, "
            f"{esc(eur(p['y']))} de media'>"
            f"<title>{esc(p['name'])} ({esc(p['country_es'] or 'sin país')}): "
            f"{esc(p['x'])} vendidos, {esc(eur(p['y']))} de media, "
            f"{esc(eur(p['size']))} total</title></circle>"
        )

    # Quien lleva nombre lo decide narrative.scatter_points (p["label"]): los
    # mayores por volumen mas las referencias fijas.
    for p in points:
        if not p.get("label") or p["x"] <= 0 or p["y"] <= 0:
            continue
        x, y = px(p["x"]), py(p["y"])
        anchor = "end" if x > SC_W * 0.6 else "start"
        parts.append(
            f"<text class='note' x='{x + (-6 if anchor == 'end' else 6):.2f}' "
            f"y='{y - 6:.2f}' text-anchor='{anchor}'>{esc(p['name'])}</text>"
        )

    parts.append(
        f"<text class='axis' x='{SC_PAD_L + pw / 2:.1f}' y='{SC_H - 5:.1f}' "
        f"text-anchor='middle'>Lotes vendidos (escala log)</text>"
    )
    legend = "".join(
        f"<span class='key'><i class='{'none' if g == '__none__' else series_color(coloured.index(g))}'>"
        f"</i>{esc(names[g])}</span>"
        for g in groups
    )
    return (
        _svg("".join(parts), w=SC_W, h=SC_H, mode="xy",
             label="Artistas por lotes vendidos y precio medio")
        + f"<div class='legend'>{legend}</div>"
    )


def heatmap_chart(matrix: dict) -> str:
    """Mapa de calor pais x anio.

    El color va con fill-opacity sobre un solo tono y no con 9 clases CSS: son
    valores continuos, y definir 9 tokens x 3 bloques de tema para una escala
    seria mucho mas fragil que calcular la opacidad aqui.
    """
    rows = matrix.get("rows") or []
    years = matrix.get("years") or []
    if not rows or not years:
        return ""
    pad_l, pad_t, pad_b = 78.0, 12.0, 20.0
    cell_h = 16.0
    w = CH_W
    cell_w = (w - pad_l) / len(years)
    h = pad_t + cell_h * len(rows) + pad_b

    top = matrix.get("max_revenue_eur") or 1
    low = matrix.get("min_revenue_eur") or 1
    ltop, llow = math.log10(max(top, 1)), math.log10(max(low, 1))
    span = (ltop - llow) or 1

    parts = []
    for ri, row in enumerate(rows):
        y = pad_t + ri * cell_h
        parts.append(
            f"<text class='axis hm-label' x='0' y='{y + cell_h * 0.68:.2f}'>"
            f"{esc(row['label'])}</text>"
        )
        for ci, cell in enumerate(row["cells"]):
            x = pad_l + ci * cell_w
            v = cell["revenue_eur"]
            data = (
                f"data-x='{x + cell_w / 2:.2f}' data-y='{y + cell_h / 2:.2f}' "
                f"data-l='{esc(row['label'])} {esc(cell['year'])}'"
            )
            if not v:
                # Sin lotes NO es volumen cero: se marca como hueco, no con el
                # extremo claro de la escala, que se leeria como "vendio poco".
                parts.append(
                    f"<rect class='hm empty' x='{x:.2f}' y='{y:.2f}' "
                    f"width='{cell_w - 1.5:.2f}' height='{cell_h - 1.5:.2f}' rx='2' "
                    f"{data} data-v='Sin lotes'>"
                    f"<title>{esc(row['label'])} {esc(cell['year'])}: sin lotes</title></rect>"
                )
                continue
            o = 0.12 + (math.log10(v) - llow) / span * 0.88
            detail = (
                f"{num(cell['lots_sold'])} vendidos de {num(cell['lots_offered'])}"
                + (", año inferido" if cell["inferred"] else "")
            )
            parts.append(
                f"<rect class='hm' x='{x:.2f}' y='{y:.2f}' "
                f"width='{cell_w - 1.5:.2f}' height='{cell_h - 1.5:.2f}' rx='2' "
                f"fill-opacity='{min(1.0, o):.3f}' {data} data-v='{esc(money(v))}' "
                f"data-d='{esc(detail)}'>"
                f"<title>{esc(row['label'])} {esc(cell['year'])}: {esc(eur(v))}, "
                f"{esc(detail)}</title></rect>"
            )
            if cell["inferred"]:
                parts.append(
                    f"<path class='hm-inferred' d='M{x:.2f},{y + cell_h - 1.5:.2f} "
                    f"L{x + cell_w - 1.5:.2f},{y:.2f}'/>"
                )
    parts.append(
        _axis_labels(years, len(years), width=w - pad_l, y=h - 6, x0=pad_l)
    )
    return _svg("".join(parts), w=w, h=h, mode="xy",
                label="Volumen por país de nacimiento y año")


# Un color por serie, en el mismo orden que las clases .s0/.s1/... del CSS.
# La leyenda y el grafico leen de aqui para que no puedan desincronizarse: antes
# la leyenda hacia zip() con una lista de 3 y la 4a casa desaparecia sin aviso.
# Paleta validada con el script del skill dataviz (CVD por pares adyacentes) en
# los dos temas; el amarillo y el aguamarina no llegan a 3:1 sobre blanco, y por
# eso todo grafico multiserie lleva leyenda y lectura en texto.
# s4 (magenta, quinta casa: Morton) es el slot 5 del orden fijo de la paleta de
# referencia; revalidada con las 5 el 2026-10-25: CVD peor par 9,1 en claro y
# 8,4 en oscuro, ambos el amarillo-aguamarina de antes. El magenta tampoco
# llega a 3:1 en claro (2,69). Contra --crit en oscuro no pasaria (7,8), pero
# --crit solo pinta alertas y avisos, nunca un grafico junto a las casas.
SERIES_COLORS = ["s0", "s1", "s2", "s3", "s4"]


def series_color(index: int) -> str:
    """Color de la serie n. Cicla si algun dia hay mas casas que colores."""
    return SERIES_COLORS[index % len(SERIES_COLORS)]


# Color FIJO por casa. Antes salia de su puesto en house_order (por volumen), y
# al entrar Morton segunda repinto a las demas: Bogota de naranja a verde,
# Zorrilla de verde a amarillo, Lefebre de amarillo a magenta. Quien ya leia la
# app veia cada casa de otro color. Los cuatro primeros son los que tenian antes
# de Morton; una casa nueva toma el siguiente slot libre de SERIES_COLORS.
HOUSE_SERIES = {
    "duran_subastas": "s0",
    "bogota_auctions": "s1",
    "zorrilla_subastas": "s2",
    "lefebre_subastas": "s3",
    "morton_subastas": "s4",
}


def house_color(slug: str) -> str:
    """Color de una casa: el suyo, este donde este en el grafico."""
    return HOUSE_SERIES.get(slug, "s0")


def stacked_chart(rows, houses, *, grow: bool = False) -> str:
    """Barras apiladas por casa y anio, con una columna tactil por anio."""
    if not rows:
        return ""
    years = sorted({r["year"] for r in rows})
    by = {(r["year"], r["house_slug"]): r.get("revenue_eur") or 0 for r in rows}
    top = max(sum(by.get((y, h), 0) for h in houses) for y in years) or 1
    n = len(years)
    slot = CH_W / n
    bw = max(2.0, slot * 0.62)
    base = CH_H - CH_PAD_B
    parts = [f"<line class='base' x1='0' y1='{base:.1f}' x2='{CH_W:.0f}' y2='{base:.1f}'/>"]
    for idx, y in enumerate(years):
        acc = 0.0
        x = idx * slot + (slot - bw) / 2
        total = 0.0
        breakdown = []
        for h in houses:
            v = by.get((y, h), 0)
            if not v:
                continue
            total += v
            breakdown.append(f"{short_house(h)} {money(v)}")
            bh = (v / top) * PLOT_H
            acc += bh
            # 1,5 unidades de hueco entre segmentos: sin el, dos casas de color
            # parecido se funden en una sola barra.
            parts.append(
                f"<rect class='bar {house_color(h)}' x='{x:.2f}' "
                f"y='{base - acc:.2f}' width='{bw:.2f}' "
                f"height='{max(0.6, bh - 1.5):.2f}' style='--i:{idx}' data-col='{idx}' "
                # data-h/n/s: el filtro multicasa de la portada re-apila en JS.
                f"data-h='{esc(h)}' data-n='{v:.2f}' data-s='{esc(short_house(h))} {esc(money(v))}'>"
                f"<title>{esc(y)}, {esc(HOUSE_LABELS.get(h, h))}: {esc(eur(v))}</title></rect>"
            )
        parts.append(
            f"<rect class='hit' x='{idx * slot:.2f}' y='0' width='{slot:.2f}' "
            f"height='{base:.2f}' data-col='{idx}' data-x='{idx * slot + slot / 2:.2f}' "
            f"data-l='{esc(y)}' data-v='{esc(money(total))}' "
            f"data-d='{esc(', '.join(breakdown))}'/>"
        )
    parts.append(_axis_labels([str(y) for y in years], n))
    return _svg("".join(parts), extra_cls="grow" if grow else "",
                label="Volumen por año, apilado por casa")


def house_legend(houses: list[str]) -> str:
    # Se recorren TODAS las casas: un zip() con una lista corta de colores
    # dejaria fuera de la leyenda a las que sobren, y en silencio.
    return "<div class='legend'>" + "".join(
        f"<span class='key' data-h='{esc(h)}'><i class='{house_color(h)}'></i>"
        f"{esc(HOUSE_LABELS.get(h, h))}</span>"
        for h in houses
    ) + "</div>"


def chart_card(svg: str, value: str, label: str, *, title: str = "",
               extra: str = "", cls: str = "", n: float | None = None) -> str:
    """Tarjeta de grafico con su lectura encima.

    La lectura arranca con un valor util (el pico, el total) y no vacia: es lo
    primero que se lee, y al soltar el dedo vuelve a el.
    """
    if not svg:
        return ""
    head = f"<h3>{esc(title)}</h3>" if title else ""
    data_n = f" data-n='{n:.2f}'" if n is not None else ""
    return (
        f"<figure class='card {cls}'><figcaption>{head}"
        "<p class='ro' aria-live='polite'>"
        f"<span class='ro-v' data-d='{esc(value)}'{data_n}>{esc(value)}</span>"
        f"<span class='ro-l' data-d='{esc(label)}'>{esc(label)}</span></p>"
        f"</figcaption>{svg}{extra}</figure>"
    )


def peak(items: list[dict], vkey: str, lkey: str) -> tuple[str, str]:
    if not items:
        return "—", ""
    best = max(items, key=lambda i: i.get(vkey) or 0)
    return money(best.get(vkey) or 0), f"Máximo en {best.get(lkey)}"
