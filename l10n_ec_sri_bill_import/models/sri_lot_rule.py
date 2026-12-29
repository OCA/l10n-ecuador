"""Where each vendor writes the lot of a line.

The XML of an invoice has no element for the lot. Vendors that state it use
the free-text ``detallesAdicionales`` of the line, each one in its own way:

    <detAdicional nombre="Lote:" valor="L:A123 V:05-2028"/>
    <detAdicional nombre="detAdicionalLote_Vence" valor="A123_31/08/2027"/>

A rule tells which ``detAdicional`` holds the lot and how to read it. Rules are
data: a vendor with a format of its own needs a new rule, not new code.
"""

import calendar
import datetime
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

#: Vendors hold no more than a lot and a date here: anything longer is not one.
MAX_VALUE_LENGTH = 500
#: Year the SRI formats use for "does not expire".
NO_EXPIRATION_YEAR = 9999

SPANISH_MONTHS = {
    "ene": 1,
    "feb": 2,
    "mar": 3,
    "abr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "ago": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dic": 12,
}

#: How each date format splits into (day, month, year); ``None`` is a part the
#: format does not state.
DATE_FORMATS = {
    "dmy": (r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$", (1, 2, 3)),
    "mdy": (r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$", (2, 1, 3)),
    "ymd": (r"^(\d{4})[/\-.]?(\d{2})[/\-.]?(\d{2})$", (3, 2, 1)),
    "my": (r"^(\d{1,2})[/\-.](\d{4})$", (None, 1, 2)),
    "my2": (r"^(\d{1,2})[/\-.](\d{2})$", (None, 1, 2)),
    "month_y2": (r"^([a-zA-Z]{3,4})[/\-. ](\d{2})$", (None, 1, 2)),
}


class L10nEcSriLotRule(models.Model):
    _name = "l10n_ec.sri.lot.rule"
    _description = "Rule to read the lot of an imported SRI invoice line"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(
        default=10,
        help="The first rule matching an additional detail is the one applied "
        "to it: the most specific rules go first.",
    )
    active = fields.Boolean(default=True)
    partner_id = fields.Many2one(
        "res.partner",
        string="Vendor",
        help="Leave it empty for a format several vendors share. The rules of "
        "a vendor are tried before the shared ones.",
    )
    name_pattern = fields.Char(
        string="Detail Name Pattern",
        required=True,
        help="Regular expression the 'nombre' of the additional detail must "
        "match, ignoring case. Example: ^Lote:$",
    )
    source = fields.Selection(
        [("value", "Value of the detail"), ("name", "Name of the detail")],
        string="Read From",
        default="value",
        required=True,
    )
    value_regex = fields.Char(
        string="Reading Pattern",
        required=True,
        help="Regular expression with the named groups (?P<lot>...) for the "
        "lot and (?P<expiration>...) for the expiration date. One of them is "
        "enough: a vendor that writes them in two details needs two rules.",
    )
    date_format = fields.Selection(
        [
            ("dmy", "Day/Month/Year (31/08/2027)"),
            ("mdy", "Month/Day/Year (8/31/2027)"),
            ("ymd", "Year/Month/Day (2027/08/31 or 20270831)"),
            ("my", "Month/Year (08/2027): last day of the month"),
            ("my2", "Month/Two-digit year (08/27): last day of the month"),
            ("month_y2", "Spanish month-Two-digit year (ago-27): last day"),
        ],
        help="How the vendor writes the expiration date.",
    )
    notes = fields.Text()
    test_name = fields.Char(
        string="Detail Name to Try",
        help="Paste the 'nombre' of an additional detail of a real document.",
    )
    test_value = fields.Char(
        string="Detail Value to Try",
        help="Paste the 'valor' of an additional detail of a real document.",
    )
    test_result = fields.Char(compute="_compute_test_result")

    @api.constrains("name_pattern", "value_regex", "date_format")
    def _check_patterns(self):
        for rule in self:
            for label, pattern in (
                (self.env._("Detail Name Pattern"), rule.name_pattern),
                (self.env._("Reading Pattern"), rule.value_regex),
            ):
                try:
                    compiled = re.compile(pattern or "")
                except re.error as error:
                    raise ValidationError(
                        self.env._(
                            "%(field)s is not a valid regular expression: %(error)s",
                            field=label,
                            error=error,
                        )
                    ) from error
            groups = compiled.groupindex
            if "lot" not in groups and "expiration" not in groups:
                raise ValidationError(
                    self.env._(
                        "The reading pattern needs the named group (?P<lot>...), "
                        "(?P<expiration>...) or both."
                    )
                )
            if "expiration" in groups and not rule.date_format:
                raise ValidationError(
                    self.env._(
                        "Choose the date format: the reading pattern reads an "
                        "expiration date."
                    )
                )

    @api.depends(
        "name_pattern",
        "source",
        "value_regex",
        "date_format",
        "test_name",
        "test_value",
    )
    def _compute_test_result(self):
        for rule in self:
            if not rule.test_name and not rule.test_value:
                rule.test_result = False
                continue
            try:
                found = rule._read(rule.test_name or "", rule.test_value or "")
            except re.error:
                rule.test_result = self.env._("A pattern is not valid.")
                continue
            if found is None:
                rule.test_result = self.env._("The rule does not apply to this detail.")
                continue
            rule.test_result = "; ".join(
                self.env._(
                    "Lot: %(lot)s - Expiration: %(expiration)s",
                    lot=lot or "-",
                    expiration=expiration or "-",
                )
                for lot, expiration in found
            )

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------

    @api.model
    def _read_lots(self, details, partner):
        """The lots a vendor states in the additional details of a line.

        :param details: list of (nombre, valor) of the ``detAdicional`` nodes
        :return: list of (lot name, expiration date); either may be ``False``.
            One item is the lot of the line. Several mean the line arrived in
            several lots.
        """
        rules = self.search([("partner_id", "in", (False, partner.id))]).sorted(
            lambda rule: (not rule.partner_id, rule.sequence, rule.id)
        )
        found = []
        for name, value in details:
            for rule in rules:
                read = rule._read(name, value)
                if read is not None:
                    found += read
                    break
        lots = list(dict.fromkeys(lot for lot, _expiration in found if lot))
        if len(lots) > 1:
            expiration_by_lot = {}
            for lot, expiration in found:
                if lot and expiration:
                    expiration_by_lot.setdefault(lot, expiration)
            return [(lot, expiration_by_lot.get(lot, False)) for lot in lots]
        # A lot and a date read from two details belong together.
        expiration = next((date for _lot, date in found if date), False)
        if not lots and not expiration:
            return []
        return [(lots[0] if lots else False, expiration)]

    def _read(self, name, value):
        """Apply this rule to one additional detail.

        :return: ``None`` when the rule does not apply, else a list of
            (lot name, expiration date).
        """
        self.ensure_one()
        name = (name or "").strip()[:MAX_VALUE_LENGTH]
        value = (value or "").strip()[:MAX_VALUE_LENGTH]
        if not re.search(self.name_pattern, name, re.IGNORECASE):
            return None
        target = name if self.source == "name" else value
        found = []
        for match in re.finditer(self.value_regex, target, re.IGNORECASE):
            groups = match.groupdict()
            lot = (groups.get("lot") or "").strip() or False
            expiration = self._parse_date(groups.get("expiration"), self.date_format)
            if lot or expiration:
                found.append((lot, expiration))
        return found or None

    @api.model
    def _parse_date(self, text, date_format):
        """``text`` as a date, or ``False`` when it is not one."""
        pattern, order = DATE_FORMATS.get(date_format) or (None, None)
        match = pattern and re.match(pattern, (text or "").strip())
        if not match:
            return False
        day, month, year = (
            match.group(position) if position else None for position in order
        )
        try:
            month = SPANISH_MONTHS[month.lower()] if month.isalpha() else int(month)
            year = int(year) + (2000 if len(year) == 2 else 0)
            if year >= NO_EXPIRATION_YEAR:
                return False
            day = int(day) if day else calendar.monthrange(year, month)[1]
            return datetime.date(year, month, day)
        except (KeyError, ValueError, calendar.IllegalMonthError):
            return False
