"""Filtros de Artistas en un navegador de verdad (Playwright).

Los demas tests miran el HTML que escribe Python; ninguno ejecuta app.js, y es
ahi donde viven el O dentro de un filtro, el Y entre filtros y la suma de las
cifras por casa. Este test los ejecuta sobre la app ya generada.

Se salta si falta Playwright, su Chromium o la app (data/ no esta en git:
solo corre en la maquina donde se genero). Las aserciones comparan conteos
entre si, nunca contra cifras fijas, para no romperse con cada scrape.
"""

from __future__ import annotations

import functools
import http.server
import threading
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "data" / "gold" / "app"

sync_api = pytest.importorskip("playwright.sync_api")
if not (APP / "index.html").exists():
    pytest.skip("sin app generada en data/gold/app", allow_module_level=True)


@pytest.fixture(scope="module")
def base_url():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(APP))
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(scope="module")
def page(base_url):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # Chromium sin instalar: `playwright install chromium`
            pytest.skip(f"Chromium no disponible: {e}")
        pg = browser.new_page(viewport={"width": 390, "height": 844})
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.goto(f"{base_url}/index.html#artistas")
        pg.wait_for_selector("#country-filter")
        yield pg
        browser.close()


def _n(page, sel="#t-artists") -> int:
    return int(page.locator(sel).inner_text().replace(".", ""))


def _value(page, fid) -> str:
    return page.locator(f"#{fid} .ms-v").inner_text()


def test_artist_filters_in_browser(page):
    total = _n(page)
    assert total > 0

    # Region entera: el titulo marca todos sus paises y el resumen dice la region.
    page.click("#country-filter > summary")
    page.click("#country-filter .ms-all:text-is('Latinoamérica')")
    latam = _n(page)
    assert 0 < latam < total
    assert _value(page, "country-filter") == "Latinoamérica"

    # Abrir otro desplegable cierra el anterior.
    page.click("#period-filter > summary")
    assert page.locator("#country-filter").get_attribute("open") is None

    # O dentro de un filtro: dos periodos dan al menos lo que da cada uno.
    page.click("#period-filter label:has-text('Moderno')")
    moderno = _n(page)
    page.click("#period-filter label:has-text('Posguerra')")
    both = _n(page)
    assert 0 < moderno <= both <= latam
    assert _value(page, "period-filter") == "2 elegidos"

    # Y entre filtros + suma por casa: el volumen de dos casas no baja del de una.
    page.click("#house-filter > summary")
    page.click("#house-filter label:has-text('Bogotá')")
    one_house = _n(page)
    page.click("#house-filter label:has-text('Morton')")
    two_houses = _n(page)
    assert one_house <= two_houses <= both

    # Limpiar devuelve la lista entera y los resumenes a "Todos".
    page.click("#artist-reset")
    assert _n(page) == total
    assert _value(page, "country-filter") == "Todos"
    assert _value(page, "house-filter") == "Todas"

    assert page.errors == []


def _money(page, sel) -> str:
    return page.locator(sel).inner_text()


def test_home_year_filter_in_browser(base_url, page):
    """Portada: con Morton marcado, tocar barras de anios filtra lo de debajo
    (titular y tarjetas) a esos anios; el boton de anios lo quita."""
    page.goto(f"{base_url}/index.html#resumen")
    page.click("#home-house label:has-text('Morton')")
    one = page.locator("[data-home='morton_subastas']")
    assert one.is_visible()
    hits = one.locator("svg .hit")
    first = hits.nth(0).get_attribute("data-l")
    hits.nth(0).click(force=True)

    multi = page.locator("[data-home='*']")
    assert multi.is_visible() and not one.is_visible()
    assert first in multi.locator(".ro-l").inner_text()
    assert "Morton" in multi.locator(".ro-l").inner_text()
    sold_1 = _n(page, "#hm-sold")
    assert sold_1 > 0
    assert not page.locator("#hm-est").is_visible()  # sin desglose por anio
    assert page.locator("#home-years").is_visible()

    # Un segundo anio suma; volver a tocarlo lo quita.
    yrs = [h.get_attribute("data-l") for h in multi.locator("svg .hit").all()]
    other = next(y for y in reversed(yrs) if y != first)
    multi.locator(f"svg .hit[data-l='{other}']").click(force=True)
    sold_2 = _n(page, "#hm-sold")
    assert sold_2 >= sold_1
    multi.locator(f"svg .hit[data-l='{other}']").click(force=True)
    assert _n(page, "#hm-sold") == sold_1

    page.click("#home-years")
    assert one.is_visible() and not page.locator("#home-years").is_visible()
    assert page.errors == []
