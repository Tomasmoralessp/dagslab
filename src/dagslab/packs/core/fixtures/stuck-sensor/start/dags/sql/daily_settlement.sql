delete from mart.daily_settlement where business_date = '{{ ds }}';

insert into mart.daily_settlement (business_date, location_id, tickets, revenue)
select business_date, location_id, count(*), sum(total)
from staging.tickets
where business_date = '{{ ds }}' and status = 'paid'
group by business_date, location_id;
