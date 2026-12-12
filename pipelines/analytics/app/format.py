"""Formato de cifras y texto de la app: escapado HTML, miles, euros, porcentajes y notas plegables."""

from __future__ import annotations

import html

from pipelines.analytics.render_html import HOUSE_LABELS


def esc(v) -> str:
    return html.escape(str(v if v is not None else ""))


def num(v) -> str:
    return "—" if v is None else f"{v:,.0f}".replace(",", ".")


def eur(v, decimals: int = 0) -> str:
    if v is None:
        return "—"
    s = f"{v:,.{decimals}f}".replace(",", "@").replace(".", ",").replace("@", ".")
    return s + " €"


def pct(v, decimals: int = 1) -> str:
    return "—" if v is None else f"{v:.{decimals}f}".replace(".", ",") + "%"


def money(v) -> str:
    """Importe corto. Replica money() del JS: la cifra de la cabecera la escribe
    Python y luego la reanima el script, y no pueden salir con formatos distintos."""
    if v is None:
        return "—"
    if v >= 1e6:
        s = f"{round(v / 1e4) / 100:.2f}".rstrip("0").rstrip(".")
        return s.replace(".", ",") + " M€"
    if v >= 1e4:
        return num(round(v / 1e3)) + " k€"
    return num(round(v)) + " €"


def short_house(slug: str) -> str:
    return HOUSE_LABELS.get(slug, slug).split()[0]


def notes(*paras: str, summary: str = "Cómo leer este dato") -> str:
    """Salvedades plegadas bajo su grafico.

    Siguen pegadas al dato que matizan (no en un apendice), pero en el movil
    seis parrafos abiertos entierran el grafico que explican.
    """
    paras = tuple(p for p in paras if p)
    if not paras:
        return ""
    body = "".join(f"<p>{p}</p>" for p in paras)
    return f"<details class='notes'><summary>{esc(summary)}</summary>{body}</details>"
