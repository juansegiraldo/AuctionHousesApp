"""Diario JSONL de la investigacion y cache HTTP en disco: solo de anadido, para reanudar sin repetir consultas."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping


JsonObject = dict[str, Any]


def utc_now() -> str:
    """Timestamp UTC estable y legible para los diarios JSONL."""

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def _json_line(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def iter_jsonl(path: Path, *, tolerate_bad_lines: bool = False) -> Iterator[JsonObject]:
    """Lee objetos JSONL; el input es estricto y los diarios reanudables no.

    Una interrupción durante un append puede dejar una última línea truncada.
    Para caché/salida se avisa y se ignora; para la dimensión de entrada se
    levanta un error con número de línea para no investigar datos corruptos.

    Se lee en BINARIO y se decodifica línea a línea a propósito: abriendo el
    fichero en modo texto, un byte inválido lanza UnicodeDecodeError al iterar,
    es decir *antes* de entrar en el try, y ni siquiera tolerate_bad_lines lo
    atrapaba. Un proceso interrumpido a mitad de escritura dejó así una caché
    de 17.511 líneas inservible por UNA línea rota.
    """

    with path.open("rb") as handle:
        for line_number, raw_bytes in enumerate(handle, start=1):
            if not raw_bytes.strip():
                continue
            try:
                text = raw_bytes.decode("utf-8").strip()
                if not text:
                    continue
                value = json.loads(text)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                if tolerate_bad_lines:
                    print(
                        f"Aviso: se ignora JSONL inválido en {path}:{line_number}: {exc}",
                        file=sys.stderr,
                    )
                    continue
                raise ValueError(f"JSONL inválido en {path}:{line_number}: {exc}") from exc
            if not isinstance(value, dict):
                if tolerate_bad_lines:
                    print(
                        f"Aviso: se ignora valor no-objeto en {path}:{line_number}",
                        file=sys.stderr,
                    )
                    continue
                raise ValueError(
                    f"Se esperaba un objeto JSON en {path}:{line_number}"
                )
            yield value


def append_jsonl(path: Path, value: Mapping[str, Any]) -> None:
    """Añade y fuerza a disco un registro completo de reanudación."""

    path.parent.mkdir(parents=True, exist_ok=True)
    needs_separator = False
    if path.exists() and path.stat().st_size:
        with path.open("rb") as existing:
            existing.seek(-1, 2)
            needs_separator = existing.read(1) not in {b"\n", b"\r"}
    # El registro y su salto de linea van en UN SOLO write. Con dos writes, dos
    # procesos escribiendo el mismo diario a la vez se cuelan entre ambos y
    # parten los registros: la corrida solapada del 2026-08-18 dejo 71 lineas
    # cortadas a media URL. Un unico write no da atomicidad formal, pero a este
    # tamanio de linea el entrelazado deja de ocurrir en la practica.
    payload = _json_line(value) + "\n"
    if needs_separator:
        # Si una interrupcion dejo la ultima linea a medias, no se pega el
        # siguiente objeto a ella: la linea rota se podra ignorar al reanudar.
        payload = "\n" + payload
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)
        handle.flush()


class JsonlResponseCache:
    """Caché append-only de respuestas API, indexada por URL canónica."""

    def __init__(self, path: Path | None):
        self.path = path
        self._responses: dict[str, JsonObject] = {}
        if path is not None and path.exists():
            for row in iter_jsonl(path, tolerate_bad_lines=True):
                key = row.get("cache_key")
                response = row.get("response")
                if isinstance(key, str) and isinstance(response, dict):
                    self._responses[key] = response

    @staticmethod
    def key_for(url: str) -> str:
        return hashlib.sha256(url.encode("utf-8")).hexdigest()

    def get(self, url: str) -> JsonObject | None:
        return self._responses.get(self.key_for(url))

    def put(self, url: str, response: JsonObject) -> None:
        key = self.key_for(url)
        self._responses[key] = response
        if self.path is not None:
            append_jsonl(
                self.path,
                {
                    "cache_key": key,
                    "fetched_at": utc_now(),
                    "request_url": url,
                    "response": response,
                },
            )
