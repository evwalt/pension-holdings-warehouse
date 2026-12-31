select quarter_end, count(*) as position_count, max(quarter_value_usd) as quarter_value_usd,
    sum(case when holding_rank <= 10 then position_weight else 0 end) as top_10_weight,
    sum(position_weight * position_weight) as position_hhi
from {{ ref('mart_holding_change') }}
where holding_rank is not null
group by quarter_end
