"""Carry reimbursed voucher details on Ecuadorian invoices and liquidations."""

from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    reimbursement_ids = fields.One2many(
        comodel_name="l10n.ec.reimbursement.detail",
        inverse_name="move_id",
        string="Reimbursed Vouchers",
        help="Third-party vouchers paid by the intermediary and re-invoiced "
        "on this document (SRI reembolso).",
    )
