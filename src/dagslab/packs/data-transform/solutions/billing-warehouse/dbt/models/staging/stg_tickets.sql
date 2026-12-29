-- The latest version of each ticket, whichever delivery brought it.
select distinct on (ticket_id)
    ticket_id,
    location_id,
    business_date::date as business_date,
    status
from {{ source('raw', 'tickets') }}
order by ticket_id, updated_at::timestamptz desc, delivered_on desc
