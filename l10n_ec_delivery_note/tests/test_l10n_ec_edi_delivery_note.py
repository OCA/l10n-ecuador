import logging
from datetime import timedelta
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from odoo.addons.l10n_ec_account_edi.models.account_edi_document import (
    AccountEdiDocument,
)
from odoo.addons.l10n_ec_account_edi.tests.sri_response import (
    patch_service_sri,
    validation_sri_response_returned,
)

from .test_l10n_ec_delivery_note_common import TestL10nDeliveryNoteCommon

_logger = logging.getLogger(__name__)


@tagged("post_install_l10n", "post_install", "-at_install")
class TestL10nDeliveryNote(TestL10nDeliveryNoteCommon):
    def test_l10n_ec_delivery_note_without_journal(self):
        """Crear guía de remisión sin journal compatible"""
        # self.journal.unlink()
        with self.assertRaises(AssertionError):
            self._l10n_ec_create_delivery_note_without_journal()

    def test_l10n_ec_delivery_note_configuration(self):
        """Validar una guía de remisión sin la configuración correcta"""
        delivery_note = self._l10n_ec_create_delivery_note()
        delivery_note.partner_id.vat = False
        delivery_note.partner_id.l10n_latam_identification_type_id = False
        delivery_note.delivery_carrier_id.vat = False
        delivery_note.delivery_address_id.street = False
        with self.assertRaises(UserError):
            delivery_note.action_confirm()

    def test_l10n_ec_delivery_date_form(self):
        """
        Test when delivery date is less than transfer date
        """
        self.setup_edi_delivery_note()
        delivery = self._l10n_ec_create_delivery_note()
        with self.assertRaises(ValidationError):
            delivery.delivery_date = delivery.delivery_date - timedelta(days=1)

    def test_l10n_ec_delivery_note_date_form(self):
        self.setup_edi_delivery_note()
        delivery_note = self._l10n_ec_create_delivery_note()
        with self.assertRaises(UserError):
            delivery_note.transfer_date = delivery_note.transfer_date + timedelta(
                days=1
            )

    def test_l10n_ec_delivery_note_fields_form(self):
        """Test prueba campos computados, onchange
        en formulario de guias de remisión"""
        self.setup_edi_delivery_note()
        delivery_note = self._l10n_ec_create_delivery_note()
        with self.assertRaises(UserError):
            delivery_note.transfer_date += timedelta(days=1)
        with self.assertRaises(UserError):
            delivery_note.delivery_line_ids = False
            delivery_note.action_confirm()
        picking = self._l10n_ec_create_or_modify_picking()
        picking.action_confirm()
        self._l10n_ec_set_done_quantities(picking)
        # The delivery note popup is returned by ``_pre_action_done_hook()`` so
        # the transfer is left unvalidated, as it was in Odoo 15.
        picking.button_validate()
        delivery_note.write(
            {
                "partner_id": False,
                "delivery_carrier_id": False,
                "delivery_address_id": False,
                "journal_id": False,
            }
        )
        with Form(delivery_note) as form:
            form.stock_picking_ids.add(picking)
        delivery_note = form.save()
        self.assertRecordValues(
            delivery_note,
            [
                {
                    "partner_id": picking.partner_id.id,
                    "delivery_address_id": picking.partner_id.address_get(["delivery"])[
                        "delivery"
                    ],
                    "delivery_carrier_id": picking.l10n_ec_delivery_carrier_id.id,
                    "l10n_ec_car_plate": (
                        picking.l10n_ec_delivery_carrier_id.l10n_ec_car_plate
                    ),
                    "journal_id": picking.l10n_ec_delivery_note_journal_id.id,
                }
            ],
        )
        stock_move_line = picking.move_line_ids
        self.assertRecordValues(
            delivery_note.delivery_line_ids,
            [
                {
                    "delivery_note_id": delivery_note.id,
                    "product_id": stock_move_line.product_id.id,
                    # ``stock.move.line.qty_done`` was renamed to ``quantity``
                    "product_qty": stock_move_line.quantity,
                    "product_uom_id": stock_move_line.product_uom_id.id,
                    "move_id": stock_move_line.move_id.id,
                    "production_lot_id": stock_move_line.lot_id.id,
                }
            ],
        )
        # ELiminar picking relacionado
        with Form(delivery_note) as form:
            form.stock_picking_ids.remove(picking.id)
            self.assertFalse(form.delivery_line_ids)

    def test_l10n_ec_delivery_note_unlink(self):
        """Cancelar y eliminar guia de remisión"""
        self.setup_edi_delivery_note()
        delivery_note = self._l10n_ec_create_delivery_note()
        delivery_note.action_confirm()
        with self.assertRaises(UserError):
            delivery_note.unlink()
        delivery_note.action_cancel()
        self.assertTrue(delivery_note.state, "cancel")
        delivery_note.action_set_draft()
        self.assertTrue(delivery_note.state, "draft")
        self.assertTrue(delivery_note.unlink())

    def test_l10n_ec_delivery_note_lines(self):
        """Reject incompatible UoMs and allow UoMs sharing a common reference."""
        delivery_note = self._l10n_ec_create_delivery_note()
        line = delivery_note.delivery_line_ids
        product_uom = line.product_id.uom_id
        incompatible_uom = (
            self.env["uom.uom"]
            .search([("relative_uom_id", "=", False)])
            .filtered(lambda u: not u._has_common_reference(product_uom))[:1]
        )
        self.assertTrue(
            incompatible_uom, "No unit of measure from another hierarchy found"
        )
        self.assertNotIn(incompatible_uom, line.allowed_uom_ids)
        with self.assertRaises(ValidationError):
            line.product_uom_id = incompatible_uom

        compatible_uom = (
            self.env["uom.uom"]
            .search([("id", "!=", product_uom.id)])
            .filtered(lambda u: u._has_common_reference(product_uom))[:1]
        )
        self.assertTrue(compatible_uom, "No compatible unit of measure found")
        self.assertIn(compatible_uom, line.allowed_uom_ids)
        line.product_uom_id = compatible_uom
        self.assertEqual(line.product_uom_id, compatible_uom)

    @patch_service_sri(validation_response=validation_sri_response_returned)
    def test_l10n_ec_delivery_note_fields_form_edi_document(self):
        """Test prueba mensajes al enviar el edi_documents"""
        self.setup_edi_delivery_note()
        # Cambiar identificación erronea de transportista
        self.partner_a.write(
            {
                "vat": "123456789",
                "l10n_ec_is_carrier": False,
                "l10n_ec_car_plate": "ABC1234",
            }
        )
        delivery_note = self._l10n_ec_create_delivery_note()
        delivery_note.delivery_carrier_id = self.partner_a
        delivery_note.action_confirm()
        self.assertEqual(delivery_note.state, "done")
        edi_doc = delivery_note._get_edi_document(self.edi_format)
        # The carrier vat is neither a 10-digit DNI nor a 13-digit RUC, but
        # its identification type still maps to an SRI tabla 6 code, so the
        # rendered XML validates against the GuiaRemision XSD instead of
        # failing with "Wrong XML File".
        xml_file = edi_doc._l10n_ec_render_xml_edi()
        self.assertTrue(edi_doc._l10n_ec_action_check_xsd(xml_file))
        # The SRI webservices are unreachable from the test environment, so the
        # transport is mocked with the very response the SRI returns when it
        # refuses a document: the messages it produces are what lands on the
        # edi document, not a log line anymore.
        delivery_note.action_process_edi_web_services()
        self.assertEqual(edi_doc.state, "to_send")
        # The XML validated (access key generated, attachment stored) and the
        # mocked SRI refused it: the error carries the SRI message, proving
        # the failure came from the SRI and not from the XSD check.
        self.assertTrue(edi_doc.l10n_ec_xml_access_key)
        self.assertTrue(edi_doc.attachment_id)
        self.assertIn("FECHA EMISIÓN EXTEMPORANEA", edi_doc.error)
        self.assertEqual(edi_doc.blocking_level, "error")
        self.assertTrue(delivery_note.edi_error_message)
        # Cambiar el transportista y reintentar el envio al SRI
        delivery_note.delivery_carrier_id = self.partner_carrier
        delivery_note.action_retry_edi_documents_error()
        self.assertTrue(edi_doc.l10n_ec_xml_access_key)
        self.assertIn("FECHA EMISIÓN EXTEMPORANEA", edi_doc.error)

    def test_l10n_ec_delivery_note_pre_printed(self):
        """No se generan documentos electrónicos con tipo de emisión
        diferente de electronico configurado en el journal"""
        self.setup_edi_delivery_note()
        self.journal_values["name"] = "Delivery Note Journal Pre Printed"
        self.journal_values["l10n_ec_emission_type"] = "pre_printed"
        self.journal_values["code"] = "GR1"
        new_journal = self.Journal.create(self.journal_values)
        delivery_note = self._l10n_ec_create_delivery_note()
        delivery_note.journal_id = new_journal.id
        delivery_note.action_confirm()
        self.assertEqual(delivery_note.state, "done")
        self.assertFalse(delivery_note.edi_document_ids)
        with self.assertRaises(UserError):
            self.env["ir.actions.report"]._render_qweb_pdf(
                "l10n_ec_delivery_note.report_delivery_note",
                delivery_note.ids,
            )

    @patch_service_sri
    def test_l10n_ec_cron_process_delivery_note_edi(self):
        """EDI cron processes pending to_send documents on done delivery notes."""

        def mock_l10n_ec_edi_send_xml_with_auth(edi_doc_instance, client_ws):
            return self._get_response_with_auth(edi_doc_instance)

        self.setup_edi_delivery_note()
        delivery_note = self._l10n_ec_create_delivery_note()
        delivery_note.delivery_carrier_id = self.partner_dni
        delivery_note.action_confirm()
        edi_doc = delivery_note._get_edi_document(self.edi_format)
        self.assertEqual(edi_doc.state, "to_send")
        with patch.object(
            AccountEdiDocument,
            "_l10n_ec_edi_send_xml_auth",
            mock_l10n_ec_edi_send_xml_with_auth,
        ):
            self.env["account.edi.document"]._cron_process_documents_web_services()
        self.assertEqual(edi_doc.state, "sent")
        self.assertTrue(edi_doc.l10n_ec_xml_access_key)

    @patch_service_sri
    def test_l10n_ec_delivery_note_sri(self):
        """Validar y enviar al SRI una guía de remisión con la configuración correcta"""
        self.setup_edi_delivery_note()
        delivery_note = self._l10n_ec_create_delivery_note()
        # Transportista con cédula
        delivery_note.delivery_carrier_id = self.partner_dni
        delivery_note.action_confirm()
        edi_doc = delivery_note._get_edi_document(self.edi_format)
        edi_doc._process_documents_web_services(with_commit=False)
        self.assertEqual(delivery_note.state, "done")
        self.assertTrue(edi_doc.l10n_ec_xml_access_key)
        try:
            delivery_note.action_sent_mail_electronic()
            delivery_note.l10n_ec_action_sent_mail_electronic()
            mail_sended = True
        except UserError as e:
            _logger.warning(e.name)
            mail_sended = False
        self.assertTrue(mail_sended)
        # TODO: validar que se autorice en el SRI con una firma válida
