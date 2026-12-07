from odoo import api, models


class AccountTax(models.Model):
    _inherit = "account.tax"

    @api.model
    def _prepare_base_line_grouping_key(self, base_line):
        """Split the generated tax lines of a withholding per invoice and tax support.

        In 19.0, ``_prepare_tax_lines`` aggregates tax lines by the grouping
        key returned here, writes it onto the generated tax lines, and matches
        existing tax lines against it. Adding the withholding dimensions keeps
        tax lines split per invoice and tax support without affecting the
        withheld amounts (which sit on the basis lines).
        """
        res = super()._prepare_base_line_grouping_key(base_line)
        record = base_line["record"]
        if isinstance(record, models.Model) and record._name == "account.move.line":
            self._l10n_ec_add_withhold_grouping_key(res, record)
        return res

    @api.model
    def _prepare_tax_line_repartition_grouping_key(self, tax_line):
        """Read the withholding keys back off an existing tax line.

        The two grouping-key builders must stay consistent with each other
        (see the parent ``account.tax`` docstring in ``account``), otherwise
        every recompute would fail to match the tax lines it just generated
        and delete/recreate them.
        """
        res = super()._prepare_tax_line_repartition_grouping_key(tax_line)
        record = tax_line["record"]
        if isinstance(record, models.Model) and record._name == "account.move.line":
            self._l10n_ec_add_withhold_grouping_key(res, record)
        return res

    @api.model
    def _l10n_ec_add_withhold_grouping_key(self, grouping_key, line):
        """Add the withholding dimensions to ``grouping_key``, in place.

        Only the basis lines of a withholding carry an invoice, so ordinary
        invoices, purchases and refunds keep the base grouping key untouched.
        """
        if not line.l10n_ec_invoice_withhold_id:
            return
        grouping_key["l10n_ec_invoice_withhold_id"] = (
            line.l10n_ec_invoice_withhold_id.id
        )
        grouping_key["l10n_ec_tax_support"] = line._get_l10n_ec_tax_support()
