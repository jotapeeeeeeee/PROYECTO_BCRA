"""Parameterized SQLite persistence for local reproducible Medallion execution."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
import sqlite3
from typing import Any


def persist_medallion_sqlite(
    db_path: str | Path,
    *,
    bronze: Sequence[dict[str, Any]],
    silver: Sequence[dict[str, Any]],
    gold: Sequence[dict[str, Any]],
    gold_summary: Sequence[dict[str, Any]],
) -> dict[str, int]:
    """Write Bronze, Silver, and Gold tables atomically using parameterized SQL statements."""
    raw_target = str(db_path)
    if "\x00" in raw_target or not raw_target.strip():
        raise ValueError("Ruta de base de datos inválida.")

    if raw_target != ":memory:":
        target_path = Path(raw_target).expanduser().resolve()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        connect_target = str(target_path)
    else:
        connect_target = ":memory:"

    with sqlite3.connect(connect_target) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bronze_bcra_indicators (
                variable_id TEXT,
                variable_name TEXT,
                value REAL,
                unit TEXT,
                date TEXT,
                categoria TEXT,
                periodicidad TEXT,
                ingestion_timestamp TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS silver_bcra_indicators (
                variable_id INTEGER NOT NULL,
                variable_name TEXT,
                value REAL NOT NULL,
                unit TEXT,
                date TEXT,
                categoria TEXT,
                periodicidad TEXT,
                indicator_date TEXT NOT NULL,
                data_quality_pass INTEGER NOT NULL,
                PRIMARY KEY (variable_id, indicator_date)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS gold_indicators_variables (
                variable_id INTEGER NOT NULL,
                variable_name TEXT,
                value REAL NOT NULL,
                unit TEXT,
                date TEXT,
                categoria TEXT,
                periodicidad TEXT,
                indicator_date TEXT NOT NULL,
                data_quality_pass INTEGER NOT NULL,
                PRIMARY KEY (variable_id, indicator_date)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS gold_category_summary (
                categoria TEXT NOT NULL,
                periodicidad TEXT NOT NULL,
                indicator_count INTEGER NOT NULL,
                min_value REAL NOT NULL,
                max_value REAL NOT NULL,
                avg_value REAL NOT NULL,
                latest_indicator_date TEXT,
                PRIMARY KEY (categoria, periodicidad)
            )
            """
        )

        conn.executemany(
            """
            INSERT INTO bronze_bcra_indicators (
                variable_id, variable_name, value, unit, date,
                categoria, periodicidad, ingestion_timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r.get("variable_id"),
                    r.get("variable_name"),
                    r.get("value"),
                    r.get("unit"),
                    r.get("date"),
                    r.get("categoria"),
                    r.get("periodicidad"),
                    r.get("ingestion_timestamp"),
                )
                for r in bronze
            ],
        )

        conn.execute("DELETE FROM silver_bcra_indicators")
        conn.executemany(
            """
            INSERT INTO silver_bcra_indicators (
                variable_id, variable_name, value, unit, date,
                categoria, periodicidad, indicator_date, data_quality_pass
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["variable_id"],
                    r["variable_name"],
                    r["value"],
                    r["unit"],
                    r["date"],
                    r["categoria"],
                    r["periodicidad"],
                    r["indicator_date"],
                    1 if r["data_quality_pass"] else 0,
                )
                for r in silver
            ],
        )

        conn.execute("DELETE FROM gold_indicators_variables")
        conn.executemany(
            """
            INSERT INTO gold_indicators_variables (
                variable_id, variable_name, value, unit, date,
                categoria, periodicidad, indicator_date, data_quality_pass
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["variable_id"],
                    r["variable_name"],
                    r["value"],
                    r["unit"],
                    r["date"],
                    r["categoria"],
                    r["periodicidad"],
                    r["indicator_date"],
                    1 if r["data_quality_pass"] else 0,
                )
                for r in gold
            ],
        )

        conn.execute("DELETE FROM gold_category_summary")
        conn.executemany(
            """
            INSERT INTO gold_category_summary (
                categoria, periodicidad, indicator_count,
                min_value, max_value, avg_value, latest_indicator_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["categoria"],
                    r["periodicidad"],
                    r["indicator_count"],
                    r["min_value"],
                    r["max_value"],
                    r["avg_value"],
                    r["latest_indicator_date"],
                )
                for r in gold_summary
            ],
        )

        counts = {
            "bronze": conn.execute("SELECT COUNT(*) FROM bronze_bcra_indicators").fetchone()[0],
            "silver": conn.execute("SELECT COUNT(*) FROM silver_bcra_indicators").fetchone()[0],
            "gold": conn.execute("SELECT COUNT(*) FROM gold_indicators_variables").fetchone()[0],
            "gold_summary": conn.execute("SELECT COUNT(*) FROM gold_category_summary").fetchone()[0],
        }
    return counts
