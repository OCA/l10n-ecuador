"""Vendor bills that receive their goods.

A company that buys without purchase orders has nothing but the vendor bill to
tell what entered the warehouse. When the company enables it, posting a vendor
bill creates and validates the receipt of its storable products, with the lot
and the expiration date typed on each line, valued at the price of the bill.
"""

import datetime

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_ec_stock_receipt_enabled = fields.Boolean(
        related="company_id.l10n_ec_sri_import_stock_receipt"
    )
    l10n_ec_receipt_warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="Receipt Warehouse",
        check_company=True,
        help="Where the storable products of this bill enter when it is "
        "posted. Left empty, the default warehouse of the company is used.",
    )
    l10n_ec_receipt_picking_ids = fields.One2many(
        "stock.picking", "l10n_ec_bill_id", string="Receipts", readonly=True
    )
    l10n_ec_receipt_count = fields.Integer(
        string="Receipt Count",
        compute="_compute_l10n_ec_receipt_count",
        compute_sudo=True,
    )

    @api.depends("l10n_ec_receipt_picking_ids")
    def _compute_l10n_ec_receipt_count(self):
        for move in self:
            move.l10n_ec_receipt_count = len(move.l10n_ec_receipt_picking_ids)

    def action_l10n_ec_open_receipts(self):
        self.ensure_one()
        pickings = self.l10n_ec_receipt_picking_ids
        action = {
            "type": "ir.actions.act_window",
            "name": self.env._("Receipts"),
            "res_model": "stock.picking",
            "view_mode": "list,form",
            "domain": [("id", "in", pickings.ids)],
        }
        if len(pickings) == 1:
            action.update(view_mode="form", res_id=pickings.id)
        return action

    # ------------------------------------------------------------------
    # Posting and cancelling
    # ------------------------------------------------------------------

    def _post(self, soft=True):
        # Before posting: a bill that cannot receive its goods is not posted.
        self._l10n_ec_stock_receipt_bills()._l10n_ec_check_receipt()
        # ``stock_account`` values again, at the price of the bill, the
        # receipts a bill posted for the second time already has.
        posted = super()._post(soft)
        bills = posted.filtered(lambda move: move.move_type == "in_invoice")
        bills._l10n_ec_learn_vendor_product_codes()
        bills._l10n_ec_stock_receipt_bills()._l10n_ec_receive_stock()
        return posted

    def button_cancel(self):
        self._l10n_ec_check_goods_returned()
        pending = self.sudo().l10n_ec_receipt_picking_ids.filtered(
            lambda picking: picking.state not in ("done", "cancel")
        )
        pending.action_cancel()
        return super().button_cancel()

    def _l10n_ec_stock_receipt_bills(self):
        return self.filtered(
            lambda move: move.move_type == "in_invoice"
            and move.l10n_ec_stock_receipt_enabled
        )

    def _l10n_ec_receivable_lines(self):
        return self.invoice_line_ids.filtered(
            lambda line: line._l10n_ec_is_receivable()
        )

    def _l10n_ec_check_receipt(self):
        """Everything the receipt needs is on the bill, or ``UserError``."""
        for bill in self:
            lines = bill._l10n_ec_receivable_lines()
            if not lines:
                continue
            bill._l10n_ec_get_receipt_warehouse()
            without_lot = lines.filtered(
                lambda line: line.product_id.tracking == "lot"
                and not (line.l10n_ec_lot_name or "").strip()
            )
            if without_lot:
                raise UserError(
                    self.env._(
                        "These products are tracked by lots: type the lot of "
                        "each line before posting.\n%(lines)s",
                        lines="\n".join(
                            f"- {line.product_id.display_name}" for line in without_lot
                        ),
                    )
                )

    def _l10n_ec_get_receipt_warehouse(self):
        self.ensure_one()
        warehouse = self.l10n_ec_receipt_warehouse_id or (
            self.env.user.with_company(self.company_id)._get_default_warehouse_id()
        )
        if not warehouse:
            raise UserError(
                self.env._(
                    "Company %(company)s has no warehouse to receive the "
                    "storable products of the bill.",
                    company=self.company_id.display_name,
                )
            )
        return warehouse

    def _l10n_ec_check_goods_returned(self):
        """A bill whose goods are still in the warehouse is not cancelled."""
        for bill in self:
            done = bill.sudo().l10n_ec_receipt_picking_ids.move_ids.filtered(
                lambda stock_move: stock_move.state == "done"
            )
            for stock_move in done:
                returned = sum(
                    stock_move.returned_move_ids.filtered(
                        lambda returned_move: returned_move.state == "done"
                    ).mapped("product_qty")
                )
                if stock_move.product_id.uom_id.compare(
                    stock_move.product_qty, returned
                ):
                    raise UserError(
                        self.env._(
                            "The goods of bill %(bill)s were received with "
                            "%(receipt)s. Return them to the vendor before "
                            "cancelling the bill.",
                            bill=bill.display_name,
                            receipt=stock_move.picking_id.display_name,
                        )
                    )

    # ------------------------------------------------------------------
    # Receipt
    # ------------------------------------------------------------------

    def _l10n_ec_receive_stock(self):
        """Create and validate the receipt of the lines not received yet."""
        pickings = self.env["stock.picking"]
        for bill in self:
            bill = bill.with_company(bill.company_id)
            lines = bill._l10n_ec_receivable_lines()
            if not lines:
                continue
            warehouse = bill._l10n_ec_get_receipt_warehouse()
            bill.l10n_ec_receipt_warehouse_id = warehouse
            # Posting the bill is what receives the goods: whoever posts it
            # needs no inventory rights of their own.
            picking = (
                self.env["stock.picking"]
                .sudo()
                .create(bill._l10n_ec_prepare_receipt(warehouse, lines))
            )
            picking.action_confirm()
            for stock_move in picking.move_ids:
                stock_move.quantity = stock_move.product_uom_qty
                lot_values = stock_move.l10n_ec_bill_line_id._l10n_ec_lot_values()
                if lot_values and stock_move.has_tracking == "lot":
                    stock_move.move_line_ids.write(lot_values)
                stock_move.picked = True
            pickings |= picking
            # One serial number per unit does not fit on a bill line: the
            # receipt is left ready for the warehouse to type them.
            with_serials = picking.move_ids.filtered(
                lambda stock_move: stock_move.has_tracking == "serial"
            )
            if not with_serials:
                picking.with_context(
                    skip_backorder=True, skip_expired=True, skip_sms=True
                ).button_validate()
            bill._l10n_ec_log_receipt(picking, warehouse)
        return pickings

    def _l10n_ec_prepare_receipt(self, warehouse, lines):
        self.ensure_one()
        picking_type = warehouse.in_type_id
        source = self.partner_id.property_stock_supplier
        destination = picking_type.default_location_dest_id
        return {
            "picking_type_id": picking_type.id,
            "partner_id": self.partner_id.id,
            "company_id": self.company_id.id,
            "origin": self.name,
            "location_id": source.id,
            "location_dest_id": destination.id,
            "l10n_ec_bill_id": self.id,
            "move_ids": [
                Command.create(
                    {
                        "product_id": line.product_id.id,
                        "product_uom_qty": line.quantity,
                        "product_uom": line.product_uom_id.id,
                        "location_id": source.id,
                        "location_dest_id": destination.id,
                        "company_id": self.company_id.id,
                        "origin": self.name,
                        "l10n_ec_bill_line_id": line.id,
                    }
                )
                for line in lines
            ],
        }

    def _l10n_ec_log_receipt(self, picking, warehouse):
        self.ensure_one()
        if picking.state == "done":
            body = self.env._(
                "The storable products of this bill entered %(warehouse)s with "
                "receipt %(receipt)s.",
                warehouse=warehouse.display_name,
                receipt=picking._get_html_link(),
            )
        else:
            body = self.env._(
                "Receipt %(receipt)s was created in %(warehouse)s and is waiting "
                "to be completed and validated in Inventory.",
                warehouse=warehouse.display_name,
                receipt=picking._get_html_link(),
            )
        self.message_post(body=body)

    # ------------------------------------------------------------------
    # Vendor product codes
    # ------------------------------------------------------------------

    def _l10n_ec_learn_vendor_product_codes(self):
        """Register on the product the code its vendor identifies it with.

        The imported line carries the vendor's code; the product is chosen by
        whoever reviews the bill. Once posted, the pair is remembered, and the
        next bill of that vendor finds the product by itself.
        """
        SupplierInfo = self.env["product.supplierinfo"].sudo()
        for bill in self:
            partner = bill.commercial_partner_id
            domain = [
                ("partner_id", "=", partner.id),
                ("company_id", "in", (False, bill.company_id.id)),
            ]
            for line in bill.invoice_line_ids:
                code = line.l10n_ec_vendor_product_code
                if not code or not line.product_id:
                    continue
                # A code already registered is not moved to another product.
                if SupplierInfo.search_count(
                    [*domain, ("product_code", "=", code)], limit=1
                ):
                    continue
                template = line.product_id.product_tmpl_id
                without_code = SupplierInfo.search(
                    [
                        *domain,
                        ("product_tmpl_id", "=", template.id),
                        ("product_id", "in", (False, line.product_id.id)),
                        ("product_code", "=", False),
                    ],
                    limit=1,
                )
                if without_code:
                    without_code.product_code = code
                    continue
                SupplierInfo.create(
                    {
                        "partner_id": partner.id,
                        "product_tmpl_id": template.id,
                        "product_id": (
                            line.product_id.id
                            if len(template.product_variant_ids) > 1
                            else False
                        ),
                        "product_code": code,
                        "price": line.price_unit,
                        "company_id": bill.company_id.id,
                    }
                )


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    l10n_ec_vendor_product_code = fields.Char(
        string="Vendor Product Code",
        readonly=True,
        copy=False,
        help="The code the vendor identifies the product with in the imported "
        "electronic document.",
    )
    l10n_ec_lot_name = fields.Char(string="Lot", copy=False)
    l10n_ec_lot_expiration_date = fields.Date(string="Expiration", copy=False)
    l10n_ec_product_tracking = fields.Selection(
        related="product_id.tracking", string="Product Tracking"
    )
    l10n_ec_use_expiration_date = fields.Boolean(
        related="product_id.use_expiration_date",
        string="Product Uses Expiration Date",
    )
    l10n_ec_receipt_move_ids = fields.One2many(
        "stock.move", "l10n_ec_bill_line_id", string="Receipt Moves", readonly=True
    )

    def _get_stock_moves(self):
        return super()._get_stock_moves() | self.l10n_ec_receipt_move_ids

    def _l10n_ec_is_receivable(self):
        """Whether posting the bill must receive the goods of this line."""
        self.ensure_one()
        product = self.product_id
        if self.display_type != "product" or not product.is_storable:
            return False
        if self.product_uom_id.compare(self.quantity, 0.0) <= 0:
            return False
        # Goods bought with a purchase order are received with its receipt.
        if "purchase_line_id" in self._fields and self.purchase_line_id:
            return False
        return not self.sudo().l10n_ec_receipt_move_ids.filtered(
            lambda stock_move: stock_move.state != "cancel"
        )

    def _l10n_ec_lot_values(self):
        """Values of the receipt line holding the lot of this bill line."""
        self.ensure_one()
        lot_name = (self.l10n_ec_lot_name or "").strip()
        if not lot_name:
            return {}
        values = {"lot_name": lot_name}
        if self.l10n_ec_lot_expiration_date and self.product_id.use_expiration_date:
            # Noon: the day stays the same in every time zone of the country.
            values["expiration_date"] = datetime.datetime.combine(
                self.l10n_ec_lot_expiration_date, datetime.time(12)
            )
        return values

    def _l10n_ec_stock_value(self):
        """What this line adds to the stock value, in company currency.

        The untaxed amount plus the taxes that are not booked in an account of
        their own, which are part of the cost. As ``purchase_stock`` does for
        the bill of a purchase order.
        """
        self.ensure_one()
        value = self.price_subtotal
        if self.tax_ids:
            value = self.tax_ids.compute_all(
                self.price_unit * (1 - (self.discount or 0.0) / 100.0),
                currency=self.currency_id,
                quantity=self.quantity,
                product=self.product_id,
                partner=self.partner_id,
                rounding_method="round_globally",
            )["total_void"]
        return self.company_id.currency_id.round(value / self.currency_rate)
