-- The catalogue as it was at the end of `as_of`: only the latest version of each product.
select
    product_id,
    name,
    category,
    unit_price::decimal(10, 2) as unit_price,
    updated_at::timestamp as updated_at
from {{ source('landing', 'product_versions') }}
where updated_at::date <= '{{ var("as_of") }}'::date
qualify row_number() over (partition by product_id order by updated_at desc) = 1
