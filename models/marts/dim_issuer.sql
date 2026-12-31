select distinct {{ dbt.hash('upper(issuer_name)') }} as issuer_key,
    upper(issuer_name) as issuer_name
from {{ ref('effective_holdings') }}
