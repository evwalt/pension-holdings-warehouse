# Runbook

Activate `.venv` and run commands from the repository root. Set `PREFECT_HOME="$PWD/.prefect"`, `PREFECT_SERVER_ANALYTICS_ENABLED=false`, and `DBT_SEND_ANONYMOUS_USAGE_STATS=false` for an offline run.

## Rerun

Run `python -m holdings.flow --skip-fetch` against the cache. The loader replaces the filing, its positions, and its quarantine records in one transaction per accession. The build refreshes the downstream models. If a run stops after loading some accessions, rerun it with the same catalog. Run one writer per target. Export again with `python -m bi.export` after a successful build.

For a Snowflake run, use the key-pair environment settings in the README and append `--target snowflake` to both commands. The configured role needs warehouse usage, database usage, schema creation or access to the `RAW` and `WAREHOUSE` schemas, and permission to create and update their relations.

## Backfill

Add the historical accession records and their matching submission files to the catalog directory, and then run the flow with `--skip-fetch --raw-dir /path/to/catalog`. This adds or replaces those accessions in the existing target. Keep both original filings and amendments so that the build can resolve the quarter. Set `DUCKDB_PATH` to an absolute path for an isolated rebuild from a complete catalog.

To refresh from the SEC, supply `SEC_USER_AGENT` and omit `--skip-fetch`. Fetch retries transient failures, downloads files atomically, and merges the current and archived SEC catalogs with cached history. Reconciliation uses the published totals for each individual submission.

## Late filing

The deployment schedule runs just after the 45-calendar-day cutoff each quarter. With a Prefect API configured, register and serve it with `python -m holdings.flow --serve`. Add `--skip-fetch` to serve an offline deployment. The deadline task checks the filing date of the earliest original and reports an overdue missing filing or an original filed after the cutoff. Calendar days are used for the check, including weekends and holidays. Use `--as-of YYYY-MM-DD` to reproduce a past check.

## Failed reconciliation

1. Find the accession in `warehouse.filing_audit`. Read the entry and value deltas, the unit evidence, and the selection status.
2. Inspect matching rows in `raw.quarantine` and compare them with the original submission at the recorded lines. Read the summary and cover for conflicting units, an amendment description, or a report-period discrepancy.
3. If the parser misread a layout, fix it and rerun the affected catalog. Keep published totals and the original periods as evidence. The latest eligible filing can contribute to marts even if the reconciliation model reports a mismatch.
4. If the filing itself appears inconsistent, use the audit fields when reporting the affected quarter. Review any proposed amendment interpretation against the underlying source rows before applying it.

## CI

The workflow uses a pre-provisioned self-hosted runner labeled `holdings-offline`. Set the runner's `HOLDINGS_VENV` to the Python 3.12 environment containing the pinned dependencies. The job runs Ruff when available and pytest against synthetic filings, including a complete DuckDB dbt build. GitHub handles checkout. Verification requires no SEC or Snowflake connection or dependency downloads.
