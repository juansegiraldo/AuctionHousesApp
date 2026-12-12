#!/usr/bin/env python3
"""Investiga, sin promover, los huecos del maestro de artistas en Wikidata.

Esta herramienta es deliberadamente independiente del pipeline. Lee la
dimensión materializada en Gold y escribe un diario de evidencia en
``data/enrichments``. Nunca modifica los shards YAML ni el JSONL de entrada.

El criterio de match es conservador: al menos un label/alias de Wikidata debe
ser exactamente igual bajo ``artist_fold`` a un nombre del maestro, y la
entidad debe declarar ``instance of (P31) human (Q5)``. Dos o más humanos que
cumplan el criterio producen ``ambiguous``; no se desempata por popularidad ni
por ocupación.

Uso desde la raíz del repositorio::

    python scripts/artist_master_web_research.py --limit 100 --sleep 0.25

La salida y la caché HTTP son JSONL append-only, por lo que una ejecución se
puede reanudar sin perder resultados ya escritos ni repetir consultas exitosas.
Los registros con ``status=error`` solo se reintentan con ``--retry-errors``.
"""

from __future__ import annotations

import argparse
import sys
import urllib.error
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Las piezas viven en scripts/artist_research/, una por capa (disco, HTTP,
# lectura de entidades, investigacion). Se reexportan aqui con su nombre de
# siempre: el test carga ESTE fichero por ruta y usa research.<nombre>.
from scripts.artist_research.jsonl_store import (
    JsonObject, JsonlResponseCache, append_jsonl, iter_jsonl, utc_now,
)
from scripts.artist_research.wikidata_client import (
    MAX_SEARCH_RESULTS_PER_LANGUAGE, MAXLAG_WAIT_FACTOR, MIN_MAXLAG_WAIT, USER_AGENT,
    WIKIDATA_API, OpenFn, SleepFn, TransientWikidataError, WikidataAPIError,
    WikidataClient, fetch_json_with_retry,
)
from scripts.artist_research.wikidata_claims import (
    HUMAN_QID, RECORDED_PROPERTIES, WIKIDATA_ENTITY_URL, _current_country_iso,
    entity_names, is_human,
)
from scripts.artist_research.research import (
    completed_fingerprints, input_fingerprint, prioritized_research_rows,
    research_artist, run_research,
)

DEFAULT_INPUT = ROOT / "data" / "gold" / "dim_artist_master.jsonl"
DEFAULT_OUTPUT = ROOT / "data" / "enrichments" / "artist_web_research.jsonl"
DEFAULT_CACHE = (
    ROOT / "data" / "enrichments" / "artist_web_research_cache.jsonl"
)


def _non_negative_int(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("debe ser >= 0")
    return value


def _non_negative_float(text: str) -> float:
    value = float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("debe ser >= 0")
    return value


def _positive_float(text: str) -> float:
    value = float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("debe ser > 0")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Investiga en Wikidata los artistas marcados needs_web_research. "
            "Solo escribe propuestas para revisión; nunca modifica el maestro."
        )
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument(
        "--limit",
        type=_non_negative_int,
        help="Máximo de artistas pendientes a procesar (0 no procesa ninguno).",
    )
    parser.add_argument(
        "--sleep",
        type=_non_negative_float,
        default=0.25,
        help="Pausa en segundos después de cada consulta HTTP no cacheada.",
    )
    parser.add_argument("--timeout", type=_positive_float, default=20.0)
    parser.add_argument(
        "--retries",
        type=_non_negative_int,
        default=3,
        help="Reintentos adicionales por consulta (por defecto 3).",
    )
    parser.add_argument("--backoff", type=_non_negative_float, default=1.0)
    parser.add_argument(
        "--retry-errors",
        action="store_true",
        help="Reprocesa fingerprints cuyo último resultado fue error.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    resolved = {args.input.resolve(), args.output.resolve(), args.cache.resolve()}
    if len(resolved) != 3:
        raise SystemExit("--input, --output y --cache deben ser ficheros distintos")

    cache = JsonlResponseCache(args.cache)
    client = WikidataClient(
        cache=cache,
        timeout=args.timeout,
        retries=args.retries,
        backoff=args.backoff,
        request_sleep=args.sleep,
    )
    try:
        counts = run_research(
            input_path=args.input,
            output_path=args.output,
            client=client,
            limit=args.limit,
            retry_errors=args.retry_errors,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print(
        "Resumen: "
        + ", ".join(
            f"{key}={counts[key]}"
            for key in ("processed", "matched", "ambiguous", "not_found", "error")
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
