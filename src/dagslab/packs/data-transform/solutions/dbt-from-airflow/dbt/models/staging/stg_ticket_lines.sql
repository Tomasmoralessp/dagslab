select line_id, ticket_id, product_id, quantity, line_total
from {{ source('raw', 'ticket_lines') }}
