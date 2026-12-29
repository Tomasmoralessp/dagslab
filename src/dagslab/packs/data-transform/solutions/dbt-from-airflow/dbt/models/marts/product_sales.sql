-- Grain: one row per day and product with paid sales.
select
    t.business_date,
    l.product_id,
    sum(l.quantity)::integer as quantity,
    sum(l.line_total)::numeric(12, 2) as revenue
from {{ ref('stg_ticket_lines') }} as l
join {{ ref('stg_tickets') }} as t using (ticket_id)
where t.status = 'paid'
group by t.business_date, l.product_id
