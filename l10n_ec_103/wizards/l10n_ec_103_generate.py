"""Generation wizard: the user-facing entry point for Form 103 prefill.

``l10n.ec.103.generate`` takes a company, a year, and a month, and pre-fills
the derivable boxes of that month's withholding return (Formulario 103) from
posted moves: the resident block, the non-resident block, and the totals. The
prefill is shown in an on-screen preview and attached as a ``casillero,valor``
summary CSV workpaper for manual entry into the SRI portal.

The period validates ``year >= 2000`` and ``1 <= month <= 12`` via model
constraints. Non-Ecuadorian fiscal countries are refused with a ``UserError``
and no attachment is produced. Box 500 (undistributed-profit advance
compensation) is case-file state supplied via ``carryover_500`` defaulting to
zero.
"""

import csv
import io
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import date_utils

L10N_EC_103_PERIOD_YEAR_FLOOR = 2000


class L10nEc103Generate(models.TransientModel):
    _name = "l10n.ec.103.generate"
    _description = "Ecuadorian Form 103 (withholding) prefill wizard"

    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    year = fields.Integer(required=True)
    month = fields.Integer(required=True)
    carryover_500 = fields.Float(
        string="Box 500: undistributed-profit advance compensation"
    )
    boxes_preview = fields.Text(readonly=True)
    attachment_id = fields.Many2one(
        "ir.attachment",
        string="CSV File",
        readonly=True,
    )

    @api.constrains("year")
    def _check_l10n_ec_103_year(self):
        for rec in self:
            if rec.year < L10N_EC_103_PERIOD_YEAR_FLOOR:
                raise ValidationError(
                    self.env._(
                        "The reported year must be %(floor)s or later, got %(year)s.",
                        floor=L10N_EC_103_PERIOD_YEAR_FLOOR,
                        year=rec.year,
                    )
                )

    @api.constrains("month")
    def _check_l10n_ec_103_month(self):
        for rec in self:
            if not 1 <= rec.month <= 12:
                raise ValidationError(
                    self.env._(
                        "The reported month must be between 1 and 12, got %(month)s.",
                        month=rec.month,
                    )
                )

    def _l10n_ec_103_period(self):
        """Return ``(date_start, date_finish)`` for the reported month."""
        self.ensure_one()
        return date_utils.get_month(date(self.year, self.month, 1))

    def _l10n_ec_103_run(self):
        """Validate the company, collect the three blocks, and attach the CSV.

        :return: ``(attachment, boxes)`` with every prefilled box.
        :raises UserError: if the company's fiscal country is not Ecuador.
        """
        self.ensure_one()
        if self.company_id.account_fiscal_country_id.code != "EC":
            raise UserError(
                self.env._(
                    "Company %(company)s has fiscal country %(country)s: "
                    "Form 103 is only available for Ecuadorian companies.",
                    company=self.company_id.display_name,
                    country=self.company_id.account_fiscal_country_id.code or "unset",
                )
            )
        date_start, date_finish = self._l10n_ec_103_period()
        collector = self.env["l10n.ec.103.collector"].with_company(self.company_id)
        residents = collector._l10n_ec_103_collect_residents(
            self.company_id, date_start, date_finish
        )
        non_residents = collector._l10n_ec_103_collect_non_residents(
            self.company_id, date_start, date_finish
        )
        totals = collector._l10n_ec_103_collect_totals(
            self.company_id,
            residents,
            non_residents,
            carryover={"500": self.carryover_500},
        )
        boxes = {**residents, **non_residents, **totals}
        self.boxes_preview = "\n".join(
            f"{box}: {amount:.2f}" for box, amount in sorted(boxes.items())
        )
        return self._l10n_ec_103_attachment(boxes), boxes

    def _l10n_ec_103_attachment(self, boxes):
        """Attach the prefill CSV workpaper to the wizard record."""
        self.ensure_one()
        if self.attachment_id:
            self.attachment_id.unlink()
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["casillero", "valor"])
        for box, amount in sorted(boxes.items()):
            writer.writerow([box, f"{amount:.2f}"])
        return self.env["ir.attachment"].create(
            {
                "name": f"formulario_103_{self.year:04d}{self.month:02d}.csv",
                "raw": buffer.getvalue().encode("utf-8"),
                "mimetype": "text/csv",
                "res_model": self._name,
                "res_id": self.id,
            }
        )

    def action_generate(self):
        """Prefill the 103 boxes, attach the CSV, and reopen the wizard dialog."""
        self.ensure_one()
        attachment, _boxes = self._l10n_ec_103_run()
        self.attachment_id = attachment
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    def action_download(self):
        """Download the generated Form 103 CSV workpaper."""
        self.ensure_one()
        if not self.attachment_id:
            attachment, _boxes = self._l10n_ec_103_run()
            self.attachment_id = attachment
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self.attachment_id.id}?download=true",
            "target": "self",
        }
