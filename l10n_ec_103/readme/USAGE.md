To prefill a month's Form 103 return:

1. Open **Invoicing ‣ Configuration ‣ Ecuadorian SRI ‣ Form 103
   (Withholding)**.
2. Select the **Company** (must have Ecuador as its fiscal country), **Year**
   (`>= 2000`), and **Month** (`1`–`12`).
3. Optionally enter **Box 500: undistributed-profit advance compensation** from
   your dividends reading (defaults to `0.00`).
4. Click **Prefill** to collect the posted moves of the month and display the
   sorted per-box amounts in the preview area. Use **Recompute** if you adjust
   inputs before closing the dialog.
5. Click **Download CSV** to save `formulario_103_YYYYMM.csv`, a two-column
   (`casillero,valor`, 2 decimals) summary workpaper to carry into the SRI
   portal alongside any manual boxes.

Companies whose fiscal country is not Ecuador are refused with a `UserError`
and no CSV file is produced.

![Form 103 wizard](../static/description/form-103-wizard.png)
