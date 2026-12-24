{
    "name": "Ecuadorian SRI Received Documents Import",
    "summary": "Create vendor bills and credit notes from the SRI, by access key "
    "or from the received documents TXT report",
    "category": "Account",
    "countries": ["ec"],
    "author": "Solnustec, Odoo Community Association (OCA)",
    "maintainers": ["JaimeCabrera"],
    "website": "https://github.com/OCA/l10n-ecuador",
    "license": "AGPL-3",
    "version": "19.0.1.0.0",
    "development_status": "Beta",
    "depends": ["l10n_ec_account_edi"],
    "data": [
        "security/ir.model.access.csv",
        "security/sri_received_document_rules.xml",
        "data/ir_cron.xml",
        "wizard/sri_import_wizard_views.xml",
        "views/sri_received_document_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "installable": True,
    "auto_install": False,
}
