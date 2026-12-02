{% snapshot snap_notification_status %}
{#
  RASFF edits notifications after publishing them: a detained consignment is
  later destroyed, a risk is reassessed, an information notice becomes an
  alert. The warehouse is rebuilt from the latest version every day, so this
  snapshot is the only place those changes are kept (type 2 history:
  dbt_valid_from / dbt_valid_to per version).
#}
{{ config(
    schema='snapshots',
    unique_key='notification_id',
    strategy='check',
    check_cols=['classification', 'risk_decision', 'fate', 'distribution_status'],
) }}
select notification_id, reference, classification, risk_decision, fate,
       distribution_status, last_updated_at
from {{ ref('fct_notifications') }}
{% endsnapshot %}
