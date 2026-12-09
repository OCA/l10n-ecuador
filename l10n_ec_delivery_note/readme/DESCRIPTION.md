The `l10n_ec_delivery_note` module adds Ecuadorian Delivery Notes (*Guías de Remisión*, document type `06`) to Odoo Inventory and Sales, including electronic generation, XSD validation, SRI web-service submission, RIDE PDF reporting, and customer portal/email delivery.

## Features

1. **Delivery Notes (`l10n_ec.delivery.note`):** Manage delivery notes linked to one or more stock transfers, sales orders, and invoices, with automatic Ecuadorian sequential numbering (`entity-emission-sequence`).
2. **Stock Transfer Integration:** Prompt for delivery note data when validating outgoing or internal transfers (including backorder confirmations), or batch multiple validated transfers into a single delivery note.
3. **Electronic Invoicing (SRI):** Generate, sign, XSD-validate (`GuiaRemision`), and submit electronic delivery notes asynchronously through `account.edi.document` and `l10n_ec_account_edi`.
4. **RIDE PDF & Email Delivery:** Print the electronic delivery note RIDE report and automatically email authorized delivery notes with their signed XML attachment to customers.
5. **Portal Access:** Allow customers to view and download their delivery notes from the Odoo portal.
