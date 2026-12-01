select distinct
    notification_id,
    upper(country_code) as country_code,
    country_name,
    lower(role)         as role   -- origin | notifying | distribution | operator | for_attention | for_follow_up
from {{ source('raw', 'country_flags') }}
where country_code is not null
  and country_code <> 'INFO'      -- INFOSAN (WHO network), not a country
