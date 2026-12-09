import csv
import io
from datetime import date

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

PERIOD_START = date(2026, 8, 1)
PERIOD_FINISH = date(2026, 8, 31)


@tagged("post_install", "-at_install")
class TestL10nEc103Wizard(AccountTestInvoicingCommon):
    """Tests for the Form 103 prefill wizard, CSV download, and access control."""

    @classmethod
    @AccountTestInvoicingCommon.setup_country("ec")
    @AccountTestInvoicingCommon.setup_chart_template("ec")
    def setUpClass(cls):
        super().setUpClass()
        chart = cls.env["account.chart.template"].with_company(cls.company)
        tax_303 = chart.ref("tax_withhold_profit_303")
        cls._withhold_sequence = 0
        move = cls.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "company_id": cls.company.id,
                "partner_id": cls.partner_a.id,
                "l10n_latam_document_number": "001-001-000000001",
                "invoice_date": PERIOD_START.isoformat(),
                "date": PERIOD_START.isoformat(),
                "journal_id": cls.company_data["default_journal_purchase"].id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "test line",
                            "quantity": 1.0,
                            "price_unit": 1000.0,
                            "account_id": (
                                cls.company_data["default_account_expense"].id
                            ),
                            "tax_ids": [(6, 0, [tax_303.id])],
                        },
                    )
                ],
            }
        )
        move.action_post()

    def _generate(self, **values):
        wizard = self.env["l10n.ec.103.generate"].create(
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

    def test_impossible_period_refused(self):
        with self.assertRaises(ValidationError):
            self.env["l10n.ec.103.generate"].create(
                {"company_id": self.company.id, "year": 1999, "month": 8}
            )
        with self.assertRaises(ValidationError):
            self.env["l10n.ec.103.generate"].create(
                {"company_id": self.company.id, "year": 2026, "month": 13}
            )

    def test_generate_offers_csv_download(self):
        wizard, action, attachment = self._generate()
        self.assertEqual(action["type"], "ir.actions.act_window")
        self.assertEqual(action["res_model"], "l10n.ec.103.generate")
        self.assertEqual(action["res_id"], wizard.id)
        self.assertEqual(action["view_mode"], "form")
        self.assertEqual(action["target"], "new")
        self.assertTrue(attachment)
        self.assertTrue(attachment.name.startswith("formulario_103_202608"))

        download_action = wizard.action_download()
        self.assertEqual(download_action["type"], "ir.actions.act_url")
        self.assertEqual(
            download_action["url"], f"/web/content/{attachment.id}?download=true"
        )

        raw_csv = attachment.raw.decode("utf-8")
        self.assertIn("303,1000.00", raw_csv)
        self.assertIn("499,100.00", raw_csv)
        boxes = self._csv_boxes(attachment)
        self.assertEqual(boxes["303"], 1000.0)
        self.assertEqual(boxes["353"], 100.0)
        self.assertEqual(boxes["499"], 100.0)
        self.assertEqual(boxes["501"], 100.0)
        self.assertIn("499: 100.00", wizard.boxes_preview)

    def test_carryover_flows_into_totals(self):
        _wizard, _action, attachment = self._generate(carryover_500=20.0)
        raw_csv = attachment.raw.decode("utf-8")
        self.assertIn("501,80.00", raw_csv)
        boxes = self._csv_boxes(attachment)
        self.assertEqual(boxes["500"], 20.0)
        self.assertEqual(boxes["501"], 80.0)

    def test_foreign_company_refused_without_file(self):
        foreign = self.env["res.company"].create({"name": "Foreign Co"})
        wizard = self.env["l10n.ec.103.generate"].create(
            {"company_id": foreign.id, "year": 2026, "month": 8}
        )
        with self.assertRaises(UserError):
            wizard.action_generate()
        self.assertFalse(wizard.attachment_id)
        self.assertFalse(
            self.env["ir.attachment"].search(
                [
                    ("res_model", "=", "l10n.ec.103.generate"),
                    ("res_id", "=", wizard.id),
                ]
            )
        )

    def test_multi_company_and_inactive_selected_company(self):
        company_b_data = self.setup_other_company(name="Company B")
        company_b = company_b_data["company"]
        company_b.account_fiscal_country_id = self.env.ref("base.ec")
        chart_b = self.env["account.chart.template"].with_company(company_b)
        tax_307_b = chart_b.ref("tax_withhold_profit_307")
        move_b = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "company_id": company_b.id,
                "partner_id": self.partner_a.id,
                "l10n_latam_document_number": "001-001-000000002",
                "invoice_date": PERIOD_START.isoformat(),
                "date": PERIOD_START.isoformat(),
                "journal_id": company_b_data["default_journal_purchase"].id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "company b line",
                            "quantity": 1.0,
                            "price_unit": 500.0,
                            "account_id": company_b_data["default_account_expense"].id,
                            "tax_ids": [(6, 0, [tax_307_b.id])],
                        },
                    )
                ],
            }
        )
        move_b.action_post()

        accounting_user = new_test_user(
            self.env,
            login="ec103_multi_company_user",
            groups="account.group_account_manager",
            company_id=self.company.id,
            company_ids=[(6, 0, (self.company | company_b).ids)],
        )
        wizard = (
            self.env["l10n.ec.103.generate"]
            .with_user(accounting_user)
            .with_company(company_b)
            .with_context(allowed_company_ids=[self.company.id])
            .create({"company_id": company_b.id, "year": 2026, "month": 8})
        )
        wizard.action_generate()
        boxes = self._csv_boxes(wizard.attachment_id)
        self.assertEqual(boxes["307"], 500.0)
        self.assertEqual(boxes["357"], 10.0)
        self.assertEqual(boxes["499"], 10.0)
        self.assertNotIn("303", boxes)

    def test_access_rights_account_manager_only(self):
        plain_user = new_test_user(
            self.env,
            login="ec103_plain_user",
            groups="base.group_user",
            company_id=self.company.id,
        )
        with self.assertRaises(AccessError):
            self.env["l10n.ec.103.generate"].with_user(plain_user).create(
                {"company_id": self.company.id, "year": 2026, "month": 8}
            )
        manager_user = new_test_user(
            self.env,
            login="ec103_manager_user",
            groups="account.group_account_manager",
            company_id=self.company.id,
        )
        wizard = (
            self.env["l10n.ec.103.generate"]
            .with_user(manager_user)
            .create({"company_id": self.company.id, "year": 2026, "month": 8})
        )
        wizard.action_generate()
        self.assertTrue(wizard.attachment_id)
