"""Load one accession per transaction and share target settings with the flow."""

import argparse
import csv
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from holdings.parser import parse

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
DUCKDB_PATH = str(ROOT / "data" / "holdings.duckdb")
ATTEMPTS = 4

TABLES = {
    "filings": """
        accession varchar not null, form varchar not null, filing_date date not null,
        report_date date not null, sec_period date, xml_period date, cover_period date,
        amendment_kind varchar not null, amendment_note varchar, stated_count bigint,
        stated_value decimal(28,8), value_multiplier integer, unit_reason varchar not null,
        median_filed_price decimal(28,8), stated_multiplier integer, stated_unit_reason varchar,
        payload_hash varchar, primary key (accession)
    """,
    "holdings": """
        accession varchar not null, line_number bigint not null, issuer varchar not null,
        title_of_class varchar, cusip varchar not null, value_as_filed decimal(28,8) not null,
        shares decimal(28,8) not null, share_type varchar, put_call varchar, discretion varchar,
        vote_sole varchar, vote_shared varchar, vote_none varchar,
        source_format varchar not null, primary key (accession, line_number)
    """,
    "quarantine": """
        accession varchar not null, line_number bigint not null, raw_text varchar not null,
        reason varchar not null, primary key (accession, line_number)
    """,
}


@contextmanager
def connect(target):
    if target == "duckdb":
        import duckdb

        path = Path(os.environ.get("DUCKDB_PATH", DUCKDB_PATH))
        path.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(path)) as connection:
            yield connection
    elif target == "snowflake":
        import snowflake.connector

        with snowflake.connector.connect(
            account=os.environ["SNOWFLAKE_ACCOUNT"],
            user=os.environ["SNOWFLAKE_USER"],
            private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
            private_key_file_pwd=os.getenv("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"),
            authenticator="SNOWFLAKE_JWT",
            role="HOLDINGS_BUILDER",
            warehouse="HOLDINGS_WH",
            database="PENSION_HOLDINGS",
            autocommit=True,
        ) as connection, connection.cursor() as cursor:
            yield cursor
    else:
        raise ValueError(f"unknown target {target}")


def insert(cursor, target, table, records):
    if not records:
        return
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", suffix=".csv") as stream:
        csv.writer(stream).writerows(records)
        stream.flush()
        if target == "duckdb":
            cursor.execute(
                f"insert into raw.{table} select * from read_csv(?, "
                "header=false, delim=',', all_varchar=true, sample_size=-1, "
                "max_line_size=33554432)", [stream.name]
            )
        else:
            name = Path(stream.name).name
            cursor.execute(f"put 'file://{stream.name}' @raw.%{table} overwrite=true")
            cursor.execute(
                f"copy into raw.{table} from @raw.%{table} files=('{name}.gz') "
                "file_format=(type=csv field_optionally_enclosed_by='\"' "
                "escape_unenclosed_field=none) on_error=abort_statement purge=true"
            )


def load(raw_dir=RAW_DIR, target="duckdb"):
    raw_dir = Path(raw_dir)
    filings = json.loads((raw_dir / "filings.json").read_text())
    accessions = [filing["accessionNumber"] for filing in filings]
    if (not accessions or len(set(accessions)) != len(accessions)
            or any(not re.fullmatch(r"\d{10}-\d{2}-\d{6}", item) for item in accessions)):
        raise ValueError("empty catalog, duplicate accession, or invalid accession")
    if missing := [item for item in accessions if not (raw_dir / f"{item}.txt").is_file()]:
        raise FileNotFoundError(f"Missing submissions: {', '.join(missing)}")
    placeholder = "?" if target == "duckdb" else "%s"
    totals = dict.fromkeys(TABLES, 0)
    with connect(target) as cursor:
        cursor.execute("create schema if not exists raw")
        for table, ddl in TABLES.items():
            cursor.execute(f"create table if not exists raw.{table} ({ddl})")
        for filing in filings:
            accession = filing["accessionNumber"]
            text = (raw_dir / f"{accession}.txt").read_text(encoding="utf-8", errors="replace")
            submission = parse(filing, text)
            data = ([submission.metadata], submission.rows, submission.rejected)
            for attempt in range(1, ATTEMPTS + 1):
                cursor.execute("begin")
                try:
                    for table, records in zip(TABLES, data, strict=True):
                        cursor.execute(f"delete from raw.{table} where accession = {placeholder}", [accession])
                        insert(cursor, target, table, records)
                    cursor.execute("commit")
                    break
                except BaseException as error:
                    cursor.execute("rollback")
                    # A dropped upload is safe to repeat: the filing rolled back whole.
                    if type(error).__name__ != "OperationalError" or attempt == ATTEMPTS:
                        raise
                    time.sleep(5 * attempt)
            for table, records in zip(TABLES, data, strict=True):
                totals[table] += len(records)
    return totals


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--target", choices=("duckdb", "snowflake"), default="duckdb")
    cli.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    args = cli.parse_args()
    print(load(args.raw_dir, args.target))
