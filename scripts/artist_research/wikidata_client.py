"""Cliente HTTP de Wikidata: User-Agent, reintentos con espera (maxlag, 429, Retry-After) y busqueda/lectura de entidades con cache."""

from __future__ import annotations

import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import (
    Any,
    Callable,
    Iterable,
    Mapping,
    Sequence,
)

from scripts.artist_research.jsonl_store import JsonObject, JsonlResponseCache


WIKIDATA_API = "https://www.wikidata.org/w/api.php"
USER_AGENT = (
    "AuctionHousesApp-ArtistResearchBot/1.0 "
    "(https://github.com/juansegiraldo/AuctionHousesApp; artist research)"
)
MAX_SEARCH_RESULTS_PER_LANGUAGE = 500

# Espera ante maxlag. Wikidata pide reintentar "tras al menos 5 segundos"; se
# aplica un factor sobre el lag declarado porque el servidor sigue retrasado
# justo despues de anunciarlo.
MIN_MAXLAG_WAIT = 5.0
MAXLAG_WAIT_FACTOR = 2.0
_QID_RE = re.compile(r"^Q[1-9]\d*$")
SleepFn = Callable[[float], None]
OpenFn = Callable[..., Any]


class WikidataAPIError(RuntimeError):
    """Respuesta inválida o error no recuperable de la API."""


class TransientWikidataError(WikidataAPIError):
    """Error de Wikidata que sí admite reintento."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


def _retry_after_seconds(exc: urllib.error.HTTPError) -> float | None:
    value = exc.headers.get("Retry-After") if exc.headers else None
    if value and value.strip().isdigit():
        return min(120.0, float(value.strip()))
    return None


def _api_error(payload: Mapping[str, Any]) -> WikidataAPIError | None:
    error = payload.get("error")
    if not isinstance(error, Mapping):
        return None
    code = str(error.get("code") or "unknown")
    message = str(error.get("info") or error.get("message") or "error de API")
    text = f"Wikidata API {code}: {message}"
    if code in {"maxlag", "ratelimited", "readonly", "internal_api_error"}:
        lag = error.get("lag")
        try:
            retry_after = float(lag) if lag is not None else None
        except (TypeError, ValueError):
            retry_after = None
        # El lag declarado es cuanto lleva retrasado el servidor AHORA, no
        # cuanto tardara en recuperarse: esperar justo eso reintenta demasiado
        # pronto y agota los intentos mientras el cluster sigue laggeado. En la
        # corrida real se perdieron asi 24 fichas, entre ellas Picasso,
        # Cruz-Diez y Grete Stern. Se espera con margen sobre el lag.
        if retry_after is not None:
            retry_after = max(MIN_MAXLAG_WAIT, retry_after * MAXLAG_WAIT_FACTOR)
        return TransientWikidataError(text, retry_after=retry_after)
    return WikidataAPIError(text)


def fetch_json_with_retry(
    url: str,
    *,
    timeout: float,
    retries: int,
    backoff: float,
    opener: OpenFn = urllib.request.urlopen,
    sleep_fn: SleepFn = time.sleep,
    user_agent: str = USER_AGENT,
) -> JsonObject:
    """GET JSON con timeout, User-Agent y backoff exponencial.

    ``retries`` es el número de intentos adicionales al primero. Solo se
    reintentan 429/5xx, fallos de transporte, timeouts, JSON truncado y errores
    transitorios declarados por la propia API.
    """

    if timeout <= 0:
        raise ValueError("timeout debe ser mayor que cero")
    if retries < 0:
        raise ValueError("retries no puede ser negativo")
    if backoff < 0:
        raise ValueError("backoff no puede ser negativo")

    for attempt in range(retries + 1):
        retry_after: float | None = None
        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": user_agent, "Accept": "application/json"},
            )
            with opener(request, timeout=timeout) as response:
                body = response.read()
            payload = json.loads(body.decode("utf-8"))
            if not isinstance(payload, dict):
                raise WikidataAPIError("Wikidata devolvió JSON que no es un objeto")
            api_exc = _api_error(payload)
            if api_exc:
                raise api_exc
            return payload
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and not 500 <= exc.code < 600:
                raise WikidataAPIError(f"Wikidata HTTP {exc.code}") from exc
            retry_after = _retry_after_seconds(exc)
            caught: BaseException = exc
        except TransientWikidataError as exc:
            retry_after = exc.retry_after
            caught = exc
        except (
            urllib.error.URLError,
            TimeoutError,
            socket.timeout,
            ConnectionError,
            OSError,
            json.JSONDecodeError,
            UnicodeDecodeError,
        ) as exc:
            caught = exc
        except WikidataAPIError:
            raise

        if attempt >= retries:
            raise WikidataAPIError(
                f"Wikidata falló tras {attempt + 1} intentos: "
                f"{type(caught).__name__}: {caught}"
            ) from caught
        delay = retry_after if retry_after is not None else backoff * (2**attempt)
        sleep_fn(min(120.0, max(0.0, delay)))

    raise AssertionError("bucle de reintentos inalcanzable")


class WikidataClient:
    """Cliente pequeño de la Action API oficial de Wikidata."""

    def __init__(
        self,
        *,
        cache: JsonlResponseCache,
        timeout: float = 20.0,
        retries: int = 3,
        backoff: float = 1.0,
        request_sleep: float = 0.25,
        search_languages: Sequence[str] = ("es", "en"),
        opener: OpenFn = urllib.request.urlopen,
        sleep_fn: SleepFn = time.sleep,
    ):
        if request_sleep < 0:
            raise ValueError("sleep no puede ser negativo")
        self.cache = cache
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.request_sleep = request_sleep
        self.search_languages = tuple(search_languages)
        self.opener = opener
        self.sleep_fn = sleep_fn

    def call(self, **params: Any) -> JsonObject:
        full_params = {
            "format": "json",
            "formatversion": 2,
            # maxlag alto a proposito: esto es lectura por lotes, no una
            # escritura interactiva. Con maxlag=5 el cluster rebotaba las
            # consultas en cuanto se retrasaba unos segundos y se perdieron
            # 135 fichas por ese motivo, entre ellas Picasso y Cruz-Diez.
            # Wikimedia recomienda un valor asi para trabajo no interactivo.
            "maxlag": 20,
            **params,
        }
        query = urllib.parse.urlencode(sorted(full_params.items()), doseq=True)
        url = f"{WIKIDATA_API}?{query}"
        cached = self.cache.get(url)
        if cached is not None:
            return cached
        payload = fetch_json_with_retry(
            url,
            timeout=self.timeout,
            retries=self.retries,
            backoff=self.backoff,
            opener=self.opener,
            sleep_fn=self.sleep_fn,
        )
        self.cache.put(url, payload)
        if self.request_sleep:
            self.sleep_fn(self.request_sleep)
        return payload

    def search(self, name: str) -> list[str]:
        """Busca items en español/inglés; el match exacto se valida después.

        Se consumen las páginas de ``search-continue`` para no declarar un
        match único cuando hay otro homónimo después de los primeros 50. Una
        consulta con más de 500 resultados por idioma se considera demasiado
        amplia y se registra como error, nunca como match inseguro.
        """

        qids: list[str] = []
        seen: set[str] = set()
        for language in self.search_languages:
            offset = 0
            retrieved = 0
            while True:
                params: JsonObject = {
                    "action": "wbsearchentities",
                    "search": name,
                    "language": language,
                    "uselang": language,
                    "type": "item",
                    "limit": 50,
                }
                if offset:
                    params["continue"] = offset
                payload = self.call(**params)
                results = payload.get("search")
                if not isinstance(results, list):
                    raise WikidataAPIError(
                        "wbsearchentities no devolvió una lista search"
                    )
                retrieved += len(results)
                for result in results:
                    qid = result.get("id") if isinstance(result, Mapping) else None
                    if (
                        isinstance(qid, str)
                        and _QID_RE.fullmatch(qid)
                        and qid not in seen
                    ):
                        seen.add(qid)
                        qids.append(qid)

                continuation = payload.get("search-continue")
                if continuation is None:
                    break
                if retrieved >= MAX_SEARCH_RESULTS_PER_LANGUAGE:
                    raise WikidataAPIError(
                        f"Búsqueda demasiado amplia para {name!r} en {language}: "
                        f">={MAX_SEARCH_RESULTS_PER_LANGUAGE} resultados"
                    )
                try:
                    next_offset = int(continuation)
                except (TypeError, ValueError) as exc:
                    raise WikidataAPIError(
                        "wbsearchentities devolvió search-continue inválido"
                    ) from exc
                if next_offset <= offset:
                    raise WikidataAPIError(
                        "wbsearchentities no avanzó su search-continue"
                    )
                offset = next_offset
        return qids

    def get_entities(
        self,
        qids: Iterable[str],
        *,
        props: Sequence[str] = ("labels", "aliases", "claims"),
    ) -> dict[str, JsonObject]:
        """Descarga entidades en lotes de 50, el máximo seguro de la API."""

        unique = sorted({qid for qid in qids if _QID_RE.fullmatch(qid)})
        entities: dict[str, JsonObject] = {}
        for start in range(0, len(unique), 50):
            batch = unique[start : start + 50]
            payload = self.call(
                action="wbgetentities",
                ids="|".join(batch),
                props="|".join(props),
                redirects="yes",
            )
            raw_entities = payload.get("entities")
            if isinstance(raw_entities, Mapping):
                iterator = raw_entities.items()
            elif isinstance(raw_entities, list):
                iterator = (
                    (str(entity.get("id")), entity)
                    for entity in raw_entities
                    if isinstance(entity, Mapping)
                )
            else:
                raise WikidataAPIError("wbgetentities no devolvió entities")
            for qid, entity in iterator:
                if isinstance(entity, dict) and not entity.get("missing"):
                    canonical_id = entity.get("id")
                    key = canonical_id if isinstance(canonical_id, str) else str(qid)
                    entities[key] = entity
                    # La forma v1 usa el QID solicitado como key aunque ``id``
                    # ya sea el destino canónico de un redirect.
                    entities[str(qid)] = entity

            redirects = payload.get("redirects")
            if isinstance(redirects, list):
                for redirect in redirects:
                    if not isinstance(redirect, Mapping):
                        continue
                    old = redirect.get("from")
                    new = redirect.get("to")
                    if isinstance(old, str) and isinstance(new, str) and new in entities:
                        entities[old] = entities[new]
        return entities
