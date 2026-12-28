delete from fact_payments where date_key = strftime(date '{day}', '%Y%m%d')::integer;

insert into fact_payments
select
    p.payment_id,
    p.ticket_id,
    strftime(date '{day}', '%Y%m%d')::integer,
    coalesce(lo.location_key, '-1'),
    p.method,
    p.amount::decimal(12, 2)
from read_csv('{folder}/payments.csv', header = true, all_varchar = true) as p
left join read_csv('{folder}/tickets.csv', header = true, all_varchar = true) as t using (ticket_id)
left join dim_location as lo on lo.location_id = t.location_id;
