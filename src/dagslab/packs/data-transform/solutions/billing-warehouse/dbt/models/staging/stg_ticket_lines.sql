select distinct on (line_id)
    line_id,
    ticket_id,
    product_id,
    quantity::integer as quantity,
    unit_price::numeric(10, 2) as unit_price,
    line_total::numeric(12, 2) as line_total,
    quantity::integer <= 0 or line_total::numeric < 0 as is_rejected
from {{ source('raw', 'ticket_lines') }}
order by line_id, delivered_on desc
