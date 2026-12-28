select distinct on (payment_id)
    payment_id,
    ticket_id,
    method,
    amount::numeric(12, 2) as amount
from {{ source('raw', 'payments') }}
order by payment_id, delivered_on desc
