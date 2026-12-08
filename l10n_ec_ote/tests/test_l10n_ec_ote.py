from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestL10nEcOte(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        city = cls.env["res.city"].create(
            {
                "name": "Test City",
                "zipcode": "0101",
                "country_id": cls.env.ref("base.ec").id,
                "state_id": cls.env.ref("base.state_ec_01").id,
            }
        )
        cls.parish = cls.env["l10n.ec.parish"].create(
            {
                "name": "Test Parish",
                "code": "010199",
                "city_id": city.id,
            }
        )

    def test_partner_parish(self):
        partner = self.env["res.partner"].create(
            {
                "name": "Ecuadorian Partner",
                "l10n_ec_parish_id": self.parish.id,
            }
        )
        self.assertEqual(partner.l10n_ec_parish_id, self.parish)

    def test_company_parish_follows_partner(self):
        company = self.env.company
        company.l10n_ec_parish_id = self.parish
        self.assertEqual(company.partner_id.l10n_ec_parish_id, self.parish)
