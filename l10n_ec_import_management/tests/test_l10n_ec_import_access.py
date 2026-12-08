from odoo.fields import Command
from odoo.tests import tagged

from .common import L10nEcImportCommon


@tagged("post_install", "-at_install")
class TestL10nEcImportAccess(L10nEcImportCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.purchase_user = cls._new_user("purchase", "purchase.group_purchase_user")
        cls.accountant = cls._new_user("accountant", "account.group_account_invoice")
        cls.stock_manager = cls._new_user("stock_manager", "stock.group_stock_manager")

    @classmethod
    def _new_user(cls, login, group_xmlid):
        return cls.env["res.users"].create(
            {
                "name": login,
                "login": login,
                "email": f"{login}@example.com",
                "company_id": cls.env.company.id,
                "company_ids": [Command.link(cls.env.company.id)],
                "group_ids": [Command.link(cls.env.ref(group_xmlid).id)],
            }
        )

    def _published_import_as_purchase(self):
        imp = (
            self.env["l10n_ec.import"]
            .with_user(self.purchase_user)
            .create(
                {
                    "dai_number": "028-2026-10-00012345",
                    "picking_ids": [Command.set(self.receipt.ids)],
                    "freight_amount": 150.0,
                    "insurance_amount": 50.0,
                }
            )
        )
        imp.action_load_receipts()
        imp.action_calculate()
        imp.action_publish()
        return imp

    def test_01_purchase_user_loads_and_publishes(self):
        imp = self._published_import_as_purchase()
        self.assertEqual(imp.state, "published")
        self.assertEqual(len(imp.line_ids), 2)

    def test_02_accountant_creates_customs_bill(self):
        imp = self._published_import_as_purchase()
        imp.with_user(self.accountant).action_create_customs_bill()
        bill = imp.sudo().customs_bill_id
        self.assertTrue(bill)
        self.assertEqual(bill.state, "draft")
        self.assertEqual(imp.with_user(self.accountant).customs_bill_id, bill)

    def test_03_stock_manager_creates_landed_cost(self):
        imp = self._published_import_as_purchase()
        imp.with_user(self.stock_manager).action_create_landed_cost()
        landed_cost = imp.sudo().landed_cost_id
        self.assertTrue(landed_cost)
        self.assertEqual(landed_cost.state, "draft")
        self.assertEqual(imp.with_user(self.stock_manager).name, imp.name)

    def test_04_purchase_user_resets_draft_documents(self):
        imp = self._published_import_as_purchase()
        imp.with_user(self.accountant).action_create_customs_bill()
        imp.with_user(self.stock_manager).action_create_landed_cost()
        bill = imp.sudo().customs_bill_id
        landed_cost = imp.sudo().landed_cost_id
        imp.with_user(self.purchase_user).action_reset_draft()
        self.assertEqual(imp.state, "draft")
        self.assertFalse(bill.exists())
        self.assertFalse(landed_cost.exists())
