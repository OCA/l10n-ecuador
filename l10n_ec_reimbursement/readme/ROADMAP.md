The following items are left as future enhancements:

- **ATS integration (`totbasesImpReemb` and `reembolsos` detail rows)**:
  Integrate reimbursement base totals and `<reembolsos>` blocks into `l10n_ec_ats`
  once that module adds ATS reimbursement support (in a separate bridge or
  extension module).
- **ICE on reimbursed vouchers**: Add ICE amount and tariff-code support to
  `l10n.ec.reimbursement.detail` so `<detalleImpuesto>` rows with `codigo = 3`
  can be recorded and emitted with an explicit SRI ICE percentage code.
- **Tax support (*sustento tributario*) cross-check**: Validate the move's
  tax support against reimbursed document types (Tabla 5) once ATS support is
  connected.
