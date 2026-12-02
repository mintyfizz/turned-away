-- EU food imports by origin country and year (HS chapters 01-24, Eurostat Comext).
-- Comext also lists aggregates (EXT_EU, INT_EU...) and EU members; only real
-- non-EU countries are kept, since border rejections concern third countries.
select
    upper(partner_iso)  as partner_iso,
    year,
    tonnes,
    value_eur
from {{ source('raw', 'food_imports') }}
where length(partner_iso) = 2
  and upper(partner_iso) not in ('AT','BE','BG','CY','CZ','DE','DK','EE','ES','FI','FR','GR','HR','HU',
                                 'IE','IT','LT','LU','LV','MT','NL','PL','PT','RO','SE','SI','SK')
  and tonnes > 0
