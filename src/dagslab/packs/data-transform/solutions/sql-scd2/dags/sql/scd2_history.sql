-- Gaps and islands: a version starts when any attribute changes with respect to the previous
-- snapshot, or when the product was missing from it.
delete from product_history;

insert into product_history
with snapshot_days as (
    select
        snapshot_date,
        lag(snapshot_date) over (order by snapshot_date) as previous_day,
        lead(snapshot_date) over (order by snapshot_date) as next_day
    from (select distinct snapshot_date from product_snapshots)
),

compared as (
    select
        s.*,
        d.next_day,
        p.product_id is null
        or (p.name, p.category, p.unit_price, p.vat_rate)
            is distinct from (s.name, s.category, s.unit_price, s.vat_rate) as starts_version
    from product_snapshots as s
    join snapshot_days as d using (snapshot_date)
    left join product_snapshots as p
        on p.product_id = s.product_id and p.snapshot_date = d.previous_day
),

numbered as (
    select
        *,
        sum(starts_version::int) over (
            partition by product_id order by snapshot_date
        ) as version
    from compared
)

select
    product_id,
    any_value(name),
    any_value(category),
    any_value(unit_price),
    any_value(vat_rate),
    min(snapshot_date) as valid_from,
    -- the snapshot after the last one with this version; null if there is none yet
    max_by(coalesce(next_day, 'infinity'::date), snapshot_date) as valid_to,
    false
from numbered
group by product_id, version;

update product_history set valid_to = null, is_current = true where valid_to = 'infinity'::date;
