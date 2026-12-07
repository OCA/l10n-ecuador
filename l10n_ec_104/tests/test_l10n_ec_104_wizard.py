import csv
import io
from datetime import date

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged
from odoo.tools import date_utils

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from . import common

PERIOD_START = date(2026, 8, 1)
PERIOD_FINISH = date(2026, 8, 31)


@tagged("post_install", "-at_install")
class TestL10nEc104Wizard(common.Base):
    """Tests for the Form 104 prefill wizard, CSV download, and access control."""

    @classmethod
    @AccountTestInvoicingCommon.setup_country("ec")
    @AccountTestInvoicingCommon.setup_chart_template("ec")
    def setUpClass(cls):
        super().setUpClass()
        chart = cls.env["account.chart.template"].with_company(cls.company)
        cls.tax_15 = chart.ref("tax_vat_15_411_goods")
        common.setup_edi_aware(
            cls, sale_journal=cls.company_data["default_journal_sale"]
        )
        move = cls.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "company_id": cls.company.id,
                "partner_id": cls.partner_a.id,
                "invoice_date": PERIOD_START.isoformat(),
                "invoice_date_due": PERIOD_START.isoformat(),
                "date": PERIOD_START.isoformat(),
                "journal_id": cls.company_data["default_journal_sale"].id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "test line",
                            "quantity": 1.0,
                            "price_unit": 100.0,
                            "account_id": (
                                cls.company_data["default_account_revenue"].id
                            ),
                            "tax_ids": [(6, 0, [cls.tax_15.id])],
                        },
                    )
                ],
            }
        )
        move.action_post()

    def _generate(self, **values):
        wizard = self.env["l10n.ec.104.generate"].create(
            {
                "company_id": self.company.id,
                "year": 2026,
                "month": 8,
                **values,
            }
        )
        action = wizard.action_generate()
        return wizard, action, wizard.attachment_id

    def _csv_boxes(self, attachment):
        attachment.ensure_one()
        rows = list(csv.DictReader(io.StringIO(attachment.raw.decode("utf-8"))))
        return {row["casillero"]: float(row["valor"]) for row in rows}

    def test_default_period_is_previous_month(self):
        expected = date_utils.subtract(
            fields.Date.context_today(self.env.user), months=1
        )
        wizard = self.env["l10n.ec.104.generate"].create(
            {"company_id": self.company.id}
        )
        self.assertEqual(wizard.year, expected.year)
        self.assertEqual(wizard.month, expected.month)

    def test_impossible_period_refused(self):
        with self.assertRaises(ValidationError):
            self.env["l10n.ec.104.generate"].create(
                {"company_id": self.company.id, "year": 1999, "month": 8}
            )
        with self.assertRaises(ValidationError):
            self.env["l10n.ec.104.generate"].create(
                {"company_id": self.company.id, "year": 2026, "month": 13}
            )

    def test_generate_offers_csv_download(self):
        wizard, action, attachment = self._generate()
        self.assertEqual(action["type"], "ir.actions.act_window")
        self.assertEqual(action["res_model"], "l10n.ec.104.generate")
        self.assertEqual(action["res_id"], wizard.id)
        self.assertEqual(action["view_mode"], "form")
        self.assertEqual(action["target"], "new")
        self.assertTrue(attachment)
        self.assertTrue(attachment.name.startswith("formulario_104_202608"))

        download_action = wizard.action_download()
        self.assertEqual(download_action["type"], "ir.actions.act_url")
        self.assertEqual(
            download_action["url"], f"/web/content/{attachment.id}?download=true"
        )
        self.assertEqual(download_action["target"], "self")

        raw_csv = attachment.raw.decode("utf-8")
        self.assertIn("429,15.00", raw_csv)
        self.assertIn("563,1.0000", raw_csv)
        boxes = self._csv_boxes(attachment)
        self.assertEqual(boxes["401"], 100.0)
        self.assertEqual(boxes["421"], 15.0)
        self.assertEqual(boxes["429"], 15.0)
        self.assertEqual(boxes["859"], 15.0)
        self.assertIn("429: 15.00", wizard.boxes_preview)
        self.assertIn("563: 1.0000", wizard.boxes_preview)

    def test_recompute_replaces_attachment(self):
        wizard, _action, first_attachment = self._generate()
        first_id = first_attachment.id
        wizard.carryover_483 = 5.0
        wizard.action_generate()
        self.assertNotEqual(wizard.attachment_id.id, first_id)
        self.assertFalse(self.env["ir.attachment"].browse(first_id).exists())

    def test_carryover_flows_into_settlement(self):
        _wizard, _action, attachment = self._generate(carryover_483=5.0)
        boxes = self._csv_boxes(attachment)
        self.assertEqual(boxes["483"], 5.0)
        self.assertEqual(boxes["499"], 20.0)
        self.assertEqual(boxes["601"], 20.0)

    def test_foreign_company_refused_without_file(self):
        foreign = self.env["res.company"].create({"name": "Foreign Co"})
        wizard = self.env["l10n.ec.104.generate"].create(
            {"company_id": foreign.id, "year": 2026, "month": 8}
        )
        with self.assertRaises(UserError):
            wizard.action_generate()
        self.assertFalse(wizard.attachment_id)
        self.assertFalse(
            self.env["ir.attachment"].search(
                [
                    ("res_model", "=", "l10n.ec.104.generate"),
                    ("res_id", "=", wizard.id),
                ]
            )
        )

    def test_multi_company_and_inactive_selected_company(self):
        company_b_data = self.setup_other_company(name="Company B")
        company_b = company_b_data["company"]
        chart_b = self.env["account.chart.template"].with_company(company_b)
        tax_15_b = chart_b.ref("tax_vat_15_411_goods")
        sale_journal_b = company_b_data["default_journal_sale"]
        common.setup_company_edi_aware(self, company_b, sale_journal=sale_journal_b)
        move_b = (
            self.env["account.move"]
            .with_company(company_b)
            .create(
                {
                    "move_type": "out_invoice",
                    "company_id": company_b.id,
                    "partner_id": self.partner_a.id,
                    "invoice_date": PERIOD_START.isoformat(),
                    "invoice_date_due": PERIOD_START.isoformat(),
                    "date": PERIOD_START.isoformat(),
                    "journal_id": sale_journal_b.id,
                    "invoice_line_ids": [
                        (
                            0,
                            0,
                            {
                                "name": "company b line",
                                "quantity": 1.0,
                                "price_unit": 200.0,
                                "account_id": (
                                    company_b_data["default_account_revenue"].id
                                ),
                                "tax_ids": [(6, 0, [tax_15_b.id])],
                            },
                        )
                    ],
                }
            )
        )
        move_b.action_post()

        self.env.user.company_ids |= company_b
        wizard = (
            self.env["l10n.ec.104.generate"]
            .with_context(allowed_company_ids=[self.company.id])
            .create({"company_id": company_b.id, "year": 2026, "month": 8})
        )
        wizard.action_generate()
        boxes = self._csv_boxes(wizard.attachment_id)
        self.assertEqual(boxes["401"], 200.0)
        self.assertEqual(boxes["421"], 30.0)
        self.assertEqual(boxes["859"], 30.0)

    def test_access_rights_account_manager_only(self):
        plain_user = new_test_user(
            self.env,
            login="ec104_plain_user",
            groups="base.group_user",
            company_id=self.company.id,
        )
        with self.assertRaises(AccessError):
            self.env["l10n.ec.104.generate"].with_user(plain_user).create(
                {"company_id": self.company.id, "year": 2026, "month": 8}
            )
        manager_user = new_test_user(
            self.env,
            login="ec104_manager_user",
            groups="account.group_account_manager",
            company_id=self.company.id,
        )
        wizard = (
            self.env["l10n.ec.104.generate"]
            .with_user(manager_user)
            .create({"company_id": self.company.id, "year": 2026, "month": 8})
        )
        wizard.action_generate()
        self.assertTrue(wizard.attachment_id)
