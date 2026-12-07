"""Wizard to import supplier facturas (01) and customer withholdings (07).

Supports two input modes feeding one parser: uploading an SRI XML file or
entering a 49-digit access key to fetch the authorized XML from the SRI
``autorizacionComprobante`` service. When both are provided, the uploaded file
takes precedence.

- Supplier ``factura`` (01): resolves or creates the supplier by RUC, maps each
  detail line to the company purchase VAT tax matching its exact rate and SRI
  ``codigoPorcentaje``, and creates a draft vendor bill (``in_invoice``) for
  tax/sustento review before posting.
- Customer ``comprobanteRetencion`` (07): matches every ``docSustento`` against
  posted customer invoices (``out_invoice``) by SRI document number and
  customer RUC, validates via ``l10n_ec.wizard.create.sale.withhold``, and logs
  a chatter warning if XML ``valorRetenido`` diverges from ``base * rate``.

Invalid XMLs, unsupported document types, missing identifiers, non-USD
currencies, invalid calendar dates, unknown tax rates, ICE/IRBPNR-only lines,
reembolsos, unmatched sustentos, and duplicates raise ``UserError`` or
``ValidationError`` before persisting documents.
"""

import base64
import re
from datetime import datetime

from zeep.helpers import serialize_object

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.translate import LazyGettext

from ..models.sri_xml import parse_sri_xml

#: SRI access keys are always 49 digits; anything else is refused as typed.
L10N_EC_XML_ACCESS_KEY_LENGTH = 49

#: Tolerance for comparing XML valorRetenido against currency-rounded base * rate.
L10N_EC_WITHHOLD_TOLERANCE = 0.02

#: Chart-template XML IDs for standard Ecuadorian purchase VAT taxes by SRI code.
L10N_EC_PURCHASE_VAT_XMLIDS = {
    "4": "tax_vat_15_510_sup_01",
    "2": "tax_vat_510_sup_01",
    "5": "tax_vat_05_510_sup_01",
    "8": "tax_vat_510_08_sup_01",
    "0": "tax_vat_517_sup_02",
    "6": "tax_vat_541_sup_02",
    "7": "tax_vat_542_sup_02",
}


class L10nEcXmlImport(models.TransientModel):
    _name = "l10n.ec.xml.import"
    _description = "Import SRI XML (supplier factura or customer retencion)"
    _check_company_auto = True

    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Purchase Journal",
        required=True,
        check_company=True,
        default=lambda self: self._default_l10n_ec_xml_journal(),
        domain=(
            "[('type', '=', 'purchase'), "
            "('l10n_ec_is_purchase_liquidation', '=', False)]"
        ),
    )
    expense_account_id = fields.Many2one(
        "account.account",
        string="Expense Account",
        required=True,
        check_company=True,
        default=lambda self: self._default_l10n_ec_xml_expense_account(),
        domain="[('account_type', '=', 'expense')]",
    )
    xml_file = fields.Binary(string="SRI XML file")
    xml_filename = fields.Char(string="XML filename")
    access_key = fields.Char(string="Access key (clave de acceso)", size=49)

    @api.model
    def _default_l10n_ec_xml_journal(self, company=None):
        company = company or self.env.company
        return self.env["account.journal"].search(
            [
                ("type", "=", "purchase"),
                ("company_id", "=", company.id),
                ("l10n_ec_is_purchase_liquidation", "=", False),
            ],
            limit=1,
        )

    @api.model
    def _default_l10n_ec_xml_expense_account(self, company=None):
        company = company or self.env.company
        return self.env["account.account"].search(
            [
                ("company_ids", "in", company.id),
                ("account_type", "=", "expense"),
            ],
            limit=1,
        )

    @api.onchange("company_id")
    def _onchange_company_id(self):
        for rec in self:
            if rec.company_id:
                rec.journal_id = rec._default_l10n_ec_xml_journal(rec.company_id)
                rec.expense_account_id = rec._default_l10n_ec_xml_expense_account(
                    rec.company_id
                )

    @api.constrains("access_key")
    def _check_l10n_ec_xml_access_key(self):
        for rec in self:
            rec._l10n_ec_validate_access_key(rec.access_key, ValidationError)

    def _l10n_ec_validate_access_key(self, access_key, exc_cls=UserError):
        if access_key and (
            not access_key.isdigit() or len(access_key) != L10N_EC_XML_ACCESS_KEY_LENGTH
        ):
            raise exc_cls(
                self.env._(
                    "A SRI access key is 49 digits, got '%(key)s'.",
                    key=access_key,
                )
            )

    def _l10n_ec_check_company_usd(self, document_label):
        self.ensure_one()
        if self.company_id.currency_id.id != self.env.ref("base.USD").id:
            raise UserError(
                self.env._(
                    "%(label)s amounts are US dollars, but company %(company)s "
                    "uses %(currency)s: review the currency before posting.",
                    label=document_label,
                    company=self.company_id.display_name,
                    currency=self.company_id.currency_id.display_name,
                )
            )

    def action_import(self):
        """Import the document and open the move that was created."""
        self.ensure_one()
        response_auth = None
        if self.xml_file:
            xml_text = self._l10n_ec_file_xml()
        elif self.access_key:
            self._l10n_ec_validate_access_key(self.access_key, UserError)
            xml_text, response_auth = self._l10n_ec_fetch_xml(self.access_key)
        else:
            raise UserError(
                self.env._(
                    "Attach the SRI XML (supplier factura or customer "
                    "retencion) or type its 49-digit access key. "
                    "Nothing was imported."
                )
            )
        try:
            parsed = parse_sri_xml(xml_text)
        except ValueError as exc:
            msg = exc.args[0] if exc.args else ""
            if isinstance(msg, LazyGettext):
                raise UserError(self.env._(msg)) from exc
            raise UserError(str(exc)) from exc
        if parsed.get("kind") == "retencion":
            withhold = self._l10n_ec_create_sale_withhold(parsed, response_auth)
            self._l10n_ec_attach_xml(withhold, xml_text, parsed["number"])
            return {
                "type": "ir.actions.act_window",
                "name": self.env._("Imported Customer Withholding"),
                "res_model": "account.move",
                "res_id": withhold.id,
                "view_mode": "form",
                "target": "current",
            }
        bill = self._l10n_ec_create_bill(parsed, response_auth)
        self._l10n_ec_attach_xml(bill, xml_text, parsed["number"])
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Imported Vendor Bill"),
            "res_model": "account.move",
            "res_id": bill.id,
            "view_mode": "form",
            "target": "current",
        }

    def _l10n_ec_file_xml(self):
        """Decode the attached file; the file wins over the key."""
        self.ensure_one()
        try:
            return base64.b64decode(self.xml_file).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as exc:
            raise UserError(
                self.env._(
                    "The attached file is not a readable XML: %(error)s.",
                    error=exc,
                )
            ) from exc

    # -- SRI fetch ------------------------------------------------------

    def _l10n_ec_fetch_xml(self, access_key):
        """Fetch the authorized XML; return ``(xml, response auth number)``."""
        self.ensure_one()
        response = self._l10n_ec_request_authorization(access_key)
        return self._l10n_ec_extract_authorized_xml(response)

    def _l10n_ec_get_auth_client(self):
        """Reuse the EDI format's zeep client (cel/celcer URLs)."""
        self.ensure_one()
        environment = self.company_id.l10n_ec_type_environment or "production"
        return self.env["account.edi.format"]._l10n_ec_get_edi_ws_client(
            environment, "authorization"
        )

    def _l10n_ec_request_authorization(self, access_key):
        self.ensure_one()
        client = self._l10n_ec_get_auth_client()
        if not client:
            raise UserError(
                self.env._(
                    "SRI did not answer the authorization query (no client). "
                    "Upload the XML file instead."
                )
            )
        try:
            return client.service.autorizacionComprobante(
                claveAccesoComprobante=access_key
            )
        except Exception as exc:
            raise UserError(
                self.env._(
                    "SRI did not answer the authorization query (%(error)s). "
                    "Upload the XML file instead.",
                    error=exc,
                )
            ) from exc

    def _l10n_ec_extract_authorized_xml(self, response):
        """Unwrap the authorized ``<comprobante>`` or refuse with its messages.

        ``l10n_ec_account_edi``'s ``_l10n_ec_edi_process_response_auth`` is an
        instance method on ``account.edi.document`` that writes authorization
        fields onto an existing EDI record and returns ``(is_auth, msj_list)``
        without returning the ``<comprobante>`` XML body, so this wizard
        unwraps the SOAP response directly without creating an EDI document.
        """
        self.ensure_one()
        data = serialize_object(response, dict) or {}
        autorizaciones = (data.get("autorizaciones") or {}).get("autorizacion")
        if not autorizaciones:
            raise UserError(
                self.env._(
                    "SRI has no authorized document for that key "
                    "(not authorized or no longer available). "
                    "Upload the XML file instead."
                )
            )
        if not isinstance(autorizaciones, list):
            autorizaciones = [autorizaciones]
        messages = []
        for doc in autorizaciones:
            for msj in self._l10n_ec_as_list(
                (doc.get("mensajes") or {}).get("mensaje")
            ):
                messages.append(
                    f"{msj.get('tipo') or ''} [{msj.get('identificador') or ''}] "
                    f"{msj.get('mensaje') or ''} "
                    f"{msj.get('informacionAdicional') or ''}"
                )
            if doc.get("estado") != "AUTORIZADO":
                continue
            body = doc.get("comprobante")
            if isinstance(body, str) and body.strip():
                return body.strip(), (doc.get("numeroAutorizacion") or "").strip()
            raise UserError(
                self.env._(
                    "SRI confirmed the authorization but returned no document. "
                    "Upload the XML file instead."
                )
            )
        detail = "; ".join(messages) or self.env._("not authorized")
        raise UserError(
            self.env._(
                "SRI has no authorized document for that key (%(detail)s). "
                "Upload the XML file instead.",
                detail=detail,
            )
        )

    @staticmethod
    def _l10n_ec_as_list(value):
        if not value:
            return []
        return value if isinstance(value, list) else [value]

    # -- bill -----------------------------------------------------------

    def _l10n_ec_create_bill(self, parsed, response_auth=None):
        """Map the parsed factura to a draft ``in_invoice``."""
        self.ensure_one()
        self._l10n_ec_check_company_usd(self.env._("Supplier XML"))
        issue_date = self._l10n_ec_issue_date(parsed.get("issue_date"))
        self._l10n_ec_check_currency(parsed.get("currency"))
        line_vals = [
            self._l10n_ec_line_vals(line, position)
            for position, line in enumerate(parsed["lines"], start=1)
        ]
        partner = self._l10n_ec_supplier(
            (parsed.get("emisor_ruc") or "").strip(),
            (parsed.get("emisor_name") or "").strip(),
        )
        auth_number = self._l10n_ec_auth_number(parsed, response_auth)
        self._l10n_ec_refuse_duplicate(partner, parsed["number"], auth_number)
        bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "company_id": self.company_id.id,
                "journal_id": self.journal_id.id,
                "partner_id": partner.id,
                "currency_id": self.company_id.currency_id.id,
                "invoice_date": issue_date,
                "date": issue_date,
                "l10n_latam_document_type_id": self._l10n_ec_document_type().id,
                "l10n_latam_document_number": parsed["number"],
                "ref": parsed["number"],
                "l10n_ec_electronic_authorization": auth_number,
                "invoice_line_ids": [(0, 0, vals) for vals in line_vals],
            }
        )
        return bill

    def _l10n_ec_check_currency(self, moneda):
        cleaned = (moneda or "").strip().upper()
        if cleaned == "DOLAR" or cleaned.startswith("DOLAR "):
            return
        raise UserError(
            self.env._(
                "Supplier XML currency '%(currency)s' is not US dollars "
                "(DOLAR): fix the XML.",
                currency=moneda,
            )
        )

    def _l10n_ec_issue_date(self, sri_date):
        cleaned = (sri_date or "").strip()
        try:
            parsed_date = datetime.strptime(cleaned, "%d/%m/%Y").date()
        except ValueError as exc:
            raise UserError(
                self.env._(
                    "SRI XML date '%(date)s' is not a real date (expected DD/MM/YYYY).",
                    date=sri_date,
                )
            ) from exc
        if parsed_date.year < 2000:
            raise UserError(
                self.env._(
                    "SRI XML date '%(date)s' is not a real date (expected DD/MM/YYYY).",
                    date=sri_date,
                )
            )
        return parsed_date

    def _l10n_ec_auth_number(self, parsed, response_auth=None):
        auth = parsed.get("autorizacion") or {}
        return (
            (response_auth or "").strip()
            or (auth.get("numero_autorizacion") or "").strip()
            or (parsed.get("clave_acceso") or "").strip()
        )

    def _l10n_ec_document_type(self):
        doc_type = self.env.ref("l10n_ec.ec_dt_01", raise_if_not_found=False)
        if not doc_type:
            raise UserError(
                self.env._(
                    "Document type 01 (factura) is not available: "
                    "the Ecuadorian chart must be installed."
                )
            )
        return doc_type

    def _l10n_ec_line_vals(self, line, position):
        iva_taxes = [
            tax for tax in (line.get("taxes") or []) if str(tax.get("code")) == "2"
        ]
        if not (line.get("taxes") or []):
            raise UserError(
                self.env._(
                    "Supplier XML line %(position)s ('%(name)s') "
                    "has no impuestos block.",
                    position=position,
                    name=line.get("description", ""),
                )
            )
        if not iva_taxes:
            raise UserError(
                self.env._(
                    "Supplier XML line %(position)s ('%(name)s') carries no IVA tax: "
                    "ICE/IRBPNR lines need the manual path.",
                    position=position,
                    name=line.get("description", ""),
                )
            )
        rates = {float(tax.get("rate", 0.0)) for tax in iva_taxes}
        if len(rates) != 1:
            raise UserError(
                self.env._(
                    "Supplier XML line %(position)s mixes VAT rates: %(rates)s.",
                    position=position,
                    rates=sorted(rates),
                )
            )
        rate = next(iter(rates))
        rate_code = iva_taxes[0].get("rate_code")
        tax = self._l10n_ec_purchase_tax(rate, rate_code)
        subtotal = float(line.get("qty") or 0) * float(line.get("unit_price") or 0)
        discount_abs = float(line.get("discount") or 0)
        discount_pct = (discount_abs / subtotal * 100.0) if subtotal else 0.0
        return {
            "name": line.get("description")
            or line.get("code")
            or self.env._("Imported SRI line %(position)s", position=position),
            "account_id": self.expense_account_id.id,
            "quantity": float(line.get("qty") or 0),
            "price_unit": float(line.get("unit_price") or 0),
            "discount": discount_pct,
            "tax_ids": [(6, 0, [tax.id])],
        }

    def _l10n_ec_purchase_tax(self, rate, rate_code):
        """Match one purchase tax by exact rate and ``l10n_ec_xml_fe_code``.

        When multiple Ecuadorian sustento variants share the same rate and
        ``l10n_ec_xml_fe_code``, preference is resolved strictly via
        non-translatable chart-template XML IDs and ``l10n_ec_code_base`` so
        tax selection is identical under any UI language.
        """
        self.ensure_one()
        candidates = self.env["account.tax"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("type_tax_use", "=", "purchase"),
                ("amount", "=", rate),
                ("l10n_ec_xml_fe_code", "=", rate_code),
            ]
        )
        if not candidates:
            available = ", ".join(
                f"{tax.display_name} ({tax.amount}%)"
                for tax in self.env["account.tax"].search(
                    [
                        ("company_id", "=", self.company_id.id),
                        ("type_tax_use", "=", "purchase"),
                        ("l10n_ec_xml_fe_code", "!=", False),
                    ]
                )
            )
            raise UserError(
                self.env._(
                    "No company purchase tax matches VAT rate '%(rate)s' "
                    "from the supplier XML. Available purchase taxes: %(available)s. "
                    "Create the missing one (same rate, debit-side VAT account) "
                    "or fix the XML.",
                    rate=rate,
                    available=available or self.env._("none configured"),
                )
            )
        default_xmlid = L10N_EC_PURCHASE_VAT_XMLIDS.get(str(rate_code or ""))
        if default_xmlid:
            chart = self.env["account.chart.template"].with_company(self.company_id)
            default_tax = chart.ref(default_xmlid, raise_if_not_found=False)
            if default_tax and default_tax in candidates:
                return default_tax
        if rate > 0:
            preferred = candidates.filtered(
                lambda tax: tax.l10n_ec_code_base in ("510", "550")
            )
        else:
            preferred = candidates.filtered(lambda tax: tax.l10n_ec_code_base == "517")
        if preferred:
            candidates = preferred
        return candidates.sorted(key=lambda tax: (tax.sequence, tax.id))[0]

    def _l10n_ec_supplier(self, ruc, name):
        """Resolve the emisor by RUC, creating it on first sight."""
        self.ensure_one()
        partner = self.env["res.partner"].search([("vat", "=", ruc)], limit=1)
        if partner:
            return partner
        if not name:
            raise UserError(
                self.env._(
                    "Supplier XML carries RUC '%(ruc)s' with no name: "
                    "create the supplier manually.",
                    ruc=ruc,
                )
            )
        clash = self.env["res.partner"].search(
            [("name", "=", name), ("vat", "!=", ruc)], limit=1
        )
        if clash:
            raise UserError(
                self.env._(
                    "Supplier name '%(name)s' already exists with a different "
                    "RUC (%(vat)s): resolve it manually.",
                    name=name,
                    vat=clash.vat,
                )
            )
        category = self.env.ref(
            "l10n_ec_xml_import.res_partner_category_imported_supplier"
        )
        partner = self.env["res.partner"].create(
            {
                "name": name,
                "vat": ruc,
                "country_id": self.env.ref("base.ec").id,
                "l10n_latam_identification_type_id": self.env.ref("l10n_ec.ec_ruc").id,
                "supplier_rank": 1,
                "category_id": [(4, category.id)],
            }
        )
        partner.message_post(
            body=self.env._(
                "Supplier '%(name)s' (%(ruc)s) was created by the SRI XML import: "
                "please review its master data.",
                name=name,
                ruc=ruc,
            )
        )
        return partner

    def _l10n_ec_refuse_duplicate(self, partner, number, auth_number):
        bill = self.env["account.move"].search(
            [
                ("move_type", "=", "in_invoice"),
                ("company_id", "=", self.company_id.id),
                ("partner_id", "=", partner.id),
                ("ref", "=", number),
            ],
            limit=1,
        )
        if bill:
            raise UserError(
                self.env._(
                    "Supplier invoice '%(number)s' was already imported as %(bill)s.",
                    number=number,
                    bill=bill.display_name,
                )
            )
        if auth_number:
            keyed = self.env["account.move"].search(
                [
                    ("move_type", "=", "in_invoice"),
                    ("company_id", "=", self.company_id.id),
                    ("l10n_ec_electronic_authorization", "=", auth_number),
                ],
                limit=1,
            )
            if keyed:
                raise UserError(
                    self.env._(
                        "Access key '%(key)s' was already imported as %(bill)s.",
                        key=auth_number,
                        bill=keyed.display_name,
                    )
                )

    def _l10n_ec_attach_xml(self, move, xml_text, number):
        self.ensure_one()
        self.env["ir.attachment"].create(
            {
                "name": self.xml_filename or f"{number}.xml",
                "raw": xml_text.encode("utf-8"),
                "mimetype": "application/xml",
                "res_model": "account.move",
                "res_id": move.id,
            }
        )

    # -- sale withhold (customer 07) --------------------------------------

    def _l10n_ec_create_sale_withhold(self, parsed, response_auth=None):
        """Create the posted sale voucher via ``l10n_ec.wizard.create.sale.withhold``.

        Every referenced sustento is matched to one posted ``out_invoice`` by
        SRI document number and customer RUC. The sale withholding wizard then
        posts the voucher with its standard lines, invoice links, and
        reconciliation attempt. Any discrepancy between XML ``valorRetenido``
        and ``base * rate`` is logged in the created move's chatter.
        """
        self.ensure_one()
        self._l10n_ec_check_company_usd(self.env._("Customer withholding"))
        issue_date = self._l10n_ec_issue_date(parsed.get("issue_date"))
        docs = parsed.get("docs") or []
        for doc in docs:
            if doc.get("doc_issue_date"):
                self._l10n_ec_issue_date(doc["doc_issue_date"])
        emisor_ruc = (parsed.get("emisor_ruc") or "").strip()
        matched = self._l10n_ec_match_sale_invoices(docs, emisor_ruc)
        if not matched:
            raise UserError(
                self.env._(
                    "The customer retencion carries no allocatable sustento documents."
                )
            )
        invoices = self.env["account.move"]
        for invoice in matched:
            invoices |= invoice
        partners = invoices.mapped("partner_id")
        if len(partners) != 1:
            raise UserError(
                self.env._(
                    "The customer retencion references invoices of %(count)s "
                    "different customers: allocate it manually.",
                    count=len(partners),
                )
            )
        partner = partners[:1]
        auth_number = self._l10n_ec_sale_auth_number(parsed, response_auth)
        self._l10n_ec_refuse_duplicate_withhold(partner, parsed["number"], auth_number)
        mismatches = self._l10n_ec_check_withhold_amounts(matched)
        sale_wizard = self.env["l10n_ec.wizard.create.sale.withhold"]
        wizard = sale_wizard.create(
            {
                "partner_id": partner.id,
                "issue_date": issue_date,
                "journal_id": self._l10n_ec_sale_withhold_journal().id,
                "electronic_authorization": auth_number,
                "invoice_ids": [(6, 0, invoices.ids)],
                "withhold_line_ids": [
                    (0, 0, self._l10n_ec_sale_line_vals(invoice, entry))
                    for invoice, entries in matched.items()
                    for entry in entries
                ],
            }
        )
        # The sale wizard only numbers purchase journals on its own: the
        # customer sequence arrives printed, so normalize it explicitly.
        wizard.write(
            {"document_number": wizard._format_document_number(parsed["number"])}
        )
        wizard.button_validate()
        withhold = self.env["account.move"].search(
            [
                ("l10n_ec_withholding_type", "=", "sale"),
                ("l10n_latam_internal_type", "=", "withhold"),
                ("company_id", "=", self.company_id.id),
                ("partner_id", "=", partner.id),
                ("ref", "=", wizard.document_number),
            ],
            limit=1,
        )
        if not withhold:
            raise UserError(
                self.env._(
                    "The customer withholding was validated but its voucher "
                    "was not found: allocate it manually."
                )
            )
        if mismatches:
            withhold.message_post(
                body=self.env._(
                    "Warning: XML valorRetenido differs from computed "
                    "base × rate:\n%(details)s",
                    details="\n".join(mismatches),
                )
            )
        return withhold

    def _l10n_ec_match_sale_invoices(self, docs, emisor_ruc):
        """Batch-match all sustento docs to posted ``out_invoice`` records."""
        self.ensure_one()
        if not docs:
            return {}
        search_numbers = set()
        doc_digits = []
        for doc in docs:
            raw = (doc.get("doc_number") or "").strip()
            digits = re.sub(r"\D", "", raw)
            if not digits:
                raise UserError(
                    self.env._(
                        "The customer retencion has a sustento without document "
                        "number: allocate it manually."
                    )
                )
            doc_digits.append((doc, raw, digits))
            search_numbers.update({raw, digits})
            if len(digits) == 15:
                search_numbers.add(f"{digits[:3]}-{digits[3:6]}-{digits[6:]}")
        partners = self.env["res.partner"].search([("vat", "=", emisor_ruc)])
        name_terms = [("name", "ilike", target) for target in sorted(search_numbers)]
        name_domain = (
            ["|"] * (len(name_terms) - 1) + name_terms
            if len(name_terms) > 1
            else name_terms
        )
        candidates = (
            self.env["account.move"].search(
                [
                    ("move_type", "=", "out_invoice"),
                    ("company_id", "=", self.company_id.id),
                    ("state", "=", "posted"),
                    ("partner_id", "in", partners.ids),
                ]
                + name_domain
            )
            if partners and name_terms
            else self.env["account.move"]
        )
        by_digits = {}
        for invoice in candidates:
            if (invoice.partner_id.vat or "").strip() != emisor_ruc:
                continue
            key = re.sub(r"\D", "", invoice.l10n_latam_document_number or "")
            by_digits.setdefault(key, self.env["account.move"])
            by_digits[key] |= invoice
        matched = {}
        for doc, raw, digits in doc_digits:
            invoices = by_digits.get(digits, self.env["account.move"])
            if len(invoices) != 1:
                raise UserError(
                    self.env._(
                        "Could not match sustento %(number)s to a posted sale "
                        "invoice of customer RUC '%(ruc)s': post and authorize "
                        "the sale, or allocate it manually after import.",
                        number=raw,
                        ruc=emisor_ruc,
                    )
                )
            matched.setdefault(invoices[:1], []).extend(doc.get("withholdings") or [])
        return matched

    def _l10n_ec_check_withhold_amounts(self, matched):
        """Warn when XML ``valorRetenido`` differs from base × rate."""
        self.ensure_one()
        currency = self.company_id.currency_id
        warnings = []
        for invoice, entries in matched.items():
            for entry in entries:
                base = float(entry.get("base") or 0.0)
                rate = float(entry.get("rate") or 0.0)
                xml_value = float(entry.get("value") or 0.0)
                expected = currency.round(base * rate / 100.0)
                if abs(xml_value - expected) > L10N_EC_WITHHOLD_TOLERANCE:
                    warnings.append(
                        self.env._(
                            "- Invoice %(invoice)s (code %(code)s): XML "
                            "valorRetenido %(xml_val).2f differs from computed "
                            "%(expected).2f (base %(base).2f × %(rate).2f%%).",
                            invoice=invoice.l10n_latam_document_number
                            or invoice.display_name,
                            code=entry.get("withholding_code")
                            or entry.get("code")
                            or "",
                            xml_val=xml_value,
                            expected=expected,
                            base=base,
                            rate=rate,
                        )
                    )
        return warnings

    def _l10n_ec_sale_line_vals(self, invoice, entry):
        self.ensure_one()
        tax = self._l10n_ec_sale_withhold_tax(entry)
        return {
            "invoice_id": invoice.id,
            "tax_group_withhold_id": tax.tax_group_id.id,
            "tax_withhold_id": tax.id,
            "base_amount": float(entry.get("base") or 0.0),
        }

    def _l10n_ec_sale_withhold_tax(self, entry):
        """Resolve one 07 withholding to its sale-side withholding tax.

        ``codigo`` 1 (income) resolves the ``withhold_income_sale`` tax of the
        exact ``porcentajeRetener``; ``codigo`` 2 (IVA) resolves the
        ``withhold_vat_sale`` tax of the exact ``codigoRetencion`` through
        ``l10n_ec_xml_fe_code``. Any other code has no sale voucher slot and
        refuses for manual allocation.
        """
        self.ensure_one()
        codigo = (entry.get("code") or "").strip()
        ret_code = (entry.get("withholding_code") or "").strip()
        rate = round(float(entry.get("rate") or 0.0), 2)
        if codigo == "1":
            candidates = self.env["account.tax"].search(
                [
                    ("company_id", "=", self.company_id.id),
                    ("tax_group_id.l10n_ec_type", "=", "withhold_income_sale"),
                ]
            )
            candidates = candidates.filtered(
                lambda tax: round(abs(tax.amount), 2) == rate
            )
            wanted = self.env._("income %(rate)s%%", rate=rate)
        elif codigo == "2":
            candidates = self.env["account.tax"].search(
                [
                    ("company_id", "=", self.company_id.id),
                    ("tax_group_id.l10n_ec_type", "=", "withhold_vat_sale"),
                    ("l10n_ec_xml_fe_code", "=", ret_code),
                ]
            )
            wanted = self.env._("IVA code '%(code)s'", code=ret_code)
        else:
            raise UserError(
                self.env._(
                    "Customer withholding impuesto '%(code)s' has no sale "
                    "voucher slot: book it manually.",
                    code=codigo,
                )
            )
        if not candidates:
            available = ", ".join(
                f"{tax.display_name} ({tax.amount}%)"
                for tax in self.env["account.tax"].search(
                    [
                        ("company_id", "=", self.company_id.id),
                        (
                            "tax_group_id.l10n_ec_type",
                            "in",
                            ["withhold_income_sale", "withhold_vat_sale"],
                        ),
                    ]
                )
            )
            raise UserError(
                self.env._(
                    "No sale withholding tax matches %(wanted)s from the "
                    "customer retencion. Available sale withholding taxes: "
                    "%(available)s. Create the missing one or fix the XML.",
                    wanted=wanted,
                    available=available or self.env._("none configured"),
                )
            )
        return candidates.sorted(key=lambda tax: (tax.sequence, tax.id))[0]

    def _l10n_ec_sale_withhold_journal(self):
        """Return the dedicated sale withholding journal."""
        self.ensure_one()
        journal = self.env["account.journal"].search(
            [
                ("type", "=", "general"),
                ("company_id", "=", self.company_id.id),
                ("l10n_ec_withholding_type", "=", "sale"),
            ],
            limit=1,
        )
        if not journal:
            raise UserError(
                self.env._(
                    "No sale withholding journal is configured for company "
                    "%(company)s: create it before importing customer "
                    "retenciones.",
                    company=self.company_id.display_name,
                )
            )
        return journal

    def _l10n_ec_sale_auth_number(self, parsed, response_auth=None):
        """Return authorization number (doubles as dedupe key)."""
        self.ensure_one()
        auth_number = self._l10n_ec_auth_number(parsed, response_auth)
        if len(auth_number) not in (10, 49):
            raise UserError(
                self.env._(
                    "Customer retencion authorization '%(key)s' is not 10 or "
                    "49 characters: fix the XML.",
                    key=auth_number,
                )
            )
        return auth_number

    def _l10n_ec_refuse_duplicate_withhold(self, partner, number, auth_number):
        self.ensure_one()
        withhold = self.env["account.move"].search(
            [
                ("l10n_ec_withholding_type", "=", "sale"),
                ("l10n_latam_internal_type", "=", "withhold"),
                ("company_id", "=", self.company_id.id),
                ("partner_id", "=", partner.id),
                ("ref", "=", number),
            ],
            limit=1,
        )
        if withhold:
            raise UserError(
                self.env._(
                    "Customer withholding '%(number)s' was already imported "
                    "as %(withhold)s.",
                    number=number,
                    withhold=withhold.display_name,
                )
            )
        if auth_number:
            keyed = self.env["account.move"].search(
                [
                    ("l10n_ec_withholding_type", "=", "sale"),
                    ("l10n_latam_internal_type", "=", "withhold"),
                    ("company_id", "=", self.company_id.id),
                    ("l10n_ec_electronic_authorization", "=", auth_number),
                ],
                limit=1,
            )
            if keyed:
                raise UserError(
                    self.env._(
                        "Access key '%(key)s' was already imported as %(withhold)s.",
                        key=auth_number,
                        withhold=keyed.display_name,
                    )
                )
