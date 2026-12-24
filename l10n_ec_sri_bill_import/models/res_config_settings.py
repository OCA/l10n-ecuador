from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    l10n_ec_sri_import_company_partners = fields.Boolean(
        related="company_id.l10n_ec_sri_import_company_partners", readonly=False
    )
    l10n_ec_sri_import_stock_receipt = fields.Boolean(
        related="company_id.l10n_ec_sri_import_stock_receipt", readonly=False
    )
