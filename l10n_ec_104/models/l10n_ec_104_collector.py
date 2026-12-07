"""Collector of Form 104 (IVA) boxes from posted moves of the period.

Single source of truth for every derivable box of the SRI *Formulario
Impuesto al Valor Agregado*: the collectors turn ``account.move`` records
(``state = 'posted'``, ``company_id``, ``move.date`` inside the reported
month) into per-box amounts, and the wizard renders them over the 104 report
of Odoo core (``odoo/addons/l10n_ec``, engine ``tax_tags``).

What core computes vs. what this module adds: Odoo core (``l10n_ec``,
``l10n_ec.tax_report_104``) defines the ``Reporte 104`` tax tags on the EC
chart template for individual sales, purchase, and withholding lines. This
collector reads those tagged balances directly via ``_get_matching_tags()``
and ``_read_group`` (never hardcoding rates or matching translated tag
names), and adds the filing layer core does not compute: section totals
(``409``/``419``/``429``, ``509``/``519``/``529``), linked credit-note
rate-difference adjustments (``423``/``424``, ``526``/``527``), slip counts
(``111``/``113``/``115``/``117``/``119``), cash-vs-credit sales settlement
(``480``–``485``/``499``), proportionality factor (``563`` at 4 decimals)
with suggested credit (``564``/``565``), and monthly tax/withholding
settlement totals (``601``/``602``/``620``/``699``/``799``/``801``/``859``).
Variable-rate boxes (``410``/``420``/``430``, ``530``/``533``/``534``)
stay at ``0.0`` until the chart publishes taxes carrying those tags.
"""

import re

from odoo import models
from odoo.tools import float_round

#: ``401 (Reporte 104)`` -> ``401``. Used only to parse core report formulas.
TAG_RE = re.compile(r"^(\d{3}) \(Reporte 104\)$")

SALES_MOVE_TYPES = ("out_invoice", "out_refund")
PURCHASE_MOVE_TYPES = ("in_invoice", "in_refund")

#: Move types carrying withhold tags. Vouchers are ``entry`` moves (the 07
#: the withhold flow posts), so the withhold boxes read invoices, refunds
#: and vouchers -- the same shape as the 103 ``WITHHOLD_MOVE_TYPES``.
SALES_WITHHOLD_MOVE_TYPES = ("out_invoice", "out_refund", "entry")
PURCHASE_WITHHOLD_MOVE_TYPES = ("in_invoice", "in_refund", "entry")
PURCHASE_WITHHOLD_BOXES = ("721", "723", "725", "727", "729", "731")

#: Boxes summed into the gross total 409. 425 (5% materials) sits inside
#: the sales section of the form, so the section total covers it. 410 reads
#: variable-rate taxes the chart does not ship yet, so it stays 0.0 until
#: the chart publishes them.
GROSS_BOXES = (
    "401",
    "402",
    "403",
    "404",
    "405",
    "406",
    "407",
    "408",
    "410",
    "425",
)
#: Boxes summed into the net total 419 (420 and 435, same remarks as 410
#: and 425: 435 is the 5% net box inside the section, 420 reads variable-rate
#: taxes the chart does not ship yet).
NET_BOXES = (
    "411",
    "412",
    "413",
    "414",
    "415",
    "416",
    "417",
    "418",
    "420",
    "435",
)
#: Tax boxes summed into the generated-tax total 429. 424 (adjustment in
#: favor) subtracts; 430 reads variable-rate taxes the chart does not ship
#: yet. 453 (credit notes to offset next month) is a manual carryover and is
#: not collected.
TAX_BOXES_ADD = ("421", "422", "423", "430", "445")
TAX_BOXES_SUB = ("424",)
#: Variable-rate sales boxes gating box 423 (see
#: ``_l10n_ec_104_rate_adjustment``).
VARIABLE_SALES_BOXES = ("410", "420", "430")
#: Boxes summed into the gross purchase total 509. 540 (5% materials)
#: sits inside the purchase section of the form, so the section total covers
#: it. 530 reads variable-rate taxes the chart does not ship yet.
PURCHASE_GROSS_BOXES = (
    "500",
    "501",
    "502",
    "503",
    "504",
    "505",
    "506",
    "507",
    "508",
    "530",
    "540",
)
#: Boxes summed into the net purchase total 519 (533 and 550, same remarks
#: as 530 and 540).
PURCHASE_NET_BOXES = (
    "510",
    "511",
    "512",
    "513",
    "514",
    "515",
    "516",
    "517",
    "518",
    "533",
    "550",
)
#: Tax boxes summed into the purchase-tax total 529. 527 (negative
#: adjustment) subtracts; 534 reads variable-rate taxes the chart does not
#: ship yet.
PURCHASE_TAX_BOXES_ADD = (
    "520",
    "521",
    "522",
    "523",
    "524",
    "525",
    "526",
    "534",
    "560",
)
PURCHASE_TAX_BOXES_SUB = ("527",)


class L10nEc104Collector(models.AbstractModel):
    _name = "l10n.ec.104.collector"
    _description = "Ecuadorian Form 104 collector"

    def _l10n_ec_104_tag_box_map(self):
        """Map ``account.account.tag`` IDs from ``l10n_ec.tax_report_104`` to boxes."""
        report = self.env.ref("l10n_ec.tax_report_104", raise_if_not_found=False)
        if not report:
            return {}
        expressions = report.line_ids.expression_ids.filtered(
            lambda expr: expr.engine == "tax_tags"
        )
        tags = expressions._get_matching_tags()
        tags_by_name = {tag.with_context(lang="en_US").name: tag for tag in tags}
        tag_to_box = {}
        for expr in expressions:
            tag_name = (expr.formula or "").lstrip("-")
            match = TAG_RE.match(tag_name)
            if not match:
                continue
            tag = tags_by_name.get(tag_name)
            if tag:
                tag_to_box[tag.id] = match.group(1)
        return tag_to_box

    def _l10n_ec_104_move_domain(
        self, company, date_start, date_finish, move_types, state="posted"
    ):
        """Return the base search domain for moves in the reported period."""
        domain = [
            ("company_id", "=", company.id),
            ("move_type", "in", list(move_types)),
            ("date", ">=", date_start),
            ("date", "<=", date_finish),
        ]
        if state:
            domain.append(("state", "=", state))
        return domain

    def _l10n_ec_104_line_domain(self, company, date_start, date_finish, move_types):
        """Return the base search domain for posted move lines in the period."""
        return [
            ("company_id", "=", company.id),
            ("parent_state", "=", "posted"),
            ("move_id.move_type", "in", list(move_types)),
            ("date", ">=", date_start),
            ("date", "<=", date_finish),
        ]

    def _l10n_ec_104_aggregate_boxes(
        self, company, date_start, date_finish, move_types, tag_to_box
    ):
        """Sum move-line balances grouped by ``tax_tag_ids`` in one query."""
        if not tag_to_box:
            return {}
        aml = self.env["account.move.line"].with_company(company)
        groups = aml._read_group(
            domain=[
                *self._l10n_ec_104_line_domain(
                    company, date_start, date_finish, move_types
                ),
                ("tax_tag_ids", "in", list(tag_to_box)),
            ],
            groupby=["tax_tag_ids"],
            aggregates=["balance:sum"],
        )
        totals = {}
        for tag, balance_sum in groups:
            box = tag_to_box.get(tag.id) if tag else None
            if box:
                totals[box] = totals.get(box, 0.0) + (balance_sum or 0.0)
        return totals

    def _l10n_ec_104_collect(self, company, date_start, date_finish, carryover=None):
        """Collect per-box amounts for the reported month.

        Composes the four blocks (sales, purchases, settlement, slip counts)
        so a caller needing the whole prefill has one entry point; the wizard
        uses the same composition.

        :param company: ``res.company`` the return is filed for.
        :param date_start: first day of the reported month.
        :param date_finish: last day of the reported month.
        :returns: ``dict`` mapping box number (``str``) to amount (``float``).
        """
        sales = self._l10n_ec_104_collect_sales(company, date_start, date_finish)
        purchases = self._l10n_ec_104_collect_purchases(
            company, date_start, date_finish
        )
        settlement = self._l10n_ec_104_collect_settlement(
            company, date_start, date_finish, sales, purchases, carryover=carryover
        )
        slips = self._l10n_ec_104_collect_slips(company, date_start, date_finish)
        return {**sales, **purchases, **settlement, **slips}

    def _l10n_ec_104_collect_slips(self, company, date_start, date_finish):
        """Count the sales/purchase slips of the period (111/113/115/117/119).

        The xlsx names only the slip totals, never which moves count, so this
        is a derived rule (D8): 111 counts posted customer invoices
        (``out_invoice``, every document type), 113 counts cancelled customer
        invoices that were posted at least once (``state = 'cancel'`` and
        ``posted_before = True``), 115 counts posted vendor bills except sales
        notes (code ``02``) and purchase liquidations, 117 counts the sales
        notes received (code ``02``), and 119 counts the purchase
        liquidations emitted (document ``internal_type``
        ``purchase_liquidation``: codes 03/45/294/344). Counts are numbers of
        documents, never amounts.
        """
        slips = self._l10n_ec_104_empty_slip_boxes()
        move_model = self.env["account.move"].with_company(company)
        sales = move_model.search(
            self._l10n_ec_104_move_domain(
                company, date_start, date_finish, ("out_invoice",), state=None
            )
        )
        slips["111"] = float(len(sales.filtered(lambda m: m.state == "posted")))
        slips["113"] = float(
            len(sales.filtered(lambda m: m.state == "cancel" and m.posted_before))
        )
        bills = move_model.search(
            self._l10n_ec_104_move_domain(
                company, date_start, date_finish, ("in_invoice",)
            )
        )
        liquidations = bills.filtered(
            lambda m: m.l10n_latam_document_type_id.internal_type
            == "purchase_liquidation"
        )
        sales_notes = bills.filtered(
            lambda m: (m.l10n_latam_document_type_id.code or "").strip() == "02"
        )
        slips["119"] = float(len(liquidations))
        slips["117"] = float(len(sales_notes))
        slips["115"] = float(len(bills - liquidations - sales_notes))
        return slips

    def _l10n_ec_104_empty_slip_boxes(self):
        """Every slip-count box the form header owns, at zero."""
        return {box: 0.0 for box in ("111", "113", "115", "117", "119")}

    def _l10n_ec_104_collect_sales(self, company, date_start, date_finish):
        """Collect the sales boxes (401-454) for the reported month.

        Every box the chart tags is read off the posted customer invoices
        and credit notes via ``_read_group`` on ``tax_tag_ids``: invoice base
        lines carry the gross tags (401…), refund base lines carry the net
        tags (411…) only, and tax lines carry the generated-tax tags (421…).
        Core reads them with the same sign (``-401 (Reporte 104)`` on both
        sides), so the collector negates every tagged balance uniformly:
        invoice credits count positive, refund debits count negative, and the
        net boxes come out as gross minus refunds with no special case.

        Boxes the chart carries no tag for are computed: 409/419 as the sum
        of their buckets, 429 as 421+422+423-424+430+445, and 423/424 from
        the credit notes linked to their invoice (``reversed_entry_id``)
        whose rate differs (see ``_l10n_ec_104_rate_adjustment``).
        """
        boxes = self._l10n_ec_104_empty_sales_boxes()
        sales_tags = {
            tid: box
            for tid, box in self._l10n_ec_104_tag_box_map().items()
            if box.startswith("4") and box < "480"
        }
        grouped = self._l10n_ec_104_aggregate_boxes(
            company, date_start, date_finish, SALES_MOVE_TYPES, sales_tags
        )
        for box, balance_sum in grouped.items():
            boxes[box] = boxes.get(box, 0.0) - balance_sum
        refunds = (
            self.env["account.move"]
            .with_company(company)
            .search(
                [
                    *self._l10n_ec_104_move_domain(
                        company, date_start, date_finish, ("out_refund",)
                    ),
                    ("reversed_entry_id", "!=", False),
                ]
            )
        )
        for refund in refunds:
            self._l10n_ec_104_rate_adjustment(
                boxes,
                refund,
                lower_box="423",
                higher_box="424",
                variable_boxes=VARIABLE_SALES_BOXES,
            )
        boxes["409"] = sum(boxes[box] for box in GROSS_BOXES)
        boxes["419"] = sum(boxes[box] for box in NET_BOXES)
        boxes["429"] = sum(boxes[box] for box in TAX_BOXES_ADD) - sum(
            boxes[box] for box in TAX_BOXES_SUB
        )
        return {box: company.currency_id.round(amount) for box, amount in boxes.items()}

    def _l10n_ec_104_empty_sales_boxes(self):
        """Every box the sales block owns, at zero."""
        return {
            box: 0.0
            for box in (
                *GROSS_BOXES,
                *NET_BOXES,
                "421",
                "422",
                "423",
                "424",
                "425",
                "430",
                "431",
                "434",
                "435",
                "441",
                "444",
                "445",
                "454",
                "409",
                "419",
                "429",
            )
        }

    def _l10n_ec_104_collect_purchases(self, company, date_start, date_finish):
        """Collect the purchase boxes (500-560) for the reported month.

        Mirror of ``_l10n_ec_104_collect_sales`` with purchase signs:
        vendor bills are debit-positive and core reads the purchase boxes
        with positive formulas (``500 (Reporte 104)``), so the collector
        adds every tagged balance uniformly: bills count positive, vendor
        credit notes count negative, and the net boxes come out as gross
        minus notes with no special case.

        Boxes the chart carries no tag for are computed: 509/519 as the sum
        of their buckets (540/550 inside the section, like 425/435 on the
        sales side), 529 as 520+521+522+523+524+525+526-527+534+560, and
        526/527 from the vendor credit notes linked to their bill
        (``reversed_entry_id``) whose rate differs.
        """
        boxes = self._l10n_ec_104_empty_purchase_boxes()
        purchase_tags = {
            tid: box
            for tid, box in self._l10n_ec_104_tag_box_map().items()
            if box.startswith("5") and box not in ("563", "564", "565")
        }
        grouped = self._l10n_ec_104_aggregate_boxes(
            company, date_start, date_finish, PURCHASE_MOVE_TYPES, purchase_tags
        )
        for box, balance_sum in grouped.items():
            boxes[box] = boxes.get(box, 0.0) + balance_sum
        refunds = (
            self.env["account.move"]
            .with_company(company)
            .search(
                [
                    *self._l10n_ec_104_move_domain(
                        company, date_start, date_finish, ("in_refund",)
                    ),
                    ("reversed_entry_id", "!=", False),
                ]
            )
        )
        for refund in refunds:
            self._l10n_ec_104_rate_adjustment(
                boxes, refund, lower_box="526", higher_box="527"
            )
        boxes["509"] = sum(boxes[box] for box in PURCHASE_GROSS_BOXES)
        boxes["519"] = sum(boxes[box] for box in PURCHASE_NET_BOXES)
        boxes["529"] = sum(boxes[box] for box in PURCHASE_TAX_BOXES_ADD) - sum(
            boxes[box] for box in PURCHASE_TAX_BOXES_SUB
        )
        return {box: company.currency_id.round(amount) for box, amount in boxes.items()}

    def _l10n_ec_104_empty_purchase_boxes(self):
        """Every box the purchase block owns, at zero."""
        return {
            box: 0.0
            for box in (
                *PURCHASE_GROSS_BOXES,
                *PURCHASE_NET_BOXES,
                "520",
                "521",
                "522",
                "523",
                "524",
                "525",
                "526",
                "527",
                "531",
                "532",
                "534",
                "535",
                "541",
                "542",
                "543",
                "544",
                "545",
                "554",
                "555",
                "560",
                "509",
                "519",
                "529",
            )
        }

    def _l10n_ec_104_collect_settlement(
        self, company, date_start, date_finish, sales, purchases, carryover=None
    ):
        """Settle the month: 480-499, 563-565, 601-699 and 799-859.

        482 carries 429 over. 484 defaults to the VAT of the cash sales:
        the guide asks for *at least* the VAT of box 480, plus the credit
        VAT *as applicable* -- unknowable from the moves alone, so the
        prefill books the cash VAT and carries the rest to 485 (= 482-484).
        499 is 483+484 with 483 (prior 485) coming from ``carryover``.
        Cash versus credit follows ``invoice_date_due``: an invoice due on
        or before its ``invoice_date`` settles cash (480), whereas one with
        a later ``invoice_date_due`` (whether from a payment term or manual
        due date) settles on credit (481). Only customer invoices classify;
        credit notes are already netted in the 411… boxes.

        563 follows the guide formula literally,
        (411+412+420+415+416+417+418)/419 -- 435 is not in the numerator
        -- with 1.0 when 419 is zero (no sales to apportion, documented
        default, editable as the portal marks it suggested). Because 563 is a
        dimensionless proportionality coefficient in ``[0.0000, 1.0000]``,
        it is rounded to 4 decimal places before computing 564 (rounded to
        company currency precision) so ``564`` matches ``credit_base * 563``
        and ``564 + 565 == credit_base``; 522 carries no credit right and
        stays out. 601/602 are mutually exclusive by construction.

        609 and 721…731 read the tags from ``l10n_ec.tax_report_104`` in
        one ``_read_group`` per side (zero until the withhold flow records
        them). 699 is 620+621, 801 is 799-800-802, 859 is 699+801 -- the
        three formulas the SRI layout sheet states. Every other box of the
        perception/withholding sections (prior balances, compensations,
        sector benefits, merger, public-sector unpaid) is cross-period or
        case-file state: it defaults to 0.0 here and travels in
        ``carryover`` when the wizard collects it from the user.
        """
        carryover = carryover or {}
        boxes = self._l10n_ec_104_empty_settlement_boxes()
        tag_to_box = self._l10n_ec_104_tag_box_map()
        cash_base, cash_tax, credit_sales_base, _credit_tax = (
            self._l10n_ec_104_cash_credit_split(
                company, date_start, date_finish, tag_to_box
            )
        )
        boxes["480"] = cash_base
        boxes["481"] = credit_sales_base
        boxes["482"] = sales.get("429", 0.0)
        boxes["483"] = carryover.get("483", 0.0)
        boxes["484"] = cash_tax
        boxes["485"] = boxes["482"] - boxes["484"]
        boxes["499"] = boxes["483"] + boxes["484"]
        total_sales = sales.get("419", 0.0)
        if total_sales:
            raw_factor = (
                sum(
                    sales.get(box, 0.0)
                    for box in ("411", "412", "420", "415", "416", "417", "418")
                )
                / total_sales
            )
            boxes["563"] = float_round(raw_factor, precision_digits=4)
        else:
            boxes["563"] = 1.0
        credit_base = sum(
            purchases.get(box, 0.0)
            for box in ("520", "521", "534", "560", "523", "524", "525", "526")
        ) - purchases.get("527", 0.0)
        boxes["564"] = company.currency_id.round(credit_base * boxes["563"])
        boxes["565"] = company.currency_id.round(credit_base - boxes["564"])
        if boxes["499"] - boxes["564"] > 0:
            boxes["601"] = company.currency_id.round(boxes["499"] - boxes["564"])
        elif boxes["564"] - boxes["499"] > 0:
            boxes["602"] = company.currency_id.round(boxes["564"] - boxes["499"])
        sales_wh_tags = {tid: box for tid, box in tag_to_box.items() if box == "609"}
        boxes["609"] = self._l10n_ec_104_aggregate_boxes(
            company, date_start, date_finish, SALES_WITHHOLD_MOVE_TYPES, sales_wh_tags
        ).get("609", 0.0)
        boxes["620"] = (
            boxes["601"]
            - boxes["602"]
            - carryover.get("603", 0.0)
            - carryover.get("604", 0.0)
            - carryover.get("605", 0.0)
            - carryover.get("606", 0.0)
            - carryover.get("607", 0.0)
            - carryover.get("608", 0.0)
            - boxes["609"]
            + carryover.get("610", 0.0)
            + carryover.get("611", 0.0)
            + carryover.get("612", 0.0)
            + carryover.get("613", 0.0)
            + carryover.get("614", 0.0)
        )
        boxes["699"] = boxes["620"] + carryover.get("621", 0.0)
        purchase_wh_tags = {
            tid: box
            for tid, box in tag_to_box.items()
            if box in PURCHASE_WITHHOLD_BOXES
        }
        purchase_wh = self._l10n_ec_104_aggregate_boxes(
            company,
            date_start,
            date_finish,
            PURCHASE_WITHHOLD_MOVE_TYPES,
            purchase_wh_tags,
        )
        for withhold_box in PURCHASE_WITHHOLD_BOXES:
            boxes[withhold_box] = -purchase_wh.get(withhold_box, 0.0)
        boxes["799"] = sum(boxes[box] for box in PURCHASE_WITHHOLD_BOXES)
        boxes["801"] = (
            boxes["799"] - carryover.get("800", 0.0) - carryover.get("802", 0.0)
        )
        boxes["859"] = boxes["699"] + boxes["801"]
        return {
            box: (amount if box == "563" else company.currency_id.round(amount))
            for box, amount in boxes.items()
        }

    def _l10n_ec_104_empty_settlement_boxes(self):
        """Every box the settlement owns, at zero."""
        return {
            box: 0.0
            for box in (
                "480",
                "481",
                "482",
                "483",
                "484",
                "485",
                "486",
                "487",
                "499",
                "563",
                "564",
                "565",
                "601",
                "602",
                "609",
                "620",
                "699",
                *PURCHASE_WITHHOLD_BOXES,
                "799",
                "801",
                "859",
            )
        }

    def _l10n_ec_104_cash_credit_split(
        self, company, date_start, date_finish, tag_to_box=None
    ):
        """Split the month's nonzero-rated sales into cash and credit.

        Returns ``(cash_base, cash_tax, credit_base, credit_tax)`` over the
        posted customer invoices (credit notes excluded, already netted):
        cash when ``invoice_date_due`` is on or before ``invoice_date``
        (falling back to ``move.date`` when unset), credit otherwise. Bases
        read the gross nonzero boxes (401/402/410/425), taxes read
        421/422/430/445.
        """
        if tag_to_box is None:
            tag_to_box = self._l10n_ec_104_tag_box_map()
        base_boxes = {"401", "402", "410", "425"}
        tax_boxes = {"421", "422", "430", "445"}
        relevant_tags = {
            tid: box
            for tid, box in tag_to_box.items()
            if box in base_boxes or box in tax_boxes
        }
        if not relevant_tags:
            return 0.0, 0.0, 0.0, 0.0
        moves = (
            self.env["account.move"]
            .with_company(company)
            .search(
                self._l10n_ec_104_move_domain(
                    company, date_start, date_finish, ("out_invoice",)
                )
            )
        )
        cash_moves = moves.filtered(
            lambda m: (m.invoice_date_due or m.invoice_date or m.date)
            <= (m.invoice_date or m.date)
        )
        credit_moves = moves - cash_moves
        aml = self.env["account.move.line"].with_company(company)
        results = []
        for subset in (cash_moves, credit_moves):
            base_total = tax_total = 0.0
            if subset:
                groups = aml._read_group(
                    domain=[
                        ("move_id", "in", subset.ids),
                        ("tax_tag_ids", "in", list(relevant_tags)),
                    ],
                    groupby=["tax_tag_ids"],
                    aggregates=["balance:sum"],
                )
                for tag, balance_sum in groups:
                    box = relevant_tags.get(tag.id) if tag else None
                    if box in base_boxes:
                        base_total -= balance_sum or 0.0
                    elif box in tax_boxes:
                        tax_total -= balance_sum or 0.0
            results.extend((base_total, tax_total))
        return tuple(results)

    def _l10n_ec_104_rate_adjustment(
        self, boxes, refund, lower_box, higher_box, variable_boxes=()
    ):
        """Book the rate-difference adjustment for a linked credit note.

        The SRI guide books the absolute tax difference when a credit note
        (returns or discounts) carries a different rate than the original
        document. On the sales side that is 423 (adjustment payable, only
        when the note uses a lower rate *and* the taxpayer files reduced
        variable rates) and 424 (adjustment in favor) otherwise; on the
        purchase side it is 526 (positive credit adjustment, note at a
        lower rate) and 527 (negative) otherwise. The chart ships no
        variable-rate tax, so without variable boxes every sales difference
        lands in 424.

        Lines pair by account and product with the reversed document; the
        compared rates are each line's first ``vat*`` tax (0.0 when the
        line carries no VAT). Multi-rate subtleties beyond one rate per
        side stay out of v1 and are recorded in the roadmap.
        """
        invoice = refund.reversed_entry_id
        invoice_lines = invoice.invoice_line_ids.filtered(
            lambda line: line.display_type == "product"
        )
        for refund_line in refund.invoice_line_ids.filtered(
            lambda line: line.display_type == "product"
        ):
            invoice_line = invoice_lines.filtered(
                lambda line, refund_line=refund_line: (
                    line.account_id == refund_line.account_id
                    and line.product_id == refund_line.product_id
                )
            )[:1]
            rate_invoice = (
                self._l10n_ec_104_vat_rate(invoice_line) if invoice_line else 0.0
            )
            rate_note = self._l10n_ec_104_vat_rate(refund_line)
            if rate_invoice == rate_note:
                continue
            amount = abs(rate_invoice - rate_note) / 100.0 * abs(refund_line.balance)
            if rate_note < rate_invoice and (
                not variable_boxes or any(boxes.get(box) for box in variable_boxes)
            ):
                boxes[lower_box] += amount
            else:
                boxes[higher_box] += amount

    def _l10n_ec_104_vat_rate(self, line):
        """First ``vat*`` tax rate on the line, 0.0 when it carries no VAT."""
        vat_taxes = line.tax_ids.filtered(
            lambda tax: (tax.tax_group_id.l10n_ec_type or "").startswith("vat")
        )
        return vat_taxes[:1].amount if vat_taxes else 0.0
