This module delivers the `l10n.ec.temporal` mixin, the effective-dated SRI ATS
referential catalogs (`Tablas A, 01, 02, 04, 05, 11, 12, 13, 14, 15, 20, 21`
and `Tabla 3.10`), and the ATS XML generation engine (`compras`, `ventas`,
`ventasEstablecimiento`, `anulados`, XML builder, business/XSD validators, and
generation wizard).

## ATS blocks outside v1 scope

V1 covers the five core blocks (`iva` header, `compras`, `ventas`,
`ventasEstablecimiento`, and `anulados`). Blocks for exports (`exportaciones`),
trusts/funds (`fideicomisos`), credit card acquirers (`recap`), and foreign tax
regimes remain out of scope until their underlying Odoo models are settled.

## Referential tables that are deliberately not loaded

Only the tables an in-scope ATS block needs are loaded. The rest exist in
`Catalogo_ATS.xls` and serve blocks outside v1 scope, so loading them now would
be speculative. Each is listed here with its workbook location and data row
count:

| Table | Title | Sheet | Rows | Cells | Why not loaded |
| --- | --- | --- | --- | --- | --- |
| `6` | Distrito aduanero | `TABLAS REFERENCIALES` | 14 | `B118:C131` | Customs district, used by the export block |
| `7` | Código régimen (hasta septiembre 2012) | `TABLAS REFERENCIALES` | 44 | `B136:C179` | Pre-2012 customs regime, export block |
| `7.1` | Código régimen (desde octubre 2012) | `TABLAS REFERENCIALES` | 9 | `E136:F145` | Current customs regime, export block |
| `8` | Tarjetas de crédito | `TABLAS REFERENCIALES` | 5 | `B184:C188` | Card brand, used by `RECAP` |
| `9` | Tipos fideicomiso | `TABLAS REFERENCIALES` | 19 | `B193:F211` | Trust type, used by trusts/funds block |
| `10` | Tipo de exportación / ingreso del exterior | `TABLAS REFERENCIALES` | 3 | `B216:E218` | Export / foreign-income kind, export block |
| `16` | Países | `TABLAS REFERENCIALES` | 260 | `B278:G364` | Country pairs across 87 rows, export block |
| `17` | Paraísos fiscales | `TABLAS REFERENCIALES` | 88 | `B369:H456` | Tax havens, foreign-regime block |
| `18` | Tipos de ingresos del exterior | `TABLAS REFERENCIALES` | 39 | `B461:F499` | Foreign-income kind, export block |
| `19` | Tipos de régimen fiscal del exterior | `TABLAS REFERENCIALES` | 3 | `B504:D506` | Foreign tax regime, export block |

`Tabla 3.10` is loaded through its own models
(`l10n.ec.ats.income.withholding.concept` and
`l10n.ec.ats.income.withholding.rate`) because it requires date eras per concept
and rate. Its 414 concepts remain unreconciled against the 17 tax groups in
`l10n_ec_base/data/account_tax_group_data.py` (where VAT groups share XML FE code
`"2"`).

## Where the withholding referential lives

`Tabla 3.10` (income withholding concepts/rates) and `Tabla 11` (IVA retention
shares) live in `l10n_ec_ats` rather than `l10n_ec_withhold`. `l10n_ec_withhold`
owns the tax capture (`account.tax.l10n_ec_code_ats`, `l10n_ec_type`, and the
timeless `l10n_ec_tax_support` `Selection`), whereas `l10n_ec_ats` owns
`l10n.ec.temporal` and per-period catalog resolution. Moving `Tabla 3.10`,
`11`, and `5` into `l10n_ec_withhold` is feasible later if that module adopts
effective dating.

## Open questions

### `totalVentas`: *"Solo Facturación Física F"*

`ESQUEMA TIPO 1 Y 2` row 10 and `ESQUEMA REGIMEN RIMPE` row 11 append *"Solo
Facturación Física F"* to the `totalVentas` formula (`baseNoGraIva +
baseImponible + baseImpGrav`), without explaining whether electronic invoices are
derived differently or whether this is a legacy clause. Following the ficha
técnica prose, the generator sums the three bases across all `ventas` rows for
the period without filtering by `tipoEmision`.

### The `000` establishment hole in `l10n_ec_base`

`account.journal._constrains_l10n_ec_entity_emission` in `l10n_ec_base` checks
only `len(value) < 3` and `not value.isnumeric()`, allowing `"000"`. The
collectors, builder, and validators in `l10n_ec_ats` each refuse `"000"`
independently; tightening the upstream journal constraint belongs in a separate
change to `l10n_ec_base`.

### Two `account.tax` rows carrying unmapped ATS codes

`l10n_ec_base/data/account_tax_data.xml` defines two template taxes carrying
`l10n_ec_code_ats` values that do not match `Tabla 3.10` concepts, while the
real catalog lookup refuses any withheld code absent from `Tabla 3.10`.
Auditing those template rows belongs in `l10n_ec_base` / `l10n_ec_withhold`.

### The `1900-01-01` sentinel

Five in-scope tables (`A`, `01`, `04`, `14`, `15`) carry no validity dates in
the SRI workbook. Their entries use `1900-01-01` as a sentinel for "undated in
source" with an empty `date_end`, avoiding any collision with real `2000-01-01`
effective dates.

### `Tabla 4` validity dates in prose footnotes

Rows `B91` and `B92` mention prose validity dates for codes `364` and `375`
while the `Fecha de vigencia` column reads `vacío` across all forty rows. All
`Tabla 4` rows remain undated until the SRI publishes structured effective
dates.

### `Tabla 2` rows without transaction types

Codes `15`, `16`, `17` (*FONDOS Y FIDEICOMISOS* vs *Fondos y Financiero*), and
`18` (*COMPROBANTES ANULADOS*, absent from `Tabla A`) leave
`transaction_type_codes` empty rather than guessing links.

### `Tabla 4` and `Tabla 5` asymmetry on code `375`

`Tabla 4` column F lists sustentos `01..08` for document `375`, while `Tabla 5`
rows `D97..D104` do not list `375` back. Both sides are stored verbatim as
published.

### Verbatim source spellings

- `Tabla 12` title is stored as `PROCENTAJE DE IVA` matching the workbook cell.
- `Tabla 4` codes `373` and `374` share the identical description `Nota de  débito
  operadora transporte / socio` and are kept distinct.

### Cancelled documents: SRI portal *bajas* and cancelled withholdings

- **Portal *bajas***: ficha técnica §2.5 excludes documents cancelled via the
  SRI online transactional portal, which no Odoo field records today.
- **Cancelled withholdings**: `anulados` currently selects cancelled sales
  documents (`out_invoice`, `out_refund`). Whether cancelled purchase
  withholdings belong in `anulados` remains open for maintainer decision.

### Collector error dictionary shape

The `anulados` error dictionaries include a `journal` key (`False` when
inapplicable) alongside `move`, `field`, and `message`, whereas earlier `compras`
and `ventas` helpers omit `journal` on move-only errors. Harmonizing the two
shapes is a minor cleanup for a future pass.

### SRI DIMM validator crash on physical-emission sales

The SRI validator (plugin 1.19.0) raises a `NullPointerException` while building
the talón grid when a `ventas` block includes `tipoEmision = F`. The generator
continues to emit `F` truthfully for journals with `l10n_latam_use_documents =
False`.

### `Tabla 3.10` `detail_group` era grouping

`detail_group` (`dividend` / `banana`) is populated per era based on each era's
description rather than timelessly from the ficha prose, so retired codes such
as `330`, `341`, and `342` are ungrouped in post-2020 eras.

## Deferred work

Effective-dated taxes on `account.tax` itself (`l10n_ec_date_start` /
`l10n_ec_date_end`, `_l10n_ec_tax_for_date(date)`, overlap constraints, and a
period coverage report) remain a separate localization-wide proposal for
`l10n_ec_base` (needed by reports 103 and 104). ATS v1 reads the tax rate from
each invoice line's own tax and is functionally independent of it.
