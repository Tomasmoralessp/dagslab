select line_id, ticket_id, quantity, line_total, 'negative_amount' as reason
from {{ ref('stg_ticket_lines') }}
where is_rejected
