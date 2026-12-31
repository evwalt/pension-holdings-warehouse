with cross_quarter as (
    select f.accession, min(previous.accession) as duplicate_prior_accession
    from {{ ref('filing_reconciliation') }} f
    join {{ ref('stg_filings') }} previous
        on f.payload_hash = previous.payload_hash and f.quarter_end <> previous.quarter_end
        and (previous.filing_date < f.filing_date
            or (previous.filing_date = f.filing_date and previous.accession < f.accession))
    group by f.accession
), flagged as (
    select f.*, d.duplicate_prior_accession,
        (coalesce(f.sec_period <> f.report_date, false)
            or coalesce(f.xml_period <> f.report_date, false)
            or coalesce(f.cover_period <> f.report_date, false)) as period_conflict,
        f.report_date <> f.quarter_end as report_date_off_quarter_end,
        f.filing_date > {{ dbt.dateadd('day', 45, 'f.quarter_end') }} as filed_after_45_days,
        case
            when f.accession = '0001140361-10-000198' then 'addition'
            when f.accession = '0000919079-06-000025' then 'restatement'
            else f.amendment_kind
        end as applied_kind,
        case
            when f.accession = '0001140361-10-000198'
                then 'Cover says restatement, but the 27 rows supplement the 4072-row original'
            when f.accession = '0000919079-06-000025'
                then 'Cover says addition, but the 9784 rows substantially overlap the preceding 8450-row amendment'
            else f.amendment_note
        end as amendment_decision
    from {{ ref('filing_reconciliation') }} f
    left join cross_quarter d on f.accession = d.accession
)
select *, case
    when duplicate_prior_accession is not null then 'cross_quarter_duplicate'
    when parsed_count = 0 then 'missing_holdings'
    when applied_kind = 'unknown' then 'unknown_amendment_type'
    else 'eligible'
end as selection_status
from flagged
