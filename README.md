# Pension holdings warehouse

This warehouse tracks quarterly Form 13F positions reported by a large public pension fund. It reads SEC submissions, keeps the original position rows, and shows how reported holdings, concentration, and individual positions changed from quarter to quarter.

![Power BI report with the latest reported value, the change from the prior quarter, value and top-10 weight by quarter since 1999, holdings by issuer, and filings by reconciliation result](docs/power-bi-report.png)

*The Power BI report, built from the warehouse. The [model, measures, and publishing script](bi/README.md) are in `bi/`.*

```mermaid
flowchart LR
    A[SEC catalog and submissions] --> B[Python loader]
    B --> C[Raw filings and positions]
    B --> D[Quarantined lines]
    C --> E[dbt staging]
    E --> F[Filing reconciliation and selection]
    D --> F
    F --> G[Effective position rows]
    G --> H[Holding fact and dimensions]
    H --> I[Top holdings, concentration, and quarter change]
    H --> J[Power BI CSVs]
    I --> J
    I --> K[Metabase SQL]
    F --> K
```

## Quick start

Requires Python 3.12. Run from the repository root. Place `filings.json` and the accession-named SEC submission files in `data/raw/`. The catalog is an array with `form`, `filingDate`, `reportDate`, and `accessionNumber` for each submission.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export PREFECT_HOME="$PWD/.prefect"
export PREFECT_SERVER_ANALYTICS_ENABLED=false
export DBT_SEND_ANONYMOUS_USAGE_STATS=false
python -m holdings.flow --skip-fetch
python -m bi.export
python -m pytest -q
```

The flow can use a local Prefect server and writes to `data/holdings.duckdb` by default. The exports go to `bi/export/`. To fetch or refresh the raw data online, set `SEC_USER_AGENT` to a contact string such as `<organization and contact>`, and then omit `--skip-fetch`.

For Snowflake, set `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, and `SNOWFLAKE_PRIVATE_KEY_PATH`. Set `SNOWFLAKE_PRIVATE_KEY_PASSPHRASE` if the PEM key is encrypted. Use `--target snowflake` with the flow, loader, and export commands. The profile uses role `HOLDINGS_BUILDER`, warehouse `HOLDINGS_WH`, and database `PENSION_HOLDINGS`.

## Model

- `raw.filings` stores submission dates, the amendment declaration, stated totals, and unit evidence. `raw.holdings` stores every parsed source row with its accession and submission line number. `raw.quarantine` stores rejected text with a reason.
- The operational models compare each filing with its stated totals and record filing-selection decisions. A restatement replaces the earlier base and its additions. Subsequent additions contribute their source rows. The two corpus-specific amendment interpretations and the cross-quarter duplicates are visible in `filing_audit`. Dates from the catalog, SEC header, and cover are retained separately. The calendar quarter is derived from the catalog date, and off-quarter dates are flagged.
- `fact_holding` has one row per quarter, CUSIP, and put/call classification. Values are in USD. Share counts and principal amounts have separate fields. `dim_security` records changes in the observed issuer name and class for a CUSIP. The validity interval includes its start and excludes its end. The most frequent name and class pair in a quarter supplies the label, with a deterministic tie-break. `dim_issuer` keys reported names, and `dim_quarter` carries the filing deadline.
- `mart_holding_change` ranks positions, calculates weights, and compares adjacent observed quarters by CUSIP and put/call. It includes entries and exits. `mart_concentration` reports the top-10 weight and the sum of squared weights. See [BI assets](bi/README.md) for the Metabase questions and Power BI model.

## Data quality

The DuckDB run loaded **147 submissions** covering **111 quarters**. **145** contained holdings, with **559,046 position rows** and **41 quarantined lines** across 10 filings. XML first appeared on 2013-08-07. The effective filing set retained 389,681 source rows, which produced 337,437 fact rows. Of those fact rows, 25,353 aggregate multiple source rows. On 2026-12-31, the full Prefect flow also ran against Snowflake. It loaded all 147 submissions, dbt finished with no errors, and the row counts, reconciliation results, and raw totals matched the DuckDB run.

**127 filings reconciled** (64 exact and 63 within tolerance). **20 did not** (15 count mismatches, one value mismatch, one count and value mismatch, two empty originals, and one missing stated totals). Some text filings contain redacted numeric fields. The 2024-08-14 filing states zero entries and contains 1,167 positions with a matching value total. The 2008-04-28 filing has 4,782 parsed rows against a stated 4,282, with its value within tolerance.

Reconciliation reports both the as-filed and USD deltas. It requires an exact entry count and exact XML totals. For text, the USD tolerance is half the row unit per parsed row plus half the summary unit. This allows for totals and positions rounded separately. In the 2006-11-01 amendment, the rows are in thousands and the summary is in dollars. The 2009-07-29 original shows the reverse. The median implied share price, header labels, and comparison with the stated total are recorded as evidence. Two dbt warnings recorded 10 CUSIP format failures and two check-digit failures.

The 2006-08-28 original repeats the 2006-01-31 positions and gives the older date on its cover. One of the 2015-08-17 amendments repeats all 3,813 positions from 2014 Q4 while reporting 2015 Q1. Both are flagged and excluded from effective selection. The other two 2015-08-17 amendments closely match filings from their stated quarters. The 2010-01-04 amendment is marked as a restatement on the cover and contains 27 CUSIPs absent from the 4,072-row original. It is applied as an addition. The 2006-11-02 amendment is marked as an addition and contains all 8,450 earlier CUSIP-and-share pairs. It is applied as a restatement.

## Limits

Form 13F covers reportable U.S.-listed securities and represents only part of the fund's portfolio. Quarterly position changes can reflect prices, trades, amendments, and coverage changes. Reported identifiers and issuer names can contain errors. The project is independent and has no affiliation with the filer or the SEC.

See the [runbook](docs/runbook.md) for reruns, backfills, and investigations.
