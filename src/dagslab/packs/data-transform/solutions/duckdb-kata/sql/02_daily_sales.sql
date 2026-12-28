create or replace table daily_sales as
select
    t.business_date,
    t.location_id,
    l.name as location_name,
    count(*) as tickets,
    sum(t.total)::decimal(12, 2) as revenue
from tickets as t
join read_csv('data/input/locations.csv', header = true, all_varchar = true) as l
    using (location_id)
where t.status = 'paid'
group by all;
