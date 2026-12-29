-- One row per version: the key depends on the product and on the day the version starts.
select
    md5(product_id || '|' || dbt_valid_from::date) as product_key,
    product_id,
    name,
    category,
    unit_price,
    dbt_valid_from::date as valid_from,
    dbt_valid_to::date as valid_to,
    dbt_valid_to is null as is_current
from {{ ref('products_snapshot') }}
union all
select '-1', 'unknown', 'unknown', 'unknown', null, null, null, true
