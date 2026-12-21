-- Rebuilt from staging in one transaction: idempotent.
begin;
delete from mart.customer_totals;
insert into mart.customer_totals (customer, orders, total)
select customer, count(*), sum(amount)
from staging.orders
where status = 'paid'
group by customer;
commit;
