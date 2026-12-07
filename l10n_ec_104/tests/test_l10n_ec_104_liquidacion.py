from datetime import date, timedelta

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from . import common

PERIOD_START = date(2026, 8, 1)
PERIOD_FINISH = date(2026, 8, 31)


@tagged("post_install", "-at_install")
class TestL10nEc104Liquidacion(common.Base):
    """Settlement from the collected boxes plus invoice due dates.

    482 carries 429 over, 484 defaults to the VAT of the cash sales (the
    guide asks for *at least* the VAT of box 480, plus the credit VAT *as
    applicable* -- unknowable from the moves alone, so the prefill books
    the cash VAT and carries the rest to 485), and 499 is 483+484. The
    563 factor follows the guide formula literally (411+412+420+415+416+
    417+418)/419 -- note 435 is not in the numerator -- rounded to 4 decimal
    places (with 1.0 when 419 is zero). 601/602 are mutually exclusive by
    construction. 615/617/618/619 and every prior-period carryover stay
    manual: cross-period state is out of v1.
    """

    @classmethod
    @AccountTestInvoicingCommon.setup_country("ec")
    @AccountTestInvoicingCommon.setup_chart_template("ec")
    def setUpClass(cls):
        super().setUpClass()
        cls.collector = cls.env["l10n.ec.104.collector"]
        chart = cls.env["account.chart.template"].with_company(cls.company)
        cls.tax_15_sale = chart.ref("tax_vat_15_411_goods")
        cls.tax_0_no_credit = chart.ref("tax_vat_413")
        cls.tax_15_purchase = chart.ref("tax_vat_15_510_sup_01")
        cls.revenue_account = cls.company_data["default_account_revenue"]
        cls.expense_account = cls.company_data["default_account_expense"]
        cls.sale_journal = cls.company_data["default_journal_sale"]
        cls.purchase_journal = cls.company_data["default_journal_purchase"]
        common.setup_edi_aware(
            cls,
            sale_journal=cls.sale_journal,
            purchase_journal=cls.purchase_journal,
        )
        cls.term_30_days = cls.env["account.payment.term"].create(
            {
                "name": "30 days",
                "company_id": cls.company.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "value": "percent",
                            "value_amount": 100.0,
                            "delay_type": "days_after",
                            "nb_days": 30,
                        },
                    )
                ],
            }
        )

    def _post_sale(self, price, tax, term=False, date_due=None):
        vals = {
            "move_type": "out_invoice",
            "company_id": self.company.id,
            "partner_id": self.partner_a.id,
            "invoice_date": PERIOD_START.isoformat(),
            "date": PERIOD_START.isoformat(),
            "journal_id": self.sale_journal.id,
            "invoice_payment_term_id": term and term.id or False,
            "invoice_line_ids": [
                (
                    0,
                    0,
                    {
                        "name": "test line",
                        "quantity": 1.0,
                        "price_unit": price,
                        "account_id": self.revenue_account.id,
                        "tax_ids": [(6, 0, [tax.id])],
                    },
                )
            ],
        }
        if date_due:
            vals["invoice_date_due"] = date_due
        elif not term:
            vals["invoice_date_due"] = PERIOD_START.isoformat()
        move = self.env["account.move"].create(vals)
        move.action_post()
        return move

    def _post_purchase(self, price, tax):
        self._purchase_sequence = getattr(self, "_purchase_sequence", 0) + 1
        move = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "company_id": self.company.id,
                "partner_id": self.partner_a.id,
                "l10n_latam_document_number": (
                    f"001-001-{self._purchase_sequence:09d}"
                ),
                "invoice_date": PERIOD_START.isoformat(),
                "date": PERIOD_START.isoformat(),
                "journal_id": self.purchase_journal.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "test line",
                            "quantity": 1.0,
                            "price_unit": price,
                            "account_id": self.expense_account.id,
                            "tax_ids": [(6, 0, [tax.id])],
                        },
                    )
                ],
            }
        )
        common.set_tax_support(move)
        move.action_post()
        return move

    def _settle(self, **carryover):
        sales = self.collector._l10n_ec_104_collect_sales(
            self.company, PERIOD_START, PERIOD_FINISH
        )
        purchases = self.collector._l10n_ec_104_collect_purchases(
            self.company, PERIOD_START, PERIOD_FINISH
        )
        return self.collector._l10n_ec_104_collect_settlement(
            self.company,
            PERIOD_START,
            PERIOD_FINISH,
            sales,
            purchases,
            carryover=carryover or None,
        )

    def test_cash_settlement(self):
        self._post_sale(100.0, self.tax_15_sale)
        boxes = self._settle()
        self.assertEqual(boxes["480"], 100.0)
        self.assertEqual(boxes["481"], 0.0)
        self.assertEqual(boxes["482"], 15.0)
        self.assertEqual(boxes["483"], 0.0)
        self.assertEqual(boxes["484"], 15.0)
        self.assertEqual(boxes["485"], 0.0)
        self.assertEqual(boxes["499"], 15.0)
        self.assertEqual(boxes["563"], 1.0)
        self.assertEqual(boxes["564"], 0.0)
        self.assertEqual(boxes["565"], 0.0)
        self.assertEqual(boxes["601"], 15.0)
        self.assertEqual(boxes["602"], 0.0)
        self.assertEqual(boxes["609"], 0.0)
        self.assertEqual(boxes["620"], 15.0)
        self.assertEqual(boxes["699"], 15.0)
        self.assertEqual(boxes["799"], 0.0)
        self.assertEqual(boxes["801"], 0.0)
        self.assertEqual(boxes["859"], 15.0)

    def test_credit_sale_defers_settlement(self):
        self._post_sale(100.0, self.tax_15_sale, term=self.term_30_days)
        boxes = self._settle()
        self.assertEqual(boxes["480"], 0.0)
        self.assertEqual(boxes["481"], 100.0)
        self.assertEqual(boxes["482"], 15.0)
        self.assertEqual(boxes["484"], 0.0)
        self.assertEqual(boxes["485"], 15.0)
        self.assertEqual(boxes["499"], 0.0)
        self.assertEqual(boxes["601"], 0.0)
        self.assertEqual(boxes["602"], 0.0)
        self.assertEqual(boxes["620"], 0.0)
        self.assertEqual(boxes["699"], 0.0)
        self.assertEqual(boxes["859"], 0.0)

    def test_credit_sale_without_term_uses_due_date(self):
        due_60_days = (PERIOD_START + timedelta(days=60)).isoformat()
        self._post_sale(100.0, self.tax_15_sale, date_due=due_60_days)
        boxes = self._settle()
        self.assertEqual(boxes["480"], 0.0)
        self.assertEqual(boxes["481"], 100.0)
        self.assertEqual(boxes["482"], 15.0)
        self.assertEqual(boxes["484"], 0.0)
        self.assertEqual(boxes["485"], 15.0)
        self.assertEqual(boxes["499"], 0.0)

    def test_proportional_credit(self):
        self._post_sale(100.0, self.tax_15_sale)
        self._post_sale(100.0, self.tax_0_no_credit)
        self._post_purchase(200.0, self.tax_15_purchase)
        boxes = self._settle()
        self.assertEqual(boxes["563"], 0.5)
        self.assertEqual(boxes["564"], 15.0)
        self.assertEqual(boxes["565"], 15.0)
        self.assertEqual(boxes["601"], 0.0)
        self.assertEqual(boxes["602"], 0.0)

    def test_proportionality_factor_four_decimals(self):
        self._post_sale(100.0, self.tax_15_sale)
        self._post_sale(200.0, self.tax_0_no_credit)
        self._post_purchase(1000.0, self.tax_15_purchase)
        boxes = self._settle()
        self.assertEqual(boxes["563"], 0.3333)
        self.assertEqual(boxes["564"], 50.0)
        self.assertEqual(boxes["565"], 100.0)
        self.assertEqual(boxes["564"] + boxes["565"], 150.0)

    def test_full_credit_exceeds_settlement(self):
        self._post_sale(100.0, self.tax_15_sale)
        self._post_purchase(200.0, self.tax_15_purchase)
        boxes = self._settle()
        self.assertEqual(boxes["563"], 1.0)
        self.assertEqual(boxes["564"], 30.0)
        self.assertEqual(boxes["565"], 0.0)
        self.assertEqual(boxes["601"], 0.0)
        self.assertEqual(boxes["602"], 15.0)
        self.assertEqual(boxes["620"], -15.0)
        self.assertEqual(boxes["699"], -15.0)
        self.assertEqual(boxes["859"], -15.0)
