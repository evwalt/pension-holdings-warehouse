# BI assets

## Metabase

Create SQL questions from the four SQL files in this directory. Set `quarter_end` as a Date variable, and `top_n` as a Number variable with a default of 10. Use a connection that can read the `warehouse` schema. Reconciliation includes the original filing fields, comparisons, and filing selection decisions.

## Power BI

`python -m bi.publish_powerbi` creates or updates the semantic model and a one-page report through the Fabric REST API. Set `POWERBI_WORKSPACE_ID` and `POWERBI_TOKEN` (an access token for the Power BI API), and then refresh the model in the workspace. The report shows reported value and top-10 weight for every quarter, holdings by issuer for the latest quarter, and filings by reconciliation result. Position detail starts at 2021-06-30 to keep the import model small.

To build a model by hand with every quarter, use the exports instead.

Run `python -m bi.export` and import the four fact and dimension CSVs in `bi/export/`. Use text for CUSIP and hash keys, Date for quarter fields, Whole Number for counts, and Decimal Number for amounts and weights. Keep CUSIP as text to preserve leading zeroes.

| Dimension (one) | Fact column (many) |
| --- | --- |
| `dim_quarter[quarter_end]` | `fact_holding[quarter_end]` |
| `dim_security[security_key]` | `fact_holding[security_key]` |
| `dim_issuer[issuer_key]` | `fact_holding[issuer_key]` |

Set the three relationships to single-direction filtering from dimension to fact. A security version belongs to the reported issuer name and class for a range of quarters. Filter by `dim_security[cusip]` to follow the same identifier across versions. Issuer keys represent reported names. An issuer filter can change across a rename.

Add the measures in `measures.dax` individually. Use one quarter at a time for quarter change measures. Use `mart_holding_change.csv` for position entries and exits, and `mart_concentration.csv` for the top-10 weight and position HHI. Both supplemental exports can be used as separate reporting tables. Values are reported market values in USD, and options retain their reported put or call classification.
