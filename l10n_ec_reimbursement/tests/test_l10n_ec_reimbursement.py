"""Reimbursed voucher details: constraints, immutability, EDI XML/XSD, ACLs."""

from datetime import date

from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.l10n_ec_account_edi.tests.test_edi_common import (
    TestL10nECEdiCommon,
)

LIQUIDATION_FORM_ID = (
    "l10n_ec_account_edi.account_invoice_liquidation_purchase_form_view"
)


@tagged("post_install_l10n", "post_install", "-at_install")
class TestL10nEcReimbursement(TestL10nECEdiCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls()._setup_edi_company_ec()
        chart = cls.env["account.chart.template"].with_company(cls.company)
        cls.tax_reemb_15 = chart.ref("tax_vat_15_545_sup_08")
        cls.tax_reemb_0 = chart.ref("tax_vat_545_sup_08_vat0")
        cls.tax_reemb_5 = chart.ref("tax_vat_05_510_sup_01")
        cls.tax_reemb_8 = chart.ref("tax_vat_510_08_sup_01")
        cls.tax_reemb_12 = chart.ref("tax_vat_510_sup_01")
        cls.tax_reemb_no_obj = chart.ref("tax_vat_545_sup_08_vat_not_charged")
        cls.tax_reemb_exempt = chart.ref("tax_vat_545_sup_08_vat_exempt")
        cls.tax_withhold = chart.ref("tax_withhold_vat_30")
        cls.partner_society = cls.Partner.create(
            {
                "name": "Proveedor Sociedad S.A.",
                "is_company": True,
                "vat": "1790012345001",
                "l10n_latam_identification_type_id": cls.env.ref("l10n_ec.ec_ruc").id,
                "country_id": cls.env.ref("base.ec").id,
            }
        )

    def _add_reimbursement(self, move, **overrides):
        values = {
            "document_type_id": self.env.ref("l10n_ec.ec_dt_01").id,
            "partner_id": self.partner_ruc.id,
            "sri_number": "001-002-000000003",
            "issue_date": date(2026, 3, 4),
            "auth_number": "1" * 49,
            "tax_id": self.tax_reemb_15.id,
            "taxed_base": 100.0,
        }
        values.update(overrides)
        values["move_id"] = move.id
        return self.env["l10n.ec.reimbursement.detail"].create(values)

    def _l10n_ec_prepare_edi_liquidation(self, auto_post=False):
        form = self._l10n_ec_create_form_move(
            move_type="in_invoice",
            internal_type="purchase_liquidation",
            partner=self.partner_dni,
            latam_document_type=self.env.ref("l10n_ec.ec_dt_03"),
            use_payment_term=True,
            form_id=LIQUIDATION_FORM_ID,
        )
        invoice = form.save()
        if auto_post:
            invoice.action_post()
        return invoice

    # ------------------------------------------------------------------
    # Model defaults, calculations, and constraints
    # ------------------------------------------------------------------

    def test_defaults_and_computed_amounts(self):
        """VAT and total base compute from tax_id and bases, and VAT stays editable."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        leg = self._add_reimbursement(move)
        self.assertEqual(leg.document_type_id, self.env.ref("l10n_ec.ec_dt_01"))
        self.assertEqual(leg.iva_amount, 15.0)
        self.assertEqual(leg.base_amount, 100.0)

        leg.write({"no_tax_base": 50.0, "exempt_base": 25.0})
        self.assertEqual(leg.base_amount, 175.0)

        # Manual 1-cent adjustment on VAT persists cleanly.
        leg.write({"taxed_base": 10.01, "iva_amount": 1.50})
        self.assertEqual(leg.iva_amount, 1.50)

    def test_missing_required_fields_refusal(self):
        """Missing SQL-required fields fail DB NOT NULL constraint cleanly."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        base = {
            "move_id": move.id,
            "document_type_id": self.env.ref("l10n_ec.ec_dt_01").id,
            "partner_id": self.partner_ruc.id,
            "sri_number": "001-002-000000003",
            "issue_date": date(2026, 3, 4),
            "auth_number": "1" * 49,
            "tax_id": self.tax_reemb_15.id,
            "taxed_base": 100.0,
        }
        Detail = self.env["l10n.ec.reimbursement.detail"]
        for missing in ("partner_id", "auth_number", "sri_number", "issue_date"):
            values = {k: v for k, v in base.items() if k != missing}
            with (
                self.env.cr.savepoint(),
                mute_logger("odoo.sql_db"),
                self.assertRaises(IntegrityError),
            ):
                Detail.create(values)

    def test_zero_and_negative_bases_refusal(self):
        """A detail with no positive base or with negative amounts refuses."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        with self.assertRaises(ValidationError):
            self._add_reimbursement(
                move,
                taxed_base=0.0,
                no_tax_base=0.0,
                exempt_base=0.0,
                iva_amount=0.0,
            )
        with self.assertRaises(ValidationError):
            self._add_reimbursement(move, taxed_base=-10.0, iva_amount=0.0)

    def test_tax_and_iva_validation(self):
        """Taxed base requires percent VAT tax; VAT coherence and withhold enforced."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        with self.assertRaises(ValidationError):
            self._add_reimbursement(
                move, tax_id=False, taxed_base=100.0, iva_amount=0.0
            )
        with self.assertRaises(ValidationError):
            self._add_reimbursement(
                move,
                tax_id=self.tax_reemb_15.id,
                taxed_base=0.0,
                no_tax_base=50.0,
                iva_amount=15.0,
            )
        with self.assertRaises(ValidationError):
            self._add_reimbursement(move, tax_id=self.tax_withhold.id, taxed_base=100.0)

        neg_vat_tax = self.Tax.create(
            {
                "name": "Negative VAT Reimb Test",
                "type_tax_use": "purchase",
                "amount_type": "percent",
                "amount": -5.0,
                "tax_group_id": self.tax_reemb_15.tax_group_id.id,
            }
        )
        with self.assertRaises(ValidationError):
            self._add_reimbursement(
                move, tax_id=neg_vat_tax.id, taxed_base=100.0, iva_amount=0.0
            )

        for amount_type in ("fixed", "division"):
            non_percent_tax = self.Tax.create(
                {
                    "name": f"Non-Percent ({amount_type}) VAT Reimb Test",
                    "type_tax_use": "purchase",
                    "amount_type": amount_type,
                    "amount": 15.0,
                    "tax_group_id": self.tax_reemb_15.tax_group_id.id,
                }
            )
            with self.assertRaises(ValidationError):
                self._add_reimbursement(
                    move,
                    tax_id=non_percent_tax.id,
                    taxed_base=100.0,
                    iva_amount=15.0,
                )

        # Incoherent VAT amounts (outside 1-cent tolerance or non-zero on 0%) fail.
        with self.assertRaises(ValidationError):
            self._add_reimbursement(move, taxed_base=100.0, iva_amount=99.0)
        with self.assertRaises(ValidationError):
            self._add_reimbursement(move, taxed_base=100.0, iva_amount=15.02)
        with self.assertRaises(ValidationError):
            self._add_reimbursement(
                move,
                tax_id=self.tax_reemb_0.id,
                taxed_base=100.0,
                iva_amount=0.01,
            )

        # 1-cent rounding adjustment passes.
        adjusted = self._add_reimbursement(
            move,
            sri_number="001-002-000000008",
            taxed_base=10.01,
            iva_amount=1.51,
        )
        self.assertEqual(adjusted.iva_amount, 1.51)

    def test_negative_iva_refusal(self):
        """Negative VAT fails validation; compute works without currency."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        with self.assertRaises(ValidationError):
            self._add_reimbursement(move, taxed_base=100.0, iva_amount=-1.0)

        in_memory = self.env["l10n.ec.reimbursement.detail"].new(
            {"tax_id": self.tax_reemb_15.id, "taxed_base": 100.0}
        )
        self.assertEqual(in_memory.iva_amount, 15.0)

    def test_iva_amount_unchanged_on_posted_move_when_tax_rate_changes(self):
        """Editing tax_id.amount later does not recompute posted iva_amount."""
        tax_modifiable = self.Tax.create(
            {
                "name": "VAT 15% Modifiable Test",
                "type_tax_use": "purchase",
                "amount_type": "percent",
                "amount": 15.0,
                "tax_group_id": self.tax_reemb_15.tax_group_id.id,
                "l10n_ec_xml_fe_code": "4",
            }
        )
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        leg = self._add_reimbursement(move, tax_id=tax_modifiable.id, taxed_base=100.0)
        self.assertEqual(leg.iva_amount, 15.0)
        move.action_post()

        tax_modifiable.write({"amount": 18.0})
        leg.invalidate_recordset()
        self.assertEqual(leg.iva_amount, 15.0)

    def test_supplier_identification_and_type(self):
        """Supplier identification codes (04..08) and society rules handle all cases."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        partner_no_vat = self.Partner.create(
            {"name": "Supplier Without VAT", "country_id": self.env.ref("base.ec").id}
        )
        leg = self._add_reimbursement(move, partner_id=partner_no_vat.id)
        with self.assertRaisesRegex(UserError, "no identification number"):
            leg._l10n_ec_get_supplier_identification_type()

        leg.write({"partner_id": self.partner_cf.id})
        self.assertEqual(leg._l10n_ec_get_supplier_identification_type(), "07")

        partner_foreign = self.Partner.create(
            {
                "name": "Foreign Supplier",
                "vat": "EXT-998877",
                "l10n_latam_identification_type_id": self.env.ref(
                    "l10n_latam_base.it_fid"
                ).id,
                "country_id": self.env.ref("base.co").id,
            }
        )
        leg.write({"partner_id": partner_foreign.id})
        self.assertEqual(leg._l10n_ec_get_supplier_identification_type(), "08")

        leg.write({"partner_id": self.partner_passport.id})
        self.assertEqual(leg._l10n_ec_get_supplier_identification_type(), "06")

        partner_ec_passport = self.Partner.create(
            {
                "name": "EC Passport Supplier",
                "vat": "EC-PASS-01",
                "l10n_latam_identification_type_id": self.env.ref(
                    "l10n_ec.ec_passport"
                ).id,
                "country_id": self.env.ref("base.ec").id,
            }
        )
        leg.write({"partner_id": partner_ec_passport.id})
        self.assertEqual(leg._l10n_ec_get_supplier_identification_type(), "06")

        unsupported_id_type = (
            self.env["l10n_latam.identification.type"]
            .sudo()
            .create(
                {
                    "name": "Unsupported EC ID Type",
                    "country_id": self.env.ref("base.ec").id,
                }
            )
        )
        partner_unsupported = self.Partner.create(
            {
                "name": "Unsupported ID Supplier",
                "vat": "123456",
                "l10n_latam_identification_type_id": unsupported_id_type.id,
                "country_id": self.env.ref("base.ec").id,
            }
        )
        leg.write({"partner_id": partner_unsupported.id})
        with self.assertRaisesRegex(UserError, "no valid Ecuadorian identification"):
            leg._l10n_ec_get_supplier_identification_type()

        # Non-company partners carrying a public (6) or private-society (9) RUC
        # must still emit supplier type '02'.
        for ruc_vat in ("1760001550001", "1790012345001"):
            individual_society = self.Partner.create(
                {
                    "name": f"Individual With Society RUC {ruc_vat}",
                    "is_company": False,
                    "vat": ruc_vat,
                    "l10n_latam_identification_type_id": self.env.ref(
                        "l10n_ec.ec_ruc"
                    ).id,
                    "country_id": self.env.ref("base.ec").id,
                }
            )
            leg.write({"partner_id": individual_society.id})
            self.assertEqual(leg._l10n_ec_get_supplier_type(), "02")

    def test_immutability_when_move_not_draft(self):
        """Create, write, and unlink refuse when the move is not in draft state."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        leg = self._add_reimbursement(move)
        move.action_post()
        self.assertEqual(move.state, "posted")

        with self.assertRaises(UserError):
            self._add_reimbursement(move, sri_number="001-002-000000004")
        with self.assertRaises(UserError):
            leg.write({"taxed_base": 200.0})
        with self.assertRaises(UserError):
            leg.unlink()

        draft_move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        draft_leg = self._add_reimbursement(draft_move)
        with self.assertRaises(UserError):
            draft_leg.write({"move_id": move.id})

        move.button_draft()
        leg.write({"taxed_base": 120.0})
        self.assertEqual(leg.taxed_base, 120.0)
        leg.unlink()

    # ------------------------------------------------------------------
    # EDI: out_invoice (doc 41) & XSD validation
    # ------------------------------------------------------------------

    def test_reembolso_xml_out_invoice_doc_41_and_xsd(self):
        """An EC out_invoice emits header codDocReembolso 41 and passes XSD."""
        self.company.l10n_ec_invoice_version = "2.1.0"
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        self._add_reimbursement(move)
        move.action_post()

        edi_doc = move._get_edi_document(self.edi_format)
        xml = edi_doc._l10n_ec_render_xml_edi()
        self.assertTrue(edi_doc._l10n_ec_action_check_xsd(xml))

        self.assertIn("<codDoc>01</codDoc>", xml)
        self.assertIn("<codDocReembolso>41</codDocReembolso>", xml)
        self.assertIn(
            "<totalComprobantesReembolso>115.00</totalComprobantesReembolso>", xml
        )
        self.assertIn(
            "<totalBaseImponibleReembolso>100.00</totalBaseImponibleReembolso>", xml
        )
        self.assertIn("<totalImpuestoReembolso>15.00</totalImpuestoReembolso>", xml)
        self.assertIn(
            "<tipoIdentificacionProveedorReembolso>"
            "04"
            "</tipoIdentificacionProveedorReembolso>",
            xml,
        )
        self.assertIn("<tipoProveedorReembolso>01</tipoProveedorReembolso>", xml)
        self.assertIn("<reembolsoDetalle>", xml)
        self.assertIn("<estabDocReembolso>001</estabDocReembolso>", xml)
        self.assertIn("<ptoEmiDocReembolso>002</ptoEmiDocReembolso>", xml)
        self.assertIn("<secuencialDocReembolso>000000003</secuencialDocReembolso>", xml)
        self.assertIn(
            "<fechaEmisionDocReembolso>04/03/2026</fechaEmisionDocReembolso>", xml
        )
        self.assertIn("<codigoPorcentaje>4</codigoPorcentaje>", xml)
        self.assertIn("<tarifa>15.00</tarifa>", xml)
        self.assertIn("<baseImponibleReembolso>100.00</baseImponibleReembolso>", xml)
        self.assertIn("<impuestoReembolso>15.00</impuestoReembolso>", xml)
        self.assertIn(
            "<numeroautorizacionDocReemb>" + "1" * 49 + "</numeroautorizacionDocReemb>",
            xml,
        )
        self.assertLess(
            xml.index("<codDocReembolso>41</codDocReembolso>"),
            xml.index("</infoFactura>"),
        )
        self.assertLess(xml.index("</detalles>"), xml.index("<reembolsos>"))

    def test_no_legs_no_block_out_invoice(self):
        """An out_invoice without details emits no reembolso nodes and passes XSD."""
        move = self._l10n_ec_prepare_edi_out_invoice(
            partner=self.partner_ruc, auto_post=True
        )
        edi_doc = move._get_edi_document(self.edi_format)
        xml = edi_doc._l10n_ec_render_xml_edi()
        self.assertTrue(edi_doc._l10n_ec_action_check_xsd(xml))
        self.assertIn("<infoFactura>", xml)
        self.assertNotIn("reembolso", xml)
        self.assertNotIn("Reembolso", xml)

    # ------------------------------------------------------------------
    # EDI: purchase liquidation 03 & dynamic supplier / tax rates
    # ------------------------------------------------------------------

    def test_reembolso_xml_03_mixed_docs_and_society_supplier(self):
        """Liquidation 03 with 01 + 03 details and society supplier passes XSD."""
        move = self._l10n_ec_prepare_edi_liquidation()
        self._add_reimbursement(
            move,
            document_type_id=self.env.ref("l10n_ec.ec_dt_01").id,
            partner_id=self.partner_society.id,
            tax_id=self.tax_reemb_15.id,
            taxed_base=100.0,
        )
        self._add_reimbursement(
            move,
            document_type_id=self.env.ref("l10n_ec.ec_dt_03").id,
            partner_id=self.partner_dni.id,
            sri_number="001-002-000000004",
            tax_id=self.tax_reemb_5.id,
            taxed_base=200.0,
        )
        move.action_post()

        edi_doc = move._get_edi_document(self.edi_format)
        xml = edi_doc._l10n_ec_render_xml_edi()
        self.assertTrue(edi_doc._l10n_ec_action_check_xsd(xml))

        # Header always carries 41 and monetary total (300 + 25 = 325.00).
        self.assertIn("<codDocReembolso>41</codDocReembolso>", xml)
        self.assertIn(
            "<totalComprobantesReembolso>325.00</totalComprobantesReembolso>", xml
        )
        self.assertIn(
            "<totalBaseImponibleReembolso>300.00</totalBaseImponibleReembolso>", xml
        )
        self.assertIn("<totalImpuestoReembolso>25.00</totalImpuestoReembolso>", xml)
        # Detail-level supplier types and document codes.
        self.assertIn("<tipoProveedorReembolso>02</tipoProveedorReembolso>", xml)
        self.assertIn("<tipoProveedorReembolso>01</tipoProveedorReembolso>", xml)
        self.assertIn("<codDocReembolso>01</codDocReembolso>", xml)
        self.assertIn("<codDocReembolso>03</codDocReembolso>", xml)
        self.assertIn(
            "<tipoIdentificacionProveedorReembolso>"
            "05"
            "</tipoIdentificacionProveedorReembolso>",
            xml,
        )
        # 15% (code 4) and 5% (code 5).
        self.assertIn("<codigoPorcentaje>4</codigoPorcentaje>", xml)
        self.assertIn("<codigoPorcentaje>5</codigoPorcentaje>", xml)
        self.assertLess(
            xml.index("<totalComprobantesReembolso>"),
            xml.index("</infoLiquidacionCompra>"),
        )
        self.assertLess(xml.index("</detalles>"), xml.index("<reembolsos>"))

    def test_vat_zero_and_all_rates_pass_xsd(self):
        """VAT 0%/5%/8%/12%/14%/15% and rounding edges pass XSD without empty tags."""
        chart = self.env["account.chart.template"].with_company(self.company)
        tax_group_14 = chart.ref("tax_group_vat14")
        tax_reemb_14 = self.Tax.create(
            {
                "name": "VAT 14% Reimb Test",
                "type_tax_use": "purchase",
                "amount_type": "percent",
                "amount": 14.0,
                "tax_group_id": tax_group_14.id,
                "l10n_ec_xml_fe_code": "3",
            }
        )

        # Standalone VAT 0% emits <detalleImpuestos> with codigoPorcentaje 0.
        move_zero = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        self._add_reimbursement(
            move_zero,
            tax_id=self.tax_reemb_0.id,
            taxed_base=100.0,
        )
        move_zero.action_post()
        edi_zero = move_zero._get_edi_document(self.edi_format)
        xml_zero = edi_zero._l10n_ec_render_xml_edi()
        self.assertTrue(edi_zero._l10n_ec_action_check_xsd(xml_zero))
        self.assertIn("<codigoPorcentaje>0</codigoPorcentaje>", xml_zero)
        self.assertIn("<tarifa>0.00</tarifa>", xml_zero)
        self.assertIn(
            "<totalComprobantesReembolso>100.00</totalComprobantesReembolso>", xml_zero
        )

        # Rounding edge (10.01 * 15% = 1.50 -> 14.99% if inferred) + 8%, 12%, 14%.
        move_rates = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        self._add_reimbursement(
            move_rates,
            sri_number="001-002-000000010",
            tax_id=self.tax_reemb_15.id,
            taxed_base=10.01,
            iva_amount=1.50,
        )
        self._add_reimbursement(
            move_rates,
            sri_number="001-002-000000011",
            tax_id=self.tax_reemb_8.id,
            taxed_base=100.0,
        )
        self._add_reimbursement(
            move_rates,
            sri_number="001-002-000000012",
            tax_id=self.tax_reemb_12.id,
            taxed_base=100.0,
        )
        self._add_reimbursement(
            move_rates,
            sri_number="001-002-000000013",
            tax_id=tax_reemb_14.id,
            taxed_base=100.0,
        )
        move_rates.action_post()
        edi_rates = move_rates._get_edi_document(self.edi_format)
        xml_rates = edi_rates._l10n_ec_render_xml_edi()
        self.assertTrue(edi_rates._l10n_ec_action_check_xsd(xml_rates))
        self.assertIn("<codigoPorcentaje>4</codigoPorcentaje>", xml_rates)
        self.assertIn("<tarifa>15.00</tarifa>", xml_rates)
        self.assertIn("<codigoPorcentaje>8</codigoPorcentaje>", xml_rates)
        self.assertIn("<codigoPorcentaje>2</codigoPorcentaje>", xml_rates)
        self.assertIn("<codigoPorcentaje>3</codigoPorcentaje>", xml_rates)

    def test_reembolso_xml_buckets_06_07_and_tax_codes(self):
        """No-object and exempt buckets render codes 6 and 7 and pass XSD."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        self._add_reimbursement(
            move,
            no_tax_base=50.0,
            exempt_base=25.0,
        )
        # Also verify explicit no-object / exempt tax_id with taxed_base works.
        self._add_reimbursement(
            move,
            sri_number="001-002-000000020",
            tax_id=self.tax_reemb_no_obj.id,
            taxed_base=30.0,
        )
        self._add_reimbursement(
            move,
            sri_number="001-002-000000021",
            tax_id=self.tax_reemb_exempt.id,
            taxed_base=20.0,
        )
        move.action_post()

        edi_doc = move._get_edi_document(self.edi_format)
        xml = edi_doc._l10n_ec_render_xml_edi()
        self.assertTrue(edi_doc._l10n_ec_action_check_xsd(xml))
        self.assertIn("<codigoPorcentaje>4</codigoPorcentaje>", xml)
        self.assertIn("<codigoPorcentaje>6</codigoPorcentaje>", xml)
        self.assertIn("<codigoPorcentaje>7</codigoPorcentaje>", xml)
        self.assertIn(
            "<totalBaseImponibleReembolso>225.00</totalBaseImponibleReembolso>", xml
        )
        self.assertIn("<totalImpuestoReembolso>15.00</totalImpuestoReembolso>", xml)
        self.assertIn(
            "<totalComprobantesReembolso>240.00</totalComprobantesReembolso>", xml
        )

    def test_sri_number_and_auth_number_validation(self):
        """Malformed voucher or authorization numbers fail validation on save."""
        move = self._l10n_ec_prepare_edi_liquidation()
        for bad_sri in ("001-002-42", "001-002-00000000A", "01-002-000000003"):
            with self.assertRaises(ValidationError):
                self._add_reimbursement(
                    move,
                    document_type_id=self.env.ref("l10n_ec.ec_dt_03").id,
                    sri_number=bad_sri,
                )
        for bad_auth in ("12345", "1" * 50, "A" * 10):
            with self.assertRaises(ValidationError):
                self._add_reimbursement(move, auth_number=bad_auth)

        leg = self._add_reimbursement(
            move,
            document_type_id=self.env.ref("l10n_ec.ec_dt_03").id,
            auth_number="1234567890",
        )
        with self.assertRaises(ValidationError):
            leg.write({"sri_number": "001-002-42"})
        with self.assertRaises(ValidationError):
            leg.write({"auth_number": "12345"})

    def test_invalid_doc_type_refuses_emission(self):
        """An invalid document type code refuses XML emission."""
        bad_doc_type = self.env["l10n_latam.document.type"].create(
            {
                "name": "Invalid 1-Digit Doc Type",
                "code": "1",
                "country_id": self.env.ref("base.ec").id,
                "internal_type": "invoice",
            }
        )
        move_bad_doc = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        self._add_reimbursement(move_bad_doc, document_type_id=bad_doc_type.id)
        move_bad_doc.action_post()
        edi_bad_doc = move_bad_doc._get_edi_document(self.edi_format)
        with self.assertRaisesRegex(UserError, "invalid document type code"):
            edi_bad_doc._l10n_ec_render_xml_edi()

    def test_tax_without_xml_fe_code_refuses_emission(self):
        """A VAT tax without l10n_ec_xml_fe_code refuses XML emission."""
        tax_no_code = self.Tax.create(
            {
                "name": "VAT 15% Without SRI Code",
                "type_tax_use": "purchase",
                "amount_type": "percent",
                "amount": 15.0,
                "tax_group_id": self.tax_reemb_15.tax_group_id.id,
                "l10n_ec_xml_fe_code": False,
            }
        )
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        self._add_reimbursement(move, tax_id=tax_no_code.id, taxed_base=100.0)
        move.action_post()
        edi_doc = move._get_edi_document(self.edi_format)
        with self.assertRaisesRegex(UserError, "l10n_ec_xml_fe_code"):
            edi_doc._l10n_ec_render_xml_edi()

    # ------------------------------------------------------------------
    # Views & Form interaction
    # ------------------------------------------------------------------

    def test_reimbursement_page_on_both_forms(self):
        """The tab composes exactly once and exposes all editable fields."""
        bill_arch = self.env["account.move"].get_view()["arch"]
        self.assertEqual(bill_arch.count('name="l10n_ec_reimbursement"'), 1)
        self.assertNotIn('name="ice_amount"', bill_arch)
        for field_name in (
            "document_type_id",
            "partner_id",
            "sri_number",
            "issue_date",
            "auth_number",
            "tax_id",
            "taxed_base",
            "no_tax_base",
            "exempt_base",
            "iva_amount",
            "base_amount",
        ):
            self.assertIn(f'name="{field_name}"', bill_arch)

        liquidation_view = self.env.ref(LIQUIDATION_FORM_ID)
        liquidation_arch = self.env["account.move"].get_view(
            view_id=liquidation_view.id
        )["arch"]
        self.assertEqual(liquidation_arch.count('name="l10n_ec_reimbursement"'), 1)
        self.assertNotIn('name="ice_amount"', liquidation_arch)

    def test_reimbursement_tab_visibility(self):
        """Tab is visible only on EC out_invoice and purchase_liquidation."""
        out_form = self._l10n_ec_create_form_move(
            move_type="out_invoice",
            internal_type="invoice",
            partner=self.partner_ruc,
            latam_document_type=self.env.ref("l10n_ec.ec_dt_01"),
            use_payment_term=True,
        )
        self.assertFalse(out_form._get_modifier("reimbursement_ids", "invisible"))

        liq_form = self._l10n_ec_create_form_move(
            move_type="in_invoice",
            internal_type="purchase_liquidation",
            partner=self.partner_dni,
            latam_document_type=self.env.ref("l10n_ec.ec_dt_03"),
            use_payment_term=True,
            form_id=LIQUIDATION_FORM_ID,
        )
        self.assertFalse(liq_form._get_modifier("reimbursement_ids", "invisible"))

        bill_form = self._l10n_ec_create_form_move(
            move_type="in_invoice",
            internal_type="invoice",
            partner=self.partner_ruc,
            latam_document_type=self.env.ref("l10n_ec.ec_dt_01"),
            use_payment_term=True,
        )
        self.assertTrue(bill_form._get_modifier("reimbursement_ids", "invisible"))

        refund_form = self._l10n_ec_create_form_move(
            move_type="out_refund",
            internal_type="credit_note",
            partner=self.partner_ruc,
            latam_document_type=self.env.ref("l10n_ec.ec_dt_04"),
            use_payment_term=True,
        )
        self.assertTrue(refund_form._get_modifier("reimbursement_ids", "invisible"))

        non_ec_company = self.env["res.company"].create(
            {
                "name": "Non-EC Reimbursement Test Company",
                "country_id": self.env.ref("base.us").id,
                "account_fiscal_country_id": self.env.ref("base.us").id,
            }
        )
        self.env["account.journal"].create(
            {
                "name": "US Sales",
                "type": "sale",
                "code": "USS",
                "company_id": non_ec_company.id,
            }
        )
        non_ec_form = Form(
            self.env["account.move"]
            .with_company(non_ec_company)
            .with_context(default_move_type="out_invoice")
        )
        self.assertTrue(non_ec_form._get_modifier("reimbursement_ids", "invisible"))

    def test_form_entry_out_invoice(self):
        """Form entry on out_invoice computes VAT and total base automatically."""
        form = self._l10n_ec_create_form_move(
            move_type="out_invoice",
            internal_type="invoice",
            partner=self.partner_ruc,
            latam_document_type=self.env.ref("l10n_ec.ec_dt_01"),
            use_payment_term=True,
        )
        with form.reimbursement_ids.new() as line:
            line.partner_id = self.partner_society
            line.sri_number = "001-002-000000099"
            line.issue_date = date(2026, 3, 4)
            line.auth_number = "1" * 49
            line.tax_id = self.tax_reemb_15
            line.taxed_base = 100.0
            self.assertEqual(line.iva_amount, 15.0)
            self.assertEqual(line.base_amount, 100.0)
        invoice = form.save()
        invoice.action_post()
        edi_doc = invoice._get_edi_document(self.edi_format)
        xml = edi_doc._l10n_ec_render_xml_edi()
        self.assertTrue(edi_doc._l10n_ec_action_check_xsd(xml))

    # ------------------------------------------------------------------
    # Security: ACLs & multi-company record rule
    # ------------------------------------------------------------------

    def test_security_acls_and_multicompany_rule(self):
        """Accounting ACLs and multi-company record rule enforce proper boundaries."""
        move = self._l10n_ec_prepare_edi_out_invoice(partner=self.partner_ruc)
        leg = self._add_reimbursement(move)

        basic_user = new_test_user(
            self.env,
            login="reimb_basic_user",
            groups="base.group_user",
            company_id=self.company.id,
        )
        readonly_user = new_test_user(
            self.env,
            login="reimb_readonly_user",
            groups="account.group_account_readonly",
            company_id=self.company.id,
        )
        invoice_user = new_test_user(
            self.env,
            login="reimb_invoice_user",
            groups="account.group_account_invoice",
            company_id=self.company.id,
        )
        other_company = self.env["res.company"].create({"name": "Other Company EC"})
        other_company_user = new_test_user(
            self.env,
            login="reimb_other_company_user",
            groups="account.group_account_invoice",
            company_id=other_company.id,
        )

        Detail = self.env["l10n.ec.reimbursement.detail"]

        # Plain internal user has no access at all.
        with self.assertRaises(AccessError):
            Detail.with_user(basic_user).browse(leg.id).read(["sri_number"])
        with self.assertRaises(AccessError):
            Detail.with_user(basic_user).create(
                {
                    "move_id": move.id,
                    "partner_id": self.partner_ruc.id,
                    "sri_number": "001-002-000000050",
                    "issue_date": date(2026, 3, 4),
                    "auth_number": "1" * 49,
                    "no_tax_base": 10.0,
                }
            )

        # Readonly accounting user can read, cannot create/write/unlink.
        data = Detail.with_user(readonly_user).browse(leg.id).read(["sri_number"])
        self.assertEqual(data[0]["sri_number"], "001-002-000000003")
        with self.assertRaises(AccessError):
            Detail.with_user(readonly_user).browse(leg.id).write({"no_tax_base": 5.0})
        with self.assertRaises(AccessError):
            Detail.with_user(readonly_user).browse(leg.id).unlink()

        # Invoicing user in the same company has full CRUD on draft moves.
        created = Detail.with_user(invoice_user).create(
            {
                "move_id": move.id,
                "partner_id": self.partner_ruc.id,
                "sri_number": "001-002-000000051",
                "issue_date": date(2026, 3, 4),
                "auth_number": "1" * 49,
                "tax_id": self.tax_reemb_15.id,
                "taxed_base": 50.0,
            }
        )
        created.with_user(invoice_user).write({"taxed_base": 60.0})
        self.assertEqual(created.iva_amount, 9.0)
        created.with_user(invoice_user).unlink()

        # User from another company cannot read the record due to ir.rule.
        self.assertFalse(
            Detail.with_user(other_company_user).search([("id", "=", leg.id)])
        )
        with self.assertRaises(AccessError):
            Detail.with_user(other_company_user).browse(leg.id).read(["sri_number"])
