with totals as (
    select quarter_end, sum(value_usd) as quarter_value_usd
    from {{ ref('fact_holding') }}
    group by quarter_end
), ranked as (
    select *,
        row_number() over (
            partition by quarter_end order by value_usd desc, cusip, put_call
        ) as holding_rank
    from {{ ref('fact_holding') }}
), adjacent as (
    select r.*, {{ quarter_end(dbt.dateadd('quarter', 1, 'r.quarter_end')) }} as next_quarter_end
    from ranked r
), positions as (
    select
        coalesce(current_holding.quarter_end, previous.next_quarter_end) as quarter_end,
        coalesce(current_holding.cusip, previous.cusip) as cusip,
        coalesce(current_holding.put_call, previous.put_call) as put_call,
        coalesce(current_holding.issuer_key, previous.issuer_key) as issuer_key,
        current_holding.holding_rank,
        coalesce(current_holding.value_usd, 0) as value_usd,
        coalesce(previous.value_usd, 0) as previous_value_usd
    from ranked current_holding
    full outer join adjacent previous on current_holding.quarter_end = previous.next_quarter_end
        and current_holding.cusip = previous.cusip and current_holding.put_call = previous.put_call
)
select p.quarter_end, p.cusip, p.put_call, i.issuer_name, p.holding_rank, p.value_usd,
    t.quarter_value_usd, 1.0 * p.value_usd / nullif(t.quarter_value_usd, 0) as position_weight,
    case when prior.quarter_end is not null then p.previous_value_usd end as previous_value_usd,
    case when prior.quarter_end is not null then p.value_usd - p.previous_value_usd end as change_usd,
    case when prior.quarter_end is not null then
        1.0 * (p.value_usd - p.previous_value_usd) / nullif(p.previous_value_usd, 0)
    end as change_pct
from positions p
join totals t on p.quarter_end = t.quarter_end
join {{ ref('dim_issuer') }} i on p.issuer_key = i.issuer_key
left join totals prior on p.quarter_end = {{ quarter_end(dbt.dateadd('quarter', 1, 'prior.quarter_end')) }}
