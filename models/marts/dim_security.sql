with names as (
    select cusip, quarter_end, upper(issuer_name) as issuer_name, title_of_class, count(*) as occurrences
    from {{ ref('effective_holdings') }}
    group by cusip, quarter_end, upper(issuer_name), title_of_class
), chosen as (
    select *, row_number() over (
        partition by cusip, quarter_end
        order by occurrences desc, issuer_name, title_of_class nulls last
    ) as name_rank
    from names
), previous as (
    select *,
        lag(issuer_name) over (partition by cusip order by quarter_end) as previous_issuer,
        lag(title_of_class) over (partition by cusip order by quarter_end) as previous_class
    from chosen
    where name_rank = 1
), changes as (
    select cusip, issuer_name, title_of_class, quarter_end as valid_from_quarter
    from previous
    where previous_issuer is null or issuer_name <> previous_issuer
        or coalesce(title_of_class, '') <> coalesce(previous_class, '')
)
select
    {{ dbt.hash(dbt.concat(['cusip', "'|'", dbt.cast('valid_from_quarter', dbt.type_string())])) }} as security_key,
    cusip, title_of_class, {{ dbt.hash('issuer_name') }} as issuer_key, valid_from_quarter,
    lead(valid_from_quarter) over (partition by cusip order by valid_from_quarter) as valid_to_quarter
from changes
