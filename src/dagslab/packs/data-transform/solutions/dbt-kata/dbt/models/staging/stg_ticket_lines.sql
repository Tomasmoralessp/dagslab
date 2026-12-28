select
    line_id,
    ticket_id,
    product_id,
    quantity::integer as quantity,
    line_total::decimal(10, 2) as line_total
from {{ source('pos', 'ticket_lines') }}
