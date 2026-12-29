select md5(location_id) as location_key, location_id, name, city
from {{ ref('stg_locations') }}
union all
select '-1', 'unknown', 'unknown', 'unknown'
