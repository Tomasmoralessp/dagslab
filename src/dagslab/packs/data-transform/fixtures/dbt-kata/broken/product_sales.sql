-- Broken on purpose: it also counts void tickets.
select
    t.business_date,
    l.product_id,
    p.product_name,
    p.category,
    sum(l.quantity)::integer as quantity,
    sum(l.line_total)::decimal(12, 2) as revenue
from {{ ref('stg_ticket_lines') }} as l
join {{ ref('stg_tickets') }} as t on t.ticket_id = l.ticket_id
join {{ ref('stg_products') }} as p on p.product_id = l.product_id
group by all
