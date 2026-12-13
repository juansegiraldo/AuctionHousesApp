"""Armazon de la app: CSS y JS (en templates/), iconos, pestanias, menu de descargas, totalizador y panel de avisos."""

from __future__ import annotations

from pathlib import Path

from pipelines.analytics.app.format import esc
from pipelines.analytics.render_html import HOUSE_LABELS


# El CSS y el JS de la app viven en ficheros propios, como fx_dashboard.html:
# se editan con resaltado de sintaxis y sin tocar el Python que los inyecta.
TEMPLATES = Path(__file__).resolve().parents[1] / "templates"  # analytics/templates


# ---------------------------------------------------------------------------
# Estilos
# ---------------------------------------------------------------------------

# Direccion: data-app tipo Tide Guide. La interfaz es monocroma (tinta sobre un
# gris frio de pared de galeria) y el color se reserva para los datos, asi que
# cada tono que aparece significa una casa o una magnitud, nunca adorno.
CSS = (TEMPLATES / "app.css").read_text(encoding="utf-8")


def _icon(path: str, size: int = 22) -> str:
    return (
        f"<svg viewBox='0 0 24 24' width='{size}' height='{size}' aria-hidden='true' fill='none' "
        "stroke='currentColor' stroke-width='1.8' stroke-linecap='round' "
        f"stroke-linejoin='round'>{path}</svg>"
    )


ICONS = {
    "resumen": _icon("<path d='M4 19V9M10 19V5M16 19v-7M22 19H2'/>"),
    "mercado": _icon("<path d='M3 17l5-6 4 3 7-8'/><path d='M15 6h4v4'/>"),
    "casas": _icon("<path d='M3 10l9-6 9 6'/><path d='M5 10v9h14v-9M9 19v-5h6v5'/>"),
    # Mazo, el mismo trazo que la marca de la cabecera.
    "subastas": _icon("<path d='m14 13-7.5 7.5a2.1 2.1 0 0 1-3-3L11 10'/>"
                      "<path d='m16 16 6-6M8 8l6-6M9 7l8 8M21 11l-8-8'/>"),
    "artistas": _icon("<circle cx='13.5' cy='6.5' r='1'/><circle cx='17.5' cy='10.5' r='1'/>"
                      "<circle cx='8.5' cy='7.5' r='1'/><path d='M12 21a9 9 0 1 1 9-9c0 2-1.5 3-3 3h-2"
                      "a2 2 0 0 0-1.5 3.3A1.7 1.7 0 0 1 12 21z'/>"),
    "paises": _icon("<circle cx='12' cy='12' r='9'/><path d='M3 12h18M12 3a14 14 0 0 1 0 18"
                    "M12 3a14 14 0 0 0 0 18'/>"),
}
ICON_MOON = _icon("<path d='M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z'/>", 20)
ICON_SUN = _icon("<circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2M4.9 4.9l1.4 1.4"
                 "M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'/>", 20)
ICON_ALERT = _icon("<path d='M12 3 2 20h20L12 3z'/><path d='M12 10v4M12 17h.01'/>", 20)
ICON_MORE = _icon("<circle cx='5' cy='12' r='1'/><circle cx='12' cy='12' r='1'/>"
                  "<circle cx='19' cy='12' r='1'/>", 20)
ICON_DL = _icon("<path d='M12 3v12M7 10l5 5 5-5M4 20h16'/>", 20)
ICON_CLOSE = _icon("<path d='M6 6l12 12M18 6 6 18'/>", 20)
ICON_GAVEL = _icon("<path d='m14 13-7.5 7.5a2.1 2.1 0 0 1-3-3L11 10'/>"
                   "<path d='m16 16 6-6M8 8l6-6M9 7l8 8M21 11l-8-8'/>", 18)

TABS = [
    ("resumen", "Resumen"), ("mercado", "Mercado"), ("casas", "Casas"),
    ("subastas", "Subastas"), ("artistas", "Artistas"), ("paises", "Países"),
]
# La barra muestra solo estas; el resto va al menu "Más" (seis no caben en un movil).
MAIN_TABS = ("resumen", "artistas", "paises")


def tab_nav() -> str:
    names = dict(TABS)
    link = lambda sid: (f"<a href='#{sid}' data-tab='{sid}'>{ICONS[sid]}"
                        f"<span>{esc(names[sid])}</span></a>")
    rest = "".join(link(sid) for sid, _ in TABS if sid not in MAIN_TABS)
    return (
        "".join(link(sid) for sid in MAIN_TABS)
        + f"<details class='tabmore'><summary>{ICON_MORE}<span>Más</span></summary>"
        f"<div class='tabmenu'>{rest}</div></details>"
    )


def dl_menu(prefix: str) -> str:
    """Las descargas, en un menu: en el movil dos botones anchos se comian la barra."""
    return (
        f"<details class='more' id='{prefix}-more'><summary aria-label='Descargar en CSV'>"
        f"{ICON_MORE}</summary><div class='menu'>"
        f"<button type='button' class='dl' id='{prefix}-dl-view'>{ICON_DL}"
        "<span>Descargar la lista<small>Lo filtrado, en CSV para Excel</small></span></button>"
        f"<button type='button' class='dl' id='{prefix}-dl-lots'>{ICON_DL}"
        "<span>Descargar los lotes<small>Uno por fila, con enlace a la casa</small></span></button>"
        "</div></details>"
    )


def totals_block(el_id: str, cards: list[tuple[str, str, str]]) -> str:
    out = [f"<div class='totals' id='{el_id}' role='status' aria-live='polite'>"]
    for cid, label, extra in cards:
        cls = "tot hi" if extra == "hi" else "tot"
        note = f"<span class='tot-n' id='{cid}-n'></span>" if extra == "note" else ""
        out.append(
            f"<div class='{cls}'><span class='tot-l'>{esc(label)}</span>"
            f"<span class='tot-v' id='{cid}'>-</span>{note}</div>"
        )
    return "".join(out) + "</div>"


def _flag_msg(f: dict) -> str:
    msg = f.get("message", "")
    for slug, nice in HOUSE_LABELS.items():
        msg = msg.replace(slug, nice)
    return msg


def critical_alerts(flags: list[dict]) -> str:
    return "".join(
        f"<div class='alert' role='note'>{ICON_ALERT}<div><strong>Ojo al comparar"
        f"{' ' + esc(HOUSE_LABELS.get(f.get('house_slug'), '')) if f.get('house_slug') else ''}"
        f"</strong>{esc(_flag_msg(f))}</div></div>"
        for f in flags if f.get("level") == "critical"
    )


def build_flags(flags: list[dict]) -> str:
    """Avisos de calidad. Los criticos van abiertos y fuera del desplegable: un
    panel que esconde sus salvedades invita a citar cifras que no aguantan."""
    if not flags:
        return ""
    order = {"critical": 0, "warn": 1, "info": 2}
    label = {"critical": "Crítico", "warn": "Aviso", "info": "Contexto"}
    ordered = sorted(flags, key=lambda x: order.get(x.get("level"), 9))
    alerts = critical_alerts(ordered)
    items = []
    for f in ordered:
        lvl = f.get("level", "info")
        house = f.get("house_slug")
        tag = label.get(lvl, lvl) + (f", {HOUSE_LABELS.get(house, house)}" if house else "")
        items.append(
            f"<li class='flag flag-{esc(lvl)}'><span class='flag-tag'>{esc(tag)}</span>"
            f"{esc(_flag_msg(f))}</li>"
        )
    return (
        alerts
        + "<details class='flags'><summary>"
        f"Los {len(flags)} avisos sobre estos datos</summary>"
        f"<ul class='flag-list'>{''.join(items)}</ul></details>"
    )


# ---------------------------------------------------------------------------
# JS: navegacion, lectura de graficos, filtro + totalizador, fichas y CSV.
# Todo inline, sin dependencias.
# ---------------------------------------------------------------------------

JS = (TEMPLATES / "app.js").read_text(encoding="utf-8")
