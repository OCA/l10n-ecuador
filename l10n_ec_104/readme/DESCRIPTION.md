This module pre-fills the derivable boxes of the Ecuadorian SRI monthly IVA
return (Formulario 104) from posted moves of the reported month and presents
them in an on-screen preview and a `casillero,valor` summary CSV workpaper for
manual entry in the SRI portal (it is a per-box summary workpaper, not an SRI
XML/JSON upload file).

It reads the tagged sales, purchase, and withholding lines directly from Odoo
core (`l10n_ec.tax_report_104`) and adds the calculations core does not ship:

- **Slip counts (`111`/`113`/`115`/`117`/`119`):** emitted posted invoices
  (`111`), cancelled previously-posted invoices (`113`), received vendor bills
  (`115`), sales notes (`117`), and purchase liquidations (`119`).
- **Sales and purchase section totals & adjustments:** gross, net, and tax
  totals (`409`/`419`/`429`, `509`/`519`/`529`), 5% construction materials
  (`425`/`435`/`445`, `540`/`550`/`560`), and rate-difference adjustments on
  linked credit notes (`423`/`424`, `526`/`527`). Variable-rate boxes
  (`410`/`420`/`430`, `530`/`533`/`534`) stay at `0.00` until the chart ships
  variable-rate taxes.
- **Cash/credit settlement & proportionality (`480`–`485`/`499`,
  `563`–`565`):** splits cash vs. credit sales by `invoice_date_due`, computes
  the proportionality factor `563` (4 decimal places) and suggested credit
  `564`/`565`, and derives `601`/`602`/`620`/`699`/`799`/`801`/`859` together
  with manual prior-period/case-file `carryover_*` inputs.
