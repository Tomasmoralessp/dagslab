-- Grain: one row per day and location with paid tickets.
select
    business_date,
    location_id,
    count(*)::integer as tickets,
    sum(total)::numeric(12, 2) as revenue
from {{ ref('stg_tickets') }}
where status = 'paid'
group by business_date, location_id
