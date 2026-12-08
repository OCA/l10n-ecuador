This module ships the `l10n.ec.temporal` mixin, the effective-dated SRI
referential catalogs, the block collectors, the XML builder, the business and
schema validators, and the generation wizard that composes them.

## Generating a month

`l10n.ec.ats.generate` takes a company, a year, and a month, and produces one
`AT{mmaaaa}.zip` holding a single XML that passes `ats.xsd` and SRI business
rules.

In the interface, open **Invoicing ‣ SRI ‣ ATS**, select the company, year, and
month, and follow the two-step workflow:

1. Click **Generate** (`action_generate()`). This validates the period, runs
   the full pipeline (`collect -> business rules -> build -> ats.xsd -> zip`),
   attaches the ZIP archive to the wizard, writes any non-blocking alerts to the
   `warnings` field, and keeps the dialog open.
2. Inspect any alerts displayed in `warnings`, adjust source records and click
   **Recompute** if needed, then click **Download ZIP** (`action_download()`) to
   download the archive.

```python
wizard = env["l10n.ec.ats.generate"].create(
    {"company_id": company.id, "anio": 2026, "mes": 8}
)
wizard.action_generate()
if wizard.warnings:
    _logger.info(wizard.warnings)
action = wizard.action_download()  # {"type": "ir.actions.act_url", "url": "/web/content/<id>?download=true"}
```

The archive name follows ficha técnica §1.2: `AT` then the month then the year,
both zero-padded, with no separator or special character (for example, March
2026 is `AT032026.zip`). Inside it there is one member, `AT{mmaaaa}.xml`. The
archive is attached to the wizard record and served through `/web/content`, so
the bytes downloaded are the exact bytes that were validated.

![ATS wizard](../static/description/ats-generate-wizard.png)

## When generation is refused

Every blocking problem in a period arrives in **one** numbered `UserError`, and
no file is produced. One error per lookup would make a bad period unreadable,
and quietly omitting unusable documents is refused; the message always closes by
stating that no value was assumed.

Four categories stop generation, naming the table, code, or record:

| Cause | How it is reached |
| --- | --- |
| **Catalog gap** | No entry covers the reported day (e.g. `Tabla 13` publishes card payment forms from 2016-05-01, so a sale declaring form `20` in March 2016 cannot be filed) |
| **Catalog overlap** | Two entries claim the same day (e.g. `Tabla 12` resolved as a whole so two VAT regimes cannot apply at once) |
| **`unresolved` `Tabla 3.10` rate** | A withheld `codRetAir` resolves to a rate window marked `unresolved` because the SRI source states no single percentage |
| **Missing or invalid source data** | Collectors aggregate per-document errors (e.g. missing SRI authorization, missing `l10n_ec_tax_support`, `000` establishment, invalid RUC) |

An out-of-range period (`anio < 2000` or `mes` outside `1..12`) raises a
`ValidationError` directly on the wizard record.

## Warnings do not block

`ESQUEMA` classifies some findings as *advertencias* / *alertas* (non-blocking)
and others as *graves* (blocking). Both come back from
`l10n.ec.ats.generate._l10n_ec_run()` as `(attachment, violations)`: blocking
violations abort generation with a `UserError`, while non-blocking alerts are
written into `wizard.warnings` and rendered in the wizard dialog beside
**Download ZIP** so the user can review them before filing.

A programmatic caller can inspect the raw violation objects directly:

```python
attachment, violations = wizard._l10n_ec_run()
for violation in violations:
    _logger.info("%s -- %s", violation.rule, violation)
```

## Reading a historical period

The reported period is the only input. Every catalog lookup resolves through
`_applicable_on(last day of the reported month)`, so generating 2016-06 resolves
`Tabla 12`'s 14% VAT regime, `Tabla 3.10`'s 8% `porcentajeAir` for concept
`304`, and the `Tabla 13` payment forms active in that month, while periods from
2024-04-01 onward resolve `Tabla 12`'s 15% VAT regime (Decreto 198).

**`valorRetIva` of `0.00` is not an error.** `ESQUEMA` row 24 states *"Debe ser
igual a la baseImpGrav aplicando el porcentajeIva (tabla 11). El valor puede ser
mayor o igual, si no existe valor colocar 0.00"*. A `ventas` row where the client
withheld no IVA files `0.00` with no finding. A non-zero value is checked against
the `Tabla 11` shares in force for the reported period, and any mismatch produces
a non-blocking alert rather than a blocking error.

## Validating an ATS document

`l10n_ec_ats.schema` exposes the schema validator directly:

```python
from odoo.addons.l10n_ec_ats.schema import ATS_XSD_PATH, validate_ats_xml

result = validate_ats_xml(xml_string)
if not result.is_valid:
    raise UserError("\n".join(result.errors))
```

`validate_ats_xml` accepts `str` or `bytes` and returns
`AtsValidationResult(is_valid, errors)`. It never raises on malformed XML:
unparseable input returns `is_valid=False` with parser diagnostics in `errors`.

## The schema is grammar, not the norm

`data/xsd/ats.xsd` is the official SRI schema, shipped with four mechanical text
normalizations (BOM removed, UTF-8 XML declaration, LF line endings, trailing
whitespace stripped) pinned by tests without altering any type, facet, pattern,
or element.

The schema enforces lexical shape and element ordering, not full SRI business
rules:

- `totalVentas` may be negative in the XSD, whereas `monedaType` cannot.
- `fechaType` checks `01..31` / `01..12` without calendar validation (such as
  `31/02/2020`).
- `establecimientoType` allows `000`, whereas `numEstabRucType` and
  `codEstab` set `minExclusive 000`.
- `razonSocial` and `denoProv` only allow `[a-zA-Z0-9\s]`, so accents and
  punctuation are stripped by the builder.

Both layers — `validators.py` for SRI business rules and `schema.py` for
`ats.xsd` grammar — run on every generated document.

## Catalog semantics

The temporal semantics of `l10n.ec.temporal` are:

- Windows are **inclusive of both endpoints** (`date_start <= d` and
  `date_end is null or d <= date_end`).
- A null `date_end` means **open-ended**.
- `date_start > date_end` raises a `ValidationError`.
- Two windows **overlap** when they share at least one day.
- Models inheriting `l10n.ec.temporal` provide `_applicable_on(date,
  domain=None)`, `_temporal_overlapping(other)`, and `_temporal_gaps(key)`.

## Evidence: SRI validator acceptance

A generated `AT112026.xml` (four purchase invoices including a foreign supplier on
a passport, one credit note, one debit note, one ICE invoice, and one invoice
with purchase withholdings) was submitted to the SRI ATS validator and returned
**accepted** with the following talón summary:

| Concept | Registros | BI tarifa 0% | BI tarifa != 0% | BI no objeto | Valor IVA |
| --- | --- | --- | --- | --- | --- |
| 01 Factura | 4 | 200.00 | 2100.00 | 300.00 | 315.00 |
| 04 Nota de crédito | 1 | 0.00 | 100.00 | 0.00 | 15.00 |
| 05 Nota de débito | 1 | 0.00 | 250.00 | 0.00 | 37.50 |
| **Total** | **6** | **200.00** | **2450.00** | **300.00** | **367.50** |

| Retención | Concepto | Registros | Base | Retenido |
| --- | --- | --- | --- | --- |
| Renta | `304` servicios donde predomina el intelecto | 1 | 1200.00 | **120.00** |
| IVA | `50%` | — | — | **75.00** |

![DIMM talón of a generated month](../static/description/ats-dimm-talon.png)

With `Tabla 12` including the 15% IVA regime under Decreto 198 (effective
2024-04-01), 15% transactions match the active catalog regime. Note that the
upstream SRI validator (plugin 1.19.0) throws a `NullPointerException` when
building the talón summary if a `ventas` block contains physical-emission sales
(`tipoEmision = F`); see `ROADMAP.md` for details.