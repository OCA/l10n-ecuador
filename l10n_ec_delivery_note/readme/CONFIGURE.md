To configure Ecuadorian delivery notes:

1. **Journal / Emission Point:**
   - Go to **Invoicing > Configuration > Journals** and open or create a **Sales** journal with **Use Documents** enabled.
   - Set the Ecuadorian **Entity**, **Emission**, **Emission Address**, and **Emission Type** (`Electronic` or `Pre Printed`).
2. **Inventory Settings:**
   - Go to **Inventory > Configuration > Settings**.
   - Configure **Days of transfer by default**, **Delivery Note Version** (`1.1.0`), and **Validate Invoice Exist** if sales orders must be invoiced before creating a delivery note.
3. **Operation Types:**
   - Go to **Inventory > Configuration > Operation Types** and enable **Default Delivery Note** on outgoing or internal picking types where delivery notes should be created by default.
4. **Carriers:**
   - On a contact (**Contacts**), enable **Is Carrier?** and set the carrier's identification type, VAT number, and **Car plate**.
