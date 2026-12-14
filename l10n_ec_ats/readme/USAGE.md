This module has no user interface. It ships the `l10n.ec.temporal` mixin, the
catalog models (`l10n.ec.ats.catalog.table`, `l10n.ec.ats.catalog.entry`,
`l10n.ec.ats.income.withholding.concept`,
`l10n.ec.ats.income.withholding.rate`) and their referential data.
`l10n.ec.ats.catalog.entry` and `l10n.ec.ats.income.withholding.rate` inherit
the mixin; the table registry and the withholding concept registry carry no
dates.

## Temporal semantics

- A window is **inclusive of both endpoints**: a record applies on day `d` when
  `date_start <= d` and (`date_end` is empty or `d <= date_end`).
- An empty `date_end` means **open-ended**, not "invalid": it applies
  arbitrarily far into the future.
- `date_start > date_end` is a data error and raises a `ValidationError`.
- Two windows **overlap** when they share at least one day; `2024-01-31` and
  `2024-02-01` are adjacent, not overlapping.
- `_temporal_gaps` reports the uncovered ranges between entries of one series;
  the span checked runs from the earliest `date_start` to the latest `date_end`.

The mixin provides `_applicable_on(date, domain=None)` (the records applicable
on a day, optionally narrowed by an ORM domain), `_temporal_overlapping(other)`
and `_temporal_gaps(key)`.

```python
# VAT percentage regime in force on 2024-04-01 (Tabla 12 -> 15%)
entry = env["l10n.ec.ats.catalog.entry"]._applicable_on(
    "2024-04-01", domain=[("table_id.code", "=", "12")]
)

# Income withholding rate for a concept on a filed month (Tabla 3.10)
rate = env["l10n.ec.ats.income.withholding.rate"]._applicable_on(
    "2026-08-06", domain=[("concept_id.code", "=", "303")]
)
```

## Reading `Tabla 3.10`

The SRI reuses a concept code for a different concept from one era to the next:
code `341` is *Otras retenciones aplicables el 2%* through 2014 and *Impuesto
único a la exportación de banano de producción propia - componente 2* from
2015, and 106 of the 414 codes carry a different description in different eras.
`description` and `family` are therefore era-scoped and live on the rate, never
on `l10n.ec.ats.income.withholding.concept`, which holds the code only. Read
them from the rate in force for the reported month; a day inside a hole in a
concept's eras resolves to no rate at all, not to a neighbouring era.

**1689 of the 3149 rates are `unresolved`**: the source cell states no single
percentage (a range, a dash, a list of CDI tariffs, a legal reference), so
`percentage` is empty and the cell text is kept verbatim in `source_note`. Do
not resolve one by hand. `family` is empty for the 854 rates whose era block
states no family header.

## Entries with no date in the source

`Tabla A`, `01`, `04`, `14` and `15` carry no validity date in the workbook.
Those entries have `date_start = 1900-01-01` as a sentinel meaning "the source
states no date", with an empty `date_end`; do not read it as business data or
filter on it.
