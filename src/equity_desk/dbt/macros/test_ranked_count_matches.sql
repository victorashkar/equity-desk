-- Rows whose stored count of ranked companies differs from the number of
-- rows in the same group that have no unranked_reason (the companies the
-- percentile was taken over). Only ranked rows carry a count.
{% test ranked_count_matches(model, column_name, partition_by) %}
select m.*
from {{ model }} m
where m.unranked_reason is null
  and m.{{ column_name }} <> (
      select count(*)
      from {{ model }} o
      where o.unranked_reason is null
        {% for c in partition_by %}and o.{{ c }} = m.{{ c }} {% endfor %}
  )
{% endtest %}
