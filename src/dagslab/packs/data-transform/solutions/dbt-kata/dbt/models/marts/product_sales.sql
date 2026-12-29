-- Grain: one row per day and product with paid sales.
select
    t.business_date,
    l.product_id,
    p.product_name,
    p.category,
    sum(l.quantity)::integer as quantity,
    sum(l.line_total)::decimal(12, 2) as revenue
from {{ ref('stg_ticket_lines') }} as l
join {{ ref('stg_tickets') }} as t using (ticket_id)
join {{ ref('stg_products') }} as p using (product_id)
where t.status = 'paid'
group by all
