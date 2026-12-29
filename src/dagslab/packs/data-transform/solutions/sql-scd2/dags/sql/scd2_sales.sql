-- As-of join: half-open periods, so each day falls in exactly one version.
select
    l.product_id,
    sum(l.quantity)::integer as quantity,
    h.unit_price,
    sum(l.quantity * h.unit_price)::decimal(12, 2) as revenue
from read_csv($lines, header = true, types = {
    'business_date': 'DATE', 'product_id': 'VARCHAR', 'quantity': 'INTEGER'
}) as l
join product_history as h
    on h.product_id = l.product_id
    and l.business_date >= h.valid_from
    and (l.business_date < h.valid_to or h.valid_to is null)
group by all
order by l.product_id
