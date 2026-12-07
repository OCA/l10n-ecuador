This module requires both `l10n_ec_account_edi` and `l10n_ec_withhold` to be
installed, along with the Ecuadorian chart of accounts (`l10n_ec`) and USD as
the company currency.

1. **Access rights:** users in the **Billing** (`account.group_account_invoice`)
   group or above can access **Invoicing ‣ Vendors ‣ Import SRI XML** and
   **Invoicing ‣ Customers ‣ Import SRI XML**. Auto-creating new suppliers on
   first sight during `01` import also requires **Contact Creation**
   (`base.group_partner_manager`).
2. **Supplier facturas (`01`):** ensure at least one regular purchase journal
   and expense account exist on the company (selectable in the wizard).
3. **Customer withholdings (`07`):** configure a **dedicated sale withholding
   journal** (`type = 'general'`, `l10n_ec_withholding_type = 'sale'`) on the
   company before importing customer `comprobanteRetencion` XMLs.
4. **Access-key lookup:** querying the SRI `autorizacionComprobante` web
   service requires outbound HTTPS access from the Odoo container to the SRI
   endpoints (`cel`/`celcer`). Uploading XML files works completely offline.
