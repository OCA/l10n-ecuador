Recording reimbursed vouchers:

On an Ecuadorian customer invoice (**Invoicing ‣ Customers ‣ Invoices**) or
purchase liquidation (**Invoicing ‣ Vendors ‣ Liquidation of Purchase**), the
**Reimbursements** tab lists one row per third-party voucher:

- **Document Type**: SRI Tabla 4 document type of the reimbursed voucher
  (defaults to `01` Invoice).
- **Supplier**: Original third-party supplier (`res.partner`), from which the
  SRI identification code (Tabla 6) and supplier type (`01` Persona Natural or
  `02` Sociedad) are derived.
- **Voucher Number**, **Issue Date**, and **Authorization Number**: SRI
  `001-001-000000001` sequential number, date, and 10–49 digit authorization.
- **VAT Tax**, **Taxed Base**, **No-Object Base**, **Exempt Base**, and
  **VAT Amount**: Selecting an Ecuadorian VAT tax (0%, 5%, 8%, 12%, 14%, 15%,
  No-Object, or Exempt) automatically computes the VAT amount while leaving it
  editable for rounding adjustments.

![Reimbursements tab on a sales invoice](../static/description/reimbursement_tab.png)

Reimbursement rows can only be added, modified, or deleted while the parent
document is in **Draft** state. When posted and rendered to XML, the output
includes the header totals (`codDocReembolso = 41` and monetary
`totalComprobantesReembolso`) and `<reembolsos>` block validated against the
SRI XSD schemas:

```xml
<infoFactura>
  ...
  <codDocReembolso>41</codDocReembolso>
  <totalComprobantesReembolso>115.00</totalComprobantesReembolso>
  <totalBaseImponibleReembolso>100.00</totalBaseImponibleReembolso>
  <totalImpuestoReembolso>15.00</totalImpuestoReembolso>
  ...
</infoFactura>
<detalles>...</detalles>
<reembolsos>
  <reembolsoDetalle>
    <tipoIdentificacionProveedorReembolso>04</tipoIdentificacionProveedorReembolso>
    <identificacionProveedorReembolso>1313109678001</identificacionProveedorReembolso>
    <tipoProveedorReembolso>01</tipoProveedorReembolso>
    <codDocReembolso>01</codDocReembolso>
    <estabDocReembolso>001</estabDocReembolso>
    <ptoEmiDocReembolso>002</ptoEmiDocReembolso>
    <secuencialDocReembolso>000000003</secuencialDocReembolso>
    <fechaEmisionDocReembolso>04/03/2026</fechaEmisionDocReembolso>
    <numeroautorizacionDocReemb>1111111111111111111111111111111111111111111111111</numeroautorizacionDocReemb>
    <detalleImpuestos>
      <detalleImpuesto>
        <codigo>2</codigo>
        <codigoPorcentaje>4</codigoPorcentaje>
        <tarifa>15.00</tarifa>
        <baseImponibleReembolso>100.00</baseImponibleReembolso>
        <impuestoReembolso>15.00</impuestoReembolso>
      </detalleImpuesto>
    </detalleImpuestos>
  </reembolsoDetalle>
</reembolsos>
```
