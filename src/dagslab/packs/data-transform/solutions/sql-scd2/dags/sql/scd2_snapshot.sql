insert into product_snapshots
select $day::date, product_id, name, category, unit_price, vat_rate
from read_csv($source, header = true, all_varchar = true)
