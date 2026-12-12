"""La investigacion de un artista y la corrida entera: prioridad de las filas, huella para reanudar y el resultado (siempre auto_promote=False)."""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import (
    Any,
    Iterable,
    Mapping,
    Sequence,
)

from pipelines.shared.artist_key import artist_fold
from scripts.artist_research.jsonl_store import (
    JsonObject,
    append_jsonl,
    iter_jsonl,
    utc_now,
)
from scripts.artist_research.wikidata_claims import (
    WIKIDATA_ENTITY_URL,
    _entity_evidence,
    _item_ids,
    entity_names,
    is_human,
)
from scripts.artist_research.wikidata_client import WIKIDATA_API, _QID_RE


_LOTS_KEYS = (
    "lots_observed",
    "lots_offered",
    "lots",
    "lot_count",
    "lots_count",
    "total_lots",
)
_REVENUE_KEYS = (
    "revenue_eur",
    "total_revenue_eur",
    "revenue",
    "total_revenue",
)


def _source_names(row: Mapping[str, Any]) -> list[dict[str, str]]:
    raw_names: list[Any] = [
        row.get("display_name"),
        row.get("artist_name"),
        row.get("name"),
    ]
    aliases = row.get("aliases")
    if isinstance(aliases, list):
        raw_names.extend(aliases)

    names: list[dict[str, str]] = []
    seen_values: set[str] = set()
    for raw in raw_names:
        if not isinstance(raw, str) or not raw.strip():
            continue
        value = raw.strip()
        fold = artist_fold(value)
        # Dos grafías pueden compartir fold pero producir resultados de
        # búsqueda distintos; se consultan ambas y se valida luego por fold.
        value_key = value.casefold()
        if fold and value_key not in seen_values:
            seen_values.add(value_key)
            names.append({"value": value, "fold": fold})
    return names


def _research_key(row: Mapping[str, Any]) -> str:
    for key in ("artist_key", "artist_id"):
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    names = _source_names(row)
    return names[0]["fold"] if names else "invalid-artist"


def input_fingerprint(row: Mapping[str, Any]) -> str:
    """Firma solo lo que puede cambiar la investigación o sus huecos."""

    material = {
        "research_key": _research_key(row),
        "names": sorted(
            (name["fold"], name["value"].casefold())
            for name in _source_names(row)
        ),
        "country_birth": row.get("country_birth"),
        "birth_year": row.get("birth_year"),
        "death_year": row.get("death_year"),
        "candidate_country_birth": row.get("candidate_country_birth"),
        "candidate_birth_year": row.get("candidate_birth_year"),
        "candidate_death_year": row.get("candidate_death_year"),
        "missing_fields": row.get("missing_fields"),
    }
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "").strip())
        except ValueError:
            return None
    return None


def _first_metric(row: Mapping[str, Any], keys: Sequence[str]) -> float | None:
    containers: list[Mapping[str, Any]] = [row]
    for nested_key in ("metrics", "observed_metrics", "stats"):
        nested = row.get(nested_key)
        if isinstance(nested, Mapping):
            containers.append(nested)
    for container in containers:
        for key in keys:
            number = _number(container.get(key))
            if number is not None:
                return number
    return None


def prioritized_research_rows(rows: Iterable[JsonObject]) -> list[JsonObject]:
    """Filtra el flag booleano y prioriza lots, luego revenue, establemente."""

    selected = [row for row in rows if row.get("needs_web_research") is True]

    def key(item: tuple[int, JsonObject]) -> tuple[Any, ...]:
        index, row = item
        lots = _first_metric(row, _LOTS_KEYS)
        revenue = _first_metric(row, _REVENUE_KEYS)
        return (
            lots is None,
            -(lots or 0.0),
            revenue is None,
            -(revenue or 0.0),
            index,
        )

    return [row for _, row in sorted(enumerate(selected), key=key)]


def _search_url(name: str) -> str:
    return "https://www.wikidata.org/w/index.php?" + urllib.parse.urlencode(
        {"search": name, "title": "Special:Search", "ns0": 1}
    )


def _base_result(row: Mapping[str, Any], names: list[dict[str, str]]) -> JsonObject:
    return {
        "schema_version": 1,
        "researched_at": utc_now(),
        "research_key": _research_key(row),
        "input_fingerprint": input_fingerprint(row),
        "artist_key": row.get("artist_key"),
        "artist_id": row.get("artist_id"),
        "display_name": row.get("display_name"),
        "aliases": row.get("aliases") if isinstance(row.get("aliases"), list) else [],
        "curation_status": row.get("curation_status"),
        "entity_type": row.get("entity_type"),
        "houses": row.get("houses") if isinstance(row.get("houses"), list) else [],
        "quality_flags": (
            row.get("quality_flags")
            if isinstance(row.get("quality_flags"), list)
            else []
        ),
        "missing_fields": (
            row.get("missing_fields")
            if isinstance(row.get("missing_fields"), list)
            else []
        ),
        "master_context": {
            key: row.get(key)
            for key in (
                "country_birth",
                "birth_year",
                "death_year",
                "candidate_country_birth",
                "candidate_birth_year",
                "candidate_death_year",
            )
            if row.get(key) is not None
        },
        "priority_metrics": {
            "lots": _first_metric(row, _LOTS_KEYS),
            "revenue": _first_metric(row, _REVENUE_KEYS),
        },
        "source_names": names,
        "source": "wikidata",
        "match_policy": "artist_fold_exact+P31_Q5",
        "review_required": True,
        "auto_promote": False,
    }


def research_artist(row: Mapping[str, Any], client: Any) -> JsonObject:
    """Investiga una fila. El cliente se inyecta para pruebas sin red."""

    names = _source_names(row)
    base = _base_result(row, names)
    if not names:
        return {
            **base,
            "status": "error",
            "source_url": WIKIDATA_API,
            "error": {
                "type": "invalid_input",
                "message": "No hay display_name/alias válido bajo artist_fold",
            },
        }

    source_folds = {name["fold"] for name in names}
    candidate_qids: list[str] = []
    try:
        for name in names:
            for qid in client.search(name["value"]):
                if qid not in candidate_qids:
                    candidate_qids.append(qid)
        entities = client.get_entities(candidate_qids)

        accepted: list[tuple[str, JsonObject]] = []
        accepted_qids: set[str] = set()
        rejected: list[JsonObject] = []
        for qid in candidate_qids:
            entity = entities.get(qid)
            if not isinstance(entity, Mapping):
                continue
            matching_names = [
                name
                for name in entity_names(entity)
                if (fold := artist_fold(name)) and fold in source_folds
            ]
            if not matching_names:
                continue
            if not is_human(entity):
                rejected.append(
                    {
                        "wikidata_id": qid,
                        "source_url": WIKIDATA_ENTITY_URL.format(qid=qid),
                        "matched_names": list(dict.fromkeys(matching_names)),
                        "reason": "not_q5_human",
                    }
                )
                continue
            canonical_qid = entity.get("id")
            if not isinstance(canonical_qid, str) or not _QID_RE.fullmatch(canonical_qid):
                canonical_qid = qid
            if canonical_qid not in accepted_qids:
                accepted_qids.add(canonical_qid)
                accepted.append((canonical_qid, dict(entity)))

        related_qids: set[str] = set()
        for _, entity in accepted:
            related_qids.update(_item_ids(entity, "P19"))
            related_qids.update(_item_ids(entity, "P106"))
        # Se piden con claims, no solo labels, porque del lugar de nacimiento
        # hace falta su P17 para resolver el pais.
        related = (
            client.get_entities(related_qids, props=("labels", "claims"))
            if related_qids
            else {}
        )
        # Segundo salto: los paises que declaran esos lugares, para leer su
        # P297 y descartar los estados historicos sin ISO vigente.
        country_qids: set[str] = set()
        for place in related.values():
            if isinstance(place, Mapping):
                country_qids.update(_item_ids(place, "P17"))
        country_qids -= set(related)
        if country_qids:
            related = {
                **related,
                **client.get_entities(country_qids, props=("labels", "claims")),
            }
        evidence = [
            _entity_evidence(qid, entity, source_folds, related)
            for qid, entity in accepted
        ]

        if len(evidence) == 1:
            match = evidence[0]
            return {
                **base,
                "status": "matched",
                "source_url": match["source_url"],
                "wikidata_id": match["wikidata_id"],
                "match": match,
                "rejected_candidates": rejected,
            }
        search_url = _search_url(names[0]["value"])
        if len(evidence) > 1:
            return {
                **base,
                "status": "ambiguous",
                "source_url": search_url,
                "candidates": evidence,
                "rejected_candidates": rejected,
            }
        return {
            **base,
            "status": "not_found",
            "source_url": search_url,
            "rejected_candidates": rejected,
        }
    except Exception as exc:  # aislamiento por artista; la corrida debe continuar
        return {
            **base,
            "status": "error",
            "source_url": WIKIDATA_API,
            "error": {
                "type": type(exc).__name__,
                "message": str(exc)[:500],
            },
        }


def completed_fingerprints(
    output_path: Path, *, retry_errors: bool = False
) -> set[str]:
    if not output_path.exists():
        return set()
    latest_status: dict[str, str] = {}
    for row in iter_jsonl(output_path, tolerate_bad_lines=True):
        fingerprint = row.get("input_fingerprint")
        status = row.get("status")
        if (
            isinstance(fingerprint, str)
            and status in {"matched", "ambiguous", "not_found", "error"}
        ):
            latest_status[fingerprint] = status
    return {
        fingerprint
        for fingerprint, status in latest_status.items()
        if not (retry_errors and status == "error")
    }


def run_research(
    *,
    input_path: Path,
    output_path: Path,
    client: Any,
    limit: int | None = None,
    retry_errors: bool = False,
) -> Counter[str]:
    """Procesa candidatos pendientes y devuelve conteos por estado."""

    if not input_path.exists():
        raise FileNotFoundError(f"No existe la dimensión de entrada: {input_path}")
    if input_path.resolve() == output_path.resolve():
        raise ValueError("input y output deben ser ficheros distintos")
    if limit is not None and limit < 0:
        raise ValueError("limit no puede ser negativo")

    done = completed_fingerprints(output_path, retry_errors=retry_errors)
    rows = prioritized_research_rows(iter_jsonl(input_path))
    pending_all: list[JsonObject] = []
    seen_pending: set[str] = set()
    already_completed = 0
    duplicates_skipped = 0
    for row in rows:
        fingerprint = input_fingerprint(row)
        if fingerprint in done:
            already_completed += 1
        elif fingerprint in seen_pending:
            duplicates_skipped += 1
        else:
            seen_pending.add(fingerprint)
            pending_all.append(row)
    pending = pending_all
    if limit is not None:
        pending = pending[:limit]

    counts: Counter[str] = Counter()
    for row in pending:
        result = research_artist(row, client)
        append_jsonl(output_path, result)
        counts[str(result["status"])] += 1
        print(
            f"{result['status']:>10}  {result['research_key']}  "
            f"{result.get('display_name') or ''}"
        )
    counts["selected"] = len(rows)
    counts["already_completed"] = already_completed
    counts["duplicates_skipped"] = duplicates_skipped
    counts["deferred_by_limit"] = len(pending_all) - len(pending)
    counts["processed"] = len(pending)
    return counts
