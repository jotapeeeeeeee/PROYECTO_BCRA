from __future__ import annotations

import json
import math
from pathlib import Path
import sqlite3
import pytest

from src.bcra_pipeline import (
    build_gold_category_summary,
    build_gold_indicators,
    fetch_bcra_data,
    parse_bcra_payload,
    persist_medallion_sqlite,
    transform_bronze_to_silver,
    validate_bcra_url,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_security_ssrf_and_protocol_downgrade_blocked():
    for unsafe_url in (
        "http://api.bcra.gob.ar/estadisticas/v4.0/monetarias",
        "https://evil.example/estadisticas/v4.0/monetarias",
        "https://api.bcra.gob.ar.evil.example/v4",
        "file:///etc/passwd",
        "https://169.254.169.254/latest/meta-data/",
    ):
        with pytest.raises(ValueError, match=r"HTTPS|Host no autorizado"):
            validate_bcra_url(unsafe_url)

    assert (
        validate_bcra_url("https://api.bcra.gob.ar/estadisticas/v4.0/monetarias")
        == "https://api.bcra.gob.ar/estadisticas/v4.0/monetarias"
    )


def test_security_fetch_rejects_invalid_timeout():
    with pytest.raises(ValueError, match="timeout"):
        fetch_bcra_data(timeout=0)
    with pytest.raises(ValueError, match="timeout"):
        fetch_bcra_data(timeout=999)


def test_security_sqlite_injection_and_null_byte_path_blocked(tmp_path):
    with pytest.raises(ValueError, match="inválida"):
        persist_medallion_sqlite("bad\x00.db", bronze=[], silver=[], gold=[], gold_summary=[])

    # SQL injection payload inside API text field must be stored safely as literal data
    malicious_payload = {
        "results": [
            {
                "idVariable": 1,
                "descripcion": "Reservas'); DROP TABLE gold_indicators_variables; --",
                "ultValorInformado": 29500.5,
                "unidadExpresion": "Millones USD",
                "ultFechaInformada": "2026-12-29",
                "categoria": "Principales Variables",
                "periodicidad": "D",
            }
        ]
    }
    bronze = parse_bcra_payload(malicious_payload, ingested_at="2026-12-30T10:00:00+00:00")
    silver = transform_bronze_to_silver(bronze)
    gold = build_gold_indicators(silver)
    summary = build_gold_category_summary(gold)

    db_file = tmp_path / "bcra.sqlite"
    counts = persist_medallion_sqlite(
        db_file, bronze=bronze, silver=silver, gold=gold, gold_summary=summary
    )
    assert counts == {"bronze": 1, "silver": 1, "gold": 1, "gold_summary": 1}

    with sqlite3.connect(db_file) as conn:
        stored_name = conn.execute(
            "SELECT variable_name FROM gold_indicators_variables WHERE variable_id = 1"
        ).fetchone()[0]
    assert "DROP TABLE" in stored_name


def test_silver_preserves_valid_zero_variations_and_deduplicates_latest():
    bronze_rows = [
        # Valid 0.0% daily variation (previously dropped by value != 0 bug!)
        {
            "variable_id": "27",
            "variable_name": "Variación mensual IPC",
            "value": 0.0,
            "unit": "%",
            "date": "2026-11-30",
            "categoria": "Inflación",
            "periodicidad": "M",
            "ingestion_timestamp": "2026-12-30T08:00:00+00:00",
        },
        # Duplicate (variable_id=4, date=2026-12-29): older vs newer snapshot
        {
            "variable_id": "4",
            "variable_name": "Tipo de Cambio Minorista",
            "value": 1050.0,
            "unit": "ARS/USD",
            "date": "2026-12-29",
            "categoria": "Divisas",
            "periodicidad": "D",
            "ingestion_timestamp": "2026-12-29T12:00:00+00:00",
        },
        {
            "variable_id": "4",
            "variable_name": "Tipo de Cambio Minorista",
            "value": 1055.5,
            "unit": "ARS/USD",
            "date": "2026-12-29",
            "categoria": "Divisas",
            "periodicidad": "D",
            "ingestion_timestamp": "2026-12-29T18:00:00+00:00",
        },
        # Negative variation is valid; negative exchange rate fails quality check
        {
            "variable_id": "28",
            "variable_name": "variación diaria reservas",
            "value": -12.4,
            "unit": "%",
            "date": "2026-12-29",
            "categoria": "Reservas",
            "periodicidad": "D",
            "ingestion_timestamp": "2026-12-29T18:00:00+00:00",
        },
        {
            "variable_id": "5",
            "variable_name": "Tipo de Cambio Mayorista",
            "value": -999.0,
            "unit": "ARS/USD",
            "date": "2026-12-29",
            "categoria": "Divisas",
            "periodicidad": "D",
            "ingestion_timestamp": "2026-12-29T18:00:00+00:00",
        },
        # Invalid records (NaN, bad date, bad id) rejected cleanly
        {
            "variable_id": "bad",
            "variable_name": "Invalido",
            "value": 10.0,
            "unit": "%",
            "date": "2026-12-29",
            "categoria": "X",
            "periodicidad": "D",
            "ingestion_timestamp": "2026-12-29T18:00:00+00:00",
        },
        {
            "variable_id": "99",
            "variable_name": "NaN row",
            "value": math.nan,
            "unit": "%",
            "date": "2026-12-29",
            "categoria": "X",
            "periodicidad": "D",
            "ingestion_timestamp": "2026-12-29T18:00:00+00:00",
        },
    ]

    silver = transform_bronze_to_silver(bronze_rows)
    by_id = {row["variable_id"]: row for row in silver}

    assert set(by_id) == {4, 5, 27, 28}
    assert by_id[27]["value"] == 0.0
    assert by_id[27]["data_quality_pass"] is True
    assert by_id[4]["value"] == 1055.5  # Latest snapshot kept deterministically
    assert by_id[28]["data_quality_pass"] is True  # Case-insensitive 'variación'
    assert by_id[5]["data_quality_pass"] is False  # Negative FX rate flagged

    gold = build_gold_indicators(silver)
    assert {r["variable_id"] for r in gold} == {4, 27, 28}

    summary = build_gold_category_summary(gold)
    assert len(summary) == 3


def test_gold_schema_matches_lakeview_dashboard_contract():
    dash_path = PROJECT_ROOT / "Proyecto BCRA.lvdash.json"
    dash = json.loads(dash_path.read_text(encoding="utf-8"))
    expected_dims = {
        dim["name"] for dim in dash["datasets"][0]["config"]["dimensions"]
    }

    bronze = parse_bcra_payload(
        {
            "results": [
                {
                    "idVariable": 1,
                    "descripcion": "Reservas Internacionales",
                    "ultValorInformado": 30000.0,
                    "unidadExpresion": "Millones USD",
                    "ultFechaInformada": "2026-12-29",
                    "categoria": "Principales Variables",
                    "periodicidad": "D",
                }
            ]
        }
    )
    gold = build_gold_indicators(transform_bronze_to_silver(bronze))
    assert len(gold) == 1
    assert expected_dims.issubset(gold[0].keys())
