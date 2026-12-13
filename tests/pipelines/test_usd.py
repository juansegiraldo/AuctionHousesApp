"""La app en dolares (usd.html): conversion por mes, vista del informe y las dos paginas.

La regla que no se puede romper: el USD sale lote a lote con la tasa del mes de
la subasta. Multiplicar el total en euros por una tasa de hoy seria volver a la
tasa unica que fx_history.yaml vino a quitar.
"""

import json

import pytest

from pipelines.analytics import build_artifact
from pipelines.analytics.app import currency
from pipelines.shared.fx import rate_for, rate_for_month, to_eur_at, to_usd_at

from tests.pipelines.test_render_html import _report


# --------------------------------------------------------------------------
# to_usd_at
# --------------------------------------------------------------------------

def test_usd_lot_is_not_converted():
    """Zorrilla cotiza en USD: su precio en usd.html es el nativo, exacto."""
    assert to_usd_at(1_234, "USD", "2019-03") == (1_234.0, "monthly")
    assert to_usd_at(1_234, "USD", None) == (1_234.0, "monthly")


def test_eur_lot_uses_its_own_month():
    """Un lote de Duran de 2014 se pasa a dolares con el EUR/USD de 2014."""
    a, method = to_usd_at(100_000, "EUR", "2014-01")
    b, _ = to_usd_at(100_000, "EUR", "2024-01")
    assert method == "monthly"
    assert a == pytest.approx(100_000 / rate_for_month("USD", "2014-01"), abs=0.01)
    assert a != b


def test_cop_crosses_through_the_euro_in_the_same_month():
    eur, _ = to_eur_at(50_000_000, "COP", "2021-07")
    usd, _ = to_usd_at(50_000_000, "COP", "2021-07")
    assert usd == pytest.approx(eur / rate_for_month("USD", "2021-07"), abs=0.01)


def test_eur_lot_without_month_falls_back_and_says_so():
    """En euros es exacto; en dolares no tiene mes. Va con la tasa estatica y
    queda marcado para contarlo (752 lotes de Duran sin fecha, 2026-12)."""
    assert to_eur_at(1_000, "EUR", None) == (1_000.0, "monthly")
    usd, method = to_usd_at(1_000, "EUR", None)
    assert method == "fallback_static"
    assert usd == pytest.approx(1_000 / rate_for("USD"), abs=0.01)


def test_unknown_currency_is_still_none_in_usd():
    assert to_usd_at(1_000, "XYZ", "2023-06") == (None, "unavailable")


# --------------------------------------------------------------------------
# La vista del informe
# --------------------------------------------------------------------------

def test_view_puts_the_usd_twin_under_the_eur_name():
    row = {"revenue_eur": 10.0, "revenue_usd": 11.0, "revenue_native": 40_000.0,
           "price_sold": 40_000, "price_sold_eur": 10.0, "price_sold_usd": 11.0,
           "message": "en EUR", "message_usd": "en USD",
           "by_house": {"x": {"revenue_eur": 1.0, "revenue_usd": 2.0}}}
    v = currency.in_usd(row)
    assert v["revenue_eur"] == 11.0 and v["price_sold_eur"] == 11.0
    assert v["message"] == "en USD"
    assert v["by_house"]["x"]["revenue_eur"] == 2.0
    # El nativo NO se toca aunque price_sold_usd tenga su nombre + "_usd".
    assert v["price_sold"] == 40_000 and v["revenue_native"] == 40_000.0
    assert not any(k.endswith("_usd") for k in v)


def test_view_renames_a_usd_only_key():
    """Los tramos de precio en USD solo traen revenue_usd."""
    assert currency.in_usd({"bands": [{"lots": 3, "revenue_usd": 9.0}]}) == \
        {"bands": [{"lots": 3, "revenue_eur": 9.0}]}


def test_money_in_dollars_writes_us_dollar_not_bare_dollar():
    """"$" a secas son pesos para un lector colombiano o mexicano."""
    with currency.using(currency.USD):
        assert build_artifact.money(4_400_000) == "4,4 M US$"
        assert build_artifact.money(934_000) == "934 k US$"
        assert build_artifact.eur(1_490) == "1.490 US$"
    assert build_artifact.money(4_400_000) == "4,4 M€", "using() tiene que volver a EUR"


def test_js_formats_with_the_same_suffixes_as_python():
    """El JS reanima la cifra de cabecera con CUR: los sufijos vienen de Python."""
    assert "+ C.big" in build_artifact.JS and "+ C.kilo" in build_artifact.JS
    assert "+ ' M€'" not in build_artifact.JS and "+ ' €'" not in build_artifact.JS


# --------------------------------------------------------------------------
# Las dos paginas
# --------------------------------------------------------------------------

def _with_usd(x):
    """Gemelas _usd = EUR x 2, para distinguir las cifras a simple vista."""
    if isinstance(x, list):
        return [_with_usd(v) for v in x]
    if not isinstance(x, dict):
        return x
    out = {k: _with_usd(v) for k, v in x.items()}
    for k, v in x.items():
        if k.endswith("_eur") and isinstance(v, (int, float)):
            out[k[:-4] + "_usd"] = v * 2
    return out


def test_write_app_writes_both_pages(tmp_path):
    rep = _with_usd(_report())
    build_artifact.write_app(rep, rep["lot_details"], tmp_path)
    eur = (tmp_path / "index.html").read_text(encoding="utf-8")
    usd = (tmp_path / "usd.html").read_text(encoding="utf-8")

    assert "405.000 €" in eur or "405 k€" in eur
    # Lo visible, sin el <script> (que trae los euros como valor por defecto).
    shown = usd.split("<script>")[0]
    assert "810 k US$" in shown and "€" not in shown
    # Cada pagina enlaza a la otra y marca la suya.
    assert "<a aria-current='page'>EUR</a>" in eur and "href='usd.html'" in eur
    assert "<a aria-current='page'>USD</a>" in usd and "href='index.html'" in usd
    # Cada una pide sus fichas; lots.json es uno para las dos.
    assert '"cards_usd"' in usd and '"cards"' in eur
    cards_usd = json.loads((tmp_path / "cards_usd.json").read_text(encoding="utf-8"))
    assert "800.000 US$" in cards_usd["fernando_botero"]
    lots = json.loads((tmp_path / "lots.json").read_text(encoding="utf-8"))
    assert "price_sold_usd" in lots["cols"] and "price_sold_eur" in lots["cols"]


def test_usd_page_shows_the_euro_figure_for_eur_houses():
    """En usd.html la moneda propia de Duran (EUR) ya no es la de la pagina, asi
    que su cifra en euros aparece; la de Zorrilla (USD) deja de repetirse."""
    page = build_artifact.build(_with_usd(_report()), None, currency.USD)
    assert "<dt>En EUR</dt>" in page
    assert "<dt>En USD</dt>" not in page
