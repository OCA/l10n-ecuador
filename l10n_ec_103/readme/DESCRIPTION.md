This module pre-fills the derivable boxes of the Ecuadorian SRI monthly
income-tax withholding return (Formulario 103) from posted vendor bills, credit
notes, and withhold entries of the reported month:

- **Resident boxes (3xx)** and subtotals `349` (bases, including box `332`
  purchases not subject to withholding) and `399` (withheld tax).
- **Non-resident boxes (4xx)** and subtotals `497` (bases) and `498` (withheld
  tax).
- **Totals** `499` (`399 + 498`), manual `500` (undistributed-profit advance
  compensation, defaulting to `0.00`), and `501` (`499 - 500`).
- **On-screen preview and CSV workpaper** (`casillero,valor`, formatted to 2
  decimals) for manual entry in the SRI portal. The CSV is a per-box summary
  workpaper, not the SRI XML/JSON upload file.

**Layout & Scope (v1):** v1 pins the August 2026 SRI Form 103 layout
(official forms and guides at
<https://www.sri.gob.ec/formularios-e-instructivos>). Boxes `302`/`352` are
collected whenever booked with core tax `income_tax_withholding_302`
(otherwise payroll outside accounting moves remains manual).
