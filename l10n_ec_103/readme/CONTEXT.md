Odoo core (`l10n_ec`, engine `tax_tags`) already computes the resident and
non-resident concept boxes of the Ecuadorian Form 103 tax report
(`l10n_ec.tax_report_103`). Those concept boxes are read directly through the
core report tags rather than recalculated.

What core does not ship is the monthly filing layer needed to prepare the SRI
*Formulario 103*: the resident and non-resident subtotals (`349`/`399`,
`497`/`498`), the return totals (`499`/`501`) combined with manual case-file
inputs such as Box 500, and a summary CSV workpaper for manual entry in the SRI
portal.
