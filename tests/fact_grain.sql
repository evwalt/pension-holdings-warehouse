select quarter_end, cusip, put_call
from {{ ref('fact_holding') }}
group by quarter_end, cusip, put_call
having count(*) <> 1
