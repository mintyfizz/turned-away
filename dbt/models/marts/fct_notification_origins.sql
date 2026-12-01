-- One row per (notification, origin country). A notification can have several
-- origins (e.g. "peanuts from the USA, via the Netherlands"), so counts by origin
-- must use this table, not fct_notifications.
with origins as (
    select notification_id, country_code, country_name
    from {{ ref('stg_country_flags') }}
    where role = 'origin'
),

top_hazard as (
    -- the worst finding decides the notification's hazard; suspect ratios don't count
    select notification_id,
           arg_max(hazard_type, coalesce(times_over_limit, 0)) as main_hazard_type,
           arg_max(substance, coalesce(times_over_limit, 0))   as main_substance,
           max(times_over_limit)                               as max_times_over_limit
    from (
        select notification_id, hazard_type, substance,
               case when not is_ratio_suspect then times_over_limit end as times_over_limit
        from {{ ref('fct_findings') }}
    )
    group by 1
)

select
    n.notification_id,
    n.reference,
    n.validated_date,
    date_trunc('month', n.validated_date) as validated_month,
    n.classification,
    n.is_border_rejection,
    n.basis,
    n.product_name,
    n.product_category,
    n.risk_decision,
    o.country_code  as origin_iso,
    o.country_name  as origin_country,
    a.african_region,
    a.iso2 is not null as is_african_origin,
    h.main_hazard_type,
    h.main_substance,
    h.max_times_over_limit
from {{ ref('stg_notifications') }} n
join origins o using (notification_id)
left join {{ ref('african_countries') }} a on a.iso2 = o.country_code
left join top_hazard h using (notification_id)
