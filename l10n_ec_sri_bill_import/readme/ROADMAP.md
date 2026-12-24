- Only invoices and credit notes are imported. Purchase liquidations, debit
  notes, waybills and withholdings are listed as *Not imported*.
- ICE and IRBPNR are not set on the lines: they are reported in the chatter to
  be added manually.
- The purchase tax matching the vendor's tax support is found through the tax
  **name** (`IVA 15% (510, 01 Créd)`), because taxes carry no tax support
  field. A renamed tax is no longer matched and the first tax of the rate is
  used instead, with a warning.
- One tax support is applied to the whole bill: the vendor's default.
- Products are only matched through the vendor code registered on the product.
