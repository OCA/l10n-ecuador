import datetime

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import SriBillImportCase


@tagged("post_install_l10n", "post_install", "-at_install")
class TestStockReceipt(SriBillImportCase):
    """Posting a vendor bill receives its storable products."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.l10n_ec_sri_import_stock_receipt = True
        # A bill without tax support cannot be posted with ``l10n_ec_withhold``.
        if "l10n_ec_tax_support" in cls.vendor._fields:
            cls.vendor.l10n_ec_tax_support = "01"
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        )
        cls.category = cls.env["product.category"].create(
            {"name": "Medicines", "property_cost_method": "average"}
        )
        cls.medicine = cls._create_storable("Losartan 50 mg", "ABC-1", tracking="lot")
        cls.medicine.use_expiration_date = True

    @classmethod
    def _create_storable(cls, name, vendor_code=None, **values):
        product = cls.env["product.product"].create(
            {
                "name": name,
                "is_storable": True,
                "categ_id": cls.category.id,
                "standard_price": 4.0,
                **values,
            }
        )
        if vendor_code:
            cls.env["product.supplierinfo"].create(
                {
                    "partner_id": cls.vendor.id,
                    "product_tmpl_id": product.product_tmpl_id.id,
                    "product_code": vendor_code,
                }
            )
        return product

    def _import_bill(self, sequential=123, product_code="ABC-1"):
        xml = self._invoice_xml(
            sequential=sequential, details=self._detail(product_code=product_code)
        )
        bill = self._import(self._access_key(sequential=sequential), xml).move_id
        self.assertTrue(bill, "the document was not imported")
        return bill

    def _import_bill_with_lot(self, lot_name="L-001", **kwargs):
        bill = self._import_bill(**kwargs)
        bill.invoice_line_ids.write(
            {
                "l10n_ec_lot_name": lot_name,
                "l10n_ec_lot_expiration_date": datetime.date(2028, 8, 31),
            }
        )
        return bill

    def _stock(self, product):
        return self.env["stock.quant"]._get_available_quantity(
            product, self.warehouse.lot_stock_id
        )

    # ------------------------------------------------------------------
    # Receipt
    # ------------------------------------------------------------------

    def test_posting_receives_the_goods_with_their_lot(self):
        bill = self._import_bill_with_lot()
        self.assertEqual(bill.invoice_line_ids.product_id, self.medicine)
        self.assertFalse(bill.l10n_ec_receipt_picking_ids)

        bill.action_post()

        picking = bill.l10n_ec_receipt_picking_ids
        self.assertEqual(len(picking), 1)
        self.assertEqual(bill.l10n_ec_receipt_count, 1)
        self.assertEqual(picking.state, "done")
        self.assertEqual(picking.picking_type_id, self.warehouse.in_type_id)
        self.assertEqual(picking.partner_id, self.vendor)
        self.assertEqual(bill.l10n_ec_receipt_warehouse_id, self.warehouse)
        self.assertEqual(self._stock(self.medicine), 1.0)
        lot = picking.move_line_ids.lot_id
        self.assertEqual(lot.name, "L-001")
        self.assertEqual(lot.expiration_date.date(), datetime.date(2028, 8, 31))
        self.assertEqual(bill.action_l10n_ec_open_receipts()["res_id"], picking.id)

    def test_receipt_is_valued_at_the_price_of_the_bill(self):
        bill = self._import_bill_with_lot()
        bill.action_post()
        stock_move = bill.invoice_line_ids.l10n_ec_receipt_move_ids
        # 10.00 of the document, not the 4.00 the product cost before, and
        # without the VAT, which is booked in its own account.
        self.assertAlmostEqual(stock_move.value, 10.0)
        self.assertAlmostEqual(self.medicine.standard_price, 10.0)
        self.assertEqual(stock_move._get_related_invoices(), bill)

    def test_lot_is_required_for_a_product_tracked_by_lots(self):
        bill = self._import_bill()
        with self.assertRaisesRegex(UserError, "tracked by lots"):
            bill.action_post()
        self.assertEqual(bill.state, "draft")
        self.assertFalse(bill.l10n_ec_receipt_picking_ids)

    def test_product_without_tracking_needs_no_lot(self):
        gauze = self._create_storable("Gauze", "GZ-1")
        bill = self._import_bill(product_code="GZ-1")
        bill.action_post()
        self.assertEqual(bill.l10n_ec_receipt_picking_ids.state, "done")
        self.assertEqual(self._stock(gauze), 1.0)

    def test_serial_numbers_are_left_to_the_warehouse(self):
        self._create_storable("Monitor", "MN-1", tracking="serial")
        bill = self._import_bill(product_code="MN-1")
        bill.action_post()
        self.assertEqual(bill.l10n_ec_receipt_picking_ids.state, "assigned")

    def test_nothing_is_received_when_the_company_disables_it(self):
        self.company.l10n_ec_sri_import_stock_receipt = False
        bill = self._import_bill()
        bill.action_post()
        self.assertFalse(bill.l10n_ec_receipt_picking_ids)
        self.assertEqual(self._stock(self.medicine), 0.0)

    def test_company_without_warehouse(self):
        bill = self._import_bill_with_lot()
        self.env["stock.warehouse"].search(
            [("company_id", "=", self.company.id)]
        ).active = False
        with self.assertRaisesRegex(UserError, "has no warehouse"):
            bill.action_post()

    def test_posting_again_values_again_and_does_not_receive_twice(self):
        bill = self._import_bill_with_lot()
        bill.action_post()
        bill.button_draft()
        bill.invoice_line_ids.price_unit = 12.0
        bill.action_post()
        self.assertEqual(len(bill.l10n_ec_receipt_picking_ids), 1)
        self.assertEqual(self._stock(self.medicine), 1.0)
        stock_move = bill.invoice_line_ids.l10n_ec_receipt_move_ids
        self.assertAlmostEqual(stock_move.value, 12.0)

    def test_bill_is_not_cancelled_while_its_goods_are_in_the_warehouse(self):
        bill = self._import_bill_with_lot()
        bill.action_post()
        bill.button_draft()
        with self.assertRaisesRegex(UserError, "Return them to the vendor"):
            bill.button_cancel()

    def test_cancelling_the_bill_cancels_a_pending_receipt(self):
        self._create_storable("Monitor", "MN-1", tracking="serial")
        bill = self._import_bill(product_code="MN-1")
        bill.action_post()
        bill.button_draft()
        bill.button_cancel()
        self.assertEqual(bill.l10n_ec_receipt_picking_ids.state, "cancel")

    # ------------------------------------------------------------------
    # Vendor product codes
    # ------------------------------------------------------------------

    def test_choosing_a_product_keeps_the_values_of_the_document(self):
        bill = self._import_bill(product_code="NEW-9")
        line = bill.invoice_line_ids
        taxes = line.tax_ids
        self.assertFalse(line.product_id)
        self.assertEqual(line.l10n_ec_vendor_product_code, "NEW-9")
        line.product_id = self._create_storable("Gauze")
        self.assertAlmostEqual(line.price_unit, 10.0)
        self.assertEqual(line.tax_ids, taxes)

    def test_vendor_code_is_learned_when_the_bill_is_posted(self):
        gauze = self._create_storable("Gauze")
        bill = self._import_bill(product_code="NEW-9")
        bill.invoice_line_ids.product_id = gauze
        bill.action_post()
        seller = gauze.seller_ids
        self.assertEqual(seller.partner_id, self.vendor)
        self.assertEqual(seller.product_code, "NEW-9")
        self.assertEqual(seller.company_id, self.company)

        second = self._import_bill(sequential=124, product_code="NEW-9")
        self.assertEqual(second.invoice_line_ids.product_id, gauze)
        second.action_post()
        self.assertEqual(len(gauze.seller_ids), 1)

    def test_vendor_code_completes_an_existing_vendor_price(self):
        gauze = self._create_storable("Gauze")
        seller = self.env["product.supplierinfo"].create(
            {"partner_id": self.vendor.id, "product_tmpl_id": gauze.product_tmpl_id.id}
        )
        bill = self._import_bill(product_code="NEW-9")
        bill.invoice_line_ids.product_id = gauze
        bill.action_post()
        self.assertEqual(gauze.seller_ids, seller)
        self.assertEqual(seller.product_code, "NEW-9")
