{% macro quarter_end(expression) -%}
cast({{ dbt.dateadd('day', -1, dbt.dateadd('quarter', 1, dbt.date_trunc('quarter', expression))) }} as date)
{%- endmacro %}
