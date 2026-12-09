To reconcile a month's Form 104 aggregates against the ATS blocks:

1. Open **Invoicing ‣ Configuration ‣ Ecuadorian SRI ‣ 104 vs ATS** (defined
   by `l10n.ec.104.ats.reconcile` in `wizards/l10n_ec_104_ats_reconcile.py` and
   `wizards/l10n_ec_104_ats_reconcile_views.xml`).
2. Select the **Company** (must have Ecuador as its fiscal country), **Year**
   (`>= 2000`, defaults to the previous month's year), and **Month** (`1`–`12`,
   defaults to the previous month).
3. Click **Reconcile** to run both collectors over the posted customer moves
   of the period and render the verdict preview (`MATCH`, or `DRIFT` with the
   ATS and 104 amounts side by side). Use **Recompute** if you adjust inputs
   before closing the dialog.
4. Click **Download CSV** to save `reconcile_104_ats_YYYYMM.csv`.

A company whose fiscal country is not Ecuador or a period that the ATS cannot
build (an unfilable document, establishment error, or header error) is refused
in a single `UserError` with the reasons, and no verdict or CSV is produced.
