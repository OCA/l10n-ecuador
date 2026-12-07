from odoo import fields, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    # The delivery note emission rules must tell a pre-printed journal apart
    # from an electronic one, and no upstream Ecuadorian module provides the
    # field, so it is declared here. Only those two emission types are offered:
    # ``auto_printer`` is retired from the Ecuadorian legislation.
    # NOTE: if it lands in ``l10n_ec_base`` or ``l10n_ec_account_edi`` instead,
    # drop this definition - this module is loaded after both, so it would win.
    l10n_ec_emission_type = fields.Selection(
        [
            ("pre_printed", "Pre Printed"),
            ("electronic", "Electronic"),
        ],
        string="Emission Type",
        default="electronic",
        help="Ecuador: whether the journal emits documents electronically.",
    )
