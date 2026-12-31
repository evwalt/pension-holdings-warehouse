{{ config(severity='warn') }}
select accession, line_number, cusip
from {{ ref('stg_holdings') }}
where ({{ valid_cusip('cusip') }})
    and {{ cusip_check_digit('cusip') }} <>
        position({{ cusip_character('cusip', 9) }} in '0123456789') - 1
