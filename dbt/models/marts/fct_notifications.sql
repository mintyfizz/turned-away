-- One row per notification with what happened to the product and who caught it.
-- A notification usually lists several actions; the most final one decides its fate.
with ranked as (
    select notification_id, fate,
           row_number() over (
               partition by notification_id
               order by case fate
                   when 'destroyed' then 1 when 'sent back' then 2
                   when 'sent back or destroyed' then 3 when 'recalled from consumers' then 4
                   when 'withdrawn from sale' then 5 when 'treated or relabelled' then 6
                   when 'detained' then 7 else 8 end) as rn
    from {{ ref('stg_measures') }}
),

notifier as (
    select notification_id, any_value(country_name) as notifying_country
    from {{ ref('stg_country_flags') }}
    where role = 'notifying'
    group by 1
)

select
    n.notification_id,
    n.validated_date,
    n.last_updated_at,
    n.reference,
    n.classification,
    n.is_border_rejection,
    n.basis,
    n.risk_decision,
    n.distribution_status,
    n.notifying_country_iso,
    coalesce(c.notifying_country, n.notifying_country_iso) as notifying_country,
    coalesce(r.fate, 'other or none')                     as fate
from {{ ref('stg_notifications') }} n
left join ranked r on r.notification_id = n.notification_id and r.rn = 1
left join notifier c on c.notification_id = n.notification_id
