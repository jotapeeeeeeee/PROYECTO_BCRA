"""Silver & Gold Medallion transformations and data-quality contracts for BCRA data."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
import math
from typing import Any


NEGATIVE_ALLOWED_KEYWORDS = (
    "variaci",
    "diferencia",
    "saldo",
    "resultado",
)


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned if cleaned else None


def _parse_iso_date(raw_date: Any) -> str | None:
    text = _clean_text(raw_date)
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return None


def _allows_negative_values(variable_name: str | None) -> bool:
    if not variable_name:
        return False
    lowered = variable_name.lower()
    return any(keyword in lowered for keyword in NEGATIVE_ALLOWED_KEYWORDS)


def transform_bronze_to_silver(
    bronze_records: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Clean, type-cast, deterministically deduplicate (keeping latest ingestion_timestamp),
    and evaluate data-quality rules WITHOUT dropping valid 0.0 economic observations.
    """
    dedup_latest: dict[tuple[int, str], tuple[str, dict[str, Any]]] = {}

    for raw in bronze_records:
        raw_id = _clean_text(raw.get("variable_id"))
        if raw_id is None:
            continue
        try:
            variable_id = int(raw_id)
        except ValueError:
            continue

        raw_val = raw.get("value")
        if raw_val is None or isinstance(raw_val, bool):
            continue
        try:
            value = float(raw_val)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value):
            continue

        indicator_date = _parse_iso_date(raw.get("date"))
        if indicator_date is None:
            continue

        variable_name = _clean_text(raw.get("variable_name"))
        unit = _clean_text(raw.get("unit"))
        categoria = _clean_text(raw.get("categoria")) or "Sin categoría"
        periodicidad = _clean_text(raw.get("periodicidad")) or "N/D"
        ingestion_ts = _clean_text(raw.get("ingestion_timestamp")) or ""

        quality_pass = (value >= 0.0) or _allows_negative_values(variable_name)

        silver_row = {
            "variable_id": variable_id,
            "variable_name": variable_name,
            "value": value,
            "unit": unit,
            "date": _clean_text(raw.get("date")),
            "categoria": categoria,
            "periodicidad": periodicidad,
            "indicator_date": indicator_date,
            "data_quality_pass": quality_pass,
        }

        dedup_key = (variable_id, indicator_date)
        existing = dedup_latest.get(dedup_key)
        if existing is None or ingestion_ts >= existing[0]:
            dedup_latest[dedup_key] = (ingestion_ts, silver_row)

    ordered_keys = sorted(dedup_latest.keys())
    return [dedup_latest[k][1] for k in ordered_keys]


def build_gold_indicators(
    silver_records: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Filter quality-verified Silver records matching Lakeview Dashboard contract."""
    return [
        dict(record)
        for record in silver_records
        if record.get("data_quality_pass") is True
    ]


def build_gold_category_summary(
    gold_records: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Aggregate analytical KPIs per (categoria, periodicidad) for Gold reporting."""
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in gold_records:
        key = (
            str(row.get("categoria") or "Sin categoría"),
            str(row.get("periodicidad") or "N/D"),
        )
        buckets.setdefault(key, []).append(row)

    summaries: list[dict[str, Any]] = []
    for (categoria, periodicidad), rows in sorted(buckets.items()):
        values = [float(r["value"]) for r in rows]
        dates = [str(r["indicator_date"]) for r in rows if r.get("indicator_date")]
        summaries.append(
            {
                "categoria": categoria,
                "periodicidad": periodicidad,
                "indicator_count": len(rows),
                "min_value": round(min(values), 6),
                "max_value": round(max(values), 6),
                "avg_value": round(sum(values) / len(values), 6),
                "latest_indicator_date": max(dates) if dates else None,
            }
        )
    return summaries
