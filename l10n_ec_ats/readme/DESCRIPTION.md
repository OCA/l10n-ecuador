This module provides the effective-dated SRI *Anexo Transaccional Simplificado*
(ATS) referential catalogs and the `l10n.ec.temporal` abstract mixin they are
built on.

The tables the SRI publishes in `Catalogo_ATS.xls` change over time: the VAT
rate regimes of `Tabla 12` change, the payment methods of `Tabla 13` expire,
and `Tabla 3.10` spreads its 414 income withholding concepts across 22 date
eras while reusing the same codes. Odoo 19 has no native way to express that:
`account.tax` carries no `fields.Date` at all, so a rate change is modelled by
duplicating the record and archiving it with `active = False`, which leaves the
history implicit and unqueryable.

This module models every catalog row as a record with a validity window, given
by `l10n.ec.temporal`: `date_start` and `date_end`, both inclusive, with an
empty `date_end` meaning the entry is still in force, plus the `_applicable_on`,
`_temporal_overlapping` and `_temporal_gaps` helpers.
