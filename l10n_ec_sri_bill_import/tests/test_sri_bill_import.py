import base64
import datetime
from unittest.mock import MagicMock, patch

import requests

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.l10n_ec_account_edi.tests.test_common import TestL10nECCommon

from ..models.sri_received_document import (
    TAX_SUPPORT_IN_NAME,
    access_key_check_digit,
    is_valid_access_key,
)

#: Synthetic RUCs with a valid check digit, held by no demo or data partner.
ISSUER_VAT = "1790012344001"
OTHER_TAXPAYER_VAT = "1790054322001"
UNUSED_VAT = "0990012342001"
MODULE_PATH = "odoo.addons.l10n_ec_sri_bill_import.models.sri_received_document"
MODEL_PATH = (
    "odoo.addons.l10n_ec_sri_bill_import.models.sri_received_document"
    ".L10nEcSriReceivedDocument"
)


@tagged("post_install_l10n", "post_install", "-at_install")
class TestSriBillImport(TestL10nECCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.partner_id.write(
            {
                "vat": "1313109678001",
                "l10n_latam_identification_type_id": cls.env.ref("l10n_ec.ec_ruc").id,
            }
        )
        cls.buyer_vat = cls.company.partner_id.vat
        cls.company_data["default_journal_purchase"].l10n_latam_use_documents = True
        cls.Document = cls.env["l10n_ec.sri.received.document"].with_company(
            cls.company
        )
        cls.Wizard = cls.env["l10n_ec.sri.import.wizard"].with_company(cls.company)
        cls.vendor = cls.Partner.create(
            {
                "name": "Test Vendor",
                "vat": ISSUER_VAT,
                "is_company": True,
                "l10n_latam_identification_type_id": cls.env.ref("l10n_ec.ec_ruc").id,
                "country_id": cls.env.ref("base.ec").id,
            }
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @classmethod
    def _access_key(cls, document_type="01", sequential=123, issuer=ISSUER_VAT):
        digits = f"17122026{document_type}{issuer}2001002{sequential:09d}123456781"
        return digits + str(access_key_check_digit(digits))

    def _detail(self, rate=15, code="4", amount="1.50", product_code="ABC-1"):
        return (
            f"<detalle><codigoPrincipal>{product_code}</codigoPrincipal>"
            f"<codigoInterno>{product_code}</codigoInterno>"
            "<descripcion>Nitrile gloves</descripcion><cantidad>1</cantidad>"
            "<precioUnitario>10.00</precioUnitario><descuento>0</descuento>"
            "<impuestos><impuesto><codigo>2</codigo>"
            f"<codigoPorcentaje>{code}</codigoPorcentaje><tarifa>{rate}</tarifa>"
            f"<valor>{amount}</valor></impuesto></impuestos></detalle>"
        )

    def _tax_info(self, sequential):
        return (
            "<infoTributaria><razonSocial>ISSUER FROM XML</razonSocial>"
            f"<ruc>{ISSUER_VAT}</ruc><estab>001</estab><ptoEmi>002</ptoEmi>"
            f"<secuencial>{sequential:09d}</secuencial>"
            "<dirMatriz>Main street 1</dirMatriz></infoTributaria>"
        )

    def _invoice_xml(self, sequential=123, buyer=None, details=None, total="11.50"):
        return (
            f"<factura>{self._tax_info(sequential)}<infoFactura>"
            "<fechaEmision>17/12/2026</fechaEmision>"
            f"<identificacionComprador>{buyer or self.buyer_vat}"
            f"</identificacionComprador><importeTotal>{total}</importeTotal>"
            "<pagos><pago><formaPago>20</formaPago></pago></pagos></infoFactura>"
            f"<detalles>{details or self._detail()}</detalles>"
            "<infoAdicional><campoAdicional nombre='Email'>a@b.c</campoAdicional>"
            "</infoAdicional></factura>"
        )

    def _credit_note_xml(self, sequential, modified):
        return (
            f"<notaCredito>{self._tax_info(sequential)}<infoNotaCredito>"
            "<fechaEmision>18/12/2026</fechaEmision>"
            f"<identificacionComprador>{self.buyer_vat}</identificacionComprador>"
            f"<numDocModificado>{modified}</numDocModificado>"
            "<fechaEmisionDocSustento>17/12/2026</fechaEmisionDocSustento>"
            "<valorModificacion>11.50</valorModificacion><motivo>Return</motivo>"
            f"</infoNotaCredito><detalles>{self._detail()}</detalles></notaCredito>"
        )

    def _skip_without_tax_support(self):
        if "l10n_ec_tax_support" not in self.vendor._fields:
            self.skipTest("l10n_ec_withhold is not installed")

    def _import(self, access_key, xml):
        """Import ``access_key`` with the SRI answering ``xml``."""
        document = self.Document._get_or_create(access_key)
        authorization = {
            "estado": "AUTORIZADO",
            "numeroAutorizacion": access_key,
            "fechaAutorizacion": datetime.datetime(
                2026, 12, 17, 15, 0, tzinfo=datetime.timezone.utc
            ),
            "comprobante": xml,
        }
        with patch(f"{MODEL_PATH}._query_sri", return_value=authorization):
            document._import_and_record_failure()
        return document

    # ------------------------------------------------------------------
    # Access key
    # ------------------------------------------------------------------

    def test_access_key_validation(self):
        access_key = self._access_key()
        self.assertTrue(is_valid_access_key(access_key))
        altered = access_key[:-1] + str((int(access_key[-1]) + 1) % 10)
        self.assertFalse(is_valid_access_key(altered))
        self.assertFalse(is_valid_access_key("123"))
        self.assertFalse(self.Document._access_key_problem(access_key))
        self.assertTrue(self.Document._access_key_problem(altered))
        with self.assertRaises(UserError):
            self.Document.create({"access_key": altered})

    def test_fields_read_from_access_key(self):
        document = self.Document._get_or_create(self._access_key("04", 7))
        self.assertEqual(document.document_type, "04")
        self.assertEqual(document.issuer_vat, ISSUER_VAT)
        self.assertEqual(document.document_number, "001-002-000000007")
        self.assertEqual(self.Document._get_or_create(document.access_key), document)

    # ------------------------------------------------------------------
    # Invoice
    # ------------------------------------------------------------------

    def test_import_invoice(self):
        details = self._detail() + self._detail(rate=0, code="0", amount="0.00")
        access_key = self._access_key()
        document = self._import(
            access_key, self._invoice_xml(details=details, total="21.50")
        )
        self.assertEqual(document.state, "imported", document.message)
        move = document.move_id
        self.assertEqual(move.move_type, "in_invoice")
        self.assertEqual(move.state, "draft")
        self.assertEqual(move.partner_id, self.vendor)
        self.assertEqual(move.l10n_latam_document_type_id.code, "01")
        self.assertEqual(move.l10n_latam_document_number, "001-002-000000123")
        self.assertEqual(move.l10n_ec_electronic_authorization, access_key)
        self.assertEqual(move.l10n_ec_sri_payment_id.code, "20")
        self.assertEqual(move.invoice_date, datetime.date(2026, 12, 17))
        self.assertEqual(
            move.invoice_line_ids.mapped("tax_ids.tax_group_id.l10n_ec_type"),
            ["vat15", "zero_vat"],
        )
        self.assertAlmostEqual(move.amount_total, 21.50, places=2)
        self.assertEqual(document.amount_total, 21.50)
        self.assertEqual(document.issue_date, datetime.date(2026, 12, 17))
        self.assertEqual(
            document.authorization_date, datetime.datetime(2026, 12, 17, 15, 0)
        )
        attachment = self.env["ir.attachment"].search(
            [("res_model", "=", "account.move"), ("res_id", "=", move.id)]
        )
        self.assertEqual(attachment.name, f"{access_key}.xml")
        self.assertIn(access_key, move.message_ids[0].body)

    def test_document_issued_to_another_taxpayer_is_refused(self):
        document = self._import(
            self._access_key(), self._invoice_xml(buyer=OTHER_TAXPAYER_VAT)
        )
        self.assertEqual(document.state, "error")
        self.assertIn(OTHER_TAXPAYER_VAT, document.message)
        self.assertFalse(document.move_id)
        self.assertEqual(document.attempts, 1)

    def test_document_issued_to_identity_card_is_accepted(self):
        document = self._import(
            self._access_key(), self._invoice_xml(buyer=self.buyer_vat[:10])
        )
        self.assertEqual(document.state, "imported", document.message)

    def test_existing_bill_is_linked_instead_of_duplicated(self):
        document = self._import(self._access_key(), self._invoice_xml())
        move = document.move_id
        document.write({"state": "pending", "move_id": False})
        document._import_and_record_failure()
        self.assertEqual(document.state, "existing")
        self.assertEqual(document.move_id, move)

    def test_total_mismatch_and_unmapped_tax_are_reported(self):
        ice = (
            "<impuesto><codigo>3</codigo><codigoPorcentaje>3023</codigoPorcentaje>"
            "<tarifa>10</tarifa><valor>1.00</valor></impuesto></impuestos>"
        )
        details = self._detail().replace("</impuestos>", ice)
        document = self._import(
            self._access_key(), self._invoice_xml(details=details, total="12.50")
        )
        body = document.move_id.message_ids[0].body
        self.assertIn("ICE", body)
        self.assertIn("12.50", body)

    def test_unsupported_document_type(self):
        document = self._import(self._access_key("07", 9), "<comprobanteRetencion/>")
        self.assertEqual(document.state, "unsupported")
        self.assertFalse(document.move_id)

    def test_unreadable_xml(self):
        document = self._import(self._access_key(), "<factura>")
        self.assertEqual(document.state, "error")
        document.action_reset_to_pending()
        self.assertEqual(document.state, "pending")
        self.assertFalse(document.message)

    # ------------------------------------------------------------------
    # Credit note
    # ------------------------------------------------------------------

    def test_credit_note_is_linked_to_its_invoice(self):
        invoice = self._import(self._access_key(), self._invoice_xml()).move_id
        document = self._import(
            self._access_key("04", 7),
            self._credit_note_xml(7, "001-002-000000123"),
        )
        self.assertEqual(document.state, "imported", document.message)
        credit_note = document.move_id
        self.assertEqual(credit_note.move_type, "in_refund")
        self.assertEqual(credit_note.reversed_entry_id, invoice)
        self.assertEqual(credit_note.l10n_ec_reason, "Return")

    def test_credit_note_of_an_invoice_missing_in_odoo(self):
        document = self._import(
            self._access_key("04", 8),
            self._credit_note_xml(8, "001-009-000000001"),
        )
        credit_note = document.move_id
        self.assertFalse(credit_note.reversed_entry_id)
        self.assertEqual(
            credit_note.l10n_ec_legacy_document_number, "001-009-000000001"
        )
        self.assertEqual(
            credit_note.l10n_ec_legacy_document_date, datetime.date(2026, 12, 17)
        )

    # ------------------------------------------------------------------
    # Vendor, product and tax support
    # ------------------------------------------------------------------

    def test_new_vendor_is_shared_by_default(self):
        self.vendor.vat = UNUSED_VAT
        partner = self._import(
            self._access_key(), self._invoice_xml()
        ).move_id.partner_id
        self.assertNotEqual(partner, self.vendor)
        self.assertEqual(partner.name, "ISSUER FROM XML")
        self.assertEqual(partner.vat, ISSUER_VAT)
        self.assertEqual(partner.street, "Main street 1")
        self.assertFalse(partner.company_id)

    def test_new_vendor_belongs_to_the_company_when_configured(self):
        self.vendor.vat = UNUSED_VAT
        self.company.l10n_ec_sri_import_company_partners = True
        partner = self._import(
            self._access_key(), self._invoice_xml()
        ).move_id.partner_id
        self.assertEqual(partner.company_id, self.company)
        second = self._import(self._access_key(sequential=124), self._invoice_xml(124))
        self.assertEqual(second.move_id.partner_id, partner)

    def test_product_is_matched_by_vendor_code(self):
        product = self.env["product.product"].create({"name": "Gloves"})
        self.env["product.supplierinfo"].create(
            {
                "partner_id": self.vendor.id,
                "product_tmpl_id": product.product_tmpl_id.id,
                "product_code": "ABC-1",
            }
        )
        move = self._import(self._access_key(), self._invoice_xml()).move_id
        self.assertEqual(move.invoice_line_ids.product_id, product)

    def test_tax_follows_the_vendor_tax_support(self):
        self._skip_without_tax_support()
        self.vendor.l10n_ec_tax_support = "06"
        move = self._import(self._access_key(), self._invoice_xml()).move_id
        self.assertEqual(move.l10n_ec_tax_support, "06")
        tax = move.invoice_line_ids.tax_ids
        names = (tax.name, tax.with_context(lang="en_US").name)
        self.assertTrue(
            any(
                (match := TAX_SUPPORT_IN_NAME.search(name)) and match.group(1) == "06"
                for name in names
            ),
            names,
        )

    def test_missing_tax_for_the_tax_support_is_reported(self):
        self._skip_without_tax_support()
        # The chart has no 15% VAT naming tax support 02.
        self.vendor.l10n_ec_tax_support = "02"
        move = self._import(self._access_key(), self._invoice_xml()).move_id
        self.assertEqual(
            move.invoice_line_ids.tax_ids.tax_group_id.l10n_ec_type, "vat15"
        )
        self.assertIn("02", move.message_ids[0].body)

    # ------------------------------------------------------------------
    # SRI query
    # ------------------------------------------------------------------

    def _query(self, response):
        document = self.Document._get_or_create(self._access_key())
        client = MagicMock()
        client.service.autorizacionComprobante.return_value = response
        with patch.object(
            type(self.env["account.edi.format"]),
            "_l10n_ec_get_edi_ws_client",
            return_value=client,
        ):
            return document._query_sri()

    def test_query_returns_the_authorized_document(self):
        authorization = self._query(
            {
                "autorizaciones": {
                    "autorizacion": [
                        {"estado": "NO AUTORIZADO", "comprobante": "<a/>"},
                        {"estado": "AUTORIZADO", "comprobante": "<b/>"},
                    ]
                }
            }
        )
        self.assertEqual(authorization["comprobante"], "<b/>")

    def test_query_without_document(self):
        with self.assertRaises(UserError):
            self._query({"autorizaciones": None})

    def test_query_without_authorized_document(self):
        with self.assertRaises(UserError):
            self._query(
                {"autorizaciones": {"autorizacion": {"estado": "NO AUTORIZADO"}}}
            )

    def test_query_when_the_sri_is_unreachable(self):
        document = self.Document._get_or_create(self._access_key())
        with (
            patch.object(
                type(self.env["account.edi.format"]),
                "_l10n_ec_get_edi_ws_client",
                return_value=None,
            ),
            patch(
                "odoo.addons.l10n_ec_sri_bill_import.models."
                "sri_received_document.time.sleep"
            ),
            self.assertRaises(UserError),
        ):
            document._query_sri()

    # ------------------------------------------------------------------
    # Wizard and batch actions
    # ------------------------------------------------------------------

    def _txt(self, rows):
        header = (
            "RUC_EMISOR\tRAZON_SOCIAL_EMISOR\tFECHA_EMISION\t"
            "IDENTIFICACION_RECEPTOR\tCLAVE_ACCESO\tIMPORTE_TOTAL\n"
        )
        return base64.b64encode((header + "\n".join(rows)).encode("cp1252"))

    def test_wizard_loads_the_txt_report(self):
        access_key = self._access_key(sequential=555)
        action = self.Wizard.create(
            {
                "mode": "file",
                "file": self._txt(
                    [
                        f"{ISSUER_VAT}\tPROVEEDOR ÑANDÚ\t16/12/2026\t"
                        f"{self.buyer_vat}\t{access_key}\t45.10",
                        f"x\tbad row\t16/12/2026\t{self.buyer_vat}\t123\t1",
                    ]
                ),
            }
        ).action_import()
        document = self.Document.search(action["domain"])
        self.assertEqual(len(document), 1)
        self.assertEqual(document.access_key, access_key)
        self.assertEqual(document.issuer_name, "PROVEEDOR ÑANDÚ")
        self.assertEqual(document.issue_date, datetime.date(2026, 12, 16))
        self.assertEqual(document.amount_total, 45.10)
        self.assertEqual(document.state, "pending")

    def test_wizard_refuses_the_report_of_another_taxpayer(self):
        row = (
            f"{ISSUER_VAT}\tX\t16/12/2026\t{OTHER_TAXPAYER_VAT}"
            f"\t{self._access_key()}\t1"
        )
        with self.assertRaises(UserError):
            self.Wizard.create(
                {"mode": "file", "file": self._txt([row])}
            ).action_import()

    def test_wizard_refuses_a_file_without_access_keys(self):
        with self.assertRaises(UserError):
            self.Wizard.create(
                {"mode": "file", "file": self._txt(["a\tb\tc\td\t1\t2"])}
            ).action_import()
        with self.assertRaises(UserError):
            self.Wizard.create({"mode": "file"}).action_import()

    def test_wizard_imports_one_access_key(self):
        access_key = self._access_key()
        authorization = {
            "estado": "AUTORIZADO",
            "numeroAutorizacion": access_key,
            "comprobante": self._invoice_xml(),
        }
        wizard = self.Wizard.create({"access_key": f" {access_key} "})
        with patch(f"{MODEL_PATH}._query_sri", return_value=authorization):
            action = wizard.action_import()
        self.assertEqual(action["res_model"], "account.move")
        self.assertEqual(
            self.env["account.move"].browse(action["res_id"]).partner_id, self.vendor
        )
        with self.assertRaises(UserError):
            self.Wizard.create({"access_key": "123"}).action_import()

    def test_batch_import_queues_what_exceeds_the_limit(self):
        documents = self.Document
        for sequential in range(1, 13):
            documents |= self.Document._get_or_create(
                self._access_key(sequential=sequential)
            )

        def answer(document):
            return {
                "estado": "AUTORIZADO",
                "numeroAutorizacion": document.access_key,
                "comprobante": self._invoice_xml(int(document.access_key[30:39])),
            }

        with patch(f"{MODEL_PATH}._query_sri", autospec=True, side_effect=answer):
            action = documents.action_import()
            self.assertEqual(action["tag"], "display_notification")
            self.assertEqual(
                len(documents.filtered(lambda d: d.state == "imported")), 10
            )
            queued = documents.filtered(lambda d: d.state == "queued")
            self.assertEqual(len(queued), 2)
            with patch.object(self.env.cr, "commit"):
                self.Document._cron_import_queued()
        self.assertEqual(set(documents.mapped("state")), {"imported"})

    # ------------------------------------------------------------------
    # Refusals and less travelled paths
    # ------------------------------------------------------------------

    def _assert_refused(self, xml, expected=None, document_type="01"):
        document = self._import(self._access_key(document_type), xml)
        self.assertEqual(document.state, "error")
        self.assertFalse(document.move_id)
        if expected:
            self.assertIn(expected, document.message)
        return document

    def test_authorization_without_document(self):
        self._assert_refused("")

    def test_xml_of_another_document_type(self):
        self._assert_refused(
            self._credit_note_xml(7, "001-002-000000123"), "notaCredito"
        )

    def test_xml_too_large(self):
        with patch(f"{MODULE_PATH}.MAX_XML_BYTES", 10):
            self._assert_refused(self._invoice_xml())

    def test_incomplete_xml(self):
        self._assert_refused("<factura/>")

    def test_document_without_lines(self):
        self._assert_refused(self._invoice_xml().replace(self._detail(), ""))

    def test_unreadable_issue_date(self):
        self._assert_refused(
            self._invoice_xml().replace("17/12/2026", "2026-12-17"), "2026-12-17"
        )

    def test_company_without_vat(self):
        self.company.partner_id.vat = False
        self._assert_refused(self._invoice_xml(), self.company.display_name)

    def test_company_without_purchase_journal_using_documents(self):
        self.env["account.journal"].search(
            [("company_id", "=", self.company.id), ("type", "=", "purchase")]
        ).write({"l10n_latam_use_documents": False})
        self._assert_refused(self._invoice_xml(), self.company.display_name)

    def test_unexpected_error_is_recorded_on_the_document(self):
        with (
            patch(f"{MODEL_PATH}._create_move", side_effect=ValueError("boom")),
            mute_logger(MODULE_PATH),
        ):
            document = self._assert_refused(self._invoice_xml(), "boom")
        self.assertEqual(document.attempts, 1)

    def test_discount_missing_description_and_payment(self):
        detail = (
            "<detalle><codigoPrincipal>ABC-1</codigoPrincipal><cantidad>10</cantidad>"
            "<precioUnitario>10.00</precioUnitario><descuento>2.00</descuento>"
            "<impuestos><impuesto><codigo>2</codigo>"
            "<codigoPorcentaje>4</codigoPorcentaje><tarifa>15</tarifa>"
            "<valor>14.70</valor></impuesto></impuestos></detalle>"
        )
        xml = self._invoice_xml(details=detail, total="112.70").replace(
            "<pagos><pago><formaPago>20</formaPago></pago></pagos>", ""
        )
        move = self._import(self._access_key(), xml).move_id
        line = move.invoice_line_ids
        self.assertEqual(line.name, "ABC-1")
        self.assertEqual(line.discount, 2.0)
        self.assertAlmostEqual(move.amount_total, 112.70, places=2)
        # Without ``pagos`` nothing is imposed: the bill keeps its own default.
        document = self.Document.search([("move_id", "=", move.id)])
        self.assertFalse(document._get_sri_payment(None))

    def test_vat_without_rate_and_unknown_vat_code(self):
        without_rate = self._detail().replace("<tarifa>15</tarifa>", "")
        unknown = without_rate.replace(
            "<codigoPorcentaje>4</codigoPorcentaje>",
            "<codigoPorcentaje>99</codigoPorcentaje>",
        )
        move = self._import(
            self._access_key(),
            self._invoice_xml(details=without_rate + unknown, total="21.50"),
        ).move_id
        first, second = move.invoice_line_ids
        self.assertEqual(first.tax_ids.tax_group_id.l10n_ec_type, "vat15")
        self.assertFalse(second.tax_ids)
        self.assertIn("99", move.message_ids[0].body)

    def test_purchase_tax_by_tax_support(self):
        document = self.Document._get_or_create(self._access_key())
        warnings = []
        tax = document._get_purchase_tax("vat15", "06", warnings)
        names = (tax.name, tax.with_context(lang="en_US").name)
        self.assertTrue(
            any(
                (match := TAX_SUPPORT_IN_NAME.search(name)) and match.group(1) == "06"
                for name in names
            ),
            names,
        )
        self.assertFalse(warnings)
        # The chart has no 15% VAT naming tax support 02: the first tax of the
        # rate is used, and the reviewer is told once.
        fallback = document._get_purchase_tax("vat15", "02", warnings)
        self.assertEqual(fallback, document._get_purchase_tax("vat15", False, []))
        document._get_purchase_tax("vat15", "02", warnings)
        self.assertEqual(len(warnings), 1)
        self.assertFalse(document._get_purchase_tax("vat99", "06", warnings))

    def test_credit_note_with_unreadable_original_date(self):
        xml = self._credit_note_xml(8, "001-009-000000001").replace(
            "<fechaEmisionDocSustento>17/12/2026</fechaEmisionDocSustento>", ""
        )
        credit_note = self._import(self._access_key("04", 8), xml).move_id
        self.assertFalse(credit_note.l10n_ec_legacy_document_date)

    def test_authorization_datetime(self):
        naive = datetime.datetime(2026, 12, 17, 10, 0)
        convert = self.Document._authorization_datetime
        self.assertEqual(convert({"fechaAutorizacion": naive}), naive)
        self.assertFalse(convert({"fechaAutorizacion": "17/12/2026"}))
        quito = datetime.timezone(datetime.timedelta(hours=-5))
        self.assertEqual(
            convert({"fechaAutorizacion": naive.replace(tzinfo=quito)}),
            datetime.datetime(2026, 12, 17, 15, 0),
        )

    def test_query_retries_after_a_connection_error(self):
        document = self.Document._get_or_create(self._access_key())
        client = MagicMock()
        client.service.autorizacionComprobante.side_effect = [
            requests.ConnectionError("down"),
            {"autorizaciones": {"autorizacion": {"estado": "AUTORIZADO"}}},
        ]
        with (
            patch.object(
                type(self.env["account.edi.format"]),
                "_l10n_ec_get_edi_ws_client",
                return_value=client,
            ),
            patch(f"{MODULE_PATH}.time.sleep") as sleep,
        ):
            authorization = document._query_sri()
        self.assertEqual(authorization["estado"], "AUTORIZADO")
        sleep.assert_called_once()

    def test_single_document_action_opens_the_bill(self):
        document = self.Document._get_or_create(self._access_key())
        authorization = {
            "estado": "AUTORIZADO",
            "numeroAutorizacion": document.access_key,
            "comprobante": self._invoice_xml(),
        }
        with patch(f"{MODEL_PATH}._query_sri", return_value=authorization):
            action = document.action_import()
        self.assertEqual(action["res_model"], "account.move")
        self.assertEqual(action["res_id"], document.move_id.id)
        self.assertTrue(document.action_reset_to_pending())
        self.assertEqual(document.state, "imported")

    def test_wizard_refuses_an_unsupported_access_key(self):
        wizard = self.Wizard.create({"access_key": self._access_key("07", 9)})
        with self.assertRaises(UserError):
            wizard.action_import()

    def test_wizard_tolerates_unreadable_dates_and_amounts(self):
        access_key = self._access_key(sequential=556)
        row = f"{ISSUER_VAT}\tX\tyesterday\t{self.buyer_vat}\t{access_key}\tmany"
        action = self.Wizard.create(
            {"mode": "file", "file": self._txt([row])}
        ).action_import()
        document = self.Document.search(action["domain"])
        self.assertFalse(document.issue_date)
        self.assertEqual(document.amount_total, 0.0)
