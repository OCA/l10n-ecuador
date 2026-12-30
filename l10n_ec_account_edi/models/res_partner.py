from odoo import models


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _l10n_ec_edi_identification(self):
        """Return the SRI identification number stored on the partner.

        In Odoo 20 the RUC stays on ``vat``, while the cédula and passport live
        in ``additional_identifiers``. The preferred legal identifier is the
        value the electronic documents must report.
        """
        self.ensure_one()
        _id_type, value = self._l10n_ec_get_identification_type()
        return value or self.vat or ""
