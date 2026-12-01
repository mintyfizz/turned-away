-- The headline table: what the EU turns away at the border from African
-- countries, by country, product category and hazard.
select
    origin_country,
    african_region,
    product_category,
    coalesce(main_hazard_type, 'documentation / other') as hazard_type,
    coalesce(main_substance, '-')                       as top_substance,
    count(distinct notification_id)                     as border_rejections,
    min(validated_date)                                 as first_seen,
    max(validated_date)                                 as last_seen,
    round(median(max_times_over_limit), 1)              as median_times_over_limit
from {{ ref('fct_notification_origins') }}
where is_border_rejection
  and is_african_origin
group by all
order by border_rejections desc
