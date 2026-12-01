-- Findings with the measured level compared against the legal limit.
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
