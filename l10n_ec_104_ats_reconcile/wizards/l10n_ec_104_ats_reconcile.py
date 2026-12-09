"""Reconciliation wizard: the user-facing entry point for 104 vs ATS checks.

``l10n.ec.104.ats.reconcile`` takes a company, a year, and a month, and
checks the 104 aggregates of that month against the ATS blocks: Σ
``ventasEstab`` vs the 104's 419 (net vs net), Σ ``montoIva`` vs the 104's
429 rebuilt gross (gross vs gross). The verdict lands on screen and in a
CSV download; a drift names its amounts on both sides instead of hiding
them.

The period defaults to the previous calendar month and validates
``year >= 2000`` and ``1 <= month <= 12`` via model constraints. Companies
whose fiscal country is not Ecuador are refused with a ``UserError`` and
no CSV attachment is produced.
"""

import csv
import io
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import date_utils

L10N_EC_104_PERIOD_YEAR_FLOOR = 2000


class L10nEc104AtsReconcile(models.TransientModel):
    _name = "l10n.ec.104.ats.reconcile"
    _description = "Ecuadorian Form 104 vs ATS reconciliation"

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
    result_preview = fields.Text(readonly=True)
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

    def _l10n_ec_104_run(self):
        """Validate the company, reconcile the period, and attach the CSV.

        :return: ``(attachment, result)`` with every check verdict.
        :raises UserError: if the company's fiscal country is not Ecuador or
            the ATS collectors report blocking problems.
        """
        self.ensure_one()
        if self.company_id.account_fiscal_country_id.code != "EC":
            raise UserError(
                self.env._(
                    "104 vs ATS reconciliation refused: the company "
                    "%(company)s has fiscal country %(country)s. "
                    "Nothing was reconciled and nothing was assumed.",
                    company=self.company_id.display_name,
                    country=self.company_id.account_fiscal_country_id.code or "unset",
                )
            )
        date_start, date_finish = self._l10n_ec_104_period()
        reconciler = self.env["l10n.ec.104.ats.reconciler"].with_company(
            self.company_id
        )
        result = reconciler._check_period(self.company_id, date_start, date_finish)
        lines = [
            f"{check['check']}: ATS {check['ats']} vs "
            f"104 {check['form_104']} (diff {check['diff']}) -- "
            f"{check['verdict']}"
            for check in result["checks"]
        ]
        lines.append("MATCH" if result["match"] else "DRIFT -- review the checks above")
        self.result_preview = "\n".join(lines)
        return self._l10n_ec_104_attachment(result["checks"]), result

    def _l10n_ec_104_attachment(self, checks):
        """Attach the verdict CSV to the wizard record that produced it."""
        self.ensure_one()
        if self.attachment_id:
            self.attachment_id.unlink()
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["check", "ats", "form_104", "diff", "verdict"])
        for check in checks:
            writer.writerow(
                [
                    check["check"],
                    check["ats"],
                    check["form_104"],
                    check["diff"],
                    check["verdict"],
                ]
            )
        return self.env["ir.attachment"].create(
            {
                "name": f"reconcile_104_ats_{self.year:04d}{self.month:02d}.csv",
                "raw": buffer.getvalue().encode("utf-8"),
                "mimetype": "text/csv",
                "res_model": self._name,
                "res_id": self.id,
            }
        )

    def action_generate(self):
        """Reconcile the month, attach the CSV, and reopen the wizard dialog."""
        self.ensure_one()
        attachment, _result = self._l10n_ec_104_run()
        self.attachment_id = attachment
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    def action_download(self):
        """Download the generated reconciliation verdict CSV."""
        self.ensure_one()
        if not self.attachment_id:
            attachment, _result = self._l10n_ec_104_run()
            self.attachment_id = attachment
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self.attachment_id.id}?download=true",
            "target": "self",
        }
