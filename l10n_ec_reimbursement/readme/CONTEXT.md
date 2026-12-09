In Ecuador, an intermediary who pays expenses on behalf of a mandante (client)
and re-invoices them uses the SRI **reembolso** mechanism defined in the
*Ficha Técnica de Comprobantes Electrónicos*:

- On a sales invoice (`out_invoice`, `codDoc = 01` in `infoTributaria`), the
  header `<infoFactura>` carries `<codDocReembolso>41</codDocReembolso>`,
  `<totalComprobantesReembolso>` (sum of bases plus taxes),
  `<totalBaseImponibleReembolso>`, and `<totalImpuestoReembolso>`, followed by
  the `<reembolsos>` section after `<detalles>`.
- On a purchase liquidation (`in_invoice` with internal type
  `purchase_liquidation`, `codDoc = 03` in `infoTributaria`), the header
  `<infoLiquidacionCompra>` carries the same four elements and `<reembolsos>`
  follows `<detalles>`.

Each `<reembolsoDetalle>` identifies the original third-party supplier partner
(Tabla 6 identification code and Persona Natural `'01'` vs Sociedad `'02'`),
the reimbursed voucher's Tabla 4 document type (`01`, `03`, etc.), its
`001-001-000000001` number, issue date, authorization number, and
`<detalleImpuestos>` rows derived from explicit Ecuadorian VAT taxes and
optional non-taxable/exempt bases.
