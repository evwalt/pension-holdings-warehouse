select
    h.quarter_end, d.security_key, d.issuer_key, h.cusip, h.put_call,
    sum(h.value_usd) as value_usd,
    sum(case when h.share_type = 'SH' then h.shares end) as shares,
    sum(case when h.share_type = 'PRN' then h.shares end) as principal_amount,
    count(*) as source_rows, count(distinct h.accession) as source_filings
from {{ ref('effective_holdings') }} h
join {{ ref('dim_security') }} d on h.cusip = d.cusip
    and h.quarter_end >= d.valid_from_quarter
    and (h.quarter_end < d.valid_to_quarter or d.valid_to_quarter is null)
group by h.quarter_end, d.security_key, d.issuer_key, h.cusip, h.put_call
