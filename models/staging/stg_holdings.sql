select
    accession, line_number, trim(issuer) as issuer_name, title_of_class, cusip,
    value_as_filed, shares, share_type, coalesce(put_call, 'NONE') as put_call,
    discretion, vote_sole, vote_shared, vote_none, source_format
from {{ source('raw', 'holdings') }}
