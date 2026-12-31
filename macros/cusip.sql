{% macro cusip_character(expression, index) -%}
substr({{ expression }}, {{ index }}, 1)
{%- endmacro %}

{% macro valid_cusip(expression) %}
    length({{ expression }}) = 9
    {% for i in range(1, 9) %}
        and position({{ cusip_character(expression, i) }} in '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ*@#') > 0
    {% endfor %}
        and position({{ cusip_character(expression, 9) }} in '0123456789') > 0
{% endmacro %}

{% macro cusip_check_digit(expression) %}
    {% set digits = [] %}
    {% for i in range(1, 9) %}
        {% set value = '(position(' ~ cusip_character(expression, i)
            ~ " in '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ*@#') - 1) * " ~ (2 if i % 2 == 0 else 1) %}
        {% do digits.append('(floor((' ~ value ~ ') / 10.0) + mod(' ~ value ~ ', 10))') %}
    {% endfor %}
    mod(10 - mod({{ digits | join(' + ') }}, 10), 10)
{% endmacro %}
