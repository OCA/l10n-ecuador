This module ships the `l10n.ec.temporal` mixin, the effective-dated SRI
referential catalog models (`l10n.ec.ats.catalog.table`,
`l10n.ec.ats.catalog.entry`, `l10n.ec.ats.income.withholding.concept`, and
`l10n.ec.ats.income.withholding.rate`), and their referential data. There is no
user interface or wizard yet; the ATS XML generation collectors, builder,
validators, and wizard follow in a separate phase.

The temporal semantics the catalogs depend on are these:

- A window is **inclusive of both endpoints**. A record applies on date `d`
  when `date_start <= d` and (`date_end` is null or `d <= date_end`).
- A null `date_end` means **open-ended**, not "invalid". It applies
  arbitrarily far into the future.
- `date_start > date_end` is a **data error** and raises a `ValidationError`.
- Two windows **overlap** when they share at least one day. `2024-01-31` and
  `2024-02-01` are adjacent, not overlapping.
- The union of the windows of one series should be **contiguous**. A hole
  means a period the SRI covered and the catalog does not.

Models that inherit `l10n.ec.temporal` gain `date_start` and `date_end` fields
plus:

- `_applicable_on(date, domain=None)`: the recordset applicable on `date`,
  optionally narrowed in the same ORM query by `domain`.
- `_temporal_overlapping(other)`: whether two windows intersect.
- `_temporal_gaps(key)`: the uncovered ranges inside one series, where `key`
  is the caller-supplied domain identifying the series.

Example lookups:

```python
# Resolve the VAT percentage regime in force on 2024-04-01 (Tabla 12 -> 15%)
vat_entry = env["l10n.ec.ats.catalog.entry"]._applicable_on(
    "2024-04-01", domain=[("table_id.code", "=", "12")]
)

# Resolve an income withholding concept rate on 2026-08-06 (Tabla 3.10)
rate = env["l10n.ec.ats.income.withholding.rate"]._applicable_on(
    "2026-08-06", domain=[("concept_id.code", "=", "303")]
)
```