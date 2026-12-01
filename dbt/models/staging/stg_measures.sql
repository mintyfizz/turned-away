-- What authorities did with the product. RASFF lists several actions per
-- notification; `fate` folds them into a few outcomes a reader cares about.
select
    notification_id,
    upper(taken_by_iso)   as taken_by_iso,
    lower(trim(action))   as action,
    case
        when lower(action) in ('destruction', 'use for other purpose than food/feed', 'use in feed')
            then 'destroyed'
        when lower(action) in ('re-dispatch', 'return to consignor', 'entry refusal')
            then 'sent back'
        when lower(action) = 'product (to be) redispatched or destroyed'
            then 'sent back or destroyed'
        when lower(action) in ('recall from consumer', 'public warning - press release')
            then 'recalled from consumers'
        when lower(action) like 'withdrawal%' or lower(action) in ('prohibition to trade - sales ban', '(requested) removal of online offer')
            then 'withdrawn from sale'
        when lower(action) in ('official detention', 'detained by operator', 'seizure', 'product under custom seals')
            then 'detained'
        when lower(action) like 'physical treatment%' or lower(action) in ('chemical treatment', 'special treatment', 'relabelling', 'transformation')
            then 'treated or relabelled'
        else 'other or none'
    end                   as fate
from {{ source('raw', 'measures') }}
