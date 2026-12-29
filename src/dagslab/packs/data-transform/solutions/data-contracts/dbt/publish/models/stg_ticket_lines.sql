select line_id, ticket_id, product_id, quantity, line_total
from {{ source('billing_raw', 'ticket_lines') }}
