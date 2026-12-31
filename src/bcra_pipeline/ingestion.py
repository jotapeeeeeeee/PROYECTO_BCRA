"""Hardened BCRA REST API v4.0 ingestion client (Bronze layer)."""

from __future__ import annotations

from datetime import UTC, datetime
import json
import ssl
from typing import Any
import urllib.parse
import urllib.request


DEFAULT_BCRA_API_URL = "https://api.bcra.gob.ar/estadisticas/v4.0/monetarias"
ALLOWED_BCRA_HOSTS = frozenset({"api.bcra.gob.ar"})
MAX_API_RESPONSE_BYTES = 5 * 1024 * 1024


def validate_bcra_url(url: str) -> str:
    """Enforce HTTPS and strict host allowlist to prevent SSRF and downgrade attacks."""
    cleaned = url.strip()
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError(f"Se requiere esquema HTTPS para la API del BCRA: {url!r}")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_BCRA_HOSTS:
        raise ValueError(f"Host no autorizado para ingesta BCRA: {host!r}")
    return cleaned


def parse_bcra_payload(
    payload: dict[str, Any],
    *,
    ingested_at: str | None = None,
) -> list[dict[str, Any]]:
    """Transform raw BCRA API JSON payload into standardized Bronze records."""
    if not isinstance(payload, dict):
        raise ValueError("La respuesta de la API del BCRA debe ser un objeto JSON.")
    results = payload.get("results")
    if results is None:
        return []
    if not isinstance(results, list):
        raise ValueError("El campo 'results' de la API del BCRA debe ser una lista.")

    ts = ingested_at or datetime.now(UTC).isoformat()
    return [
        {
            "variable_id": (
                str(item["idVariable"]).strip()
                if item.get("idVariable") is not None
                else None
            ),
            "variable_name": item.get("descripcion"),
            "value": item.get("ultValorInformado"),
            "unit": item.get("unidadExpresion"),
            "date": item.get("ultFechaInformada"),
            "categoria": item.get("categoria"),
            "periodicidad": item.get("periodicidad"),
            "ingestion_timestamp": ts,
        }
        for item in results
        if isinstance(item, dict)
    ]


def fetch_bcra_data(
    api_url: str = DEFAULT_BCRA_API_URL,
    *,
    timeout: int = 30,
    max_bytes: int = MAX_API_RESPONSE_BYTES,
) -> list[dict[str, Any]]:
    """Fetch monetary statistics from the official BCRA API over verified TLS."""
    if timeout <= 0 or timeout > 120:
        raise ValueError("timeout debe estar entre 1 y 120 segundos.")
    safe_url = validate_bcra_url(api_url)
    tls_context = ssl.create_default_context()
    req = urllib.request.Request(  # noqa: S310  # nosec B310
        safe_url,
        headers={"Accept": "application/json", "User-Agent": "bcra-medallion-pipeline/1.1"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout, context=tls_context) as resp:  # noqa: S310  # nosec B310
        raw_bytes = resp.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"La respuesta del BCRA excede el límite seguro ({max_bytes} bytes).")

    payload = json.loads(raw_bytes.decode("utf-8"))
    return parse_bcra_payload(payload)
