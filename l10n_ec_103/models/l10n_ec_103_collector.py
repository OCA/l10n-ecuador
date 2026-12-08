"""Collector of Form 103 boxes from posted moves of the period.

Single source of truth for every derivable box of the SRI *Formulario 103
Retenciones en la Fuente*. The collector aggregates posted
``account.move.line`` balances (``parent_state = 'posted'``, ``company_id``,
``date`` within the reported month, ``move_type`` in
``in_invoice``/``in_refund``/``entry``) grouped by the ``account.account.tag``
records referenced by the core ``l10n_ec.tax_report_103`` report via
``_get_matching_tags()``, rather than matching translated tag names.

The wizard renders the collected amounts as an on-screen preview and a
``casillero,valor`` CSV workpaper for manual entry into the SRI portal (it is a
per-box summary CSV, not the SRI XML/JSON upload file).

Layout & Scope (v1):
    v1 pins the August 2026 Form 103 layout (``Formulario RF desde ago 2026``).
    Boxes 302/352 are collected whenever booked with core tax
    ``income_tax_withholding_302`` (otherwise payroll outside accounting moves
    remains manual). Box 332 (purchases not subject to withholding) is included
    in the resident base subtotal 349.

Derived Rules (D1-D5):
    - **D1 — Base legs add, tax legs negate:** Withholding taxes carry
      negative rates, so tax lines (``tax_line_id != False``) post opposite-
      signed to base lines while core formulas remain positive; vendor credit
      notes mirror both sides, keeping net boxes exact.
    - **D2 — Resident/non-resident split by first digit:** Resident boxes
      start with ``3`` (subtotals ``349``/``399``) and non-resident boxes start
      with ``4`` (subtotals ``497``/``498``).
    - **D3 — 499 = 399 + 498; base subtotals stay out:** Box 499 sums only
      the withheld tax subtotals; base subtotals 349 and 497 are informative.
    - **D4 — Box 500 defaults to 0.0 as named input:** Undistributed-profit
      advance compensation (art. 39.2.1 LRTI) travels in ``carryover``; box 501
      is ``499 - 500``.
    - **D5 — v1 pins the August 2026 layout:** Multi-version temporal
      selection is out of v1 scope (see ADR 0001).
"""

import re

from odoo import models

#: Fallback regex for ``tax_tags`` formulas on lines with empty report code.
TAG_RE = re.compile(r"^(\d{3,4}) \(Reporte 103\)$")

WITHHOLD_MOVE_TYPES = ("in_invoice", "in_refund", "entry")

SUBTOTAL_BOXES = frozenset({"349", "399", "487", "497", "498"})


class L10nEc103Collector(models.AbstractModel):
    _name = "l10n.ec.103.collector"
    _description = "Ecuadorian Form 103 box collector"

    def _l10n_ec_103_tag_box_map(self):
        """Map ``account.account.tag`` IDs from ``l10n_ec.tax_report_103`` to boxes."""
        report = self.env.ref("l10n_ec.tax_report_103", raise_if_not_found=False)
        if not report:
            return {}
        expressions = report.line_ids.expression_ids.filtered(
            lambda expr: expr.engine == "tax_tags"
        )
        tags = expressions._get_matching_tags()
        tags_by_name = {tag.with_context(lang="en_US").name: tag for tag in tags}
        tag_to_box = {}
        for expr in expressions:
            code = expr.report_line_id.code or ""
            if code.startswith("c") and code[1:].isdigit():
                box = code[1:]
            else:
                match = TAG_RE.match((expr.formula or "").lstrip("-"))
                box = match.group(1) if match else ""
            if not box or box in SUBTOTAL_BOXES:
                continue
            tag_name = (expr.formula or "").lstrip("-")
            tag = tags_by_name.get(tag_name)
            if tag:
                tag_to_box[tag.id] = box
        return tag_to_box

    def _l10n_ec_103_collect_residents(self, company, date_start, date_finish):
        """Collect the resident boxes (3xx) and subtotals (349/399) for the month.

        Every box the chart tags is read off posted vendor bills, credit notes,
        and withhold entries: base lines carry the base boxes (302...), tax
        lines carry the withheld boxes (352...). Box 332 is included in 349.
        """
        boxes, base_by_digit, tax_by_digit = self._l10n_ec_103_collect_all(
            company, date_start, date_finish
        )
        out = {box: amount for box, amount in boxes.items() if box[0] == "3"}
        out["349"] = base_by_digit.get("3", 0.0)
        out["399"] = tax_by_digit.get("3", 0.0)
        return {box: company.currency_id.round(amount) for box, amount in out.items()}

    def _l10n_ec_103_collect_non_residents(self, company, date_start, date_finish):
        """Collect the non-resident boxes (4xx) and subtotals (497/498) for the month.

        Mirror of :meth:`_l10n_ec_103_collect_residents` over boxes starting
        with 4 (402-433 bases, 452-482 withheld). Treaty and tax-haven
        classification per payee remains manual in v1.
        """
        boxes, base_by_digit, tax_by_digit = self._l10n_ec_103_collect_all(
            company, date_start, date_finish
        )
        out = {box: amount for box, amount in boxes.items() if box[0] == "4"}
        out["497"] = base_by_digit.get("4", 0.0)
        out["498"] = tax_by_digit.get("4", 0.0)
        return {box: company.currency_id.round(amount) for box, amount in out.items()}

    def _l10n_ec_103_collect_totals(
        self, company, residents, non_residents, carryover=None
    ):
        """Compute Form 103 total boxes: 499, 500, and 501.

        Box 499 sums both withheld subtotals (399 + 498); base subtotals
        (349 + 497) remain informative. Box 500 (undistributed-profit advance
        compensation) travels in ``carryover`` defaulting to 0.0; 501 is
        499 - 500.
        """
        carryover = carryover or {}
        boxes = {
            "499": residents.get("399", 0.0) + non_residents.get("498", 0.0),
            "500": carryover.get("500", 0.0),
        }
        boxes["501"] = boxes["499"] - boxes["500"]
        return {box: company.currency_id.round(amount) for box, amount in boxes.items()}

    def _l10n_ec_103_collect_all(self, company, date_start, date_finish):
        """Aggregate tagged boxes plus base/tax legs keyed by first digit.

        Returns ``(boxes, base_by_digit, tax_by_digit)`` over posted vendor
        bills, credit notes, and withhold entries of the period using
        ``_read_group`` on ``account.move.line``.
        """
        tag_to_box = self._l10n_ec_103_tag_box_map()
        if not tag_to_box:
            return {}, {}, {}
        aml = self.env["account.move.line"].with_company(company)
        base_domain = [
            ("company_id", "=", company.id),
            ("parent_state", "=", "posted"),
            ("move_id.move_type", "in", list(WITHHOLD_MOVE_TYPES)),
            ("date", ">=", date_start),
            ("date", "<=", date_finish),
            ("tax_tag_ids", "in", list(tag_to_box)),
        ]
        boxes = {}
        base_by_digit = {}
        tax_by_digit = {}
        for is_tax_line, tax_filter in (
            (False, ("tax_line_id", "=", False)),
            (True, ("tax_line_id", "!=", False)),
        ):
            groups = aml._read_group(
                domain=[*base_domain, tax_filter],
                groupby=["tax_tag_ids"],
                aggregates=["balance:sum"],
            )
            for tag, balance_sum in groups:
                box = tag_to_box.get(tag.id) if tag else None
                if not box:
                    continue
                amount = -(balance_sum or 0.0) if is_tax_line else (balance_sum or 0.0)
                boxes[box] = boxes.get(box, 0.0) + amount
                leg = tax_by_digit if is_tax_line else base_by_digit
                leg[box[0]] = leg.get(box[0], 0.0) + amount
        return boxes, base_by_digit, tax_by_digit
