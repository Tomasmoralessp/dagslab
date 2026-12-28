-- Add the tickets of today's load to the mart.
insert into mart.daily_revenue (business_date, location_id, tickets, revenue)
select business_date, location_id, count(*), sum(total)
from staging.tickets
where status = 'paid'
  and loaded_at >= current_date
group by business_date, location_id;
