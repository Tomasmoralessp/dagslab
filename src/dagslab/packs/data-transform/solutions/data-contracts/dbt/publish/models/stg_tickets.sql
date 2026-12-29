select ticket_id, location_id, business_date, status
from {{ source('billing_raw', 'tickets') }}
