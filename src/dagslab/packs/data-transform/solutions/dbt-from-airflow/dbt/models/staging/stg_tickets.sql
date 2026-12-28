select ticket_id, location_id, business_date, status, total
from {{ source('raw', 'tickets') }}
