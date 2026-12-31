select
    h.*, f.quarter_end, f.reconciliation_status,
    h.value_as_filed * f.value_multiplier as value_usd
from {{ ref('stg_holdings') }} h
join {{ ref('effective_filings') }} f on h.accession = f.accession
