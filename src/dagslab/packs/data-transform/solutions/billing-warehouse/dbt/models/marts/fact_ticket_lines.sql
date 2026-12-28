-- Grain: one valid line of a paid ticket.
select
    l.line_id,
    l.ticket_id,
    to_char(t.business_date, 'YYYYMMDD')::integer as date_key,
    coalesce(lo.location_key, '-1') as location_key,
    coalesce(p.product_key, '-1') as product_key,
    l.quantity,
    l.unit_price,
    l.line_total
from {{ ref('stg_ticket_lines') }} as l
join {{ ref('stg_tickets') }} as t using (ticket_id)
left join {{ ref('dim_location') }} as lo using (location_id)
left join {{ ref('dim_product') }} as p
    on p.product_id = l.product_id
    and t.business_date >= p.valid_from
    and (t.business_date < p.valid_to or p.valid_to is null)
where t.status = 'paid' and not l.is_rejected
