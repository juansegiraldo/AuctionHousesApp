"""Lectura de una entidad de Wikidata, sin red: nombres, si es humano, fechas, lugar de nacimiento y su pais actual (P19 -> P17 -> P297)."""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from pipelines.shared.artist_key import artist_fold
from scripts.artist_research.jsonl_store import JsonObject
from scripts.artist_research.wikidata_client import _QID_RE


WIKIDATA_ENTITY_URL = "https://www.wikidata.org/wiki/{qid}"

HUMAN_QID = "Q5"
RECORDED_PROPERTIES = ("P569", "P570", "P19", "P106")
_WIKIDATA_TIME_RE = re.compile(r"^([+-])(\d+)-")


def _text_values(bucket: Any) -> list[str]:
    values: list[str] = []
    if not isinstance(bucket, Mapping):
        return values
    for language_values in bucket.values():
        if isinstance(language_values, Mapping):
            language_values = [language_values]
        if not isinstance(language_values, list):
            continue
        for item in language_values:
            value = item.get("value") if isinstance(item, Mapping) else None
            if isinstance(value, str) and value.strip():
                values.append(value.strip())
    return values


def entity_names(entity: Mapping[str, Any]) -> list[str]:
    """Todos los labels y aliases de una entidad, sin perder idiomas."""

    names = _text_values(entity.get("labels")) + _text_values(entity.get("aliases"))
    return list(dict.fromkeys(names))


def _statement_values(
    entity: Mapping[str, Any], prop: str, *, include_deprecated: bool = False
) -> list[Any]:
    claims = entity.get("claims")
    statements = claims.get(prop) if isinstance(claims, Mapping) else None
    if not isinstance(statements, list):
        return []
    values: list[Any] = []
    for statement in statements:
        if not isinstance(statement, Mapping):
            continue
        if not include_deprecated and statement.get("rank") == "deprecated":
            continue
        snak = statement.get("mainsnak")
        if not isinstance(snak, Mapping) or snak.get("snaktype") not in (None, "value"):
            continue
        datavalue = snak.get("datavalue")
        if isinstance(datavalue, Mapping) and "value" in datavalue:
            values.append(datavalue["value"])
    return values


def _item_ids(entity: Mapping[str, Any], prop: str) -> list[str]:
    qids: list[str] = []
    for value in _statement_values(entity, prop):
        qid = value.get("id") if isinstance(value, Mapping) else None
        if isinstance(qid, str) and _QID_RE.fullmatch(qid) and qid not in qids:
            qids.append(qid)
    return qids


def is_human(entity: Mapping[str, Any]) -> bool:
    return HUMAN_QID in _item_ids(entity, "P31")


def _preferred_label(entity: Mapping[str, Any], fallback: str) -> str:
    labels = entity.get("labels")
    if isinstance(labels, Mapping):
        for language in ("es", "en"):
            item = labels.get(language)
            value = item.get("value") if isinstance(item, Mapping) else None
            if isinstance(value, str) and value.strip():
                return value.strip()
    names = _text_values(labels)
    return names[0] if names else fallback


def _time_claims(entity: Mapping[str, Any], prop: str) -> list[JsonObject]:
    claims: list[JsonObject] = []
    for value in _statement_values(entity, prop):
        if not isinstance(value, Mapping) or not isinstance(value.get("time"), str):
            continue
        claim: JsonObject = {"time": value["time"]}
        if isinstance(value.get("precision"), int):
            claim["precision"] = value["precision"]
        if isinstance(value.get("calendarmodel"), str):
            claim["calendar_model"] = value["calendarmodel"]
        if claim not in claims:
            claims.append(claim)
    return claims


def _linked_claims(
    entity: Mapping[str, Any],
    prop: str,
    related: Mapping[str, Mapping[str, Any]],
) -> list[JsonObject]:
    claims: list[JsonObject] = []
    for qid in _item_ids(entity, prop):
        linked = related.get(qid, {})
        claim: JsonObject = {
            "id": qid,
            "label": _preferred_label(linked, qid),
            "source_url": WIKIDATA_ENTITY_URL.format(qid=qid),
        }
        # Para el lugar de nacimiento se anota tambien su pais actual: la tabla
        # _countries.yaml solo cubre ciudades grandes, y sin esto un artista
        # nacido en Oslo o Lausana se quedaria sin pais pese a estar el dato.
        if prop == "P19":
            iso = _current_country_iso(linked, related)
            if iso:
                claim["country_iso"] = iso
        claims.append(claim)
    return claims


def _current_country_iso(
    place: Mapping[str, Any],
    related: Mapping[str, Mapping[str, Any]],
) -> str | None:
    """Pais VIGENTE de un lugar, via P17 filtrado por codigo ISO (P297).

    Wikidata lista en P17 todos los estados que gobernaron el sitio: Minsk
    declara catorce, del Rus de Kiev a Ucrania. Quedarse con el primero
    publicaria un pais desaparecido, asi que solo cuentan los que tienen ISO
    3166-1 hoy. Si aun asi queda mas de uno, devuelve None: la duda se ve.
    """
    codes: set[str] = set()
    fallback: set[str] = set()
    # Si Wikidata marca un estado como preferred (el actual), solo cuenta ese:
    # Amsterdam declara tambien a Francia (1810-1813), con codigo vigente, y
    # ganaba al NL deprecated de Paises Bajos.
    statements = (place.get("claims") or {}).get("P17") or []
    preferred = [s for s in statements if isinstance(s, Mapping) and s.get("rank") == "preferred"]
    if preferred:
        place = {"claims": {"P17": preferred}}
    for qid in _item_ids(place, "P17"):
        country = related.get(qid)
        if not isinstance(country, Mapping):
            continue
        for value in _statement_values(country, "P297"):
            if isinstance(value, str) and value.strip():
                codes.add(value.strip().upper())
        # Respaldo: Wikidata marca el P297 "NL" de Paises Bajos como
        # deprecated, y descartarlo dejaba sin pais a Haarlem, La Haya y
        # Amsterdam, es decir a todos los pintores neerlandeses. Un codigo
        # deprecated es peor que uno vigente pero mucho mejor que ninguno.
        # Solo se mira si el pais no aporto ningun codigo normal, para no
        # reintroducir la URSS por la puerta de atras.
        if not codes:
            for value in _statement_values(country, "P297", include_deprecated=True):
                if isinstance(value, str) and value.strip():
                    fallback.add(value.strip().upper())
    chosen = codes or fallback
    return next(iter(chosen)) if len(chosen) == 1 else None


def _year_from_claim(claim: Mapping[str, Any]) -> int | None:
    precision = claim.get("precision")
    # Precision 9 = año; valores más precisos también fijan el año.
    if not isinstance(precision, int) or precision < 9:
        return None
    raw = claim.get("time")
    match = _WIKIDATA_TIME_RE.match(raw) if isinstance(raw, str) else None
    if not match:
        return None
    year = int(match.group(2))
    return -year if match.group(1) == "-" else year


def _single_year(claims: Sequence[Mapping[str, Any]]) -> int | None:
    years = {_year_from_claim(claim) for claim in claims}
    years.discard(None)
    return next(iter(years)) if len(years) == 1 else None


def _entity_evidence(
    qid: str,
    entity: Mapping[str, Any],
    source_folds: set[str],
    related: Mapping[str, Mapping[str, Any]],
) -> JsonObject:
    matched_names = []
    matched_folds: set[str] = set()
    for name in entity_names(entity):
        fold = artist_fold(name)
        if fold and fold in source_folds:
            matched_names.append(name)
            matched_folds.add(fold)

    claims = {
        "P569": _time_claims(entity, "P569"),
        "P570": _time_claims(entity, "P570"),
        "P19": _linked_claims(entity, "P19", related),
        "P106": _linked_claims(entity, "P106", related),
    }
    proposal: JsonObject = {
        "display_name": _preferred_label(entity, qid),
        "birth_places": claims["P19"],
        "occupations": claims["P106"],
    }
    birth_year = _single_year(claims["P569"])
    death_year = _single_year(claims["P570"])
    if birth_year is not None:
        proposal["birth_year"] = birth_year
    if death_year is not None:
        proposal["death_year"] = death_year

    return {
        "wikidata_id": qid,
        "source_url": WIKIDATA_ENTITY_URL.format(qid=qid),
        "label": _preferred_label(entity, qid),
        "human_q5": True,
        "matched_names": list(dict.fromkeys(matched_names)),
        "matched_folds": sorted(matched_folds),
        "claims": claims,
        "proposal": proposal,
    }
