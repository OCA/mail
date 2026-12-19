# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "AhaSend",
    "summary": "Connect Odoo to AhaSend, the European email service",
    "version": "19.0.1.0.0",
    "category": "Social Network",
    "website": "https://github.com/OCA/mail",
    "author": "AhaSend B.V., Odoo Community Association (OCA)",
    "maintainers": ["MarkNLD"],
    "development_status": "Beta",
    "license": "AGPL-3",
    "application": False,
    "installable": True,
    "depends": ["mail"],
    "external_dependencies": {"python": ["requests"]},
    "data": [
        "wizards/res_config_settings_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "mail_ahasend/static/src/js/ahasend_error.esm.js",
        ],
    },
}
