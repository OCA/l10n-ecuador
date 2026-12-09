This module provides the effective-dated SRI *Anexo Transaccional Simplificado*
(ATS) referential catalogs and temporal foundation for Ecuadorian companies.

The referential catalogs published by the SRI (`Catalogo_ATS.xls`) are
**effective-dated**: the VAT rate regimes of `Tabla 12` change over time, the
withholding codes of `Tabla 11` start on different dates, most payment methods
of `Tabla 13` expired on 2016-08-31, and `Tabla 3.10` spreads its 414 income
withholding concepts across 22 date eras. Odoo 19 has no way to express that:
`account.tax` carries no `fields.Date` at all, so a rate change is currently
modelled by duplicating the record and archiving it with `active = False`,
which leaves the history implicit and unqueryable.

This module therefore introduces `l10n.ec.temporal`, an abstract mixin that
gives effective dating to the catalog models it hosts: a
`[date_start, date_end]` window that is inclusive of both endpoints, where a
null `date_end` means open-ended, plus the resolution and structural-check
helpers (`_applicable_on`, `_temporal_overlapping`, and `_temporal_gaps`)
needed to verify catalog completeness and support the ATS XML generator.