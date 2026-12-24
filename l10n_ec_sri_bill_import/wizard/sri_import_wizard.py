import base64
import csv
import datetime

from odoo import fields, models
from odoo.exceptions import UserError

from ..models.sri_received_document import is_valid_access_key


class L10nEcSriImportWizard(models.TransientModel):
    _name = "l10n_ec.sri.import.wizard"
    _description = "Import documents received from the SRI"

    mode = fields.Selection(
        [
            ("access_key", "One access key"),
            ("file", "Received documents TXT file"),
        ],
        default="access_key",
        required=True,
    )
    access_key = fields.Char()
    file = fields.Binary(string="TXT File")
    filename = fields.Char()

    def action_import(self):
        self.ensure_one()
        if self.mode == "access_key":
            return self._import_access_key()
        return self._load_file()

    def _import_access_key(self):
        Document = self.env["l10n_ec.sri.received.document"]
        access_key = "".join((self.access_key or "").split())
        problem = Document._access_key_problem(access_key)
        if problem:
            raise UserError(problem)
        document = Document._get_or_create(access_key)
        # No safety net here: with a single key, the reason of a failure must
        # show on screen instead of being stored on a list.
        move = document._import()
        if not move:
            raise UserError(document.message)
        return document.action_open_move()

    def _load_file(self):
        """List the rows of the TXT report without querying the SRI yet.

        Loading a file of hundreds of rows is therefore immediate; the SRI is
        queried later, only for what the user decides to import.
        """
        if not self.file:
            raise UserError(
                self.env._("Select the TXT file downloaded from the SRI portal.")
            )
        content = base64.b64decode(self.file)
        # The SRI report usually comes encoded as cp1252.
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1252", errors="replace")
        rows = {}
        for row in csv.DictReader(text.splitlines(), delimiter="\t"):
            access_key = (row.get("CLAVE_ACCESO") or "").strip()
            if is_valid_access_key(access_key):
                rows.setdefault(access_key, row)
        if not rows:
            raise UserError(
                self.env._(
                    "The file has no valid access keys. It must be the "
                    "'Comprobantes recibidos' TXT report of the SRI portal, "
                    "unmodified."
                )
            )
        company = self.env.company
        vat = (company.partner_id.vat or "").strip()
        others = sorted(
            {
                (row.get("IDENTIFICACION_RECEPTOR") or "").strip()
                for row in rows.values()
            }
            - {"", vat, vat[:10]}
        )
        if others:
            raise UserError(
                self.env._(
                    "This file holds documents issued to %(others)s, but the "
                    "active company is %(company)s (RUC %(vat)s). Switch to the "
                    "company of that RUC and load it again.",
                    others=", ".join(others),
                    company=company.display_name,
                    vat=vat or "-",
                )
            )
        Document = self.env["l10n_ec.sri.received.document"]
        documents = Document
        for access_key, row in rows.items():
            documents |= Document._get_or_create(
                access_key,
                {
                    "issuer_name": (row.get("RAZON_SOCIAL_EMISOR") or "").strip()
                    or False,
                    "issue_date": self._parse_date(row.get("FECHA_EMISION")),
                    "amount_total": self._parse_amount(row.get("IMPORTE_TOTAL")),
                },
            )
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Documents of the file"),
            "res_model": "l10n_ec.sri.received.document",
            "view_mode": "list,form",
            "domain": [("id", "in", documents.ids)],
        }

    @staticmethod
    def _parse_date(text):
        try:
            return datetime.datetime.strptime(
                (text or "").strip()[:10], "%d/%m/%Y"
            ).date()
        except ValueError:
            return False

    @staticmethod
    def _parse_amount(text):
        try:
            return float((text or "").strip() or 0.0)
        except ValueError:
            return 0.0
