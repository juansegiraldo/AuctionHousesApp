"""Moneda en la que se pinta la app: index.html en euros, usd.html en dolares.

Son dos paginas y no un interruptor dentro de una: Python escribe cada importe
y la geometria de cada grafico (la altura de una barra depende de la moneda),
asi que una pagina con las dos llevaria dos veces todo.

Para no tocar los ~90 sitios que leen `revenue_eur`, `avg_sold_price_eur`...,
usd.html se pinta con in_usd(rep): una copia del informe en la que cada clave
*_eur lleva el valor de su gemela *_usd. Dentro de esa vista "_eur" significa
"la moneda de esta pagina". Gold y report_gold emiten las gemelas; el importe
en USD sale lote a lote con la tasa del mes (pipelines.shared.fx.to_usd_at),
nunca multiplicando el agregado en euros por un factor.

Se escribe "US$" y no "$": para un lector colombiano o mexicano "$" son pesos.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Currency:
    code: str    # "EUR": columnas de CSV, comparacion con la moneda de cada casa
    sym: str     # sufijo de un importe: "1.234 €"
    big: str     # sufijo de millones: "1,2 M€"
    kilo: str    # sufijo de miles: "11 k€"
    word: str    # "en euros"
    noun: str    # "Su moneda es el euro"
    page: str    # pagina que pinta esta moneda
    cards: str   # nombre (sin .json) de sus fichas de artista

    def js(self) -> dict:
        """Lo que necesita app.js para formatear igual que Python."""
        return asdict(self)


EUR = Currency("EUR", " €", " M€", " k€", "euros", "euro", "index.html", "cards")
USD = Currency("USD", " US$", " M US$", " k US$", "dólares", "dólar", "usd.html", "cards_usd")

# La que se esta pintando. La fija build_artifact.build() y la devuelve a EUR
# al terminar.
# ponytail: estado de modulo, vale porque build() pinta una pagina cada vez;
# si algun dia se pintan en paralelo, pasar la moneda como argumento.
CUR: Currency = EUR


def other(cur: Currency) -> Currency:
    return USD if cur is EUR else EUR


@contextmanager
def using(cur: Currency):
    """Pinta en `cur` lo que se renderice dentro; al salir vuelve a EUR."""
    global CUR
    CUR = cur
    try:
        yield cur
    finally:
        CUR = EUR


def view(data, cur: Currency):
    """El informe (o el detalle de lotes) tal como lo lee la pagina de `cur`."""
    return data if cur is EUR else in_usd(data)


def in_usd(x):
    """Copia de x donde cada *_eur lleva el valor de su gemela en dolares.

    - `k_eur` con `k_usd` al lado -> valor de `k_usd`.
    - `k` con `k_usd` al lado (message, price_distribution...) -> `k_usd`,
      salvo que exista `k_eur`: entonces `k` es el nativo y no se toca.
    - `k_usd` sin gemela en EUR (tramos de precio en USD) -> pasa a `k_eur`.
    Las claves _usd desaparecen: en la vista solo queda un nombre por cifra.
    """
    if isinstance(x, list):
        return [in_usd(v) for v in x]
    if not isinstance(x, dict):
        return x
    out = {}
    for k, v in x.items():
        if k.endswith("_usd"):
            twin = k[:-4] + "_eur"
            if twin not in x and k[:-4] not in x:
                out[twin] = in_usd(v)
            continue
        if k.endswith("_eur"):
            alt = k[:-4] + "_usd"
        # price_sold (nativo) convive con price_sold_eur/_usd: ese _usd es la
        # gemela del _eur, no de price_sold, que se queda como esta.
        elif k + "_eur" in x:
            alt = None
        else:
            alt = k + "_usd"
        out[k] = in_usd(x[alt] if alt in x else v)
    return out
