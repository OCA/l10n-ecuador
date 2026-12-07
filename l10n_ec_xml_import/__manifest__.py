{
    "name": "Ecuadorian SRI XML Import",
    "summary": "Import supplier facturas (01) and customer retenciones (07) from XML",
    "category": "Account",
    "countries": ["ec"],
    "author": "Odoo Community Association (OCA)",
    "maintainers": ["cormaza"],
    "website": "https://github.com/OCA/l10n-ecuador",
    "license": "AGPL-3",
    "version": "19.0.1.0.0",
    "depends": ["l10n_ec_account_edi", "l10n_ec_withhold"],
    "data": [
        "security/ir.model.access.csv",
        "data/res_partner_category_data.xml",
        "wizards/l10n_ec_xml_import_views.xml",
    ],
    "installable": True,
    "auto_install": False,
}
