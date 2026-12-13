"""Mapa mundial de la pestania Paises: geometria versionada (Natural Earth 110m, ya proyectada) y tramos fijos."""

from __future__ import annotations

import json
from pathlib import Path

from pipelines.analytics.app import currency
from pipelines.analytics.app.format import (
    esc,
    eur,
    money,
    num,
)


# parents[3]: app/ -> analytics/ -> pipelines/ -> raiz del repo.
WORLD_PATH = Path(__file__).resolve().parents[3] / "pipelines" / "config" / "world_110m.json"

# Tramos fijos en decadas, no cuantiles: "entre 100 k€ y 1 M€" se entiende sin
# leer la leyenda dos veces, y no cambia de significado al reconstruir el dato.
# Con la cola tan larga, una escala lineal pintaria dos paises azules y el
# resto del mundo del mismo celeste.
# Las fronteras son las mismas en usd.html, leidas en dolares; {M} y {k} se
# rellenan con el sufijo de la moneda que se pinta (app/currency.py).
MAP_BINS = [
    (5e6, "q5", "5{M} o más"),
    (1e6, "q4", "1–5{M}"),
    (1e5, "q3", "100{k}–1{M}"),
    (1e4, "q2", "10–100{k}"),
    (0.0, "q1", "Menos de 10{k}"),
]

# Encuadres en coordenadas ya proyectadas (Equal Earth, ver
# scripts/build_world_map.py). En un movil Europa entera mide dos centimetros:
# sin zoom, media docena de paises con ventas serian intocables.
MAP_VIEWS = [
    ("mundo", "Mundo", None),
    ("america", "América", "175 -120 251 311"),
    ("europa", "Europa", "472 -204 109 77"),
]


def map_bin(revenue: float) -> str:
    return next(cls for floor, cls, _ in MAP_BINS if revenue >= floor)


def world_map(countries: list[dict], world: dict | None = None) -> tuple[str, list[str]]:
    """Coropletas por pais de nacimiento: gris sin ventas, azul mas oscuro cuanto
    mas vendido. Devuelve el SVG y los paises con ventas que no tienen forma en
    el mapa (Checoslovaquia), para declararlos en vez de perderlos en silencio."""
    if world is None:
        if not WORLD_PATH.exists():
            return "", []
        world = json.loads(WORLD_PATH.read_text(encoding="utf-8"))
    shapes = world["countries"]
    data = {c["country"]: c for c in countries if c.get("country")}
    missing = [c.get("country_es") or code for code, c in data.items() if code not in shapes]

    sold, empty = [], []
    for code, shape in shapes.items():
        c = data.get(code)
        cx, cy = shape["c"]
        common = f"d='{shape['d']}' data-x='{cx}' data-y='{cy}'"
        if c and (c.get("revenue_eur") or 0) > 0:
            name = c.get("country_es") or shape["name"]
            sold.append(
                f"<path class='geo {map_bin(c['revenue_eur'])}' {common} "
                f"data-l='{esc(name)}' data-v='{esc(money(c['revenue_eur']))}' "
                f"data-d='{esc(num(c.get('artists')))} artistas, "
                f"{esc(num(c.get('lots_sold')))} lotes vendidos'>"
                f"<title>{esc(name)}: {esc(eur(c['revenue_eur']))}</title></path>"
            )
        else:
            empty.append(
                f"<path class='geo' {common} data-l='{esc(shape['name'])}' "
                f"data-v='Sin ventas' data-d='ningún artista nacido aquí en el ranking'/>"
            )
    vb = " ".join(f"{v:g}" for v in world["viewBox"])
    # Los paises con ventas van despues: su borde resaltado no queda tapado
    # por el vecino gris.
    svg = (
        f"<svg class='chart scrub map' viewBox='{vb}' data-vb='{vb}' "
        "preserveAspectRatio='xMidYMid meet' role='img' tabindex='0' data-mode='xy' "
        "aria-label='Mapa del volumen vendido por país de nacimiento del artista'>"
        f"{''.join(empty)}{''.join(sold)}</svg>"
    )
    zoom = "<div class='zoom' role='group' aria-label='Zona del mapa'>" + "".join(
        f"<button type='button' data-vb='{esc(v or vb)}' "
        f"aria-pressed='{'true' if key == 'mundo' else 'false'}'>{esc(label)}</button>"
        for key, label, v in MAP_VIEWS
    ) + "</div>"
    legend = "<div class='legend'>" + "".join(
        f"<span class='key'><i class='{cls}'></i>"
        f"{esc(label.format(M=currency.CUR.big, k=currency.CUR.kilo))}</span>"
        for _, cls, label in reversed(MAP_BINS)
    ) + "<span class='key'><i class='nd'></i>Sin ventas</span></div>"
    return zoom + svg + legend, missing
