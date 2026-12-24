import datetime

from odoo import fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    l10n_ec_bill_id = fields.Many2one(
        "account.move",
        string="Vendor Bill",
        readonly=True,
        copy=False,
        index="btree_not_null",
        help="The vendor bill whose posting created this receipt.",
    )


class StockMove(models.Model):
    _inherit = "stock.move"

    # Not copied: the return of a receipt leaves at the cost of the product,
    # not at the price of the bill.
    l10n_ec_bill_line_id = fields.Many2one(
        "account.move.line",
        string="Vendor Bill Line",
        readonly=True,
        copy=False,
        index="btree_not_null",
        ondelete="set null",
    )

    def _get_value_from_account_move(self, quantity, at_date=None):
        """Value the receipt of a bill at the price of that bill.

        Odoo only reads the price of a bill through a purchase order line. A
        receipt created by a bill has none, and would be valued at the current
        cost of the product: the bill would never reach the average cost.
        """
        data = super()._get_value_from_account_move(quantity, at_date=at_date)
        line = self.l10n_ec_bill_line_id
        if (
            data["quantity"]
            or not line
            or line.parent_state != "posted"
            or line.move_type != "in_invoice"
        ):
            return data
        if isinstance(at_date, datetime.datetime):
            at_date = at_date.date()
        if at_date and line.date > at_date:
            return data
        uom = self.product_id.uom_id
        billed = line.product_uom_id._compute_quantity(line.quantity, uom)
        if uom.compare(billed, 0.0) <= 0:
            return data
        valued = min(quantity, billed)
        value = line._l10n_ec_stock_value() * valued / billed
        data.update(
            quantity=valued,
            value=value,
            description=self.env._(
                "%(value)s for %(quantity)s %(unit)s from %(bill)s",
                value=self.company_currency_id.format(value),
                quantity=valued,
                unit=uom.name,
                bill=line.move_id.display_name,
            ),
        )
        return data

    def _get_related_invoices(self):
        bills = self.l10n_ec_bill_line_id.move_id.filtered(
            lambda move: move.state == "posted"
        )
        return super()._get_related_invoices() | bills
