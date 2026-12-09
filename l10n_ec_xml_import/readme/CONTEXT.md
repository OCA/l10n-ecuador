## Why a dedicated wizard instead of `_get_edi_decoder()`

Odoo's core `account.edi.common` `_get_edi_decoder()` hook only decodes files
attached directly onto an existing move or journal upload; it does not support:

1. **Fetching from the SRI by 49-digit access key:** users often receive only
   the *clave de acceso* on a RIDE PDF and need the wizard to query the public
   SRI `autorizacionComprobante` SOAP service, unwrap the authorized
   `<comprobante>`, and import it in one step.
2. **Matching customer `07` withholdings to posted sales:** a customer
   `comprobanteRetencion` is not a vendor bill; each `docSustento` must match
   one of our posted `out_invoice` documents by SRI number and customer RUC and
   route through `l10n_ec.wizard.create.sale.withhold` so invoice links,
   reconciliation, Form 104, and ATS behave identically to manual entry.
3. **Explicit purchase defaults:** choosing the target purchase journal and
   expense account upfront keeps draft vendor bill creation predictable.

## Why supplier `01` and customer `07` share one wizard

In Ecuadorian accounting workflows, supplier *facturas* (`01`) and customer
*comprobantes de retención* (`07`) are the two primary third-party SRI XML
documents received by a company, and both arrive through the same two channels:
an XML file (bare or `<autorizacion>` envelope) or a 49-digit *clave de acceso*
retrieved from the SRI `autorizacionComprobante` service.

Keeping both in `l10n_ec_xml_import` shares the SRI XML/envelope parser
(`models/sri_xml.py`), SOAP unwrapping, input-mode validation, duplicate
authorization-key/reference checks, and XML attachment logic without duplicating
module or wizard plumbing. After `parse_sri_xml()` identifies `codDoc`, the
wizard dispatches each flow to its own accounting target: a draft vendor bill
(`01`) vs. a posted sale withholding voucher via
`l10n_ec.wizard.create.sale.withhold` (`07`), exposed under both **Vendors**
and **Customers**.

## Architecture & Validation Rules

- **Standalone parser (`models/sri_xml.py`):** parses bare `factura` (`01`) and
  `comprobanteRetencion` (`07`) documents as well as `<autorizacion>` envelopes
  according to the public SRI *Ficha Técnica* schema. Raises `ValueError` (with
  lazy translations) on malformed XML, unsupported document types, missing
  required tags, or non-numeric amounts before any SQL writes occur.
- **Purchase VAT tax resolution (`01`):** matches `company_id`,
  `type_tax_use = 'purchase'`, exact `amount`, and `l10n_ec_xml_fe_code`.
  Multiple sustento variants are disambiguated via non-translatable Ecuadorian
  chart-template XML IDs (`tax_vat_15_510_sup_01`, `tax_vat_510_sup_01`,
  `tax_vat_05_510_sup_01`, `tax_vat_510_08_sup_01`, `tax_vat_517_sup_02`,
  `tax_vat_541_sup_02`, `tax_vat_542_sup_02`) and `l10n_ec_code_base`, ensuring
  identical behavior regardless of user language.
- **Draft bills vs. posted withholdings:** vendor bills remain in `draft` so
  accountants review tax sustainment (`l10n_ec_code_ats`) and inventory lines
  before posting. Customer `07` withholdings post via
  `l10n_ec.wizard.create.sale.withhold` and log a chatter warning if the XML
  `valorRetenido` differs from `round(base * rate / 100, 2)` beyond tolerance.
- **SRI authorization response unwrapping:** `l10n_ec_account_edi`'s
  `_l10n_ec_edi_process_response_auth` operates on an existing
  `account.edi.document` record, writes authorization metadata onto it, and does
  not return the `<comprobante>` XML payload; therefore this wizard unwraps the
  SOAP response directly without creating an EDI document.
- **Refusals:** ICE/IRBPNR-only lines, *reembolsos*, non-USD companies or
  non-DOLAR currencies, invalid calendar dates, mismatched customers, and
  duplicate document numbers or authorization keys raise `UserError`.
