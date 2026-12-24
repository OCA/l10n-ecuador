from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_ec_sri_import_company_partners = fields.Boolean(
        string="Vendors Created by the SRI Import Belong to the Company",
        help="When a received document is imported and its issuer is not a "
        "contact yet, the vendor is created for this company only. Leave it "
        "unchecked to create a vendor shared by all companies.",
    )
