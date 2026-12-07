from odoo import api, models
from odoo.exceptions import UserError


class ReportDeliveryNote(models.AbstractModel):
    _name = "report.l10n_ec_delivery_note.report_delivery_note"
    _description = "Delivery Note Report"

    @api.model
    def _get_report_values(self, docids, data=None):
        docs = self.env["l10n_ec.delivery.note"].browse(docids)
        non_edi_docs = docs.filtered(lambda d: not d.edi_document_ids)
        if non_edi_docs:
            raise UserError(
                self.env._(
                    "Pre-printed delivery note PDF report is not implemented yet "
                    "(%(notes)s).",
                    notes=", ".join(non_edi_docs.mapped("display_name")),
                )
            )
        return {
            "doc_ids": docids,
            "doc_model": "l10n_ec.delivery.note",
            "docs": docs,
            "data": data,
        }
