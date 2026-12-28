-- Rows whose combination of columns has no row in `to` with the same values
-- (a relationships test on several columns at once). `to_columns` names the
-- matching columns of `to` where they are named differently.
{% test keys_exist_in(model, columns, to, to_columns=none) %}
{% set tc = to_columns or columns %}
select m.*
from {{ model }} m
left join {{ to }} t
  on {% for c in columns %}m.{{ c }} = t.{{ tc[loop.index0] }}{% if not loop.last %} and {% endif %}{% endfor %}
where t.{{ tc[0] }} is null
{% endtest %}
