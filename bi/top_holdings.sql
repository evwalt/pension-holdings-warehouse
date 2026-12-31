select quarter_end, holding_rank, issuer_name, cusip, put_call, value_usd, position_weight
from warehouse.mart_holding_change
where quarter_end = {{quarter_end}} and holding_rank <= {{top_n}}
order by holding_rank
