"""CLI entrypoint to run the BCRA Medallion pipeline locally against SQLite."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .ingestion import DEFAULT_BCRA_API_URL, fetch_bcra_data
from .medallion import (
    build_gold_category_summary,
    build_gold_indicators,
    transform_bronze_to_silver,
)
from .storage import persist_medallion_sqlite


def main() -> None:
    parser = argparse.ArgumentParser(description="Run BCRA Medallion ETL locally")
    parser.add_argument("--api-url", default=DEFAULT_BCRA_API_URL)
    parser.add_argument(
        "--db-path",
        default=str(Path(__file__).resolve().parents[2] / "data" / "bcra_medallion.sqlite"),
    )
    args = parser.parse_args()

    bronze = fetch_bcra_data(args.api_url)
    silver = transform_bronze_to_silver(bronze)
    gold = build_gold_indicators(silver)
    gold_summary = build_gold_category_summary(gold)
    counts = persist_medallion_sqlite(
        args.db_path,
        bronze=bronze,
        silver=silver,
        gold=gold,
        gold_summary=gold_summary,
    )
    print(json.dumps({"db_path": args.db_path, "rows": counts}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
