-- Rows whose combination of columns has no row in `to` with the same values
-- (a relationships test on several columns at once).
{% test keys_exist_in(model, columns, to) %}
select m.*
from {{ model }} m
left join {{ to }} t
  on {% for c in columns %}m.{{ c }} = t.{{ c }}{% if not loop.last %} and {% endif %}{% endfor %}
where t.{{ columns[0] }} is null
{% endtest %}
