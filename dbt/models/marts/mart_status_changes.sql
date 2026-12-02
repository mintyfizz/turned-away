-- Every change RASFF made to a notification after we first saw it, one row
-- per changed field, from the type 2 snapshot.
with versions as (
    select *,
           lag(classification)      over w as prev_classification,
           lag(risk_decision)       over w as prev_risk_decision,
           lag(fate)                over w as prev_fate,
           lag(distribution_status) over w as prev_distribution_status
    from {{ ref('snap_notification_status') }}
    window w as (partition by notification_id order by dbt_valid_from)
),

changes as (
    select notification_id, reference, dbt_valid_from as changed_at, 'classification' as field,
           prev_classification as old_value, classification as new_value
    from versions where prev_classification is distinct from classification and prev_classification is not null
    union all
    select notification_id, reference, dbt_valid_from, 'risk_decision', prev_risk_decision, risk_decision
    from versions where prev_risk_decision is distinct from risk_decision and prev_risk_decision is not null
    union all
    select notification_id, reference, dbt_valid_from, 'fate', prev_fate, fate
    from versions where prev_fate is distinct from fate and prev_fate is not null
    union all
    select notification_id, reference, dbt_valid_from, 'distribution_status', prev_distribution_status, distribution_status
    from versions where prev_distribution_status is distinct from distribution_status and prev_distribution_status is not null
)

select * from changes
