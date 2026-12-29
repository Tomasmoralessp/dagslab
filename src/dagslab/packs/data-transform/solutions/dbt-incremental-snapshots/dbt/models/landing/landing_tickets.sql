-- What had been delivered by the end of `as_of`.
select
    ticket_id,
    location_id,
    business_date::date as business_date,
    status,
    total::decimal(10, 2) as total,
    delivered_on::date as delivered_on
from {{ source('landing', 'daily_tickets') }}
where delivered_on::date <= '{{ var("as_of") }}'::date
