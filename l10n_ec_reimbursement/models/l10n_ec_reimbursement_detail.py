"""One reimbursed voucher detail for SRI electronic invoicing.

Each row records a third-party voucher paid by an intermediary and
re-invoiced on a sales invoice (``codDocReembolso = 41``) or purchase
liquidation (``codDoc = 03``): its SRI document type (Tabla 4), the original
supplier partner, the ``001-001-000000001`` voucher number, issue date,
authorization number, VAT tax, and reimbursement bases.
"""

import re

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_is_zero

from odoo.addons.l10n_ec.models.res_partner import (
    PartnerIdTypeEc,
    verify_final_consumer,
)

VAT_EC_TYPES = (
    "vat05",
    "vat08",
    "vat12",
    "vat13",
    "vat14",
    "vat15",
    "zero_vat",
    "not_charged_vat",
    "exempt_vat",
)
SRI_NUMBER_RE = re.compile(r"[0-9]{3}-[0-9]{3}-[0-9]{9}")
AUTH_NUMBER_RE = re.compile(r"[0-9]{10,49}")


class L10nEcReimbursementDetail(models.Model):
    _name = "l10n.ec.reimbursement.detail"
    _description = "SRI reimbursed voucher detail"
    _order = "id"
    _check_company_auto = True

    move_id = fields.Many2one(
        comodel_name="account.move",
        required=True,
        ondelete="cascade",
        index=True,
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        related="move_id.company_id",
        store=True,
        index=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        related="move_id.currency_id",
        readonly=True,
    )
    document_type_id = fields.Many2one(
        comodel_name="l10n_latam.document.type",
        string="Document Type",
        required=True,
        domain="[('country_id.code', '=', 'EC'), "
        "('internal_type', 'in', ('invoice', 'purchase_liquidation'))]",
        default=lambda self: self.env.ref("l10n_ec.ec_dt_01", raise_if_not_found=False),
        help="SRI Tabla 4 document type of the reimbursed voucher.",
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Supplier",
        required=True,
        check_company=True,
        help="Original supplier on the reimbursed third-party voucher.",
    )
    sri_number = fields.Char(
        string="Voucher Number",
        required=True,
        help="SRI sequential number of the reimbursed voucher (001-001-000000001).",
    )
    issue_date = fields.Date(
        required=True,
        help="Issue date of the reimbursed voucher.",
    )
    auth_number = fields.Char(
        string="Authorization Number",
        required=True,
        help="SRI authorization number of the reimbursed voucher (10 to 49 digits).",
    )
    tax_id = fields.Many2one(
        comodel_name="account.tax",
        string="VAT Tax",
        check_company=True,
        domain=[
            ("type_tax_use", "=", "purchase"),
            ("amount_type", "=", "percent"),
            ("tax_group_id.l10n_ec_type", "in", VAT_EC_TYPES),
        ],
        help="Ecuadorian VAT tax applied to the taxed base of the reimbursed voucher.",
    )
    taxed_base = fields.Monetary(
        currency_field="currency_id",
        help="Base subject to the selected VAT tax (baseImponibleReembolso).",
    )
    no_tax_base = fields.Monetary(
        string="No-Object Base",
        currency_field="currency_id",
        help="Base not subject to VAT (No Objeto de IVA, code 6).",
    )
    exempt_base = fields.Monetary(
        currency_field="currency_id",
        help="VAT-exempt base (Exento de IVA, code 7).",
    )
    iva_amount = fields.Monetary(
        string="VAT Amount",
        currency_field="currency_id",
        compute="_compute_iva_amount",
        store=True,
        readonly=False,
        help="VAT amount of the reimbursed voucher (impuestoReembolso).",
    )
    base_amount = fields.Monetary(
        string="Total Base",
        currency_field="currency_id",
        compute="_compute_base_amount",
        store=True,
        help="Total base of the reimbursed voucher (taxed, no-object, and exempt).",
    )

    @api.depends("taxed_base", "tax_id", "currency_id")
    def _compute_iva_amount(self):
        for detail in self:
            if detail.tax_id and detail.taxed_base:
                amount = detail.taxed_base * (detail.tax_id.amount or 0.0) / 100.0
                detail.iva_amount = (
                    detail.currency_id.round(amount)
                    if detail.currency_id
                    else round(amount, 2)
                )
            else:
                detail.iva_amount = 0.0

    @api.depends("taxed_base", "no_tax_base", "exempt_base")
    def _compute_base_amount(self):
        for detail in self:
            detail.base_amount = (
                (detail.taxed_base or 0.0)
                + (detail.no_tax_base or 0.0)
                + (detail.exempt_base or 0.0)
            )

    @api.model_create_multi
    def create(self, vals_list):
        move_ids = {vals["move_id"] for vals in vals_list if vals.get("move_id")}
        if move_ids:
            non_draft = (
                self.env["account.move"]
                .browse(move_ids)
                .filtered(lambda move: move.state != "draft")
            )
            if non_draft:
                raise UserError(
                    self.env._(
                        "You cannot add reimbursement entries to %(move)s because "
                        "it is not in draft state.",
                        move=non_draft[0].display_name,
                    )
                )
        return super().create(vals_list)

    def write(self, vals):
        moves = self.mapped("move_id")
        if vals.get("move_id"):
            moves |= self.env["account.move"].browse(vals["move_id"])
        non_draft = moves.filtered(lambda move: move.state != "draft")
        if non_draft:
            raise UserError(
                self.env._(
                    "You cannot modify reimbursement entries on %(move)s because "
                    "it is not in draft state.",
                    move=non_draft[0].display_name,
                )
            )
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_non_draft(self):
        non_draft = self.mapped("move_id").filtered(lambda move: move.state != "draft")
        if non_draft:
            raise UserError(
                self.env._(
                    "You cannot delete reimbursement entries on %(move)s because "
                    "it is not in draft state.",
                    move=non_draft[0].display_name,
                )
            )

    @api.constrains("taxed_base", "no_tax_base", "exempt_base")
    def _check_positive_base(self):
        """Ensure at least one reimbursement base is positive and none are negative."""
        for detail in self:
            bases = (detail.taxed_base, detail.no_tax_base, detail.exempt_base)
            if any(amount < 0 for amount in bases):
                raise ValidationError(
                    self.env._(
                        "Reimbursement entry on %(move)s cannot have negative "
                        "base amounts.",
                        move=detail.move_id.display_name,
                    )
                )
            if not any(amount > 0 for amount in bases):
                raise ValidationError(
                    self.env._(
                        "Reimbursement entry on %(move)s needs at least one "
                        "base amount above zero (taxed, no-object, or exempt).",
                        move=detail.move_id.display_name,
                    )
                )

    @api.constrains("tax_id", "taxed_base", "iva_amount")
    def _check_tax_and_iva(self):
        """Ensure VAT tax and amounts are consistent on each detail."""
        for detail in self:
            if detail.iva_amount < 0:
                raise ValidationError(
                    self.env._(
                        "Reimbursement entry on %(move)s cannot have negative "
                        "VAT amounts.",
                        move=detail.move_id.display_name,
                    )
                )
            if detail.iva_amount and not detail.taxed_base:
                raise ValidationError(
                    self.env._(
                        "Reimbursement entry on %(move)s has a VAT amount "
                        "without a taxed base.",
                        move=detail.move_id.display_name,
                    )
                )
            if (detail.taxed_base or detail.iva_amount) and not detail.tax_id:
                raise ValidationError(
                    self.env._(
                        "Reimbursement entry on %(move)s requires a VAT tax "
                        "when a taxed base or VAT amount is entered.",
                        move=detail.move_id.display_name,
                    )
                )
            if detail.tax_id and (
                detail.tax_id.tax_group_id.l10n_ec_type not in VAT_EC_TYPES
                or detail.tax_id.amount_type != "percent"
                or detail.tax_id.amount < 0
            ):
                raise ValidationError(
                    self.env._(
                        "Tax %(tax)s on %(move)s is not a valid Ecuadorian "
                        "VAT tax for reimbursement.",
                        tax=detail.tax_id.display_name,
                        move=detail.move_id.display_name,
                    )
                )
            if detail.tax_id and detail.taxed_base:
                currency = detail.currency_id or self.env.company.currency_id
                rounding = currency.rounding if currency else 0.01
                expected_iva = detail.taxed_base * detail.tax_id.amount / 100.0
                expected_iva = (
                    currency.round(expected_iva) if currency else round(expected_iva, 2)
                )
                tolerance = (
                    0.0
                    if float_is_zero(detail.tax_id.amount, precision_digits=4)
                    else rounding
                )
                if (
                    float_compare(
                        abs(detail.iva_amount - expected_iva),
                        tolerance,
                        precision_rounding=rounding,
                    )
                    > 0
                ):
                    raise ValidationError(
                        self.env._(
                            "Reimbursement entry on %(move)s has VAT amount "
                            "%(iva)s incompatible with taxed base %(base)s and "
                            "tax %(tax)s (expected %(expected)s).",
                            move=detail.move_id.display_name,
                            iva=detail.iva_amount,
                            base=detail.taxed_base,
                            tax=detail.tax_id.display_name,
                            expected=expected_iva,
                        )
                    )

    @api.constrains("sri_number")
    def _check_sri_number(self):
        """Validate the 3-3-9 SRI voucher number format on save."""
        for detail in self:
            detail._l10n_ec_split_sri_number()

    @api.constrains("auth_number")
    def _check_auth_number(self):
        """Validate the 10-49 digit SRI authorization number format on save."""
        for detail in self:
            auth_number = (detail.auth_number or "").strip()
            if not AUTH_NUMBER_RE.fullmatch(auth_number):
                raise ValidationError(
                    self.env._(
                        "Reimbursement entry on %(move)s has invalid "
                        "authorization number '%(auth)s' "
                        "(expected 10 to 49 digits).",
                        move=detail.move_id.display_name,
                        auth=detail.auth_number,
                    )
                )

    def _l10n_ec_split_sri_number(self):
        """Split ``001-001-000000001`` into establishment, emission point, sequential.

        :raises ValidationError: when the stored number does not match the
            3-3-9 digit SRI format required by the XSD schema.
        """
        self.ensure_one()
        sri_number = (self.sri_number or "").strip()
        if not SRI_NUMBER_RE.fullmatch(sri_number):
            raise ValidationError(
                self.env._(
                    "Reimbursement entry on %(move)s has invalid SRI number "
                    "'%(number)s' (expected '001-001-000000001').",
                    move=self.move_id.display_name,
                    number=self.sri_number,
                )
            )
        return tuple(sri_number.split("-"))

    def _l10n_ec_get_supplier_identification_type(self):
        """Return SRI Tabla 6 identification code (04..08) for the supplier."""
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id
        if not partner.vat:
            raise UserError(
                self.env._(
                    "Reimbursed supplier %(partner)s on %(move)s has no "
                    "identification number (VAT).",
                    partner=partner.display_name,
                    move=self.move_id.display_name,
                )
            )
        if verify_final_consumer(partner.vat):
            return PartnerIdTypeEc.FINAL_CONSUMER.value
        partner_vat_type = partner._l10n_ec_get_identification_type()
        if partner_vat_type == "foreign":
            return PartnerIdTypeEc.FOREIGN.value
        if partner_vat_type in ("ec_passport", "passport"):
            return PartnerIdTypeEc.OUT_PASSPORT.value
        ats_code = PartnerIdTypeEc.get_ats_code_for_partner(partner, "out_")
        if not ats_code:
            raise UserError(
                self.env._(
                    "Reimbursed supplier %(partner)s on %(move)s has no valid "
                    "Ecuadorian identification type.",
                    partner=partner.display_name,
                    move=self.move_id.display_name,
                )
            )
        return ats_code.value

    def _l10n_ec_get_supplier_type(self):
        """Return SRI supplier type: ``02`` for Sociedad, ``01`` for Persona Natural."""
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id
        is_society = partner.is_company or (
            partner._l10n_ec_get_identification_type() == "ruc"
            and bool(partner.vat)
            and len(partner.vat) >= 3
            and partner.vat[2] in ("6", "9")
        )
        return "02" if is_society else "01"
