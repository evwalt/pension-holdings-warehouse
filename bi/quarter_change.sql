select quarter_end, issuer_name, cusip, put_call, previous_value_usd, value_usd, change_usd, change_pct
from warehouse.mart_holding_change
where quarter_end = {{quarter_end}} and change_usd is not null
order by abs(change_usd) desc, cusip, put_call
