select distinct on (location_id) location_id, name, city
from {{ source('raw', 'locations') }}
order by location_id, delivered_on desc
