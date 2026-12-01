-- Fails if less than 85% of findings that carry a result end up numeric or qualitative.
-- Catches silent regressions when RASFF changes how labs write results.
select usable_pct
from (
    select 100.0 * count(*) filter (where result_status in ('numeric', 'qualitative'))
           / nullif(count(*) filter (where result_status <> 'empty'), 0) as usable_pct
    from {{ ref('stg_findings') }}
)
where usable_pct < 85
