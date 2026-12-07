![Import SRI XML wizard](../static/description/import_sri_xml.png)

## Supplier *factura* (`01`)

1. Open **Invoicing ‣ Vendors ‣ Import SRI XML**.
2. Select the target **Purchase Journal** and **Expense Account**.
3. Attach the supplier `factura` XML file, or enter its 49-digit access key
   (*clave de acceso*). When both are provided, the file takes precedence.
4. Click **Import**. The wizard creates and opens a **draft** vendor bill:
   - Resolves the supplier by RUC (auto-creating it under *Imported Suppliers*
     on first sight if no name/RUC conflict exists).
   - Sets the SRI number as vendor reference / LATAM document number and stores
     the authorization number in `l10n_ec_electronic_authorization`.
   - Creates one bill line per XML detail mapped to the company purchase VAT
     tax matching its exact rate and SRI `codigoPorcentaje`.
   - Attaches the source XML to the bill.
5. Review taxes, sustento, and amounts, then post the bill. Duplicate bills
   (same supplier and SRI number, or same authorization key) are refused.

## Customer *retención* (`07`)

1. Open **Invoicing ‣ Customers ‣ Import SRI XML** (also available under
   **Invoicing ‣ Vendors ‣ Import SRI XML**).
2. Attach the customer `comprobanteRetencion` XML file, or enter its 49-digit
   access key. When both are provided, the file takes precedence.
3. Click **Import**. Each `docSustento` is matched to a posted customer invoice
   (`out_invoice`) by SRI number and customer RUC, and the sale withholding
   voucher is created and posted via `l10n_ec.wizard.create.sale.withhold` with
   the source XML attached.
4. If the XML `valorRetenido` differs from `base × rate` beyond rounding
   tolerance, the withholding voucher is still created and a warning is logged
   in its chatter for review.
5. Unmatched invoices, customer mismatches, draft invoices, unknown withholding
   rates, or duplicates are refused with a clear error message.

## Importing by access key

1. Leave **SRI XML file** empty, enter the 49-digit access key, and click
   **Import**.
2. The wizard queries the public SRI `autorizacionComprobante` service, unwraps
   the authorized `<comprobante>`, and runs the same import flow. If the SRI
   does not return an authorized document, upload the XML file directly.
