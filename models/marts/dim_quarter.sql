select distinct quarter_end,
    extract(year from quarter_end) as calendar_year,
    extract(quarter from quarter_end) as quarter_number,
    cast({{ dbt.dateadd('day', 45, 'quarter_end') }} as date) as filing_due_date
from {{ ref('stg_filings') }}
