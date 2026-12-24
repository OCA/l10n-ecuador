To import one document:

1. Open **Invoicing ‣ Vendors ‣ SRI Documents ‣ Import from the SRI**.
2. Keep **One access key** selected and paste the 49 digits.
3. Click **Import**. The SRI is queried and the vendor bill opens in draft.

To import many documents:

1. Download the *Comprobantes recibidos* TXT report from the SRI portal.
2. Open **Import from the SRI**, select **Received documents TXT file** and
   load the report unmodified.
3. In the list that opens, select the rows to import and click **Import
   Selected**. The first ten are imported right away; the rest is queued and
   imported in the background.

Every imported bill carries the XML as an attachment and a note in the chatter
listing what must be reviewed before posting: lines without product, taxes that
could not be set and differences between the computed total and the total of
the document.

To receive the goods of a bill, with *Vendor Bills Receive Their Storable
Products* enabled:

1. On the draft bill, choose the product of each line the import left without
   one. The price and the taxes of the document are kept.
2. Choose the **Receipt Warehouse**, or leave it empty to use the default one.
3. Check the **Lot** and the **Expiration** of the lines whose product is
   tracked by lots. They are filled in when the vendor states them in the
   document and a lot reading rule knows its format; type them otherwise.
4. Post the bill. The receipt is created and validated, and the **Receipts**
   button opens it. A product tracked by serial numbers leaves the receipt
   waiting in Inventory for its serial numbers.

Resetting the bill to draft keeps the receipt; posting it again values the
receipt at the new price and receives only the lines not received yet. A bill
whose goods are in the warehouse cannot be cancelled until they are returned to
the vendor.
