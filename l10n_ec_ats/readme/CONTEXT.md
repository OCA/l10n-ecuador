Ecuadorian companies required to file the *Anexo Transaccional Simplificado*
(ATS) with the *Servicio de Rentas Internas* (SRI) report tax support types,
document types, payment methods, VAT rate regimes, and income withholding
concepts using the official referential tables published in `Catalogo_ATS.xls`.

Those referential tables change over time: Ecuadorian VAT regimes shift between
12%, 14%, and 15%, payment methods expire, and income withholding concepts in
`Tabla 3.10` change rates, descriptions, and resident/non-resident families
across 22 historical date eras while reusing the same codes. Filing or
re-filing a historical period therefore requires resolving every catalog entry
as of the reported period rather than reading only the currently active rows.

## Referential data

The XML files under `data/` are a direct transcription of the workbook the SRI
publishes as `Catalogo_ATS.xls` (the `Tabla 3.10` files name it
`Catalogo_ATS.xlsx` in their header). There is no generator or import script in
the module or in the repository: each file is committed as written, its header
comment names the sheet, the columns and the row range it was read from, and
each catalog entry repeats that reference in `source_reference`.

Tables imported: `A`, `01`, `02`, `04`, `05`, `11`, `12`, `13`, `14`, `15`,
`20`, `21` from the `TABLAS REFERENCIALES` sheet, and `Tabla 3.10` (concepts
and rates) from the `TABLAS RETENCIONES` sheet. One entry does not come from
the workbook: the 15% VAT regime effective 2024-04-01, which the workbook stops
short of; its citation is in the header of
`l10n_ec_ats_catalog_12_data.xml`.

To update the catalogs when the SRI publishes a new workbook, transcribe the
changed table into its own `data/l10n_ec_ats_*_data.xml` file, keeping the
record-id scheme (`l10n_ec_ats_catalog_entry_<table>_<n>` for the 1-based row
position, concept code plus era start date for `Tabla 3.10`), and update the
table's `entry_count` to the new row count: the test suite asserts that every
table's loaded entries match its `entry_count`, so a truncated transcription
fails the tests.
