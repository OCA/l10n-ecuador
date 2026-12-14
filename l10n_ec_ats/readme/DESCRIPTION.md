This module provides the effective-dated SRI *Anexo Transaccional Simplificado*
(ATS) referential catalogs and the ATS XML generation engine for Ecuadorian
companies.

The referential catalogs published by the SRI (`Catalogo_ATS.xls`) are
**effective-dated**: the VAT rate regimes of `Tabla 12` change over time, the
withholding codes of `Tabla 11` start on different dates, most payment methods
of `Tabla 13` expired on 2016-08-31, and `Tabla 3.10` spreads its 414 income
withholding concepts across 22 date eras. Odoo 19 has no way to express that:
`account.tax` carries no `fields.Date` at all, so a rate change is currently
modelled by duplicating the record and archiving it with `active = False`,
which leaves the history implicit and unqueryable.

This module therefore provides:

- `l10n.ec.temporal`: an abstract mixin giving effective dating to catalog
  models (`[date_start, date_end]` inclusive windows, open-ended when
  `date_end` is null) plus `_applicable_on`, `_temporal_overlapping`, and
  `_temporal_gaps`.
- **Versioned SRI referential catalogs**: `l10n.ec.ats.catalog.table`,
  `l10n.ec.ats.catalog.entry`, `l10n.ec.ats.income.withholding.concept`, and
  `l10n.ec.ats.income.withholding.rate` covering `Tablas A, 01, 02, 04, 05, 11,
  12, 13, 14, 15, 20, 21` and `Tabla 3.10` (including the 15% IVA regime under
  Decreto 198).
- **ATS generation engine**: `l10n.ec.ats.collector` (collecting `compras`,
  `ventas`, `ventasEstablecimiento`, `anulados`, and the `iva` header), the
  schema-ordered XML builder, the SRI business-rule validator, the `ats.xsd`
  schema validator, and the `l10n.ec.ats.generate` wizard producing
  `AT{mmaaaa}.zip`.