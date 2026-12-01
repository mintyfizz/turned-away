-- How much of the raw lab data the parser turned into usable numbers.
select
    result_status,
    unit_family,
    count(*)                                      as findings,
    round(100.0 * count(*) / sum(count(*)) over (), 1) as pct
from {{ ref('stg_findings') }}
group by all
order by findings desc
