"""Emit the ``reembolsos`` block and header totals on SRI 01 and 03 XML documents.

The values merge into ``_l10n_ec_get_info_invoice`` and
``_l10n_ec_get_info_liquidation``. Documents without reimbursement details
keep byte-identical XML output because the inherited templates only emit
when ``reembolsos`` is non-empty.

Placement follows the SRI XSD sequence: the four header totals sit inside
``infoFactura`` / ``infoLiquidacionCompra`` right after ``totalDescuento``,
and ``reembolsos`` sits right after ``detalles``.
"""

import re

from odoo import models
from odoo.exceptions import UserError

from odoo.addons.l10n_ec_account_edi.models.account_edi_document import (
    EDI_DATE_FORMAT,
)


class AccountEdiDocument(models.Model):
    _inherit = "account.edi.document"

    def _l10n_ec_get_info_invoice(self):
        values = super()._l10n_ec_get_info_invoice()
        values.update(self._l10n_ec_get_reimbursement_edi_values())
        return values

    def _l10n_ec_get_info_liquidation(self):
        values = super()._l10n_ec_get_info_liquidation()
        values.update(self._l10n_ec_get_reimbursement_edi_values())
        return values

    def _l10n_ec_get_reimbursement_edi_values(self):
        """Return the ``reembolsos`` payload and header totals for the move.

        Per SRI Ficha Técnica, when a sales invoice or purchase liquidation
        includes reimbursed vouchers:

        - Header ``codDocReembolso`` is ``'41'``.
        - Header ``totalComprobantesReembolso`` is the monetary total
          ``totalBaseImponibleReembolso + totalImpuestoReembolso``.
        - Each ``reembolsoDetalle`` carries its own ``document_type_id.code``
          and reads tax codes directly from ``tax_id``.
        """
        self.ensure_one()
        details = self.move_id.reimbursement_ids
        values = {
            "reembolsos": [],
            "codDocReembolso": False,
            "totalComprobantesReembolso": self._l10n_ec_number_format(0.0),
            "totalBaseImponibleReembolso": self._l10n_ec_number_format(0.0),
            "totalImpuestoReembolso": self._l10n_ec_number_format(0.0),
        }
        if not details:
            return values
        reembolsos = [
            self._l10n_ec_reimbursement_edi_line(detail, index)
            for index, detail in enumerate(details, start=1)
        ]
        currency = self.move_id.currency_id or self.env.company.currency_id
        total_base = currency.round(
            sum(
                detail.taxed_base + detail.no_tax_base + detail.exempt_base
                for detail in details
            )
        )
        total_tax = currency.round(sum(detail.iva_amount for detail in details))
        total_comprobantes = currency.round(total_base + total_tax)
        values.update(
            {
                "reembolsos": reembolsos,
                "codDocReembolso": "41",
                "totalComprobantesReembolso": self._l10n_ec_number_format(
                    total_comprobantes
                ),
                "totalBaseImponibleReembolso": self._l10n_ec_number_format(total_base),
                "totalImpuestoReembolso": self._l10n_ec_number_format(total_tax),
            }
        )
        return values

    def _l10n_ec_reimbursement_edi_line(self, detail, index):
        """Return one ``reembolsoDetalle`` payload in SRI XSD element order."""
        establishment, point, sequential = detail._l10n_ec_split_sri_number()
        doc_code = (detail.document_type_id.code or "").strip()
        if not re.fullmatch(r"\d{2,3}", doc_code):
            raise UserError(
                self.env._(
                    "Reimbursement entry %(index)s on %(move)s has invalid "
                    "document type code '%(code)s'.",
                    index=index,
                    move=detail.move_id.display_name,
                    code=doc_code,
                )
            )
        partner = detail.partner_id.commercial_partner_id
        return {
            "tipoIdentificacionProveedorReembolso": (
                detail._l10n_ec_get_supplier_identification_type()
            ),
            "identificacionProveedorReembolso": partner.vat,
            "tipoProveedorReembolso": detail._l10n_ec_get_supplier_type(),
            "codDocReembolso": doc_code,
            "estabDocReembolso": establishment,
            "ptoEmiDocReembolso": point,
            "secuencialDocReembolso": sequential,
            "fechaEmisionDocReembolso": detail.issue_date.strftime(EDI_DATE_FORMAT),
            "numeroautorizacionDocReemb": (detail.auth_number or "").strip(),
            "impuestos": self._l10n_ec_reimbursement_edi_taxes(detail, index),
        }

    def _l10n_ec_reimbursement_edi_taxes(self, detail, index):
        """Return the ``detalleImpuesto`` rows for one reimbursed voucher."""
        taxes = []
        if detail.taxed_base:
            tax = detail.tax_id
            tax_code = tax.tax_group_id.l10n_ec_xml_fe_code
            percent_code = tax.l10n_ec_xml_fe_code
            if not tax_code or not percent_code:
                raise UserError(
                    self.env._(
                        "Tax %(tax)s on reimbursement entry %(index)s of "
                        "%(move)s is missing its Ecuadorian electronic tax "
                        "code (l10n_ec_xml_fe_code).",
                        tax=tax.display_name,
                        index=index,
                        move=detail.move_id.display_name,
                    )
                )
            taxes.append(
                {
                    "codigo": tax_code,
                    "codigoPorcentaje": percent_code,
                    "tarifa": self._l10n_ec_number_format(tax.amount),
                    "baseImponible": self._l10n_ec_number_format(detail.taxed_base),
                    "valor": self._l10n_ec_number_format(detail.iva_amount),
                }
            )
        if detail.no_tax_base:
            taxes.append(
                {
                    "codigo": "2",
                    "codigoPorcentaje": "6",
                    "tarifa": self._l10n_ec_number_format(0.0),
                    "baseImponible": self._l10n_ec_number_format(detail.no_tax_base),
                    "valor": self._l10n_ec_number_format(0.0),
                }
            )
        if detail.exempt_base:
            taxes.append(
                {
                    "codigo": "2",
                    "codigoPorcentaje": "7",
                    "tarifa": self._l10n_ec_number_format(0.0),
                    "baseImponible": self._l10n_ec_number_format(detail.exempt_base),
                    "valor": self._l10n_ec_number_format(0.0),
                }
            )
        return taxes
