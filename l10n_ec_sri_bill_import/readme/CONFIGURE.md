- **Company**: set a valid RUC on the company's partner. A document is only
  imported when it was issued to that RUC, or to the identity card it derives
  from.
- **Purchase journal**: at least one purchase journal of the company must use
  documents (`l10n_latam_use_documents`).
- **Vendors**: when `l10n_ec_withhold` is installed, set the **Tax Support** on
  the vendor to have it copied to the bill and to pick the purchase tax that
  matches it. Register the vendor's
  product codes on the *Purchase* tab of the products to have the lines linked
  to them.
- **Multi-company**: under **Invoicing ‣ Configuration ‣ Settings ‣ Ecuadorian
  Localization**, check *Vendors Created by the SRI Import Belong to the
  Company* to create new vendors for the importing company only. Otherwise new
  vendors are shared by all companies. A contact that belongs to another
  company is never used.
- **Background import**: the scheduled action *SRI: import queued received
  documents* runs every five minutes and imports twenty queued documents per
  run.
- **Receiving goods**: under **Invoicing ‣ Configuration ‣ Settings ‣ Ecuadorian
  Localization**, check *Vendor Bills Receive Their Storable Products* to have
  the posting of a vendor bill receive its storable products. It is a setting
  of each company and the company needs a warehouse. Set **Tracking: By Lots**
  and **Expiration Date** on the products whose lots must be typed on the bill.
- **Lot reading rules**: under **Invoicing ‣ Vendors ‣ SRI Documents ‣ Lot
  Reading Rules**, each rule tells which additional detail (`detAdicional`) of
  a line holds the lot and the expiration date, and how to read them with a
  regular expression. The module ships the formats known so far. Add a rule,
  optionally for one vendor only, when a vendor writes them differently; the
  *Try It* section shows what the rule reads from a pasted detail.
