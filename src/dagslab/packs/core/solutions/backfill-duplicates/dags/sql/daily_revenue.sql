-- Rebuild the day of the run, whenever it runs: no clocks here.
delete from mart.daily_revenue where business_date = '{{ ds }}';

insert into mart.daily_revenue (business_date, location_id, tickets, revenue)
select business_date, location_id, count(*), sum(total)
from staging.tickets
where status = 'paid'
  and business_date = '{{ ds }}'
group by business_date, location_id;
