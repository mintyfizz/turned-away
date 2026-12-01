-- One row per lab finding. Converts results and legal limits to mg/kg where the
-- unit allows it, so "17.6 µg/kg" and "0.0176 mg/kg" compare as equal.
with f as (
    select * from {{ source('raw', 'findings') }}
)

select
    notification_id,
    finding_seq,
    notification_id || '-' || finding_seq                 as finding_id,
    lower(trim(coalesce(substance, finding_label)))       as substance,
    lower(hazard_type)                                    as hazard_type,
    lower(definition)                                     as definition,
    result_raw,
    result_status,
    result_qualitative,
    result_censor,
    result_n_samples,
    result_flags,
    unit,
    unit_family,
    result_max,
    case when unit_to_mg_per_kg is not null
         then result_max * unit_to_mg_per_kg end           as result_mg_per_kg,
    limit_raw,
    limit_status,
    limit_max,
    limit_unit,
    -- RASFF often leaves the limit unit empty when it equals the result unit
    case when limit_max is not null
         then limit_max * coalesce(limit_unit_to_mg_per_kg, unit_to_mg_per_kg) end
                                                          as limit_mg_per_kg,
    legislation_ref
from f
