"""Export the marts as CSV files with headers."""

import argparse
import csv
from pathlib import Path

from holdings.warehouse import ROOT, connect

MARTS = {
    "dim_quarter": "quarter_end",
    "dim_issuer": "issuer_key",
    "dim_security": "security_key",
    "fact_holding": "quarter_end, cusip, put_call",
    "mart_holding_change": "quarter_end, cusip, put_call",
    "mart_concentration": "quarter_end",
}


def export(output, target="duckdb"):
    output.mkdir(parents=True, exist_ok=True)
    with connect(target) as cursor:
        for table, ordering in MARTS.items():
            cursor.execute(f"select * from warehouse.{table} order by {ordering}")
            path = output / f"{table}.csv"
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow([column[0].lower() for column in cursor.description])
                while batch := cursor.fetchmany(10_000):
                    writer.writerows(batch)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=ROOT / "bi" / "export")
    cli.add_argument("--target", choices=("duckdb", "snowflake"), default="duckdb")
    args = cli.parse_args()
    export(args.output, args.target)
