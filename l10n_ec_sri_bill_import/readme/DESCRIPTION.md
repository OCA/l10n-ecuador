This module imports the electronic documents that vendors issued to the company
and creates the matching vendor bill or credit note in draft.

A document is fetched from the SRI authorization web service with its 49-digit
access key. The key is either typed by the user or read from the *Comprobantes
recibidos* TXT report downloaded from the SRI portal, whose rows are listed so
the user chooses which ones to import.

The bill is created on top of the OCA Ecuadorian localization: document type
and number, electronic authorization, SRI payment method and purchase taxes are
filled in, plus the tax support when `l10n_ec_withhold` is installed, which are the values the ATS requires for
purchases afterwards.

Invoices (`01`) and credit notes (`04`) are imported. The other document types
are listed and left untouched.

For companies that buy without purchase orders, the bill is also what receives
the goods. When the company enables it, posting a vendor bill creates and
validates the receipt of its storable products in the chosen warehouse, with
the lot and expiration date typed on each bill line, and values it at the price
of the bill instead of the current cost of the product.

The code the vendor uses for each product is kept on the imported line. Once a
product is chosen and the bill posted, the code is registered on that product
and the next bill of the vendor finds it by itself.

The lot and the expiration date are read from the additional details of each
invoice line, where vendors write them in formats of their own, through
configurable reading rules.
