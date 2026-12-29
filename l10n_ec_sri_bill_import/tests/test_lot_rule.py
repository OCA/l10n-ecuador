import datetime

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import SriBillImportCase


@tagged("post_install_l10n", "post_install", "-at_install")
class TestLotRule(SriBillImportCase):
    """The lot of a line is read from its additional details."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Rule = cls.env["l10n_ec.sri.lot.rule"]

    def _read(self, *details, partner=None):
        return self.Rule._read_lots(list(details), partner or self.vendor)

    def _import_with_details(self, *details):
        nodes = "".join(
            f'<detAdicional nombre="{name}" valor="{value}"/>'
            for name, value in details
        )
        detail = self._detail().replace(
            "</detalle>",
            f"<detallesAdicionales>{nodes}</detallesAdicionales></detalle>",
        )
        xml = self._invoice_xml(details=detail)
        return self._import(self._access_key(), xml).move_id

    # ------------------------------------------------------------------
    # Formats of the rules that ship with the module
    # ------------------------------------------------------------------

    def test_formats_holding_lot_and_expiration(self):
        cases = [
            (
                ("detAdicionalLote_Vence", "A2504-1_31/08/2027"),
                ("A2504-1", datetime.date(2027, 8, 31)),
            ),
            (("Lote:", "L:B5521 V:05-2028"), ("B5521", datetime.date(2028, 5, 31))),
            (
                (".", "Lote: 240915 | Fecha Caducidad: 2027/09/30"),
                ("240915", datetime.date(2027, 9, 30)),
            ),
            (
                ("NOTAS", "LOTE 20251128 VENC 11/2030"),
                ("20251128", datetime.date(2030, 11, 30)),
            ),
            (
                ("Lote", "M2231 Elab: 01/02/2025 Cad: 01/02/2028"),
                ("M2231", datetime.date(2028, 2, 1)),
            ),
        ]
        for detail, expected in cases:
            with self.subTest(detail=detail):
                self.assertEqual(self._read(detail), [expected])

    def test_lot_and_expiration_in_two_details(self):
        self.assertEqual(
            self._read(("LOTE", "X99812"), ("FECHA_VENCIMIENTO", "20271231")),
            [("X99812", datetime.date(2027, 12, 31))],
        )
        self.assertEqual(
            self._read(("Numero_Lote", "77-A"), ("Fecha_Lote", "5/21/2029")),
            [("77-A", datetime.date(2029, 5, 21))],
        )
        self.assertEqual(
            self._read(("LOTE/REG.SAN", "K0425/1234-MEE-0518"), ("CADUCA", "03/30")),
            [("K0425", datetime.date(2030, 3, 31))],
        )

    def test_lot_in_a_numeric_detail_and_expiration_in_a_dictionary(self):
        dictionary = (
            "{'lineanegocio':'RPR','lnegfechavence':'08-mar-27',"
            "'lotefechavence':'sep-29','lotefechaelabora':'sep-25'}"
        )
        self.assertEqual(
            self._read(("55", "UNIDAD"), ("0", "I251322"), (dictionary, "sep-29")),
            [("I251322", datetime.date(2029, 9, 30))],
        )
        # A number or a word under a numeric name is not a lot.
        self.assertEqual(self._read(("1", "CAJA"), ("2", "12"), ("3", "BLANCO")), [])

    def test_several_lots_in_one_line(self):
        self.assertEqual(
            self._read(
                ("DETALLE_1", "10: L2401 F: 31/01/2027; 5: L2402 F: 28/02/2027")
            ),
            [
                ("L2401", datetime.date(2027, 1, 31)),
                ("L2402", datetime.date(2027, 2, 28)),
            ],
        )

    def test_details_that_state_no_lot(self):
        self.assertEqual(self._read(("Observ", "SERIE: VGU6252001120 OFICINA")), [])
        self.assertEqual(self._read(("bultos", "1"), (None, None)), [])
        # The year the SRI formats use for "does not expire".
        self.assertEqual(
            self._read((".", "Lote: 55 | Fecha Caducidad: 9999/12/31")), [("55", False)]
        )
        # An expiration without lot is still worth keeping.
        self.assertEqual(
            self._read(("CADUCA", "03/30")), [(False, datetime.date(2030, 3, 31))]
        )

    def test_dates(self):
        parse = self.Rule._parse_date
        self.assertEqual(parse("29/02/2028", "dmy"), datetime.date(2028, 2, 29))
        self.assertEqual(parse("02-2027", "my"), datetime.date(2027, 2, 28))
        self.assertEqual(parse("ago-27", "month_y2"), datetime.date(2027, 8, 31))
        self.assertEqual(parse("2027-08-31", "ymd"), datetime.date(2027, 8, 31))
        for text, date_format in (
            ("31/02/2027", "dmy"),
            ("13/2027", "my"),
            ("xyz-27", "month_y2"),
            ("soon", "dmy"),
            ("", "dmy"),
            ("31/08/2027", False),
        ):
            with self.subTest(text=text):
                self.assertFalse(parse(text, date_format))

    # ------------------------------------------------------------------
    # Rules
    # ------------------------------------------------------------------

    def test_rule_of_the_vendor_goes_before_the_shared_ones(self):
        self.Rule.create(
            {
                "name": "Vendor writes the lot after a dash",
                "sequence": 99,
                "partner_id": self.vendor.id,
                "name_pattern": "^LOTE$",
                "value_regex": r"-(?P<lot>\w+)$",
            }
        )
        self.assertEqual(self._read(("LOTE", "REF-ZZ9")), [("ZZ9", False)])
        self.assertEqual(
            self._read(("LOTE", "REF-ZZ9"), partner=self.partner_ruc),
            [("REF-ZZ9", False)],
        )

    def test_rule_reading_the_name_of_the_detail(self):
        self.Rule.create(
            {
                "name": "Lot in the name",
                "sequence": 1,
                "name_pattern": "^LT-",
                "source": "name",
                "value_regex": r"^LT-(?P<lot>\w+)$",
            }
        )
        self.assertEqual(self._read(("LT-ABC1", "anything")), [("ABC1", False)])

    def test_invalid_rules_are_refused(self):
        values = {"name": "Rule", "name_pattern": "^LOTE$"}
        for wrong in (
            {"value_regex": "(?P<lot>"},
            {"value_regex": "^.+$"},
            {"value_regex": r"(?P<expiration>\d+)"},
            {"name_pattern": "[", "value_regex": "(?P<lot>.+)"},
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValidationError):
                self.Rule.create({**values, **wrong})

    def test_rule_can_be_tried_on_a_real_detail(self):
        rule = self.env.ref("l10n_ec_sri_bill_import.lot_rule_l_v")
        self.assertIn("B5521", rule.test_result)
        self.assertIn("2028-05-31", rule.test_result)
        rule.test_name = "Other"
        self.assertIn("does not apply", rule.test_result)
        rule.write({"test_name": False, "test_value": False})
        self.assertFalse(rule.test_result)

    # ------------------------------------------------------------------
    # Import
    # ------------------------------------------------------------------

    def test_import_sets_the_lot_of_the_line(self):
        bill = self._import_with_details(("Lote:", "L:B5521 V:05-2028"))
        line = bill.invoice_line_ids
        self.assertEqual(line.l10n_ec_lot_name, "B5521")
        self.assertEqual(line.l10n_ec_lot_expiration_date, datetime.date(2028, 5, 31))

    def test_import_reports_a_line_in_several_lots(self):
        bill = self._import_with_details(
            ("DETALLE_1", "10: L2401 F: 31/01/2027; 5: L2402 F: 28/02/2027")
        )
        self.assertFalse(bill.invoice_line_ids.l10n_ec_lot_name)
        self.assertIn("L2401, L2402", bill.message_ids[0].body)

    def test_import_without_lot_details(self):
        bill = self._import(self._access_key(), self._invoice_xml()).move_id
        self.assertFalse(bill.invoice_line_ids.l10n_ec_lot_name)
        self.assertFalse(bill.invoice_line_ids.l10n_ec_lot_expiration_date)

    def test_credit_note_reads_no_lot(self):
        xml = self._credit_note_xml(124, "001-002-000000123").replace(
            "</detalle>",
            '<detallesAdicionales><detAdicional nombre="LOTE" valor="X1"/>'
            "</detallesAdicionales></detalle>",
        )
        credit_note = self._import(self._access_key("04", 124), xml).move_id
        self.assertTrue(credit_note)
        self.assertFalse(credit_note.invoice_line_ids.l10n_ec_lot_name)
