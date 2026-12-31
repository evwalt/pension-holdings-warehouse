with source_totals as (
    select quarter_end, count(*) as n, sum(value_usd) as usd
    from {{ ref('effective_holdings') }}
    group by quarter_end
), fact_totals as (
    select quarter_end, sum(source_rows) as n, sum(value_usd) as usd
    from {{ ref('fact_holding') }}
    group by quarter_end
)
select coalesce(s.quarter_end, f.quarter_end) as quarter_end
from source_totals s
full outer join fact_totals f on s.quarter_end = f.quarter_end
where s.n is distinct from f.n or s.usd is distinct from f.usd
