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
