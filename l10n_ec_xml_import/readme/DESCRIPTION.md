This module imports Ecuadorian SRI electronic XML documents—both supplier
*facturas* (`01`) and customer *comprobantes de retención* (`07`)—through a
single wizard with two input modes:

1. **XML file upload:** attach the signed XML or `<autorizacion>` envelope
   provided by the supplier or customer.
2. **SRI 49-digit access key:** enter the *clave de acceso* and let the wizard
   retrieve the authorized `<comprobante>` from the public SRI
   `autorizacionComprobante` web service.

Both modes run the same parser and apply strict validation before persistence:

- **Supplier *facturas* (`01`):** resolve or create the supplier by RUC (tagged
  under *Imported Suppliers*), map each detail line to the company purchase VAT
  tax matching its exact rate and SRI `codigoPorcentaje`, attach the source
  XML, prevent duplicates by `(supplier, SRI number)` or authorization key, and
  create a **draft** vendor bill for tax/sustento review prior to posting.
- **Customer *retenciones* (`07`):** match every `docSustento` against posted
  customer invoices (`out_invoice`) by SRI number and customer RUC, create and
  post the sale withholding voucher via `l10n_ec.wizard.create.sale.withhold`
  (preserving standard invoice links and reconciliation), attach the source
  XML, prevent duplicates, and log a chatter warning if the XML
  `valorRetenido` diverges from `base × rate`.
