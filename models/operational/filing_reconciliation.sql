with positions as (
    select accession, count(*) as parsed_count, sum(value_as_filed) as parsed_value,
        min(source_format) as source_format
    from {{ ref('stg_holdings') }}
    group by accession
), rejects as (
    select accession, count(*) as quarantined_count
    from {{ source('raw', 'quarantine') }}
    group by accession
), totals as (
    select f.*, p.source_format,
        coalesce(p.parsed_count, 0) as parsed_count,
        coalesce(p.parsed_value, 0) as parsed_value_as_filed,
        coalesce(r.quarantined_count, 0) as quarantined_count,
        coalesce(p.parsed_count, 0) - f.stated_count as entry_delta,
        coalesce(p.parsed_value, 0) - f.stated_value as value_delta_as_filed,
        coalesce(p.parsed_value, 0) * f.value_multiplier as parsed_usd,
        f.stated_value * f.stated_multiplier as stated_usd,
        case when p.source_format = 'xml' then 0
            else (coalesce(p.parsed_count, 0) * f.value_multiplier + f.stated_multiplier) * 0.5
        end as tolerance_usd
    from {{ ref('stg_filings') }} f
    left join positions p on f.accession = p.accession
    left join rejects r on f.accession = r.accession
)
select *, parsed_usd - stated_usd as value_delta_usd,
    case
        when parsed_count = 0 then 'missing_holdings'
        when stated_count is null or stated_value is null then 'missing_stated_totals'
        when entry_delta <> 0 and abs(parsed_usd - stated_usd) > tolerance_usd then 'count_and_value_mismatch'
        when entry_delta <> 0 then 'count_mismatch'
        when abs(parsed_usd - stated_usd) > tolerance_usd then 'value_mismatch'
        when quarantined_count > 0 then 'quarantined_lines'
        when parsed_usd = stated_usd then 'exact'
        else 'within_tolerance'
    end as reconciliation_status
from totals
