insert or replace into dim_date
select
    strftime(day, '%Y%m%d')::integer, day, year(day), month(day), day(day),
    isodow(day), isodow(day) >= 6
from (select date '{day}' as day);

-- The key depends only on the natural key: loading again never changes it.
insert or replace into dim_location
select md5(location_id), location_id, name, city
from read_csv('{folder}/locations.csv', header = true, all_varchar = true)
union all
select '-1', 'unknown', 'unknown', 'unknown';

insert or replace into dim_shift
select md5(shift_id), shift_id, name, opened_at::timestamp, closed_at::timestamp
from read_csv('{folder}/shifts.csv', header = true, all_varchar = true)
union all
select '-1', 'unknown', 'unknown', null, null;

insert or replace into product_versions
select product_id, name, category, unit_price, vat_rate, updated_at
from read_csv('{folder}/products.csv', header = true, all_varchar = true);
