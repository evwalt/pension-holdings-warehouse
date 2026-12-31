with ordered as (
    select *, row_number() over (
        partition by quarter_end order by filing_date, accession
    ) as filing_order
    from {{ ref('filing_audit') }}
    where selection_status = 'eligible'
), anchored as (
    select *, max(case when applied_kind in ('original', 'restatement') then filing_order end)
        over (partition by quarter_end) as anchor_order
    from ordered
)
select accession, quarter_end, applied_kind, value_multiplier, reconciliation_status
from anchored
where filing_order >= anchor_order
