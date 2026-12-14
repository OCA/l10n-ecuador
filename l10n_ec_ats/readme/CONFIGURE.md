The module requires `l10n_ec_base`, `l10n_ec_account_edi`, and
`l10n_ec_withhold`, and exposes the generation wizard under **Invoicing ‣ SRI ‣
ATS**.

## Access rights

Users who generate ATS files need **Accounting / Billing Administrator**
(`account.group_account_manager`) rights, which grant access to
`l10n.ec.ats.generate`. Referential catalog models are readable by every
internal user (`base.group_user`) and maintained by **Settings**
(`base.group_system`). `l10n.ec.ats.collector` is an `AbstractModel` and carries
no ACL of its own.

## Company and journals

- **Company (`res.company`)**: set a valid Ecuadorian RUC on `partner_id.vat`
  (validated by the module 11 check digit) and a business name on
  `l10n_ec_business_name` or `partner_id.name`. Set `l10n_ec_regimen` when the
  taxpayer files under a semestral RIMPE regime (`regimenMicroempresa`).
- **Journals (`account.journal`)**: configure `l10n_ec_entity` and
  `l10n_ec_emission` (`001` or higher; `000` is rejected across collectors,
  builder, and validators) on issuing and purchase journals, and set
  `l10n_latam_use_documents` so `tipoEmision` (`E` vs `F`) resolves accurately.
  Configure `l10n_ec_sri_payment_id` for default payment forms (`Tabla 13`).

## Partners, vendor bills, and taxes

- **Partners (`res.partner`)**: ensure `vat`, identification type, and
  `country_id` (required for foreign partners to resolve `tipoProv` /
  `tipoCliente` from `Tabla 14`) are set, along with `l10n_ec_related_party`.
- **Vendor bills (`account.move`)**: capture `l10n_ec_tax_support` (`Tabla 05`),
  supplier document number (`ESTABLISHMENT-POINT-SEQUENTIAL`), and
  `l10n_ec_electronic_authorization`. Missing authorizations or document
  numbers abort generation rather than substituting placeholder values.
- **Taxes (`account.tax`)**: set `l10n_ec_code_ats` to the `Tabla 3.10`
  concept code on income withholding taxes and ensure each tax belongs to its
  corresponding Ecuadorian tax group (`l10n_ec_type`).

## Effective-dated catalogs

All referential tables (`Tablas A, 01, 02, 04, 05, 11, 12, 13, 14, 15, 20, 21`
and `Tabla 3.10`) are loaded as data records with inclusive
`[date_start, date_end]` windows:

- Undated SRI tables carry the sentinel `1900-01-01` in `date_start` with an
  empty `date_end`.
- `Tabla 3.10` entries whose SRI cell states a range, dash, or legal reference
  instead of a single percentage are marked `unresolved` with the verbatim cell
  text in `source_note`; periods that reference an `unresolved` rate refuse to
  generate rather than guessing a percentage.
