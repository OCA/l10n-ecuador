Out of scope in v1, with rationale and a v2 proposal. Each entry states the
evidence and what a future version would need.

| Boxes | Why out of v1 | Evidence | v2 proposal |
|---|---|---|---|
| Payroll under dependent relation (302/352) | Payroll outside accounting moves stays manual; moves booked with `income_tax_withholding_302` are collected | SRI Form 103 boxes 302, 352 | Manual override or payroll integration alongside move-based collection |
| Dividends (325-331 / 375-381) and non-resident dividends (404-407, 415-418, 425-428 / serv) | Board deeds and shareholder composition, user assertion | SRI Form 103 boxes 325-331, 404-407 and peers | Manual boxes with deed traceability |
| IRU banana / sports betting / donations (3xxx/39xx) | Sector registries (boxes, deeds, MAG/SENAE data) absent from Odoo | SRI Form 103 boxes 5100-3998 | Sector glue, only for those taxpayers |
| Payment section (890, 897/898/899, 880, 902/903/904/999) | Treasury/post-filing, not accounting | SRI Form 103 boxes 890-999 | `l10n_ec_103_payment` glue |
| Treaty classification (con/contra convenio, paraísos) | Needs treaty + haven lists resolved per payee | SRI Form 103 sections 402-433 | Input classification per partner, then derivation |
| Form-version resolution across the 12 published layouts | The layout mutates (2019 → Aug 2026); v1 pins the August 2026 layout | SRI published Form 103 layouts (<https://www.sri.gob.ec/formularios-e-instructivos>), 12 sheets | Temporal selector period→version (ADR 0001) |
| Purchase-side ATS reconciliation | Needs the ATS installable chain first | Same seam as `l10n_ec_104_ats_reconcile` | `l10n_ec_103_ats_reconcile` glue |
