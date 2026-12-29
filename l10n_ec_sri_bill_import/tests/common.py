import datetime
from unittest.mock import patch

from odoo.addons.l10n_ec_account_edi.tests.test_common import TestL10nECCommon

from ..models.sri_received_document import access_key_check_digit

#: Synthetic RUCs with a valid check digit, held by no demo or data partner.
ISSUER_VAT = "1790012344001"
OTHER_TAXPAYER_VAT = "1790054322001"
UNUSED_VAT = "0990012342001"
MODULE_PATH = "odoo.addons.l10n_ec_sri_bill_import.models.sri_received_document"
MODEL_PATH = (
    "odoo.addons.l10n_ec_sri_bill_import.models.sri_received_document"
    ".L10nEcSriReceivedDocument"
)


class SriBillImportCase(TestL10nECCommon):
    """A company able to import the documents of ``ISSUER_VAT``."""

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
