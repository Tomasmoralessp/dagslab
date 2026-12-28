select distinct
    to_char(business_date, 'YYYYMMDD')::integer as date_key,
    business_date as date,
    extract(year from business_date)::integer as year,
    extract(month from business_date)::integer as month,
    extract(day from business_date)::integer as day,
    extract(isodow from business_date)::integer as iso_weekday
from {{ ref('stg_tickets') }}
