"""Run or serve the quarterly holdings refresh with Prefect."""

import argparse
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from prefect import flow, get_run_logger, task
from prefect.schedules import Cron

from holdings.warehouse import DUCKDB_PATH, RAW_DIR, ROOT, connect, load
from scripts.fetch import fetch

QUARTERLY_SCHEDULES = [
    Cron("0 12 15 2,8,11 *", timezone="UTC"),
    Cron("0 12 16 5 *", timezone="UTC"),
]


def previous_quarter(as_of):
    return date(as_of.year, 1 + 3 * ((as_of.month - 1) // 3), 1) - timedelta(days=1)


def filing_deadline(as_of, first_filed):
    first_filed = {quarter: filed for quarter, filed in first_filed.items() if filed <= as_of}
    quarter = previous_quarter(as_of)
    due = quarter + timedelta(days=45)
    if as_of <= due and quarter not in first_filed:
        quarter = previous_quarter(quarter)
        due = quarter + timedelta(days=45)
    filed = first_filed.get(quarter)
    if filed:
        return quarter, due, "filed_late" if filed > due else "on_time"
    return quarter, due, "overdue" if as_of > due else "pending"


fetch_task = task(fetch, name="fetch-sec", retries=3, retry_delay_seconds=15)
load_task = task(load, name="load-raw")


@task
def dbt_build(target):
    executable = Path(sys.executable).with_name("dbt")
    env = dict(os.environ)
    env.setdefault("DUCKDB_PATH", DUCKDB_PATH)
    env["DBT_SEND_ANONYMOUS_USAGE_STATS"] = "false"
    subprocess.run(
        [str(executable), "build", "--profiles-dir", ".", "--target", target],
        cwd=ROOT, env=env, check=True,
    )


@task
def reconcile(target, as_of=None):
    as_of = date.fromisoformat(as_of) if as_of else date.today()
    with connect(target) as cursor:
        statuses = cursor.execute("""
            select reconciliation_status, count(*)
            from warehouse.filing_reconciliation group by reconciliation_status
            order by reconciliation_status
        """).fetchall()
        originals = cursor.execute("""
            select quarter_end, min(filing_date) from warehouse.stg_filings
            where form = '13F-HR' group by quarter_end
        """).fetchall()
    logger = get_run_logger()
    for status, count in statuses:
        log = logger.info if status in ("exact", "within_tolerance") else logger.warning
        log("%s: %d filings", status, count)
    quarter, due, status = filing_deadline(as_of, dict(originals))
    log = logger.warning if status in ("overdue", "filed_late") else logger.info
    log("Quarter %s, due %s: %s", quarter, due, status)
    return {"reconciliation": dict(statuses), "deadline_status": status}


@flow(name="pension-holdings")
def refresh(target="duckdb", raw_dir=str(RAW_DIR), skip_fetch=False, as_of=None):
    if not skip_fetch:
        fetch_task(raw_dir)
    totals = load_task(raw_dir, target)
    get_run_logger().info("Loaded %s", totals)
    dbt_build(target)
    return reconcile(target, as_of)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--target", choices=("duckdb", "snowflake"), default="duckdb")
    cli.add_argument("--raw-dir", default=str(RAW_DIR))
    cli.add_argument("--skip-fetch", action="store_true")
    cli.add_argument("--as-of", help="Override the deadline check date (YYYY-MM-DD)")
    cli.add_argument("--serve", action="store_true")
    args = vars(cli.parse_args())
    if args.pop("serve"):
        refresh.serve(name="quarterly", schedules=QUARTERLY_SCHEDULES, parameters=args, global_limit=1)
    else:
        refresh(**args)
