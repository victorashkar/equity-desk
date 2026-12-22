-- Put models in the schema named in dbt_project.yml (staging, mart) instead of
-- dbt's default "<target schema>_<custom schema>", so dbt writes the same tables
-- the Python build writes and the app reads.
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
