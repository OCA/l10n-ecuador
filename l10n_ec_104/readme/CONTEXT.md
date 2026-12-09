Odoo core (`l10n_ec`, engine `tax_tags`) already provides the Ecuadorian
Form 104 tax report (`l10n_ec.tax_report_104`) and attaches `Reporte 104`
tax tags to the Ecuadorian chart template for individual sales, purchase, and
withholding lines. Those tagged boxes are read directly through the core report
expressions rather than recalculated.

What core does not ship is the monthly filing layer needed to prepare the SRI
*Formulario 104* for private companies: section totals (`409`/`419`/`429`,
`509`/`519`/`529`), rate-difference adjustments on linked credit notes
(`423`/`424`, `526`/`527`), slip counts (`111`/`113`/`115`/`117`/`119`),
cash-vs-credit sales settlement (`480`–`485`/`499`), proportionality factor
(`563` to 4 decimals) with suggested credit (`564`/`565`), tax and withholding
settlement totals (`601`/`602`/`620`/`699`/`799`/`801`/`859`) combined with
manual prior-period/case-file inputs (`carryover_*`), and a summary CSV
workpaper for manual entry in the SRI portal.

The official form layout and taxpayer guide (*Formulario IVA* and *Guía para
el llenado del Formulario de Impuesto al Valor Agregado (IVA)*) are published on
the SRI [Formularios e instructivos](https://www.sri.gob.ec/formularios-e-instructivos)
page. Where those references leave formulas or operational details implicit,
the prefill applies the following rules:

- **Section totals** (`409`/`419`/`429`, `509`/`519`/`529`): Include the 5%
  construction-materials boxes (`409` includes `425`, `419` includes `435`,
  `509` includes `540`, `519` includes `550`). Tax subtotals compute
  `429 = 421 + 422 + 423 - 424 + 430 + 445` and
  `529 = 520 + 521 + 522 + 523 + 524 + 525 + 526 - 527 + 534 + 560`, subtracting
  the favor/negative adjustment box (`424` / `527`).
- **Rate-difference credit-note adjustments** (`423`/`424`, `526`/`527`): `423`
  applies only when a linked sales credit note uses a lower rate *and*
  variable-rate boxes (`410`/`420`/`430`) are present; otherwise rate
  differences book to `424` (`423` remains `0.00` while the chart ships no
  variable-rate taxes). Purchases mirror this to `526` (lower-rate credit note)
  and `527`.
- **Slip counts** (`111`/`113`/`115`/`117`/`119`): `111` counts posted customer
  invoices (`out_invoice`); `113` counts cancelled customer invoices that were
  previously posted (`posted_before = True`, excluding cancelled drafts); `115`
  counts posted vendor bills (`in_invoice`) excluding sales notes (code `02`)
  and purchase liquidations; `117` counts received sales notes (code `02`); and
  `119` counts purchase liquidations (`purchase_liquidation`).
- **Cash vs. credit sales settlement** (`480`–`485`/`499`): Customer invoices
  (`out_invoice`) with `invoice_date_due <= invoice_date` (falling back to
  `move.date`) settle as cash (`480`/`484`); invoices with a later
  `invoice_date_due` settle on credit (`481`). Box `484` defaults to the cash
  VAT and carries the remainder to `485` (`482 - 484`) rather than estimating
  credit collection timing.
- **Proportionality factor** (`563`–`565`): `563` applies the SRI guide formula
  `(411 + 412 + 420 + 415 + 416 + 417 + 418) / 419` rounded to 4 decimal places
  (`1.0000` when `419 = 0` to keep full credit). Box `564` multiplies the
  eligible purchase-VAT credit base by the rounded `563` factor, ensuring
  `564 + 565 = credit_base`.
- **Withholdings** (`609`, `721`–`731`): Read directly from
  `l10n_ec.tax_report_104` tax tags (reporting `0.00` unless a withholding
  workflow such as `l10n_ec_withhold` posts tagged voucher lines). Sales
  voucher `609` debits and purchase voucher `72x` credits are reported positive
  as filed.
- **Prior-period carryovers** (`carryover_*`): Default to `0.00` as explicit
  wizard inputs rather than inferring prior-period balances; automated
  prior-filing persistence is planned for v2 (`l10n_ec_104_balances`).
