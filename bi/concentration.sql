select quarter_end, position_count, quarter_value_usd, top_10_weight, position_hhi
from warehouse.mart_concentration
order by quarter_end
