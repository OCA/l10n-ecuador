## Tables deliberately not loaded

Only the tables an in-scope ATS block needs are loaded. `Tabla 6` (distrito
aduanero), `7` and `7.1` (código régimen), `8` (tarjetas de crédito), `9`
(tipos de fideicomiso), `10` (tipo de exportación), `16` (países), `17`
(paraísos fiscales), `18` (tipos de ingresos del exterior) and `19` (tipos de
régimen fiscal del exterior) exist in `Catalogo_ATS.xls` and serve ATS blocks
outside this module's scope: exports, trusts and funds, card issuers, and
foreign tax regimes.

## Known issues

- `Tabla 2` codes `15`, `16`, `17` and `18` have an empty
  `transaction_type_codes`: the transaction type they name matches no row of
  the referred table, so it is left empty rather than guessed.
- `Tabla 4` gives codes `373` and `374` the same description, and reproduces
  the source's `PROCENTAJE DE IVA` title spelling verbatim.
- `Tabla 4` states validity dates only in prose footnotes for codes `364` and
  `375`; its `Fecha de vigencia` column is empty in every row, so the whole
  table carries the `1900-01-01` sentinel.
- `Tabla 3.10` blocks `AF` and `AK` state no non-resident header, so their 87
  rows over the 44 `5xx` codes read `residente` while nineteen other eras read
  `no_residente`; it is recorded as the source states it.
- The 15% VAT regime in `Tabla 12` (effective 2024-04-01) comes from Decreto
  Ejecutivo Nro. 198, not from the workbook.
