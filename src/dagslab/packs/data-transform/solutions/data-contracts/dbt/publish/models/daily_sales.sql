{{ config(materialized='table') }}

-- Grain: one row per day and location. Audited here, then copied to `published`.
select
    t.business_date,
    t.location_id,
    count(distinct t.ticket_id)::integer as tickets,
    sum(l.quantity)::integer as units,
    sum(l.line_total)::numeric(12, 2) as revenue
from {{ ref('stg_tickets') }} as t
join {{ ref('stg_ticket_lines') }} as l using (ticket_id)
where t.status = 'paid'
group by t.business_date, t.location_id
