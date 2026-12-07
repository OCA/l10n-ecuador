To prefill a month's Form 104 return:

1. Open **Invoicing ‣ Configuration ‣ Ecuadorian SRI ‣ Form 104 (IVA)**.
2. Select the **Company** (must have Ecuador as its fiscal country), **Year**
   (`>= 2000`, defaults to the previous month's year), and **Month** (`1`–`12`,
   defaults to the previous month).
3. Optionally enter any manual **Prior-period boxes** (`carryover_*`, such as
   prior-month tax to settle `483` or prior credit balances `605`–`608`) from
   your previous filing; they default to `0.00`.
4. Click **Prefill** to collect the posted moves of the month and display the
   sorted per-box amounts in the preview area. Use **Recompute** if you adjust
   inputs before closing the dialog.
5. Click **Download CSV** to save `formulario_104_YYYYMM.csv`, a two-column
   (`casillero,valor`, 4 decimals for box `563` and 2 decimals for all other
   boxes) summary workpaper to carry into the SRI portal alongside any manual
   boxes.

A company whose fiscal country is not Ecuador is refused with a `UserError` and
no file is produced.

![Form 104 wizard](../static/description/form_104_wizard.png)
