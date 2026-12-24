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
- One lot is typed per bill line. Goods of one line that arrive in several lots
  need the line split, or the receipt corrected in Inventory.
- The lot is read from the additional details of the line with the *Lot
  Reading Rules*. A vendor whose format has no rule yet needs one, and until
  then its lots are typed by hand. A line the vendor states in several lots is
  reported and left without lot.
- The line is received in the unit of measure of the bill line. A vendor that
  invoices boxes of a product stocked in units needs the unit of measure set on
  the line before posting.
- Credit notes do not return goods: the return is made from the receipt.
- A bill reset to draft keeps its receipt. Changing the quantity or the product
  of a line already received does not change what was received.
