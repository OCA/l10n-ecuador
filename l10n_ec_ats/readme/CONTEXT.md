Ecuadorian companies required to file the *Anexo Transaccional Simplificado*
(ATS) with the *Servicio de Rentas Internas* (SRI) must report tax support
types, document types, payment methods, VAT rate regimes, and income withholding
concepts using the official referential tables published in `Catalogo_ATS.xls`.

Those referential tables change over time: Ecuadorian VAT regimes shift
between 12%, 14%, and 15%, payment methods expire, and income withholding
concepts in `Tabla 3.10` change rates, descriptions, and resident/non-resident
families across 22 historical date eras while reusing the same codes. Filing or
re-filing a historical period therefore requires resolving every catalog entry as
of the reported period rather than reading only the currently active rows.

This module provides the `l10n.ec.temporal` effective-dated mixin and the
versioned SRI ATS referential catalogs (`l10n.ec.ats.catalog.table`,
`l10n.ec.ats.catalog.entry`, `l10n.ec.ats.income.withholding.concept`, and
`l10n.ec.ats.income.withholding.rate`) with structural integrity guarantees. The
ATS XML generation engine (collectors, XML builder, business/XSD validators,
and generation wizard) is planned in a follow-up phase built on top of this
foundation.
