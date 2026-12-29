select
    ticket_id,
    location_id,
    business_date::date as business_date,
    status,
    total::decimal(10, 2) as total
from {{ source('pos', 'tickets') }}
