{{ config(severity='warn') }}
select accession, line_number, cusip
from {{ ref('stg_holdings') }}
where not ({{ valid_cusip('cusip') }})
