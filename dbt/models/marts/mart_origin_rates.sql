-- Border rejections per origin and year, against how much food the EU imported
-- from that country. A notification year without published trade data yet
-- (the running year) is compared with the latest year that has it.
with rejections as (
    select
        -- Northern Ireland (XI) trades as part of the UK in Comext
        case when origin_iso = 'XI' then 'GB' else origin_iso end as origin_iso,
        any_value(origin_country)                                  as origin_country,
        year(validated_date)                                       as year,
        count(distinct notification_id)                            as border_rejections
    from {{ ref('fct_notification_origins') }}
    where is_border_rejection
    group by 1, 3
),

latest as (
    select max(year) as max_year from {{ ref('stg_food_imports') }}
)

select
    r.origin_iso,
    r.origin_country,
    r.year,
    least(r.year, l.max_year)                                     as imports_year,
    r.border_rejections,
    i.tonnes                                                      as food_imports_tonnes,
    i.value_eur                                                   as food_imports_eur,
    round(1e5 * r.border_rejections / nullif(i.tonnes, 0), 2)     as rejections_per_100k_tonnes,
    round(1e9 * r.border_rejections / nullif(i.value_eur, 0), 2)  as rejections_per_eur_bn
from rejections r
cross join latest l
left join {{ ref('stg_food_imports') }} i
       on i.partner_iso = r.origin_iso
      and i.year = least(r.year, l.max_year)
