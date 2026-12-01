select
    notification_id,
    reference,
    trim(subject)                                          as subject,
    strptime(validated_at_raw, '%d-%m-%Y %H:%M:%S')        as validated_at,
    cast(strptime(validated_at_raw, '%d-%m-%Y %H:%M:%S') as date) as validated_date,
    strptime(last_update_raw, '%d-%m-%Y %H:%M:%S')         as last_updated_at,
    lower(classification)                                  as classification,
    lower(classification) = 'border rejection notification' as is_border_rejection,
    lower(basis)                                           as basis,
    lower(product_type)                                    as product_type,
    trim(product_name)                                     as product_name,
    lower(product_category)                                as product_category,
    lower(risk_decision)                                   as risk_decision,
    lower(distribution_status)                             as distribution_status,
    notifying_country_iso
from {{ source('raw', 'notifications') }}
