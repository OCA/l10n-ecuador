To create and send delivery notes:

1. **From a Stock Transfer:**
   - Create or open an outgoing or internal transfer (`stock.picking`), enable **Create Delivery note?**, and select the **Emission Point**, **Delivery Note Carrier**, **Car plate**, and **Document Type** (`06`).
   - Click **Validate**. A wizard opens to confirm the document number, transfer/delivery dates, R.I.S.E., D.A.U., and notes before completing validation.
   - If the transfer creates or cancels a backorder, the delivery note fields appear directly inside the backorder confirmation dialog.
2. **Batch Creation from Multiple Transfers:**
   - Select one or more validated transfers for the same partner from the list view and run the **Create Delivery Note** action to group them into a single delivery note.
3. **Electronic Submission & Printing:**
   - Confirming the delivery note queues its `account.edi.document` for SRI authorization (or click **Process now** on the form).
   - Once authorized, print the electronic RIDE PDF or send it to the customer via **Send by email** (or let the scheduled email cron send it automatically).
