Both the Form 104 collector (`l10n.ec.104.collector`) and the ATS collector
(`l10n.ec.ats.collector`) read the same posted customer moves of a company
within a monthly accounting window, yet their published totals follow different
sign conventions when credit notes exist:

- **Net sales (`ventasEstab` vs Form 104 box `419`)**: ATS
  `ventasEstablecimiento` nets credit notes out of each establishment's
  `ventasEstab`, matching Form 104 box `419`. Check A compares these directly.
- **Gross VAT (`montoIva` vs Form 104 box `429`)**: ATS `detalleVentas`
  reports credit-note rows with positive `montoIva` magnitudes (distinguished by
  document type), whereas Form 104 box `429` nets credit-note tax out and
  includes linked rate-difference adjustments (`423` added, `424` subtracted)
  that have no ATS counterpart. Check B therefore compares `sum(montoIva)`
  against `429 - 423 + 424 + 2 * credit_note_tax`.

If the ATS collectors detect unfilable sales documents or catalog/header errors
for the month, reconciliation is refused with every reported problem rather
than comparing against a partial ATS period. A period with no posted customer
moves reconciles trivially to `0.00` on both checks.
