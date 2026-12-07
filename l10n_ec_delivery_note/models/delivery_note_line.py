from odoo import api, fields, models
from odoo.exceptions import ValidationError


class DeliveryNoteLine(models.Model):
    _name = "l10n_ec.delivery.note.line"
    _description = "Delivery Note lines"
    _rec_name = "product_id"

    delivery_note_id = fields.Many2one(
        "l10n_ec.delivery.note",
        "Delivery Note",
        ondelete="cascade",
        bypass_search_access=True,
        index=True,
    )
    product_id = fields.Many2one("product.product", "Product", index=True)
    allowed_uom_ids = fields.Many2many(
        "uom.uom",
        compute="_compute_allowed_uom_ids",
    )
    product_uom_id = fields.Many2one(
        "uom.uom",
        string="UoM",
        ondelete="restrict",
        domain="[('id', 'in', allowed_uom_ids)]",
    )
    product_qty = fields.Float("Quantity", digits="Product Unit")
    production_lot_id = fields.Many2one(
        "stock.lot",
        "Production Lot",
        index=True,
        domain="[('product_id', '=', product_id)]",
    )
    move_id = fields.Many2one("stock.move", "Stock Move", required=False, index=True)
    move_line_id = fields.Many2one(
        "stock.move.line", "Stock Move line", required=False, index=True
    )
    company_id = fields.Many2one(
        "res.company", "Company", related="delivery_note_id.company_id", store=True
    )
    description = fields.Char()

    @api.depends("product_id", "product_id.uom_id", "product_id.uom_ids")
    def _compute_allowed_uom_ids(self):
        for line in self:
            base_uom = line.product_id.uom_id
            if not base_uom:
                line.allowed_uom_ids = self.env["uom.uom"]
                continue
            allowed = (
                base_uom
                | line.product_id.uom_ids
                | line.sudo().product_id.seller_ids.product_uom_id
            )
            if base_uom.parent_path:
                root_id = base_uom.parent_path.split("/")[0]
                allowed |= (
                    self.env["uom.uom"]
                    .with_context(active_test=True)
                    .search([("parent_path", "=like", f"{root_id}/%")])
                    .filtered(
                        lambda u, base_uom=base_uom: u._has_common_reference(base_uom)
                    )
                )
            line.allowed_uom_ids = allowed

    @api.onchange(
        "product_id",
    )
    def onchange_product_id(self):
        if self.product_id:
            self.product_uom_id = self.product_id.uom_id.id
            self.description = self.product_id.name

    @api.constrains("product_id", "product_uom_id")
    def _check_product_uom(self):
        for line in self:
            if not (line.product_id and line.product_uom_id and line.product_id.uom_id):
                continue
            if not line.product_uom_id._has_common_reference(line.product_id.uom_id):
                raise ValidationError(
                    self.env._(
                        "You cannot perform the move "
                        "because the unit of measure: %(unit_name)s has a "
                        "different category "
                        "as the product unit of measure: %(categ_name)s.",
                        unit_name=line.product_uom_id.display_name,
                        categ_name=line.product_id.uom_id.display_name,
                    )
                )

    @api.model
    def _prepare_delivery_note_line(self, delivery_note, stock_move_line):
        vals = {
            "delivery_note_id": delivery_note.id,
            "product_id": stock_move_line.product_id.id,
            "description": stock_move_line.move_id.sale_line_id.name
            or stock_move_line.product_id.name,
            "product_qty": stock_move_line.quantity,
            "product_uom_id": stock_move_line.product_uom_id.id,
            "move_id": stock_move_line.move_id.id,
            "move_line_id": stock_move_line.id,
            "production_lot_id": stock_move_line.lot_id.id,
        }
        return vals

    def l10n_ec_get_delivery_note_edi_data(self):
        self.ensure_one()
        EdiDocument = self.env["account.edi.document"]
        res = {
            "codigoInterno": EdiDocument._l10n_ec_clean_str(
                self.product_id.default_code or "NA"
            )[:25],
            "codigoAdicional": False,
            "descripcion": EdiDocument._l10n_ec_clean_str(
                (self.description or "NA")[:300]
            ),
            "cantidad": EdiDocument._l10n_ec_number_format(
                self.product_qty, decimals=6
            ),
            "detallesAdicionales": (
                self._l10n_ec_get_delivery_note_edi_additional_data()
            ),
        }
        return res

    def _l10n_ec_get_delivery_note_edi_additional_data(self):
        res = []
        return res
