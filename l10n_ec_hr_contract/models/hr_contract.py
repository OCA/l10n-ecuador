# Copyright 2015 Michael Telahun Makonnen <mmakonnen@gmail.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class HrVersion(models.Model):
    _inherit = "hr.version"

    trial_date_end = fields.Date(
        compute="_compute_trial_date_end",
        store=True,
        readonly=False,
    )
    l10n_ec_state = fields.Selection(
        [
            ("draft", "Borrador"),
            ("trial", "Pruebas"),
            ("trial_ending", "Terminando Pruebas"),
            ("open", "Abierto"),
            ("contract_ending", "Finalizando"),
            ("pending_done", "Pendiente de Cierre"),
            ("done", "Completado"),
        ],
        string="Estado",
        compute="_compute_l10n_ec_state",
        store=True,
    )
    l10n_ec_end_job_id = fields.Many2one(
        "hr.job",
        string="Job Position at End",
        readonly=True,
        help="Job title held when the contract ended.",
    )
    l10n_ec_base_trial_days = fields.Integer(
        default=lambda self: self._default_base_trial_days(),
    )
    l10n_ec_wage_base_legal = fields.Float(
        digits=(16, 2),
        default=lambda self: self._default_wage_base_legal(),
        groups="hr.group_hr_manager",
    )
    l10n_ec_p_hipotecario = fields.Float(
        string="Prestamo Hipotecario",
        digits=(16, 2),
        help="Valor Prestamo Hipotecario IESS",
        groups="hr.group_hr_manager",
    )
    l10n_ec_p_quirografario = fields.Float(
        string="Prestamo Quirografario",
        digits=(16, 2),
        help="Valor Prestamo Quirografario IESS",
        groups="hr.group_hr_manager",
    )
    l10n_ec_anticipo_sueldo = fields.Float(
        digits=(16, 2),
        help="Valor Prestamo Anticipo de sueldo en la empresa",
        groups="hr.group_hr_manager",
    )
    l10n_ec_otros_descuentos = fields.Float(
        digits=(16, 2),
        groups="hr.group_hr_manager",
    )
    l10n_ec_age_days = fields.Integer(
        compute="_compute_l10n_ec_age_days",
        string="Días de Contrato",
    )
    l10n_ec_code_contract_id = fields.Many2one(
        "l10n_ec.hr.contract.code",
        string="Código Sectorial",
    )

    @api.depends("contract_date_start", "l10n_ec_base_trial_days")
    def _compute_trial_date_end(self):
        for version in self:
            if version.contract_date_start and version.l10n_ec_base_trial_days:
                version.trial_date_end = version.contract_date_start + relativedelta(
                    days=version.l10n_ec_base_trial_days
                )
            else:
                version.trial_date_end = False

    @api.depends(
        "contract_date_start",
        "contract_date_end",
        "trial_date_end",
        "l10n_ec_end_job_id",
        "active",
    )
    def _compute_l10n_ec_state(self):
        today = fields.Date.context_today(self)
        trial_limit = today + relativedelta(days=10)
        contract_limit = today + relativedelta(days=30)
        for version in self:
            if not version.active:
                state = "done"
            elif not version.contract_date_start:
                state = "draft"
            elif version.l10n_ec_end_job_id:
                state = "done"
            elif version.contract_date_end and version.contract_date_end < today:
                state = "pending_done"
            elif (
                version.contract_date_end
                and version.contract_date_end <= contract_limit
            ):
                state = "contract_ending"
            elif version.trial_date_end and version.trial_date_end >= today:
                state = (
                    "trial_ending" if version.trial_date_end <= trial_limit else "trial"
                )
            else:
                state = "open"
            version.l10n_ec_state = state

    @api.depends("contract_date_start", "contract_date_end")
    def _compute_l10n_ec_age_days(self):
        today = fields.Date.context_today(self)
        for version in self:
            if not version.contract_date_start:
                version.l10n_ec_age_days = 0
                continue
            end = version.contract_date_end or today
            version.l10n_ec_age_days = (end - version.contract_date_start).days

    @api.model
    def _default_base_trial_days(self):
        return int(
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("l10n_ec_hr_contract.base_trial_days", 90)
        )

    @api.model
    def _default_wage_base_legal(self):
        return float(
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("l10n_ec_hr_contract.wage_base_legal", 0)
        )

    def action_end_trial(self):
        self.write({"trial_date_end": fields.Date.context_today(self)})
        return True

    def action_end_contract(self):
        for version in self:
            if not version.contract_date_start:
                raise UserError(
                    self.env._("No se puede terminar un contrato sin fecha de inicio.")
                )
            version.write(
                {
                    "contract_date_end": version.contract_date_end
                    or fields.Date.context_today(version),
                    "l10n_ec_end_job_id": version.job_id.id,
                    "job_id": False,
                }
            )
        return True

    @api.model
    def _cron_update_state(self):
        versions = self.search(
            [("active", "=", True), ("l10n_ec_state", "!=", "done")]
        )
        versions.modified(
            ["contract_date_start", "trial_date_end", "contract_date_end"]
        )
        versions.flush_recordset(["l10n_ec_state"])
