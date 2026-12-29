{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key=['business_date', 'location_id'],
    on_schema_change='fail'
) }}

-- Grain: one row per day and location. Tickets arrive up to two days late, so every run
-- computes the last three business days again, whole.
select
    business_date,
    location_id,
    count(*)::integer as tickets,
    sum(total)::decimal(12, 2) as revenue,
    '{{ var("as_of") }}'::date as loaded_as_of
from {{ ref('landing_tickets') }}
where status = 'paid'
{% if is_incremental() %}
    and business_date >= '{{ var("as_of") }}'::date - 2
{% endif %}
group by all
