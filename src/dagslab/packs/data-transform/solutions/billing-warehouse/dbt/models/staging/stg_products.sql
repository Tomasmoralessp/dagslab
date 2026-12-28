-- Only the latest catalogue: the snapshot remembers the earlier ones.
select
    product_id,
    name,
    category,
    unit_price::numeric(10, 2) as unit_price,
    updated_at::timestamp as updated_at
from {{ source('raw', 'products') }}
where delivered_on = (select max(delivered_on) from {{ source('raw', 'products') }})
