-- Findings with the measured level compared against the legal limit.
-- RASFF limits are typed by hand and sometimes carry the wrong unit (a 0.01 mg/kg
-- limit entered as 0.01 µg/kg). Ratios above 1000x are kept but flagged as
-- suspect, and left out of anything that summarises severity.
with f as (
    select
        f.*,
        n.validated_date,
        n.is_border_rejection,
        n.product_category,
        n.risk_decision,
        case
            when f.result_mg_per_kg is not null and f.limit_mg_per_kg > 0
            then round(f.result_mg_per_kg / f.limit_mg_per_kg, 2)
        end as times_over_limit
    from {{ ref('stg_findings') }} f
    join {{ ref('stg_notifications') }} n using (notification_id)
)

select
    *,
    coalesce(times_over_limit > 1000, false) as is_ratio_suspect
from f
