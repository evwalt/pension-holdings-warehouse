select *, {{ quarter_end('report_date') }} as quarter_end
from {{ source('raw', 'filings') }}
