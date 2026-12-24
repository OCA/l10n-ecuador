"""Received electronic documents: from the SRI to a draft vendor bill.

Every document follows the same path:

    access key -> SRI authorization web service -> XML -> draft vendor bill

The access key is either typed by the user or read from a row of the SRI
"received documents" TXT report. The authorized XML is the only source of
values: the TXT report only provides what is needed to list the row before the
SRI is queried.

The bill is left in draft. What the XML does not state -- the expense account,
the product when the vendor's code is not registered, the tax support -- is
completed by whoever reviews it.
"""

import datetime
import logging
import re
import time

import requests
from lxml import etree
from markupsafe import Markup
from zeep.exceptions import Error as ZeepError
from zeep.helpers import serialize_object

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import float_compare, float_round

_logger = logging.getLogger(__name__)

ACCESS_KEY_LENGTH = 49

#: ``codDoc`` of the access key (positions 9 and 10).
DOCUMENT_TYPES = [
    ("01", "Invoice"),
    ("03", "Purchase liquidation"),
    ("04", "Credit note"),
    ("05", "Debit note"),
    ("06", "Waybill"),
    ("07", "Withholding"),
]

#: What this module turns into an accounting document, and into which one.
MOVE_TYPE_BY_DOCUMENT_TYPE = {"01": "in_invoice", "04": "in_refund"}
ROOT_TAG_BY_DOCUMENT_TYPE = {"01": "factura", "04": "notaCredito"}

#: Position 24 of the access key: the environment the document was issued in.
TEST_ENVIRONMENT = "1"

#: ``codigo`` of a tax in the XML.
TAX_VAT, TAX_ICE, TAX_IRBPNR = "2", "3", "5"

#: VAT ``codigoPorcentaje`` values that are a condition rather than a rate.
VAT_TYPE_WITHOUT_RATE = {"0": "zero_vat", "6": "not_charged_vat", "7": "exempt_vat"}
#: Fallback for an XML that carries no ``tarifa``.
VAT_TYPE_BY_CODE = {
    "2": "vat12",
    "3": "vat14",
    "4": "vat15",
    "5": "vat05",
    "8": "vat08",
    "10": "vat13",
}

#: The tax support inside the name of a purchase tax of the localization:
#: "IVA 15% (510, 01 Créd)" or "VAT 15% 510 01". Taxes carry no tax support
#: field, so the name is the only place where it is stated.
TAX_SUPPORT_IN_NAME = re.compile(r"\b5\d\d,?\s+(\d{2})\b")

MAX_XML_BYTES = 5 * 1024 * 1024
SRI_ATTEMPTS = 3
#: How many documents are imported while the user waits; the rest is queued.
INTERACTIVE_LIMIT = 10
CRON_LIMIT = 20


def access_key_check_digit(first_48_digits):
    """Modulo 11 check digit of an access key, over its first 48 digits."""
    total = 0
    factor = 2
    for digit in reversed(first_48_digits):
        total += int(digit) * factor
        factor = 2 if factor == 7 else factor + 1
    result = 11 - total % 11
    return {11: 0, 10: 1}.get(result, result)


def is_valid_access_key(access_key):
    """Whether ``access_key`` is 49 digits with a matching check digit."""
    return bool(
        access_key
        and access_key.isdigit()
        and len(access_key) == ACCESS_KEY_LENGTH
        and access_key_check_digit(access_key[:48]) == int(access_key[48])
    )


def _text(node, path):
    return (node.findtext(path) or "").strip() if node is not None else ""


def _number(node, path):
    try:
        return float(_text(node, path) or 0.0)
    except ValueError:
        return 0.0


class L10nEcSriReceivedDocument(models.Model):
    _name = "l10n_ec.sri.received.document"
    _description = "Electronic document received from the SRI"
    _order = "issue_date desc, id desc"
    _rec_name = "document_number"

    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    access_key = fields.Char(required=True, size=ACCESS_KEY_LENGTH, index=True)
    document_type = fields.Selection(
        DOCUMENT_TYPES, compute="_compute_from_access_key", store=True
    )
    issuer_vat = fields.Char(
        string="Issuer RUC", compute="_compute_from_access_key", store=True
    )
    document_number = fields.Char(compute="_compute_from_access_key", store=True)
    issuer_name = fields.Char(string="Issuer")
    issue_date = fields.Date()
    authorization_date = fields.Datetime()
    amount_total = fields.Monetary(string="Total")
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("queued", "Queued"),
            ("imported", "Imported"),
            ("existing", "Already in Odoo"),
            ("error", "Error"),
            ("unsupported", "Not imported"),
        ],
        default="pending",
        required=True,
        copy=False,
    )
    message = fields.Text(readonly=True, copy=False)
    move_id = fields.Many2one(
        "account.move", string="Accounting Document", readonly=True, copy=False
    )
    attempts = fields.Integer(readonly=True, copy=False)

    _access_key_uniq = models.Constraint(
        "UNIQUE(company_id, access_key)",
        "That document is already listed for this company.",
    )

    @api.depends("access_key")
    def _compute_from_access_key(self):
        document_types = dict(DOCUMENT_TYPES)
        for document in self:
            access_key = document.access_key or ""
            if len(access_key) != ACCESS_KEY_LENGTH or not access_key.isdigit():
                document.document_type = False
                document.issuer_vat = False
                document.document_number = False
                continue
            code = access_key[8:10]
            document.document_type = code if code in document_types else False
            document.issuer_vat = access_key[10:23]
            document.document_number = (
                f"{access_key[24:27]}-{access_key[27:30]}-{access_key[30:39]}"
            )

    @api.constrains("access_key")
    def _check_access_key(self):
        for document in self:
            problem = self._access_key_problem(document.access_key)
            if problem:
                raise UserError(
                    self.env._(
                        "%(access_key)s: %(problem)s",
                        access_key=document.access_key,
                        problem=problem,
                    )
                )

    @api.model
    def _access_key_problem(self, access_key):
        """Why ``access_key`` is not an access key, or ``False`` when it is."""
        if (
            not access_key
            or not access_key.isdigit()
            or len(access_key) != ACCESS_KEY_LENGTH
        ):
            return self.env._("The access key must be exactly 49 digits long.")
        if not is_valid_access_key(access_key):
            return self.env._(
                "The check digit of the access key does not match: make sure it "
                "was copied correctly."
            )
        return False

    @api.model
    def _get_or_create(self, access_key, values=None):
        """The record of ``access_key`` in the active company, created if
        missing."""
        document = self.search(
            [
                ("company_id", "=", self.env.company.id),
                ("access_key", "=", access_key),
            ],
            limit=1,
        )
        if document:
            return document
        return self.create(dict(values or {}, access_key=access_key))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_import(self):
        """Import the selection; whatever exceeds the limit is queued."""
        to_import = self.filtered(
            lambda document: document.state in ("pending", "error", "queued")
        )
        now, later = to_import[:INTERACTIVE_LIMIT], to_import[INTERACTIVE_LIMIT:]
        later.write({"state": "queued", "message": False})
        for document in now:
            document._import_and_record_failure()
        if len(self) == 1 and self.move_id:
            return self.action_open_move()
        if later:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "type": "info",
                    "sticky": False,
                    "message": self.env._(
                        "%(done)s documents were imported. The remaining "
                        "%(queued)s were queued and are imported in the "
                        "background.",
                        done=len(now),
                        queued=len(later),
                    ),
                    "next": {"type": "ir.actions.client", "tag": "soft_reload"},
                },
            }
        return True

    def action_reset_to_pending(self):
        self.filtered(lambda document: document.state in ("error", "queued")).write(
            {"state": "pending", "message": False}
        )
        return True

    def action_open_move(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "res_id": self.move_id.id,
            "view_mode": "form",
        }

    @api.model
    def _cron_import_queued(self, limit=CRON_LIMIT):
        queued = self.search([("state", "=", "queued")], order="id", limit=limit)
        for document in queued:
            document.with_company(document.company_id)._import_and_record_failure()
            # Each document stands alone: what is already imported must survive
            # the failure of the next one, or the SRI going silent.
            self.env.cr.commit()  # pylint: disable=invalid-commit

    # ------------------------------------------------------------------
    # Import
    # ------------------------------------------------------------------

    def _import_and_record_failure(self):
        """Import one document and store the reason on the row when it fails.

        For batch imports: one document failing neither stops the others nor
        rolls back the ones already imported.
        """
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                self._import()
        except UserError as error:
            self.write(
                {
                    "state": "error",
                    "message": str(error.args[0]) if error.args else str(error),
                    "attempts": self.attempts + 1,
                }
            )
        except Exception as error:  # pylint: disable=broad-except
            # A document carrying data nobody foresaw must not take the batch
            # down: it is flagged, and the full traceback goes to the log.
            _logger.exception("SRI: error importing access key %s", self.access_key)
            self.write(
                {
                    "state": "error",
                    "message": self.env._("Unexpected error: %(error)s", error=error),
                    "attempts": self.attempts + 1,
                }
            )

    def _import(self):
        """Create the accounting document of this record. Raises ``UserError``."""
        self.ensure_one()
        if self.document_type not in MOVE_TYPE_BY_DOCUMENT_TYPE:
            self.write(
                {
                    "state": "unsupported",
                    "message": self.env._(
                        "Only invoices and credit notes are imported."
                    ),
                }
            )
            return self.env["account.move"]
        existing = self._existing_move()
        if existing:
            self.write({"state": "existing", "move_id": existing.id, "message": False})
            return existing
        authorization = self._query_sri()
        root = self._parse_xml(authorization.get("comprobante"))
        move = self._create_move(root, authorization)
        self.write({"state": "imported", "move_id": move.id, "message": False})
        return move

    def _existing_move(self):
        return self.env["account.move"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("move_type", "in", ("in_invoice", "in_refund")),
                ("state", "!=", "cancel"),
                ("l10n_ec_electronic_authorization", "=", self.access_key),
            ],
            limit=1,
        )

    # ------------------------------------------------------------------
    # SRI query
    # ------------------------------------------------------------------

    def _query_sri(self):
        """The authorization of the document, as the SRI returns it.

        :return: dict with ``numeroAutorizacion``, ``fechaAutorizacion`` and
            ``comprobante`` (the XML).
        """
        self.ensure_one()
        environment = (
            "test" if self.access_key[23] == TEST_ENVIRONMENT else "production"
        )
        edi_format = self.env["account.edi.format"]
        last_error = self.env._("the service did not answer")
        response = None
        for attempt in range(SRI_ATTEMPTS):
            if attempt:
                time.sleep(2 * attempt)
            client = edi_format._l10n_ec_get_edi_ws_client(environment, "authorization")
            if client is None:
                continue
            try:
                response = client.service.autorizacionComprobante(
                    claveAccesoComprobante=self.access_key
                )
                break
            except (requests.RequestException, ZeepError, OSError) as error:
                last_error = str(error)
                _logger.info(
                    "SRI: attempt %s/%s failed for access key %s: %s",
                    attempt + 1,
                    SRI_ATTEMPTS,
                    self.access_key,
                    error,
                )
        if response is None:
            raise UserError(
                self.env._(
                    "The SRI could not be queried after %(attempts)s attempts "
                    "(%(error)s). Try again in a few minutes.",
                    attempts=SRI_ATTEMPTS,
                    error=last_error[:200],
                )
            )
        data = serialize_object(response, dict) or {}
        authorizations = (data.get("autorizaciones") or {}).get("autorizacion") or []
        if not isinstance(authorizations, list):
            authorizations = [authorizations]
        # The SRI sometimes returns several authorizations for one key, some
        # rejected and one authorized: the authorized one is the document.
        for authorization in authorizations:
            if authorization.get("estado") == "AUTORIZADO":
                return authorization
        if not authorizations:
            raise UserError(self.env._("The SRI has no document with that access key."))
        states = ", ".join(sorted({a.get("estado") or "?" for a in authorizations}))
        raise UserError(
            self.env._(
                "The SRI does not hold that document as authorized "
                "(state: %(states)s).",
                states=states,
            )
        )

    def _parse_xml(self, xml_content):
        self.ensure_one()
        if not xml_content:
            raise UserError(
                self.env._("The SRI returned the authorization without the document.")
            )
        content = (
            xml_content.encode("utf-8") if isinstance(xml_content, str) else xml_content
        )
        if len(content) > MAX_XML_BYTES:
            raise UserError(
                self.env._("The XML of the document is too large to be imported.")
            )
        parser = etree.XMLParser(
            resolve_entities=False, no_network=True, huge_tree=False
        )
        try:
            root = etree.fromstring(content, parser=parser)
        except etree.XMLSyntaxError as error:
            raise UserError(
                self.env._(
                    "The XML of the document could not be read: %(error)s",
                    error=error,
                )
            ) from error
        expected = ROOT_TAG_BY_DOCUMENT_TYPE[self.document_type]
        if root.tag != expected:
            raise UserError(
                self.env._(
                    "An XML of type '%(expected)s' was expected and the SRI "
                    "returned '%(received)s'.",
                    expected=expected,
                    received=root.tag,
                )
            )
        return root

    # ------------------------------------------------------------------
    # From the XML to the accounting document
    # ------------------------------------------------------------------

    def _create_move(self, root, authorization):
        self.ensure_one()
        company = self.company_id
        tax_info = root.find("infoTributaria")
        is_invoice = self.document_type == "01"
        info = root.find("infoFactura" if is_invoice else "infoNotaCredito")
        if tax_info is None or info is None:
            raise UserError(self.env._("The XML of the document is incomplete."))

        self._check_buyer(_text(info, "identificacionComprador"))
        partner = self._get_or_create_partner(tax_info)
        warnings = []
        # The default tax support of the vendor, a field ``l10n_ec_withhold``
        # adds when it is installed. On screen an ``onchange`` of that module
        # sets it on the bill; it does not run when creating from code, and a
        # bill without tax support cannot be posted.
        tax_support = (
            "l10n_ec_tax_support" in partner._fields and partner.l10n_ec_tax_support
        ) or False
        lines = [
            Command.create(self._prepare_line(detail, partner, tax_support, warnings))
            for detail in root.findall("detalles/detalle")
        ]
        if not lines:
            raise UserError(self.env._("The document has no detail lines."))

        authorization_number = (
            authorization.get("numeroAutorizacion") or self.access_key
        )
        issue_date = self._parse_date(_text(info, "fechaEmision"))
        values = {
            "move_type": MOVE_TYPE_BY_DOCUMENT_TYPE[self.document_type],
            "company_id": company.id,
            "journal_id": self._get_purchase_journal().id,
            "partner_id": partner.id,
            "invoice_date": issue_date,
            "l10n_latam_document_type_id": self._get_latam_document_type().id,
            "l10n_latam_document_number": "-".join(
                (
                    _text(tax_info, "estab"),
                    _text(tax_info, "ptoEmi"),
                    _text(tax_info, "secuencial"),
                )
            ),
            "l10n_ec_electronic_authorization": authorization_number,
            "invoice_line_ids": lines,
        }
        if tax_support:
            values["l10n_ec_tax_support"] = tax_support
        payment_method = self._get_sri_payment(info)
        if payment_method:
            values["l10n_ec_sri_payment_id"] = payment_method.id
        if not is_invoice:
            values.update(self._prepare_credit_note_values(info, partner, warnings))

        move = self.env["account.move"].with_company(company).create(values)

        xml_total = _number(info, "importeTotal" if is_invoice else "valorModificacion")
        if float_compare(move.amount_total, xml_total, precision_digits=2):
            warnings.append(
                self.env._(
                    "The computed total (%(computed).2f) does not match the total "
                    "of the document (%(document).2f). Review taxes and discounts "
                    "before posting.",
                    computed=move.amount_total,
                    document=xml_total,
                )
            )
        self._log_import(move, root, warnings)
        self.write(
            {
                "issuer_name": partner.name,
                "issue_date": issue_date,
                "authorization_date": self._authorization_datetime(authorization),
                "amount_total": xml_total,
            }
        )
        return move

    def _check_buyer(self, identification):
        """The document must have been issued to this company.

        Importing another taxpayer's invoice would book it in an accounting
        and an ATS that are not its own.
        """
        vat = (self.company_id.partner_id.vat or "").strip()
        if not vat:
            raise UserError(
                self.env._(
                    "Company %(company)s has no RUC configured.",
                    company=self.company_id.display_name,
                )
            )
        # A document issued to the owner's identity card is valid for the RUC
        # of a natural person, which is the card number followed by 001.
        if identification == vat or (
            len(identification) == 10 and vat.startswith(identification)
        ):
            return
        raise UserError(
            self.env._(
                "The document was issued to identification %(identification)s "
                "and the active company is %(company)s (RUC %(vat)s). Switch to "
                "the matching company.",
                identification=identification or "-",
                company=self.company_id.display_name,
                vat=vat,
            )
        )

    def _get_or_create_partner(self, tax_info):
        """The vendor holding the issuer's RUC, created when missing.

        A contact of another company is never used. A contact without company
        belongs to every company, so it is used when this company has none of
        its own. Whether a new vendor is created for this company or shared is
        the company's ``l10n_ec_sri_import_company_partners`` setting.
        """
        vat = _text(tax_info, "ruc")
        Partner = self.env["res.partner"]
        partner = Partner.search(
            [
                ("vat", "=", vat),
                ("parent_id", "=", False),
                ("company_id", "in", (self.company_id.id, False)),
            ],
            # The company's own first: ascending order puts empty values last.
            order="company_id, id",
            limit=1,
        )
        if partner:
            return partner
        return Partner.create(self._prepare_partner_values(tax_info))

    def _prepare_partner_values(self, tax_info):
        vat = _text(tax_info, "ruc")
        company = self.company_id
        return {
            "name": _text(tax_info, "razonSocial") or vat,
            "vat": vat,
            "is_company": True,
            "company_id": (
                company.id if company.l10n_ec_sri_import_company_partners else False
            ),
            "country_id": self.env.ref("base.ec").id,
            "l10n_latam_identification_type_id": self.env.ref("l10n_ec.ec_ruc").id,
            "street": _text(tax_info, "dirMatriz") or False,
        }

    def _get_purchase_journal(self):
        Journal = self.env["account.journal"]
        journal = Journal.search(
            [
                *Journal._check_company_domain(self.company_id),
                ("type", "=", "purchase"),
                ("l10n_latam_use_documents", "=", True),
            ],
            limit=1,
        )
        if not journal:
            raise UserError(
                self.env._(
                    "Company %(company)s has no purchase journal using documents.",
                    company=self.company_id.display_name,
                )
            )
        return journal

    def _get_latam_document_type(self):
        document_type = self.env["l10n_latam.document.type"].search(
            [("country_id.code", "=", "EC"), ("code", "=", self.document_type)],
            limit=1,
        )
        if not document_type:
            raise UserError(
                self.env._(
                    "Document type %(code)s does not exist in Odoo.",
                    code=self.document_type,
                )
            )
        return document_type

    def _get_sri_payment(self, info):
        code = _text(info, "pagos/pago/formaPago")
        Payment = self.env["l10n_ec.sri.payment"]
        return Payment.search([("code", "=", code)], limit=1) if code else Payment

    def _prepare_credit_note_values(self, info, partner, warnings):
        values = {"l10n_ec_reason": _text(info, "motivo")[:300] or False}
        number = _text(info, "numDocModificado")
        # ``l10n_latam_document_number`` is not stored: the number lives at the
        # end of ``name``, after the prefix of the document type.
        original = number and self.env["account.move"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("move_type", "=", "in_invoice"),
                ("state", "!=", "cancel"),
                ("commercial_partner_id", "=", partner.id),
                ("name", "=like", "% " + number),
            ],
            limit=1,
        )
        if original:
            values["reversed_entry_id"] = original.id
        else:
            values["l10n_ec_legacy_document_number"] = number or False
            values["l10n_ec_legacy_document_date"] = self._parse_date(
                _text(info, "fechaEmisionDocSustento"), required=False
            )
            warnings.append(
                self.env._(
                    "The invoice %(number)s modified by this credit note is not "
                    "in Odoo: it was recorded as an external document.",
                    number=number or "-",
                )
            )
        return values

    def _prepare_line(self, detail, partner, tax_support, warnings):
        quantity = _number(detail, "cantidad")
        price_unit = _number(detail, "precioUnitario")
        discount = _number(detail, "descuento")
        gross = quantity * price_unit
        description = _text(detail, "descripcion")
        # An invoice uses ``codigoPrincipal`` and ``codigoAuxiliar``; a credit
        # note, ``codigoInterno`` and ``codigoAdicional``.
        codes = [
            code
            for code in (
                _text(detail, "codigoPrincipal"),
                _text(detail, "codigoAuxiliar"),
                _text(detail, "codigoInterno"),
                _text(detail, "codigoAdicional"),
            )
            if code
        ]
        taxes = self._get_taxes(detail, description, tax_support, warnings)
        values = {
            "name": description or (codes[0] if codes else "/"),
            "quantity": quantity,
            "price_unit": price_unit,
            "discount": (
                float_round(discount / gross * 100, precision_digits=2)
                if gross and discount
                else 0.0
            ),
            "tax_ids": [Command.set(taxes.ids)],
            # Kept on the line: once a product is chosen and the bill posted,
            # the vendor's code is registered on that product.
            "l10n_ec_vendor_product_code": codes[0] if codes else False,
            # Choosing the product afterwards must not replace the price and
            # the taxes of the document with the ones of the product.
            "is_imported": True,
        }
        product = self._get_product(partner, codes)
        if product:
            values["product_id"] = product.id
        values.update(self._get_lot_values(detail, partner, description, warnings))
        return values

    def _get_lot_values(self, detail, partner, description, warnings):
        """The lot and expiration date the vendor states for the line.

        They are kept on the line whatever its product is: the product is
        often chosen later, and only one tracked by lots uses them.
        """
        if self.document_type != "01":
            return {}
        details = [
            (node.get("nombre"), node.get("valor"))
            for node in detail.findall("detallesAdicionales/detAdicional")
        ]
        lots = self.env["l10n_ec.sri.lot.rule"].sudo()._read_lots(details, partner)
        if len(lots) > 1:
            warnings.append(
                self.env._(
                    "Line '%(line)s' arrived in several lots (%(lots)s): the "
                    "lot was not set. Split the line or correct the receipt.",
                    line=description[:60],
                    lots=", ".join(lot for lot, _expiration in lots),
                )
            )
            return {}
        if not lots:
            return {}
        lot, expiration = lots[0]
        return {
            "l10n_ec_lot_name": lot,
            "l10n_ec_lot_expiration_date": expiration,
        }

    def _get_product(self, partner, codes):
        """The product the vendor identifies with one of ``codes``.

        Only through the vendor code registered on the product: comparing the
        issuer's code with the company's internal reference would be a
        coincidence, not an identification.
        """
        if not codes:
            return self.env["product.product"]
        supplier_info = self.env["product.supplierinfo"].search(
            [
                ("partner_id", "=", partner.id),
                ("product_code", "in", codes),
                ("company_id", "in", (False, self.company_id.id)),
            ],
            limit=1,
        )
        return (
            supplier_info.product_id or supplier_info.product_tmpl_id.product_variant_id
        )

    def _get_taxes(self, detail, description, tax_support, warnings):
        taxes = self.env["account.tax"]
        for tax_node in detail.findall("impuestos/impuesto"):
            code = _text(tax_node, "codigo")
            percentage_code = _text(tax_node, "codigoPorcentaje")
            tax_type = False
            if code == TAX_VAT:
                tax_type = VAT_TYPE_WITHOUT_RATE.get(percentage_code)
                if not tax_type:
                    try:
                        rate = int(float(_text(tax_node, "tarifa")))
                        tax_type = f"vat{rate:02d}"
                    except ValueError:
                        tax_type = VAT_TYPE_BY_CODE.get(percentage_code)
            found = (
                self._get_purchase_tax(tax_type, tax_support, warnings)
                if tax_type
                else self.env["account.tax"]
            )
            if found:
                taxes |= found
                continue
            amount = _number(tax_node, "valor")
            if amount or code == TAX_VAT:
                tax_name = {TAX_ICE: "ICE", TAX_IRBPNR: "IRBPNR"}.get(
                    code, self.env._("VAT (code %(code)s)", code=percentage_code)
                )
                warnings.append(
                    self.env._(
                        "Line '%(line)s': tax %(tax)s for %(amount).2f was not "
                        "set; add it manually.",
                        line=description[:60],
                        tax=tax_name,
                        amount=amount,
                    )
                )
        return taxes

    def _get_purchase_tax(self, tax_type, tax_support, warnings):
        """The purchase tax of group ``tax_type`` matching ``tax_support``.

        The localization ships several taxes per rate, one per tax support,
        told apart only by their name. With the vendor's tax support, the one
        naming it is picked; without it, or when none names it, the first tax
        of the group is used and a warning tells the reviewer to check it.
        """
        Tax = self.env["account.tax"]
        candidates = Tax.search(
            [
                *Tax._check_company_domain(self.company_id),
                ("type_tax_use", "=", "purchase"),
                ("tax_group_id.l10n_ec_type", "=", tax_type),
            ],
            order="sequence, id",
        )
        if not tax_support or not candidates:
            return candidates[:1]
        in_english = candidates.with_context(lang="en_US")
        for tax, source_tax in zip(candidates, in_english, strict=True):
            for name in (tax.name, source_tax.name):
                match = TAX_SUPPORT_IN_NAME.search(name or "")
                if match and match.group(1) == tax_support:
                    return tax
        warning = self.env._(
            "There is no '%(group)s' tax for the vendor's tax support "
            "%(support)s: '%(tax)s' was used. Check that it is the right one.",
            group=candidates[0].tax_group_id.name,
            support=tax_support,
            tax=candidates[0].name,
        )
        if warning not in warnings:
            warnings.append(warning)
        return candidates[:1]

    def _log_import(self, move, root, warnings):
        """Attach the XML and post a note with the origin and what to review."""
        self.env["ir.attachment"].create(
            {
                "name": f"{self.access_key}.xml",
                "raw": etree.tostring(root, encoding="UTF-8", xml_declaration=True),
                "mimetype": "application/xml",
                "res_model": "account.move",
                "res_id": move.id,
            }
        )
        lines = move.invoice_line_ids
        without_product = len(lines.filtered(lambda line: not line.product_id))
        if without_product:
            warnings.append(
                self.env._(
                    "%(missing)s of %(total)s lines have no product: the vendor "
                    "does not have those codes registered.",
                    missing=without_product,
                    total=len(lines),
                )
            )
        additional_info = [
            (field.get("nombre") or "", (field.text or "").strip())
            for field in root.findall("infoAdicional/campoAdicional")
        ]
        body = Markup("<p>%s</p>") % self.env._(
            "Imported from the SRI with access key %(access_key)s.",
            access_key=self.access_key,
        )
        if warnings:
            body += Markup("<p><b>%s</b></p><ul>%s</ul>") % (
                self.env._("To review before posting:"),
                Markup("").join(
                    Markup("<li>%s</li>") % warning for warning in warnings
                ),
            )
        if additional_info:
            body += Markup("<p><b>%s</b></p><ul>%s</ul>") % (
                self.env._("Additional information of the document:"),
                Markup("").join(
                    Markup("<li>%s: %s</li>") % pair for pair in additional_info
                ),
            )
        move.message_post(body=body)

    @api.model
    def _parse_date(self, text, required=True):
        try:
            return datetime.datetime.strptime(text, "%d/%m/%Y").date()
        except ValueError as error:
            if not required:
                return False
            raise UserError(
                self.env._(
                    "Unreadable issue date in the document: '%(date)s'.", date=text
                )
            ) from error

    @api.model
    def _authorization_datetime(self, authorization):
        value = authorization.get("fechaAutorizacion")
        if not isinstance(value, datetime.datetime):
            return False
        if value.tzinfo:
            value = value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return value
