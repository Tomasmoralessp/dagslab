delete from fact_ticket_lines where date_key = strftime(date '{day}', '%Y%m%d')::integer;

insert into fact_ticket_lines
select
    li.line_id,
    li.ticket_id,
    li.line_number::integer,
    strftime(t.business_date::date, '%Y%m%d')::integer,
    coalesce(lo.location_key, '-1'),
    coalesce(sh.shift_key, '-1'),
    coalesce(pr.product_key, '-1'),
    t.status,
    li.quantity::integer,
    li.unit_price::decimal(10, 2),
    li.line_total::decimal(12, 2)
from read_csv('{folder}/ticket_lines.csv', header = true, all_varchar = true) as li
join read_csv('{folder}/tickets.csv', header = true, all_varchar = true) as t using (ticket_id)
left join dim_location as lo on lo.location_id = t.location_id
left join dim_shift as sh on sh.shift_id = t.shift_id
left join dim_product as pr
    on pr.product_id = li.product_id
    and t.business_date::date >= pr.valid_from
    and (t.business_date::date < pr.valid_to or pr.valid_to is null);
