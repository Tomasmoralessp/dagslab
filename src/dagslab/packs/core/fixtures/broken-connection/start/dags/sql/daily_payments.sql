delete from mart.daily_payments where business_date = '{{ ds }}';

insert into mart.daily_payments (business_date, method, payments, amount)
select business_date, method, count(*), sum(amount)
from staging.payments
where business_date = '{{ ds }}'
group by business_date, method;
