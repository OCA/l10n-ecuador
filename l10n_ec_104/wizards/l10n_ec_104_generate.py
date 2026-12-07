"""Generation wizard: the user-facing entry point for Form 104 prefill.

``l10n.ec.104.generate`` takes a company, a year, and a month, and pre-fills
the derivable boxes of that month's Form 104 from its posted moves: the sales
block (401-454), the purchase block (500-560), the settlement (480-499,
563-565, 601-699, 799-859), and the slip counts (111/113/115/117/119).
The prefill is shown in an on-screen preview and attached as a
``casillero,valor`` summary CSV workpaper for manual entry into the SRI portal,
where suggested boxes (563/564/565, carryovers) remain editable.

The period defaults to the previous calendar month and validates
``year >= 2000`` and ``1 <= month <= 12`` via model constraints. Companies
whose fiscal country is not Ecuador are refused with a ``UserError`` and no
CSV attachment is produced. Cross-period inputs (prior 485, prior credit
balances, compensations) travel in the ``carryover_*`` fields defaulting to
zero.
"""

import csv
import io
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import date_utils

L10N_EC_104_PERIOD_YEAR_FLOOR = 2000

#: Prior-period and case-file boxes the collector cannot derive, as
#: ``(field_suffix, box, label)``. They default to 0.0 and travel to the
#: settlement as the ``carryover`` dict.
CARRYOVER_BOXES = (
    ("483", "483", "Prior-month tax to settle"),
    ("603", "603", "E-invoicing / senior-citizen offset"),
    ("604", "604", "Solidarity-zone offset"),
    ("605", "605", "Prior credit balance (purchases/imports)"),
    ("606", "606", "Prior credit balance (withholdings received)"),
    ("607", "607", "Prior credit balance (e-invoicing offset)"),
    ("608", "608", "Prior credit balance (solidarity offset)"),
    ("610", "610", "E-invoicing refund adjustment"),
    ("611", "611", "Solidarity-zone refund adjustment"),
    ("612", "612", "Returned/rejected VAT adjustment (credit)"),
    ("613", "613", "Returned/rejected VAT adjustment (withholdings)"),
    ("614", "614", "Public-sector VAT refund adjustment"),
    ("621", "621", "Gambling presumptive / multi-rate sales withholding"),
    ("800", "800", "Provisional VAT refund offset"),
    ("802", "802", "Unpaid withholdings (public sector)"),
)


class L10nEc104Generate(models.TransientModel):
    _name = "l10n.ec.104.generate"
    _description = "Ecuadorian Form 104 (IVA) prefill wizard"

    @api.model
    def _default_period_date(self):
        return date_utils.subtract(fields.Date.context_today(self), months=1)

    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    year = fields.Integer(
        required=True,
        default=lambda self: self._default_period_date().year,
    )
    month = fields.Integer(
        required=True,
        default=lambda self: self._default_period_date().month,
    )
    carryover_483 = fields.Float(string="Box 483: prior-month tax to settle")
    carryover_603 = fields.Float(string="Box 603: e-invoicing offset")
    carryover_604 = fields.Float(string="Box 604: solidarity-zone offset")
    carryover_605 = fields.Float(string="Box 605: prior credit (purchases)")
    carryover_606 = fields.Float(string="Box 606: prior credit (withheld)")
    carryover_607 = fields.Float(string="Box 607: prior credit (e-invoicing)")
    carryover_608 = fields.Float(string="Box 608: prior credit (solidarity)")
    carryover_610 = fields.Float(string="Box 610: e-invoicing adjustment")
    carryover_611 = fields.Float(string="Box 611: solidarity adjustment")
    carryover_612 = fields.Float(string="Box 612: returned VAT (credit)")
    carryover_613 = fields.Float(string="Box 613: returned VAT (withheld)")
    carryover_614 = fields.Float(string="Box 614: public-sector refund")
    carryover_621 = fields.Float(string="Box 621: presumptive/miscellaneous")
    carryover_800 = fields.Float(string="Box 800: provisional refund offset")
    carryover_802 = fields.Float(string="Box 802: unpaid (public sector)")
    boxes_preview = fields.Text(readonly=True)
    attachment_id = fields.Many2one(
        "ir.attachment",
        string="CSV File",
        readonly=True,
    )

    @api.constrains("year")
    def _check_l10n_ec_104_year(self):
        for rec in self:
            if rec.year < L10N_EC_104_PERIOD_YEAR_FLOOR:
                raise ValidationError(
                    self.env._(
                        "The reported year must be %(floor)s or later, got %(year)s.",
                        floor=L10N_EC_104_PERIOD_YEAR_FLOOR,
                        year=rec.year,
                    )
                )

    @api.constrains("month")
    def _check_l10n_ec_104_month(self):
        for rec in self:
            if not 1 <= rec.month <= 12:
                raise ValidationError(
                    self.env._(
                        "The reported month must be between 1 and 12, got %(month)s.",
                        month=rec.month,
                    )
                )

    def _l10n_ec_104_period(self):
        """Return ``(date_start, date_finish)`` for the reported month."""
        self.ensure_one()
        return date_utils.get_month(date(self.year, self.month, 1))

    def _l10n_ec_104_carryover(self):
        """User-filled prior-period boxes, as the collector expects them."""
        self.ensure_one()
        return {
            box: self[f"carryover_{box}"]
            for _field_suffix, box, _label in CARRYOVER_BOXES
        }

    @api.model
    def _l10n_ec_104_format_box(self, box, amount):
        """Format box value: 4 decimals for factor 563, 2 decimals otherwise."""
        return f"{amount:.4f}" if box == "563" else f"{amount:.2f}"

    def _l10n_ec_104_run(self):
        """Validate the company, collect all boxes, and attach the CSV.

        :return: ``(attachment, boxes)`` with every prefilled box.
        :raises UserError: if the company's fiscal country is not Ecuador.
        """
        self.ensure_one()
        if self.company_id.account_fiscal_country_id.code != "EC":
            raise UserError(
                self.env._(
                    "Company %(company)s has fiscal country %(country)s: "
                    "Form 104 is only available for Ecuadorian companies.",
                    company=self.company_id.display_name,
                    country=self.company_id.account_fiscal_country_id.code or "unset",
                )
            )
        date_start, date_finish = self._l10n_ec_104_period()
        collector = self.env["l10n.ec.104.collector"].with_company(self.company_id)
        boxes = collector._l10n_ec_104_collect(
            self.company_id,
            date_start,
            date_finish,
            carryover=self._l10n_ec_104_carryover(),
        )
        self.boxes_preview = "\n".join(
            f"{box}: {self._l10n_ec_104_format_box(box, amount)}"
            for box, amount in sorted(boxes.items())
        )
        return self._l10n_ec_104_attachment(boxes), boxes

    def _l10n_ec_104_attachment(self, boxes):
        """Attach the prefill CSV workpaper to the wizard record."""
        self.ensure_one()
        if self.attachment_id:
            self.attachment_id.unlink()
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["casillero", "valor"])
        for box, amount in sorted(boxes.items()):
            writer.writerow([box, self._l10n_ec_104_format_box(box, amount)])
        return self.env["ir.attachment"].create(
            {
                "name": f"formulario_104_{self.year:04d}{self.month:02d}.csv",
                "raw": buffer.getvalue().encode("utf-8"),
                "mimetype": "text/csv",
                "res_model": self._name,
                "res_id": self.id,
            }
        )

    def action_generate(self):
        """Prefill the 104 boxes, attach the CSV, and reopen the wizard dialog."""
        self.ensure_one()
        attachment, _boxes = self._l10n_ec_104_run()
        self.attachment_id = attachment
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    def action_download(self):
        """Download the generated Form 104 CSV workpaper."""
        self.ensure_one()
        if not self.attachment_id:
            attachment, _boxes = self._l10n_ec_104_run()
            self.attachment_id = attachment
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self.attachment_id.id}?download=true",
            "target": "self",
        }
