# ADR 0001: the layout mutates, v1 pins the current one

Date: 2026-10-12. Status: accepted (v1).

## Context

The official SRI Form 103 workbook (`FORMULARIO RETENCIONES EN LA FUENTE`, published at
<https://www.sri.gob.ec/formularios-e-instructivos>) carries twelve sheets, one layout
per validity window from 2019 to August 2026. Boxes appear (3440, sports-betting 348x,
donations 349x), split (312 → 3120/3121), and change meaning across sheets. A collector
hardcoding one layout files wrong the month the SRI publishes the next one -- and the
SRI publishes roughly one a year.

## Decision

v1 implements the `Formulario RF desde ago 2026` sheet and documents that pinned scope
in `models/l10n_ec_103_collector.py`. The version selector (period → layout, temporal
like `l10n.ec.temporal` in the ATS addon) is designed but explicitly out of v1: it needs
the twelve sheets parsed into effective-dated box rows, which is its own module-sized
task with its own tests (one layout diff per sheet).

## Consequences

- Filing a period predating August 2026 with this module is user error, and the module
  documentation states so; the wizard does not date-check beyond the 2000 floor on
  purpose (the floor is validation, the layout is policy).
- When the selector lands, rule D5 in `models/l10n_ec_103_collector.py` is the
  assumption that changes first: it pins the August 2026 layout.
- Future layout-version work parses directly from the official SRI published
  specifications rather than vendored binary copies in this repository.
